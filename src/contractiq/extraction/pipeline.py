"""One document through context, the provider, validation, and the budget gate.

The pipeline does not read gold files. A schema failure gets one more
structured call. That call still sets `response_format`. There is no
plain-text retry.
"""

import time
import uuid
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from contractiq.catalog.fields import FieldCatalog
from contractiq.extraction.assemble import assemble_output
from contractiq.extraction.budget import BudgetPort
from contractiq.extraction.context import ContextBundle
from contractiq.extraction.errors import BudgetExhausted, DuplicateExtraction, PriceUnavailable, ProviderError
from contractiq.logging import get_logger
from contractiq.extraction.prompt import PromptTemplate, render_user
from contractiq.extraction.provider import LanguageModel
from contractiq.extraction.response_schema import EXTRACTION_RESPONSE_SCHEMA, RESPONSE_SCHEMA_NAME
from contractiq.extraction.store import ExperimentStore, dump_model
from contractiq.extraction.tokens import estimate_tokens
from contractiq.parsing.document import ParsedDocument
from contractiq.parsing.quality import needs_ocr
from contractiq.schema.models import ExtractedField, ValidationIssue
from contractiq.schema.states import FailureCategory, FieldState

HALT_CLASSIFICATIONS = frozenset({"auth", "payment", "structured_output_unavailable", "bad_request"})
_log = get_logger(component="extraction")


@dataclass
class AttemptRecord:
    request_id: str
    document_id: str
    window_index: int
    repair: bool
    status: str
    error_class: str | None
    error_detail: str | None
    requested_model: str
    actual_model: str | None
    generation_id: str | None
    provider: str | None
    input_tokens: int
    output_tokens: int
    estimated_usd: Decimal | None
    reserved_usd: Decimal | None
    provider_usd: Decimal | None
    debited_usd: Decimal
    duration_ms: int
    schema_valid: bool | None
    context_token_estimate: int
    context_coverage: float
    reconciliation_note: str
    content: str | None = None
    transport_retries: int = 0


@dataclass
class DocumentExtraction:
    document_id: str
    contract_id: str | None
    fields: list[ExtractedField]
    issues: list[ValidationIssue]
    attempts: list[AttemptRecord] = field(default_factory=list)
    context: ContextBundle | None = None
    duration_ms: int = 0
    status: str = "completed"
    parser_name: str = ""
    parser_version: str = ""
    halt: bool = False


