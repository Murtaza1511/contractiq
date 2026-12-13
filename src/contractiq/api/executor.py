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
from contractiq.ingestion.store import DocumentRepository
from contractiq.logging import get_logger
from contractiq.parsing.document import ParsedDocument
from contractiq.parsing.errors import ParserError
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.schema.models import ExtractedField


class DocumentParser(Protocol):
    def parse(self, path: Path) -> ParsedDocument: ...

_log = get_logger(component="serving")


class DispatchingModel:
    """Mark the provider call before it starts, and store the response before returning it."""

    def __init__(self, inner: LanguageModel, store: ServingStore, job_id: str, settings: Settings) -> None:
        self._inner = inner
        self._store = store
        self._job_id = job_id
        self._settings = settings

    def complete(self, **kwargs) -> Completion:
        from datetime import UTC, datetime

        now = datetime.now(UTC)
        self._store.mark_dispatched(self._job_id, now=now, lease_seconds=self._settings.serving_lease_seconds)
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
            provider_usd=completion.provider_cost_usd,
            content=completion.content,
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
) -> None:
    reader = parser or PdfiumParser()
    try:
        _run(job, store=store, documents=documents, settings=settings, model=model, parser=reader)
    except Exception:
        _record_interrupted(store, job.job_id)
        raise


def reconcile_job(
    job_id: str,
    *,
    store: ServingStore,
    documents: DocumentRepository,
    settings: Settings,
    parser: DocumentParser | None = None,
    expected_generation_id: str | None = None,
) -> None:
    """Finish a job from a stored provider response. This does not call a model."""
    job = store.job(job_id)
    if job is None or job.status != "outcome_unknown":
        raise ApiError(409, "outcome_unknown", "Only an uncertain extraction can be reconciled.")
    response = store.latest_response(job_id)
    if response is None:
        raise ApiError(409, "outcome_unknown", "No stored provider response is available to reconcile.")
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
    stored = documents.get(job.document_id)
    if stored is None:
        raise ApiError(404, "not_found", "Document was not found.")
    try:
        blob = documents.contained_blob(stored.blob_path)
    except ValueError as exc:
        raise ApiError(409, "reconcile_rejected", "The document blob is not inside document storage.") from exc
    reader = parser or PdfiumParser()
    parsed = reader.parse(blob)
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
) -> None:
    stored = documents.get(job.document_id)
    if stored is None:
        store.fail_job(job.job_id, "not_found")
        return
    try:
        blob = documents.contained_blob(stored.blob_path)
    except ValueError:
        store.fail_job(job.job_id, "storage_rejected")
        _log.info(
            "job_finished",
            job_id=job.job_id,
            document_id=job.document_id,
            stage="storage",
            status="failed",
            error_code="storage_rejected",
        )
        return
    try:
        parsed = parser.parse(blob)
    except ParserError:
        store.fail_job(job.job_id, "invalid_pdf")
        _log.info("job_finished", job_id=job.job_id, document_id=job.document_id, stage="parse", status="failed", error_code="invalid_pdf")
        return
    if settings.context_strategy != "full":
        store.fail_job(job.job_id, "unsupported_context")
        return
    catalog = load_catalog()
    context = FullDocumentContext().build(parsed, catalog.active_fields, settings.context_token_budget)
    prompt = load_prompt(settings.prompt_version)
    cap = serving_cap(settings.pilot_budget_usd, settings.dev_eval_budget_usd, settings.serving_budget_usd)
    pipeline = ExtractionPipeline(
        model=DispatchingModel(model, store, job.job_id, settings),
        catalog=catalog,
        prompt=prompt,
        budget=LedgerBudget(
            store,
            job.job_id,
            cap_usd=cap,
            safety_multiplier=settings.cost_safety_multiplier,
            output_token_reserve=OUTPUT_TOKEN_RESERVE,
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
        store.fail_job(job.job_id, extraction.status)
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
    )
    _log.info(
        "job_finished",
        job_id=job.job_id,
        document_id=job.document_id,
        stage="execution",
        status="completed",
    )


def _record_interrupted(store: ServingStore, job_id: str) -> None:
    current = store.job(job_id)
    if current is None or current.status in {"completed", "failed", "outcome_unknown"}:
        return
    if current.provider_dispatched:
        reason = "response_not_finalized" if store.has_provider_response(job_id) else "provider_outcome_unconfirmed"
        store.mark_outcome_unknown(job_id, reason)
        _log.error(
            "job_interrupted",
            job_id=job_id,
            document_id=current.document_id,
            stage="execution",
            status="outcome_unknown",
            error_code=reason,
        )
        return
    store.fail_job(job_id, "unexpected")
    _log.error(
        "job_interrupted",
        job_id=job_id,
        document_id=current.document_id,
        stage="execution",
        status="failed",
        error_code="unexpected",
    )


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
