"""Worker process. Durability is the database, not an in-process background task."""

import argparse
import os
import signal
import time
import uuid
from datetime import UTC, datetime

from pydantic import ValidationError

from contractiq.api.executor import execute_job, require_serving_retry_limit
from contractiq.api.backend import open_serving_store
from contractiq.api.store import JobRecord, ServingStore
from contractiq.config import ServingBudgetError, Settings, get_settings, require_serving_budget
from contractiq.ingestion.store import DocumentRepository
from contractiq.logging import configure_logging, get_logger
from contractiq.ops.health import clear_worker_status, write_worker_status
from contractiq.ops.permissions import assert_service_identity, assert_serving_tree
from contractiq.api.services.lifecycle import drain_cleanup, drain_deletions
from contractiq.security.staging import CloudStagingError, require_cloud_runtime
from contractiq.storage.factory import open_object_store
from contractiq.parsing.pypdfium_parser import PdfiumParser

_log = get_logger(component="worker")


def run_once(
    *,
    store: ServingStore,
    documents: DocumentRepository,
    settings: Settings,
    model,
    parser=None,
    owner: str | None = None,
    now: datetime | None = None,
    objects=None,
) -> JobRecord | None:
    require_serving_retry_limit(model)
    moment = now or datetime.now(UTC)
    store.recover(now=moment)
    worker_owner = owner or uuid.uuid4().hex
    job = store.claim_next(worker_owner, now=moment, lease_seconds=settings.serving_lease_seconds)
    if job is None:
        return None
    if hasattr(store, "list_open_deletions"):
        drain_deletions(store, objects, job.tenant_id, owner=worker_owner)
    if objects is not None and hasattr(store, "list_cleanup"):
        drain_cleanup(store, objects, job.tenant_id, owner=worker_owner)
    execute_job(job, store=store, documents=documents, settings=settings, model=model, parser=parser, now=now, objects=objects)
    return job


def serving_client(settings: Settings, **overrides):
    """Build the worker's provider client. Retries stay off after dispatch.

    Research scripts pass `settings.max_retries` themselves. This function does
    not read that setting, and a caller cannot turn retries back on.
    """
    if settings.extraction_provider == "offline":
        if settings.require_tls:
            raise SystemExit("CONTRACTIQ_REQUIRE_TLS refuses the offline demonstration provider")
        from contractiq.extraction.offline import OfflineDemoModel

        return OfflineDemoModel()
    from contractiq.extraction.openrouter import OpenRouterModel

    arguments = {
        "api_key": settings.openrouter_api_key,
        "base_url": settings.openrouter_base_url,
        "max_retries": 0,
    }
    arguments.update(overrides)
    arguments["max_retries"] = 0
    return OpenRouterModel(**arguments)


def load_settings() -> Settings:
    """Load worker settings. An illegal glyph-recovery value stops the process."""
    try:
        return get_settings()
    except ValidationError as exc:
        glyph_errors = [
            item
            for item in exc.errors()
            if "glyph_recovery" in item.get("loc", ()) or "CONTRACTIQ_GLYPH_RECOVERY" in item.get("loc", ())
        ]
        if glyph_errors and len(glyph_errors) == len(exc.errors()):
            raise SystemExit(str(glyph_errors[0]["msg"])) from None
        raise


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run queued ContractIQ extractions.")
    parser.add_argument("--once", action="store_true", help="Claim at most one job and exit.")
    args = parser.parse_args(argv)
    settings = load_settings()
    configure_logging(settings.log_level)
    try:
        require_cloud_runtime(settings, process="worker")
    except CloudStagingError as exc:
        raise SystemExit(str(exc)) from None
    if settings.extraction_provider == "offline":
        if settings.require_tls:
            raise SystemExit("CONTRACTIQ_REQUIRE_TLS refuses the offline demonstration provider")
        _log.info("extraction_provider_offline", simulated=True, provider="offline-demo")
    elif not settings.openrouter_api_key:
        raise SystemExit("OPENROUTER_API_KEY is required to run the worker")
    try:
        cap = require_serving_budget(settings.serving_budget_usd)
    except ServingBudgetError as exc:
        raise SystemExit(str(exc)) from None
    _log.info("serving_budget_configured", serving_budget_usd=str(cap))
    _log.info("extraction_provider_selected", provider=settings.extraction_provider)
    os.umask(0o077)
    root = settings.data_dir / "serving"
    try:
        assert_service_identity(settings.service_user)
        assert_serving_tree(root)
    except OSError as exc:
        raise SystemExit(str(exc)) from None
    store = open_serving_store(settings, role="worker")
    documents = DocumentRepository(root / "documents.sqlite", root / "blobs")
    objects = open_object_store(settings, blob_dir=root / "blobs")
    model = serving_client(settings)
    reader = PdfiumParser()
    stop = False

    def _handle_stop(signum: int, _frame: object) -> None:
        nonlocal stop
        stop = True
        _log.info("worker_shutdown_requested", signal=int(signum))

    previous_term = signal.signal(signal.SIGTERM, _handle_stop)
    previous_int = signal.signal(signal.SIGINT, _handle_stop)
    write_worker_status(root)
    try:
        while not stop:
            try:
                if hasattr(store, "list_open_deletion_organizations"):
                    for organization_id in store.list_open_deletion_organizations():
                        drain_deletions(store, objects, organization_id, owner="worker-deletion")
                        if objects is not None and hasattr(store, "list_cleanup"):
                            drain_cleanup(store, objects, organization_id, owner="worker-cleanup")
                job = run_once(store=store, documents=documents, settings=settings, model=model, parser=reader, objects=objects)
            except Exception as exc:
                _log.error("worker_iteration_failed", stage="worker", error_type=type(exc).__name__)
                job = None
            write_worker_status(root)
            if args.once or stop:
                return
            if job is None:
                time.sleep(1)
    finally:
        signal.signal(signal.SIGTERM, previous_term)
        signal.signal(signal.SIGINT, previous_int)
        clear_worker_status(root)


if __name__ == "__main__":
    main()