class ExtractionPipeline:
    def __init__(
        self,
        *,
        model: LanguageModel,
        catalog: FieldCatalog,
        prompt: PromptTemplate,
        budget: BudgetPort,
        requested_model: str,
        timeout_s: float,
        ocr_min_alnum_chars: int,
        schema_version: str,
        store: ExperimentStore | None = None,
        run_id: str | None = None,
    ) -> None:
        self.model = model
        self.catalog = catalog
        self.prompt = prompt
        self.budget = budget
        self.requested_model = requested_model
        self.timeout_s = timeout_s
        self.ocr_min_alnum_chars = ocr_min_alnum_chars
        self.schema_version = schema_version
        self.store = store
        self.run_id = run_id
        self._pending: list[AttemptRecord] = []

    def extract_document(
        self,
        *,
        document_id: str,
        contract_id: str | None,
        parsed: ParsedDocument,
        context: ContextBundle,
    ) -> DocumentExtraction:
        if self.store is not None and self.run_id is not None:
            existing = self.store.document_status(self.run_id, document_id)
            if existing is not None:
                _log.warning(
                    "duplicate_extraction",
                    document_id=document_id,
                    run_id=self.run_id,
                    stage="orchestration",
                    status=existing,
                )
                raise DuplicateExtraction(self.run_id, document_id, existing)
        started = time.perf_counter()
        active = self.catalog.active_fields
        base = DocumentExtraction(
            document_id=document_id,
            contract_id=contract_id,
            fields=[],
            issues=[],
            context=context,
            parser_name=parsed.parser_name,
            parser_version=parsed.parser_version,
        )
        if needs_ocr(parsed, min_alnum_chars=self.ocr_min_alnum_chars):
            return self._finish(
                base,
                status="needs_ocr",
                fields=_failed(active, "parsed text is below the OCR floor; OCR was not run"),
                issues=[
                    ValidationIssue(
                        category=FailureCategory.NEEDS_OCR,
                        detail="parsed text is below the OCR floor",
                    )
                ],
                started=started,
            )
        if not context.fits or not context.windows:
            detail = context.reason or "context did not fit the strategy"
            return self._finish(
                base,
                status="context_exceeded",
                fields=_failed(active, detail),
                issues=[ValidationIssue(category=FailureCategory.EXTRACTION_FAILED, detail=detail)],
                started=started,
            )

        window_fields: list[list[ExtractedField]] = []
        window_issues: list[list[ValidationIssue]] = []
        for index, window in enumerate(context.windows):
            try:
                fields, issues, halt = self._window(
                    document_id=document_id,
                    parsed=parsed,
                    shown_text=window.shown_text,
                    window_index=index,
                    context=context,
                )
            except BudgetExhausted as exc:
                fields = _failed(active, str(exc))
                issues = [ValidationIssue(category=FailureCategory.EXTRACTION_FAILED, detail=str(exc))]
                halt = True
            window_fields.append(fields)
            window_issues.append(issues)
            if halt:
                base.halt = True
                break
        merged_fields, merged_issues = _merge_windows(active, window_fields, window_issues)
        if not base.halt:
            status = "completed"
        elif any(attempt.error_class == "budget_exhausted" for attempt in self._pending):
            status = "budget_exhausted"
        else:
            status = "provider_error"
        return self._finish(base, status=status, fields=merged_fields, issues=merged_issues, started=started)

    def _window(
        self,
        *,
        document_id: str,
        parsed: ParsedDocument,
        shown_text: str,
        window_index: int,
        context: ContextBundle,
    ) -> tuple[list[ExtractedField], list[ValidationIssue], bool]:
        user = render_user(self.prompt, self.catalog.active_fields, shown_text)
        try:
            fields, issues, schema_ok, halt = self._call(
            document_id=document_id,
            parsed=parsed,
            system=self.prompt.system,
            user=user,
            window_index=window_index,
            repair=False,
            context=context,
            )
        except BudgetExhausted as exc:
            detail = str(exc)
            return (
                _failed(self.catalog.active_fields, detail),
                [ValidationIssue(category=FailureCategory.EXTRACTION_FAILED, detail=detail)],
                True,
            )
        if halt or schema_ok:
            return fields, issues, halt
        repair_user = (
            user
            + "\n\nThe previous response failed schema validation: "
            + (issues[0].detail if issues else "invalid payload")
            + "\nReturn one JSON object that matches the schema. Do not switch to prose."
        )
        try:
            repaired, repair_issues, repair_ok, repair_halt = self._call(
                document_id=document_id,
                parsed=parsed,
                system=self.prompt.system,
                user=repair_user,
                window_index=window_index,
                repair=True,
                context=context,
            )
        except BudgetExhausted:
            return fields, issues, True
        if repair_ok:
            return repaired, repair_issues, repair_halt
        return repaired, repair_issues, repair_halt

    def _call(
        self,
        *,
        document_id: str,
        parsed: ParsedDocument,
        system: str,
        user: str,
        window_index: int,
        repair: bool,
        context: ContextBundle,
    ) -> tuple[list[ExtractedField], list[ValidationIssue], bool, bool]:
        active = self.catalog.active_fields
        input_estimate = estimate_tokens(system) + estimate_tokens(user)
        request_id = uuid.uuid4().hex
        try:
            reservation = self.budget.reserve(self.requested_model, input_estimate)
        except BudgetExhausted as exc:
            attempt = _local_failure(
                request_id=request_id,
                document_id=document_id,
                window_index=window_index,
                repair=repair,
                requested_model=self.requested_model,
                error_class="budget_exhausted",
                error_detail=str(exc),
                context=context,
            )
            self._persist_attempt(attempt)
            # The caller's attempts list is attached after _call returns via the extraction object.
            # Store the attempt on a side channel by raising after recording? The extract path
            # needs the attempt. Attach through a list on self for the current document.
            self._pending.append(attempt)
            raise
        except PriceUnavailable as exc:
            attempt = _local_failure(
                request_id=request_id,
                document_id=document_id,
                window_index=window_index,
                repair=repair,
                requested_model=self.requested_model,
                error_class="price_unavailable",
                error_detail=str(exc),
                context=context,
            )
            self._pending.append(attempt)
            self._persist_attempt(attempt)
            fields = _failed(active, str(exc))
            issues = [ValidationIssue(category=FailureCategory.EXTRACTION_FAILED, detail=str(exc))]
            return fields, issues, False, True

        started = time.perf_counter()
        try:
            completion = self.model.complete(
                model=self.requested_model,
                system=system,
                user=user,
                json_schema=EXTRACTION_RESPONSE_SCHEMA,
                schema_name=RESPONSE_SCHEMA_NAME,
                timeout_s=self.timeout_s,
                request_id=request_id,
            )
            if getattr(completion, "provider_cost_state", "") == "malformed" and not getattr(
                self.model, "preserve_unsettled_failure", False
            ):
                raise InvalidOperation("provider cost was malformed")
        except ProviderError as exc:
            _log.warning(
                "provider_call_failed",
                document_id=document_id,
                run_id=self.run_id,
                stage="provider",
                error_class=exc.classification,
            )
            if getattr(self.model, "preserve_unsettled_failure", False):
                raise
            duration_ms = int((time.perf_counter() - started) * 1000)
            # Payment, auth, and schema rejections are not retried here.
            # HALT_CLASSIFICATIONS stops the rest of the pilot.
            reconciliation = self.budget.commit(
                reservation,
                provider_usd=None,
                input_tokens=None,
                output_tokens=None,
                rejected_before_work=exc.classification
                in {"auth", "payment", "bad_request", "structured_output_unavailable"},
            )
            attempt = AttemptRecord(
                request_id=request_id,
                document_id=document_id,
                window_index=window_index,
                repair=repair,
                status="failed",
                error_class=exc.classification,
                error_detail=str(exc),
                requested_model=self.requested_model,
                actual_model=None,
                generation_id=exc.generation_id,
                provider=None,
                input_tokens=0,
                output_tokens=0,
                estimated_usd=reservation.estimate.estimated_usd,
                reserved_usd=reservation.reserved_usd,
                provider_usd=None,
                debited_usd=reconciliation.debited_usd,
                duration_ms=duration_ms,
                schema_valid=None,
                context_token_estimate=context.estimated_tokens,
                context_coverage=context.coverage,
                reconciliation_note=reconciliation.note,
                transport_retries=getattr(self.model, "last_transport_retries", 0),
            )
            self._pending.append(attempt)
            self._persist_attempt(attempt)
            fields = _failed(active, f"{exc.classification}: {exc}")
            issues = [
                ValidationIssue(category=FailureCategory.EXTRACTION_FAILED, detail=f"{exc.classification}: {exc}")
            ]
            # A provider failure is not a schema-invalid completion, so it is not repaired.
            # The document status becomes provider_error. Scripts stop the batch only when
            # the classification is also in HALT_CLASSIFICATIONS.
            return fields, issues, False, True
        except Exception as exc:
            if getattr(self.model, "preserve_unsettled_failure", False):
                _log.error(
                    "provider_call_failed",
                    document_id=document_id,
                    run_id=self.run_id,
                    stage="provider",
                    error_class="unexpected",
                    error_type=type(exc).__name__,
                )
                raise
            duration_ms = int((time.perf_counter() - started) * 1000)
            reconciliation = self.budget.commit(
                reservation,
                provider_usd=None,
                input_tokens=None,
                output_tokens=None,
                rejected_before_work=False,
            )
            _log.error(
                "provider_call_failed",
                document_id=document_id,
                run_id=self.run_id,
                stage="provider",
                error_class="unexpected",
                error_type=type(exc).__name__,
            )
            attempt = AttemptRecord(
                request_id=request_id,
                document_id=document_id,
                window_index=window_index,
                repair=repair,
                status="failed",
                error_class="unexpected",
                error_detail=type(exc).__name__,
                requested_model=self.requested_model,
                actual_model=None,
                generation_id=None,
                provider=None,
                input_tokens=0,
                output_tokens=0,
                estimated_usd=reservation.estimate.estimated_usd,
                reserved_usd=reservation.reserved_usd,
                provider_usd=None,
                debited_usd=reconciliation.debited_usd,
                duration_ms=duration_ms,
                schema_valid=None,
                context_token_estimate=context.estimated_tokens,
                context_coverage=context.coverage,
                reconciliation_note=reconciliation.note,
            )
            self._pending.append(attempt)
            self._persist_attempt(attempt)
            raise
        duration_ms = int((time.perf_counter() - started) * 1000)
        cost_malformed = getattr(completion, "provider_cost_state", "") == "malformed"
        provider_usd = None if cost_malformed else _reported_provider_cost(self.model, completion, timeout_s=self.timeout_s)
        reconciliation = self.budget.commit(
            reservation,
            provider_usd=provider_usd,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            rejected_before_work=False,
            cost_malformed=cost_malformed,
            provider_cost_text=getattr(completion, "provider_cost_raw", None) if cost_malformed else None,
        )
        fields, issues, schema_ok = assemble_output(
            completion.content,
            document=parsed,
            active_fields=active,
        )
        attempt = AttemptRecord(
            request_id=request_id,
            document_id=document_id,
            window_index=window_index,
            repair=repair,
            status="success",
            error_class=None if schema_ok else "schema_invalid",
            error_detail=None if schema_ok else (issues[0].detail if issues else "schema invalid"),
            requested_model=self.requested_model,
            actual_model=completion.actual_model,
            generation_id=completion.generation_id,
            provider=completion.provider,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            estimated_usd=reservation.estimate.estimated_usd,
            reserved_usd=reservation.reserved_usd,
            provider_usd=provider_usd,
            debited_usd=reconciliation.debited_usd,
            duration_ms=duration_ms,
            schema_valid=schema_ok,
            context_token_estimate=context.estimated_tokens,
            context_coverage=context.coverage,
            reconciliation_note=reconciliation.note,
            content=completion.content,
            transport_retries=completion.transport_retries,
        )
        self._pending.append(attempt)
        self._persist_attempt(attempt)
        return fields, issues, schema_ok, False

    def _finish(
        self,
        base: DocumentExtraction,
        *,
        status: str,
        fields: list[ExtractedField],
        issues: list[ValidationIssue],
        started: float,
    ) -> DocumentExtraction:
        base.fields = fields
        base.issues = issues
        base.attempts = list(self._pending)
        self._pending.clear()
        base.duration_ms = int((time.perf_counter() - started) * 1000)
        base.status = status
        if self.store is not None and self.run_id is not None:
            document_row = {
                "run_id": self.run_id,
                "document_id": base.document_id,
                "contract_id": base.contract_id,
                "status": status,
                "context_strategy": None if base.context is None else base.context.strategy,
                "context_token_estimate": None if base.context is None else base.context.estimated_tokens,
                "context_coverage": None if base.context is None else base.context.coverage,
                "duration_ms": base.duration_ms,
                "validation_json": dump_model([issue.model_dump() for issue in issues]),
            }
            field_rows = [
                {
                    "run_id": self.run_id,
                    "document_id": base.document_id,
                    "field_id": extracted.field_id,
                    "state": extracted.state.value,
                    "value_json": dump_model(extracted.value),
                    "model_confidence": extracted.model_confidence,
                    "failure_detail": extracted.failure_detail,
                    "evidence_json": dump_model([span.model_dump() for span in extracted.evidence]),
                }
                for extracted in fields
            ]
            self.store.save_document_result(document_row, field_rows)
        return base

    def _persist_attempt(self, attempt: AttemptRecord) -> None:
        if self.store is None or self.run_id is None:
            return
        self.store.save_request(_attempt_row(self.run_id, attempt))


