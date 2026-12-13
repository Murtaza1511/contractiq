"""Field precision, recall, and F1 for one finished run.

Precision uses accepted extractions plus rejected emissions on fields the
gold marks empty. Abstaining does not add to the precision denominator.
Recall is undefined when a field has no gold positives. Precision is
undefined when nothing was extracted or rejected. F1 is undefined when
either input is undefined. A zero-positive field stays undefined rather
than being scored as zero.

Model confidence is not read.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from contractiq.catalog.fields import FieldTask
from contractiq.evaluation.jaccard import jaccard, parties_match
from contractiq.extraction.normalize import values_match
from contractiq.schema.models import ExtractedField, ValidationIssue
from contractiq.schema.states import ExistenceStatus, FailureCategory, FieldState, MatchMethod, quote_is_located


@dataclass
class ScoreAttempt:
    repair: bool
    status: str
    error_class: str | None
    schema_valid: bool | None
    input_tokens: int
    output_tokens: int
    provider_usd: Decimal | None
    estimated_usd: Decimal | None
    debited_usd: Decimal
    duration_ms: int
    requested_model: str
    actual_model: str | None
    generation_id: str | None
    provider: str | None
    document_id: str
    request_id: str


@dataclass
class ScoreDocument:
    contract_id: str
    fields: list[ExtractedField]
    issues: list[ValidationIssue]
    attempts: list[ScoreAttempt]
    context_recall: float | None
    duration_ms: int
    status: str


@dataclass
class GoldAnswer:
    field_id: str
    task: FieldTask
    answer: str | None
    spans: list[str]
    train_spans: list[str]


@dataclass
class FieldScore:
    field_id: str
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    gold_positive: int = 0
    gold_answer_missing: int = 0
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    span_tp: int = 0
    span_fp: int = 0
    span_fn: int = 0


@dataclass
class ExperimentScore:
    name: str
    requested_model: str
    contracts_scored: int
    field_scores: list[FieldScore]
    macro_f1: float | None
    macro_defined_fields: int
    macro_f1_undefined_as_zero: float | None
    undefined_f1_fields: list[str] = field(default_factory=list)
    micro_precision: float | None = None
    micro_recall: float | None = None
    micro_f1: float | None = None
    micro_tp: int = 0
    micro_fp: int = 0
    micro_fn: int = 0
    grounding_rate: float | None = None
    grounding_found: int = 0
    grounding_quotes: int = 0
    schema_valid_rate: float | None = None
    schema_valid_first: int = 0
    schema_first_responses: int = 0
    schema_valid_terminal_rate: float | None = None
    unsupported_value_rate: float | None = None
    unsupported_fields: int = 0
    unsupported_denominator: int = 0
    context_recall: float | None = None
    context_recall_documents: int = 0
    mean_latency_ms: float | None = None
    mean_request_latency_ms: float | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_usd: Decimal = Decimal("0")
    provider_usd: Decimal | None = None
    provider_cost_missing: int = 0
    debited_usd: Decimal = Decimal("0")
    failed_requests: list[dict] = field(default_factory=list)
    actual_model_ids: list[str] = field(default_factory=list)
    # Unique grounding is a quote with one original offset. An ambiguous quote
    # occurred more than once and is not counted as unique. Occurrence is
    # unique plus ambiguous. Neither rate treats semantic support as verified.
    evidence_unique: int = 0
    evidence_ambiguous: int = 0
    evidence_not_found: int = 0
    evidence_occurrence_rate: float | None = None
    unique_grounding_rate: float | None = None
    ambiguous_evidence_rate: float | None = None
    missing_fields: int = 0
    missing_field_slots: int = 0
    missing_field_rate: float | None = None
    completed_documents: int = 0
    cost_per_completed_document: Decimal | None = None
    field_failures: list[dict] = field(default_factory=list)


def score_experiment(
    *,
    name: str,
    requested_model: str,
    documents: list[ScoreDocument],
    gold_by_contract: dict[str, list[GoldAnswer]],
    field_ids: list[str],
) -> ExperimentScore:
    scores = {field_id: FieldScore(field_id=field_id) for field_id in field_ids}
    grounding_found = 0
    grounding_quotes = 0
    unsupported_fields = 0
    unsupported_denominator = 0
    recalls: list[float] = []
    latencies: list[int] = []
    request_latencies: list[int] = []
    input_tokens = 0
    output_tokens = 0
    estimated = Decimal("0")
    provider_present = Decimal("0")
    provider_missing = 0
    provider_seen = False
    debited = Decimal("0")
    failed: list[dict] = []
    actual_models: list[str] = []
    schema_valid_first = 0
    schema_first = 0
    terminal_valid = 0
    terminal_documents = 0
    evidence_unique = 0
    evidence_ambiguous = 0
    evidence_not_found = 0
    missing_fields = 0
    missing_slots = 0
    completed_documents = 0
    field_failures: list[dict] = []

    for document in documents:
        gold_fields = {item.field_id: item for item in gold_by_contract[document.contract_id]}
        predicted = {item.field_id: item for item in document.fields}
        latencies.append(document.duration_ms)
        if document.context_recall is not None:
            recalls.append(document.context_recall)
        _schema_counts(document, failed, actual_models, request_latencies)
        for attempt in document.attempts:
            input_tokens += attempt.input_tokens
            output_tokens += attempt.output_tokens
            debited += attempt.debited_usd
            if attempt.estimated_usd is not None:
                estimated += attempt.estimated_usd
            if attempt.provider_usd is None and attempt.status == "success":
                provider_missing += 1
            elif attempt.provider_usd is not None:
                provider_present += attempt.provider_usd
                provider_seen = True
            if not attempt.repair and attempt.schema_valid is not None:
                schema_first += 1
                if attempt.schema_valid:
                    schema_valid_first += 1
        if any(attempt.schema_valid is not None for attempt in document.attempts):
            terminal_documents += 1
            if any(attempt.schema_valid for attempt in document.attempts):
                terminal_valid += 1
        if any(attempt.status == "success" for attempt in document.attempts):
            completed_documents += 1
        for field_id in field_ids:
            gold = gold_fields[field_id]
            extracted = predicted[field_id]
            label = _accumulate(scores[field_id], gold, extracted, document.issues)
            grounding_found, grounding_quotes = _ground(
                extracted, grounding_found, grounding_quotes
            )
            unique, ambiguous, not_found = _evidence_buckets(extracted)
            evidence_unique += unique
            evidence_ambiguous += ambiguous
            evidence_not_found += not_found
            if extracted.state in {
                FieldState.ABSENT,
                FieldState.EXTRACTION_FAILED,
                FieldState.NOT_EVALUATED,
            }:
                missing_fields += 1
            missing_slots += 1
            unsupported_fields, unsupported_denominator = _unsupported(
                extracted, document.issues, unsupported_fields, unsupported_denominator
            )
            failure = _field_failure(
                document.contract_id,
                extracted,
                document.issues,
                label,
                unique,
                ambiguous,
                not_found,
            )
            if failure is not None:
                field_failures.append(failure)

    field_scores = [_finalize(scores[field_id]) for field_id in field_ids]
    micro_tp = sum(item.tp for item in field_scores)
    micro_fp = sum(item.fp for item in field_scores)
    micro_fn = sum(item.fn for item in field_scores)
    micro_precision = _ratio(micro_tp, micro_tp + micro_fp)
    micro_recall = _ratio(micro_tp, micro_tp + micro_fn)
    unique_rate = _ratio(evidence_unique, grounding_quotes)
    cost_per_document = None
    if provider_seen and provider_missing == 0 and completed_documents:
        cost_per_document = provider_present / Decimal(completed_documents)
    defined = [item.f1 for item in field_scores if item.f1 is not None]
    undefined = [item.field_id for item in field_scores if item.f1 is None]
    macro = sum(defined) / len(defined) if defined else None
    macro_zero = sum(item.f1 or 0 for item in field_scores) / len(field_scores) if field_scores else None
    return ExperimentScore(
        name=name,
        requested_model=requested_model,
        contracts_scored=len(documents),
        field_scores=field_scores,
        macro_f1=macro,
        macro_defined_fields=len(defined),
        macro_f1_undefined_as_zero=macro_zero,
        undefined_f1_fields=undefined,
        micro_precision=micro_precision,
        micro_recall=micro_recall,
        micro_f1=_f1(micro_precision, micro_recall),
        micro_tp=micro_tp,
        micro_fp=micro_fp,
        micro_fn=micro_fn,
        grounding_rate=unique_rate,
        grounding_found=grounding_found,
        grounding_quotes=grounding_quotes,
        schema_valid_rate=_ratio(schema_valid_first, schema_first),
        schema_valid_first=schema_valid_first,
        schema_first_responses=schema_first,
        schema_valid_terminal_rate=_ratio(terminal_valid, terminal_documents),
        unsupported_value_rate=_ratio(unsupported_fields, unsupported_denominator),
        unsupported_fields=unsupported_fields,
        unsupported_denominator=unsupported_denominator,
        context_recall=sum(recalls) / len(recalls) if recalls else None,
        context_recall_documents=len(recalls),
        mean_latency_ms=sum(latencies) / len(latencies) if latencies else None,
        mean_request_latency_ms=sum(request_latencies) / len(request_latencies) if request_latencies else None,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_usd=estimated,
        provider_usd=provider_present if provider_seen else None,
        provider_cost_missing=provider_missing,
        debited_usd=debited,
        failed_requests=failed,
        actual_model_ids=sorted(set(actual_models)),
        evidence_unique=evidence_unique,
        evidence_ambiguous=evidence_ambiguous,
        evidence_not_found=evidence_not_found,
        evidence_occurrence_rate=_ratio(evidence_unique + evidence_ambiguous, grounding_quotes),
        unique_grounding_rate=unique_rate,
        ambiguous_evidence_rate=_ratio(evidence_ambiguous, grounding_quotes),
        missing_fields=missing_fields,
        missing_field_slots=missing_slots,
        missing_field_rate=_ratio(missing_fields, missing_slots),
        completed_documents=completed_documents,
        cost_per_completed_document=cost_per_document,
        field_failures=field_failures,
    )


def accepted(field: ExtractedField, issues: list[ValidationIssue]) -> bool:
    if field.state is not FieldState.PRESENT or field.value is None:
        return False
    if any(
        issue.field_id == field.field_id and issue.category is FailureCategory.VALUE_NOT_IN_EVIDENCE
        for issue in issues
    ):
        return False
    if any(not quote_is_located(span.existence) for span in field.evidence):
        return False
    return True


def _accumulate(score: FieldScore, gold: GoldAnswer, extracted: ExtractedField, issues: list[ValidationIssue]) -> str:
    if gold.task is FieldTask.NORMALIZED_VALUE and gold.spans and not (gold.answer or "").strip():
        score.gold_answer_missing += 1
        _span_counts(score, gold, extracted)
        return "gold_answer_missing"
    gold_positive = _gold_positive(gold)
    if gold_positive:
        score.gold_positive += 1
    is_accepted = accepted(extracted, issues)
    rejected = extracted.value is not None and not is_accepted and extracted.state is not FieldState.ABSENT
    if gold.task is FieldTask.CLAUSE_PRESENCE:
        said_yes = _says_yes(extracted.value)
        predicted_positive = (is_accepted and said_yes) or (rejected and said_yes)
        correct = is_accepted and said_yes and gold_positive
    else:
        predicted_positive = is_accepted or rejected
        correct = is_accepted and values_match(gold.field_id, extracted.value, gold.answer)
    if correct:
        score.tp += 1
        label = "tp"
    elif predicted_positive and not gold_positive:
        score.fp += 1
        label = "fp"
    elif predicted_positive and gold_positive:
        score.fp += 1
        score.fn += 1
        label = "fp_fn"
    elif gold_positive:
        score.fn += 1
        label = "fn"
    else:
        score.tn += 1
        label = "tn"
    _span_counts(score, gold, extracted)
    return label


def _gold_positive(gold: GoldAnswer) -> bool:
    if gold.task is FieldTask.CLAUSE_PRESENCE:
        return any(span.strip() for span in gold.spans)
    return bool((gold.answer or "").strip())


def _says_yes(value: str | list[str] | None) -> bool:
    if isinstance(value, str):
        return value.casefold() == "yes"
    return False


def _span_counts(score: FieldScore, gold: GoldAnswer, extracted: ExtractedField) -> None:
    predicted = [span.quote for span in extracted.evidence if span.quote.strip()]
    gold_spans = [span for span in gold.train_spans if span.strip()]
    remaining = predicted[:]
    tp = 0
    for gold_span in gold_spans:
        match_at = None
        for index, quote in enumerate(remaining):
            matched = (
                parties_match(gold_span, quote)
                if gold.field_id == "Parties"
                else jaccard(gold_span, quote) >= 0.5
            )
            if matched:
                match_at = index
                break
        if match_at is not None:
            tp += 1
            remaining.pop(match_at)
    score.span_tp += tp
    score.span_fp += len(remaining)
    score.span_fn += len(gold_spans) - tp


def _evidence_buckets(field: ExtractedField) -> tuple[int, int, int]:
    unique = 0
    ambiguous = 0
    not_found = 0
    for span in field.evidence:
        if not span.quote.strip():
            continue
        if quote_is_located(span.existence):
            unique += 1
        elif span.existence is ExistenceStatus.AMBIGUOUS or span.match_method is MatchMethod.AMBIGUOUS_MATCH:
            ambiguous += 1
        else:
            not_found += 1
    return unique, ambiguous, not_found


def _field_failure(
    contract_id: str,
    extracted: ExtractedField,
    issues: list[ValidationIssue],
    label: str,
    unique: int,
    ambiguous: int,
    not_found: int,
) -> dict | None:
    reasons: list[str] = []
    if extracted.state is FieldState.EXTRACTION_FAILED:
        reasons.append("extraction_failed")
    if ambiguous:
        reasons.append("ambiguous_evidence")
    if not_found:
        reasons.append("evidence_not_found")
    if any(
        issue.field_id == extracted.field_id and issue.category is FailureCategory.VALUE_NOT_IN_EVIDENCE
        for issue in issues
    ):
        reasons.append("unsupported_value")
    if label in {"fp", "fp_fn"}:
        reasons.append("false_positive")
    if label in {"fn", "fp_fn"}:
        reasons.append("false_negative")
    if label == "gold_answer_missing":
        reasons.append("gold_answer_missing")
    if not reasons:
        return None
    return {
        "contract_id": contract_id,
        "field_id": extracted.field_id,
        "state": extracted.state.value,
        "label": label,
        "reasons": "|".join(reasons),
        "evidence_unique": unique,
        "evidence_ambiguous": ambiguous,
        "evidence_not_found": not_found,
        "failure_detail": extracted.failure_detail,
    }


def _ground(field: ExtractedField, found: int, total: int) -> tuple[int, int]:
    for span in field.evidence:
        if not span.quote.strip():
            continue
        total += 1
        if quote_is_located(span.existence):
            found += 1
    return found, total


def _unsupported(
    field: ExtractedField,
    issues: list[ValidationIssue],
    count: int,
    denominator: int,
) -> tuple[int, int]:
    located = any(quote_is_located(span.existence) and span.quote.strip() for span in field.evidence)
    if field.value is None or not located:
        return count, denominator
    denominator += 1
    if any(
        issue.field_id == field.field_id and issue.category is FailureCategory.VALUE_NOT_IN_EVIDENCE
        for issue in issues
    ):
        count += 1
    return count, denominator


def _schema_counts(
    document: ScoreDocument,
    failed: list[dict],
    actual_models: list[str],
    request_latencies: list[int],
) -> None:
    for attempt in document.attempts:
        request_latencies.append(attempt.duration_ms)
        if attempt.actual_model:
            actual_models.append(attempt.actual_model)
        if attempt.status != "success" or attempt.schema_valid is False:
            failed.append(
                {
                    "request_id": attempt.request_id,
                    "document_id": attempt.document_id,
                    "error_class": attempt.error_class,
                    "repair": attempt.repair,
                    "generation_id": attempt.generation_id,
                }
            )


def _finalize(score: FieldScore) -> FieldScore:
    score.precision = _ratio(score.tp, score.tp + score.fp)
    score.recall = _ratio(score.tp, score.tp + score.fn)
    score.f1 = _f1(score.precision, score.recall)
    return score


def _ratio(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return numerator / denominator


def _f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None:
        return None
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)
