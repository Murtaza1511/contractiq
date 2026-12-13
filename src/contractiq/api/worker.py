"""Worker process. Durability is the database, not an in-process background task."""

import argparse
import os
import signal
import time
import uuid
from datetime import UTC, datetime

from contractiq.api.executor import execute_job
from contractiq.api.store import JobRecord, ServingStore
from contractiq.config import ServingBudgetError, Settings, get_settings, require_serving_budget
from contractiq.ingestion.store import DocumentRepository
from contractiq.logging import configure_logging, get_logger
from contractiq.ops.health import clear_worker_status, write_worker_status
from contractiq.ops.permissions import assert_service_identity, assert_serving_tree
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
) -> JobRecord | None:
    moment = now or datetime.now(UTC)
    store.recover(now=moment)
    job = store.claim_next(owner or uuid.uuid4().hex, now=moment, lease_seconds=settings.serving_lease_seconds)
    if job is None:
        return None
    execute_job(job, store=store, documents=documents, settings=settings, model=model, parser=parser)
    return job


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run queued ContractIQ extractions.")
    parser.add_argument("--once", action="store_true", help="Claim at most one job and exit.")
    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_level)
    if not settings.openrouter_api_key:
        raise SystemExit("OPENROUTER_API_KEY is required to run the worker")
    try:
        cap = require_serving_budget(settings.serving_budget_usd)
    except ServingBudgetError as exc:
        raise SystemExit(str(exc)) from None
    _log.info("serving_budget_configured", serving_budget_usd=str(cap))
    os.umask(0o077)
    root = settings.data_dir / "serving"
    try:
        assert_service_identity(settings.service_user)
        assert_serving_tree(root)
    except OSError as exc:
        raise SystemExit(str(exc)) from None
    store = ServingStore(root / "serving.sqlite")
    documents = DocumentRepository(root / "documents.sqlite", root / "blobs")
    from contractiq.extraction.openrouter import OpenRouterModel

    model = OpenRouterModel(
        api_key=settings.openrouter_api_key,
        base_url=settings.openrouter_base_url,
        max_retries=settings.max_retries,
    )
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
                job = run_once(store=store, documents=documents, settings=settings, model=model, parser=reader)
            except Exception as exc:
                _log.error("worker_iteration_failed", stage="worker", error_type=type(exc).__name__)
                job = None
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