def _attempt_row(run_id: str, attempt: AttemptRecord) -> dict:
    return {
        "request_id": attempt.request_id,
        "run_id": run_id,
        "document_id": attempt.document_id,
        "window_index": attempt.window_index,
        "repair": int(attempt.repair),
        "status": attempt.status,
        "error_class": attempt.error_class,
        "error_detail": attempt.error_detail,
        "requested_model": attempt.requested_model,
        "actual_model": attempt.actual_model,
        "generation_id": attempt.generation_id,
        "provider": attempt.provider,
        "input_tokens": attempt.input_tokens,
        "output_tokens": attempt.output_tokens,
        "estimated_usd": _money(attempt.estimated_usd),
        "reserved_usd": _money(attempt.reserved_usd),
        "provider_usd": _money(attempt.provider_usd),
        "debited_usd": _money(attempt.debited_usd),
        "duration_ms": attempt.duration_ms,
        "schema_valid": None if attempt.schema_valid is None else int(attempt.schema_valid),
        "context_token_estimate": attempt.context_token_estimate,
        "context_coverage": attempt.context_coverage,
    }


def _money(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return str(value)


def _local_failure(
    *,
    request_id: str,
    document_id: str,
    window_index: int,
    repair: bool,
    requested_model: str,
    error_class: str,
    error_detail: str,
    context: ContextBundle,
) -> AttemptRecord:
    return AttemptRecord(
        request_id=request_id,
        document_id=document_id,
        window_index=window_index,
        repair=repair,
        status="failed",
        error_class=error_class,
        error_detail=error_detail,
        requested_model=requested_model,
        actual_model=None,
        generation_id=None,
        provider=None,
        input_tokens=0,
        output_tokens=0,
        estimated_usd=None,
        reserved_usd=None,
        provider_usd=None,
        debited_usd=Decimal("0"),
        duration_ms=0,
        schema_valid=None,
        context_token_estimate=context.estimated_tokens,
        context_coverage=context.coverage,
        reconciliation_note="request was not sent",
    )


def _reported_provider_cost(model: object, completion: object, *, timeout_s: float) -> Decimal | None:
    """Use the completion's reported cost. Look up the generation only when it is absent.

    A lookup failure leaves the cost unknown. The budget gate may still debit
    a snapshot so the run cannot continue as if the call were free. That debit
    is not reported as API expenditure.
    """
    reported = getattr(completion, "provider_cost_usd", None)
    if reported is not None:
        return reported
    lookup = getattr(model, "reported_cost", None)
    generation_id = getattr(completion, "generation_id", None)
    if lookup is None or not generation_id:
        return None
    try:
        return lookup(generation_id, timeout_s=min(timeout_s, 30))
    except ProviderError:
        return None


def _failed(active, detail: str) -> list[ExtractedField]:
    return [
        ExtractedField(field_id=spec.field_id, state=FieldState.EXTRACTION_FAILED, failure_detail=detail)
        for spec in active
    ]


def _merge_windows(active, window_fields, window_issues):
    if not window_fields:
        return _failed(active, "no window was extracted"), [
            ValidationIssue(category=FailureCategory.EXTRACTION_FAILED, detail="no window was extracted")
        ]
    if len(window_fields) == 1:
        return window_fields[0], window_issues[0]
    merged: list[ExtractedField] = []
    issues: list[ValidationIssue] = []
    for spec in active:
        candidates = []
        for fields, field_issues in zip(window_fields, window_issues, strict=True):
            found = next(item for item in fields if item.field_id == spec.field_id)
            candidates.append((found, field_issues))
        present = [
            (item, item_issues)
            for item, item_issues in candidates
            if item.state is FieldState.PRESENT and item.value is not None
        ]
        if not present:
            failed = [
                item
                for item, _ in candidates
                if item.state is FieldState.EXTRACTION_FAILED or item.state is FieldState.EVIDENCE_UNSUPPORTED
            ]
            if failed:
                merged.append(failed[0])
                for item, item_issues in candidates:
                    if item is failed[0]:
                        issues.extend(item_issues)
            else:
                merged.append(ExtractedField(field_id=spec.field_id, state=FieldState.ABSENT))
            continue
        first_value = present[0][0].value
        if any(item.value != first_value for item, _ in present[1:]):
            detail = "windows disagreed on the value"
            merged.append(
                ExtractedField(
                    field_id=spec.field_id,
                    state=FieldState.EXTRACTION_FAILED,
                    failure_detail=detail,
                )
            )
            issues.append(ValidationIssue(category=FailureCategory.EXTRACTION_FAILED, field_id=spec.field_id, detail=detail))
            continue
        evidence = []
        seen = set()
        for item, _ in present:
            for span in item.evidence:
                if span.quote in seen:
                    continue
                seen.add(span.quote)
                evidence.append(span)
        merged.append(present[0][0].model_copy(update={"evidence": evidence}))
        issues.extend(issue for _, item_issues in present for issue in item_issues)
    return merged, issues
