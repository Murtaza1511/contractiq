"""Run one leased job. The provider is whatever model the caller passes in."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from contractiq.api.budget_ledger import LedgerBudget
from contractiq.api.errors import ApiError
from contractiq.api.store import JobRecord, ServingStore, serving_cap
from contractiq.catalog.fields import load_catalog
from contractiq.config import OUTPUT_TOKEN_RESERVE, Settings
from contractiq.extraction.assemble import assemble_output
from contractiq.extraction.context import FullDocumentContext
from contractiq.extraction.pipeline import ExtractionPipeline
from contractiq.extraction.prompt import load_prompt
from contractiq.extraction.provider import Completion, LanguageModel
from contractiq.api.services.lifecycle import materialized_pdf
from contractiq.ingestion.store import DocumentRepository
from contractiq.logging import get_logger
from contractiq.storage.base import ObjectStore
from contractiq.parsing.document import ParsedDocument
from contractiq.parsing.errors import ParserError
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.schema.models import ExtractedField


class DocumentParser(Protocol):
    def parse(self, path: Path) -> ParsedDocument: ...

_log = get_logger(component="serving")


class ServingRetryError(RuntimeError):
    """Serving execution was given a client that can send another HTTP attempt."""


def require_serving_retry_limit(model: object) -> None:
    """Reject a serving call when the client declares internal retries.

    Research scripts construct their own client and do not call this. A test
    double that does not declare a retry count is left alone.
    """
    if not hasattr(model, "_max_retries") and not hasattr(model, "max_retries"):
        return
    retries = getattr(model, "_max_retries", getattr(model, "max_retries", 0))
    if retries != 0:
        raise ServingRetryError("serving execution requires a client with max_retries=0")


class DispatchingModel:
    """Mark the provider call before it starts, and store the response before returning it.

    A failure after that mark leaves the reservation unsettled. The worker then
    records outcome_unknown. A provider status is not treated as proof of zero cost.
    """

    preserve_unsettled_failure = True

    def __init__(
        self,
        inner: LanguageModel,
        store: ServingStore,
        job_id: str,
        settings: Settings,
        lease_owner: str | None = None,
        now=None,
    ) -> None:
        self._inner = inner
        self._store = store
        self._job_id = job_id
        self._settings = settings
        self._lease_owner = lease_owner
        self._now = now

    def complete(self, **kwargs) -> Completion:
        from datetime import UTC, datetime

        now = self._now or datetime.now(UTC)
        self._store.mark_dispatched(
            self._job_id,
            now=now,
            lease_seconds=self._settings.serving_lease_seconds,
            lease_owner=self._lease_owner,
        )
        completion = self._inner.complete(**kwargs)
        current = self._store.job(self._job_id)
        self._store.save_provider_response(
            request_id=str(kwargs["request_id"]),
            job_id=self._job_id,
            reservation_id=self._store.open_reservation_id(self._job_id),
            generation_id=completion.generation_id,
            document_sha256="" if current is None else current.document_id,
            actual_model=completion.actual_model,
            provider=completion.provider,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            provider_usd=(
                completion.provider_cost_raw
                if getattr(completion, "provider_cost_state", "") == "malformed"
                else completion.provider_cost_usd
            ),
            content=completion.content,
            lease_owner=self._lease_owner,
            now=now,
        )
        return completion


def execute_job(
    job: JobRecord,
    *,
    store: ServingStore,
    documents: DocumentRepository,
    settings: Settings,
    model: LanguageModel,
    parser: DocumentParser | None = None,
    now=None,
    objects: ObjectStore | None = None,
) -> None:
    require_serving_retry_limit(model)
    reader = parser or PdfiumParser()
    try:
        _run(job, store=store, documents=documents, settings=settings, model=model, parser=reader, now=now, objects=objects)
    except Exception:
        _record_interrupted(store, job.job_id, now=now)
        raise


def reconcile_job(
    job_id: str,
    *,
    store: ServingStore,
    documents: DocumentRepository,
    settings: Settings,
    parser: DocumentParser | None = None,
    expected_generation_id: str | None = None,
    objects: ObjectStore | None = None,
) -> None:
    """Finish a job from a stored provider response. This does not call a model."""
    job = store.job(job_id)
    if job is None or job.status != "outcome_unknown":
        raise ApiError(409, "outcome_unknown", "Only an uncertain extraction can be reconciled.")
    response = _response_to_assemble(store, job_id)
    if str(response.get("job_id")) != job.job_id:
        raise ApiError(409, "reconcile_rejected", "The stored response is not bound to this job.")
    generation_id = response.get("generation_id")
    if not _generation_id_ok(generation_id):
        raise ApiError(409, "reconcile_rejected", "The stored response has no usable generation id.")
    if expected_generation_id is not None and expected_generation_id != generation_id:
        raise ApiError(409, "reconcile_rejected", "The generation id does not match the stored response.")
    bound_document = str(response.get("document_sha256") or "")
    if bound_document and bound_document != job.document_id:
        raise ApiError(409, "reconcile_rejected", "The stored response is not bound to this document.")
    reader = parser or PdfiumParser()
    try:
        with materialized_pdf(
            store=store,
            documents=documents,
            objects=objects,
            tenant_id=job.tenant_id,
            document_id=job.document_id,
        ) as blob:
            parsed = reader.parse(blob)
            parsed = _maybe_shadow(settings, blob, parsed, job_id=job.job_id, document_id=job.document_id)
    except ApiError as exc:
        if exc.code == "not_found":
            raise
        raise ApiError(409, "reconcile_rejected", "The document blob is not inside document storage.") from exc
    catalog = load_catalog()
    try:
        fields, issues, schema_ok = assemble_output(
            str(response["content"]),
            document=parsed,
            active_fields=catalog.active_fields,
        )
    except Exception:
        raise ApiError(409, "reconcile_rejected", "The stored response could not be assembled.") from None
    if not schema_ok:
        raise ApiError(409, "reconcile_rejected", "The stored response could not be assembled.")
    prompt = load_prompt(settings.prompt_version)
    store.settle_open_reservations(job_id)
    store.complete_job(
        job_id,
        _result_row(
            job,
            prompt_sha1=prompt.content_sha1,
            schema_version=settings.schema_version,
            parser_name=parsed.parser_name,
            parser_version=parsed.parser_version,
            actual_model=None if response["actual_model"] is None else str(response["actual_model"]),
            generation_id=None if response["generation_id"] is None else str(response["generation_id"]),
            input_tokens=int(response["input_tokens"]),
            output_tokens=int(response["output_tokens"]),
            estimated_usd=None,
            provider_usd=None if response["provider_usd"] is None else str(response["provider_usd"]),
            debited_usd=store.debited_total(job_id),
            fields=fields,
            issues=issues,
        ),
    )
    _log.info(
        "job_reconciled",
        job_id=job_id,
        document_id=job.document_id,
        stage="reconcile",
        status="completed",
    )


def _run(
    job: JobRecord,
    *,
    store: ServingStore,
    documents: DocumentRepository,
    settings: Settings,
    model: LanguageModel,
    parser: DocumentParser,
    now=None,
    objects: ObjectStore | None = None,
) -> None:
    lease_owner = job.lease_owner
    moment = now
    if lease_owner:
        from datetime import UTC, datetime

        store.renew_lease(
            job.job_id,
            lease_owner=lease_owner,
            now=moment or datetime.now(UTC),
            lease_seconds=settings.serving_lease_seconds,
        )
    try:
        with materialized_pdf(
            store=store,
            documents=documents,
            objects=objects,
            tenant_id=job.tenant_id,
            document_id=job.document_id,
        ) as blob:
            try:
                parsed = parser.parse(blob)
            except ParserError:
                store.fail_job(job.job_id, "invalid_pdf", lease_owner=lease_owner, now=moment)
                _log.info("job_finished", job_id=job.job_id, document_id=job.document_id, stage="parse", status="failed", error_code="invalid_pdf")
                return
            parsed = _maybe_shadow(settings, blob, parsed, job_id=job.job_id, document_id=job.document_id)
            _extract_parsed(
                job,
                store=store,
                settings=settings,
                model=model,
                parsed=parsed,
                lease_owner=lease_owner,
                moment=moment,
                now=now,
            )
            return
    except ApiError as exc:
        code = "not_found" if exc.code == "not_found" else "storage_rejected"
        store.fail_job(job.job_id, code, lease_owner=lease_owner, now=moment)
        _log.info(
            "job_finished",
            job_id=job.job_id,
            document_id=job.document_id,
            stage="storage",
            status="failed",
            error_code=code,
        )
        return


def _extract_parsed(
    job: JobRecord,
    *,
    store: ServingStore,
    settings: Settings,
    model: LanguageModel,
    parsed: ParsedDocument,
    lease_owner: str | None,
    moment,
    now=None,
) -> None:
    if settings.context_strategy != "full":
        store.fail_job(job.job_id, "unsupported_context", lease_owner=lease_owner, now=moment)
        return
    catalog = load_catalog()
    context = FullDocumentContext().build(parsed, catalog.active_fields, settings.context_token_budget)
    prompt = load_prompt(settings.prompt_version)
    cap = serving_cap(settings.pilot_budget_usd, settings.dev_eval_budget_usd, settings.serving_budget_usd)
    pipeline = ExtractionPipeline(
        model=DispatchingModel(model, store, job.job_id, settings, lease_owner=job.lease_owner, now=now),
        catalog=catalog,
        prompt=prompt,
        budget=LedgerBudget(
            store,
            job.job_id,
            cap_usd=cap,
            safety_multiplier=settings.cost_safety_multiplier,
            output_token_reserve=OUTPUT_TOKEN_RESERVE,
            lease_owner=lease_owner,
            now=moment,
        ),
        requested_model=job.requested_model,
        timeout_s=settings.request_timeout_s,
        ocr_min_alnum_chars=settings.ocr_min_alnum_chars,
        schema_version=settings.schema_version,
        store=None,
        run_id=None,
    )
    extraction = pipeline.extract_document(
        document_id=job.document_id,
        contract_id=None,
        parsed=parsed,
        context=context,
    )
    if extraction.status != "completed":
        store.fail_job(job.job_id, extraction.status, lease_owner=lease_owner, now=moment)
        _log.info(
            "job_finished",
            job_id=job.job_id,
            document_id=job.document_id,
            stage="execution",
            status="failed",
            error_code=extraction.status,
        )
        return
    attempts = extraction.attempts
    store.complete_job(
        job.job_id,
        _result_row(
            job,
            prompt_sha1=prompt.content_sha1,
            schema_version=settings.schema_version,
            parser_name=parsed.parser_name,
            parser_version=parsed.parser_version,
            actual_model=_last(attempts, "actual_model"),
            generation_id=_last(attempts, "generation_id"),
            input_tokens=_sum_int(attempts, "input_tokens"),
            output_tokens=_sum_int(attempts, "output_tokens"),
            estimated_usd=_sum_decimal(attempts, "estimated_usd"),
            provider_usd=_sum_decimal(attempts, "provider_usd"),
            debited_usd=_sum_decimal(attempts, "debited_usd"),
            fields=extraction.fields,
            issues=extraction.issues,
        ),
        lease_owner=lease_owner,
        now=moment,
    )
    _log.info(
        "job_finished",
        job_id=job.job_id,
        document_id=job.document_id,
        stage="execution",
        status="completed",
    )


def _record_interrupted(store: ServingStore, job_id: str, *, now=None) -> None:
    current = store.job(job_id)
    if current is None or current.status in {"completed", "failed", "outcome_unknown"}:
        return
    if current.provider_dispatched:
        reason = store.interrupt_reason(job_id)
        store.mark_outcome_unknown(job_id, reason, lease_owner=current.lease_owner, now=now)
        _log.error(
            "job_interrupted",
            job_id=job_id,
            document_id=current.document_id,
            stage="execution",
            status="outcome_unknown",
            error_code=reason,
        )
        return
    store.fail_job(job_id, "unexpected", lease_owner=current.lease_owner, now=now)
    _log.error(
        "job_interrupted",
        job_id=job_id,
        document_id=current.document_id,
        stage="execution",
        status="failed",
        error_code="unexpected",
    )


def _response_to_assemble(store: ServingStore, job_id: str) -> dict:
    """Use the unfinished request's own response. Do not borrow another request's body."""
    open_rows = store.open_reservations(job_id)
    if open_rows:
        for row in open_rows:
            if store.response_for_open_reservation(job_id, str(row["reservation_id"])) is None:
                raise ApiError(409, "reconcile_rejected", "An uncertain request has no stored response.")
        matched = store.response_for_open_reservation(job_id, str(open_rows[-1]["reservation_id"]))
        if matched is None:
            raise ApiError(409, "reconcile_rejected", "An uncertain request has no stored response.")
        return matched
    responses = store.provider_responses(job_id)
    if not responses:
        raise ApiError(409, "outcome_unknown", "No stored provider response is available to reconcile.")
    return responses[-1]


def _generation_id_ok(value: object) -> bool:
    if not isinstance(value, str) or not value or len(value) > 128:
        return False
    return all(character.isalnum() or character in "-_." for character in value)


def _result_row(
    job: JobRecord,
    *,
    prompt_sha1: str,
    schema_version: str,
    parser_name: str,
    parser_version: str,
    actual_model: str | None,
    generation_id: str | None,
    input_tokens: int | None,
    output_tokens: int | None,
    estimated_usd: str | None,
    provider_usd: str | None,
    debited_usd: str | None,
    fields: list[ExtractedField],
    issues,
) -> dict:
    return {
        "job_id": job.job_id,
        "prompt_sha1": prompt_sha1,
        "schema_version": schema_version,
        "parser_name": parser_name,
        "parser_version": parser_version,
        "requested_model": job.requested_model,
        "actual_model": actual_model,
        "generation_id": generation_id,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "estimated_usd": estimated_usd,
        "provider_usd": provider_usd,
        "debited_usd": debited_usd,
        "fields_json": json.dumps([_field_payload(field) for field in fields]),
        "issues_json": json.dumps(
            [{"category": issue.category.value, "field_id": issue.field_id} for issue in issues]
        ),
    }


def _maybe_shadow(
    settings: Settings,
    path: Path,
    parsed: ParsedDocument,
    *,
    job_id: str,
    document_id: str,
) -> ParsedDocument:
    """Measure edge glyphs. The returned document is the object that was parsed."""
    if settings.glyph_recovery != "shadow":
        return parsed
    from contractiq.parsing.glyph_shadow import inspect_document, log_shadow

    try:
        log_shadow(inspect_document(path, parsed), job_id=job_id, document_id=document_id)
    except Exception as exc:
        _log.info(
            "glyph_shadow_failed",
            job_id=job_id,
            document_id=document_id,
            error_type=type(exc).__name__,
        )
    return parsed


def _field_payload(field: ExtractedField) -> dict:
    return {
        "field_id": field.field_id,
        "state": field.state.value,
        "value": field.value,
        "failure_detail": field.failure_detail,
        "evidence": [
            {
                "quote": span.quote,
                "page_number": span.page_number,
                "existence": span.existence.value,
                "lexical_support": span.lexical_support.value,
                "semantic_support": span.semantic_support.value,
            }
            for span in field.evidence
        ],
    }


def _last(attempts, name: str):
    if not attempts:
        return None
    return getattr(attempts[-1], name)


def _sum_int(attempts, name: str) -> int | None:
    if not attempts:
        return None
    return sum(int(getattr(item, name) or 0) for item in attempts)


def _sum_decimal(attempts, name: str) -> str | None:
    if not attempts:
        return None
    total = Decimal("0")
    seen = False
    for item in attempts:
        value = getattr(item, name)
        if value is None:
            continue
        total += Decimal(value)
        seen = True
    if not seen:
        return None
    return str(total)
