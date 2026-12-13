"""Stage F. Deterministic value support after quote existence.

Quote existence stays in `validation.evidence`. This module does not ask a
model whether a quote means the value. A date written as prose can support
an ISO value when both are the same calendar day. A list is supported when
each item occurs in at least one located quote, not necessarily in every quote.
Semantic support remains `not_evaluated`.
"""

from contractiq.catalog.fields import FieldTask
from contractiq.extraction.normalize import parse_complete_date, quote_supports_date
from contractiq.schema.models import EvidenceSpan, ExtractedField, ValidationIssue
from contractiq.parsing.textnorm import PRODUCTION_EVIDENCE_STEPS, apply_transforms
from contractiq.schema.states import FailureCategory, FieldState, LexicalSupport, quote_is_located
from contractiq.validation.evidence import collapse_whitespace


def apply_field_support(
    field: ExtractedField,
    issues: list[ValidationIssue],
    *,
    task: FieldTask,
) -> tuple[ExtractedField, list[ValidationIssue]]:
    if field.state is not FieldState.PRESENT:
        return field, issues
    if field.value is None or not field.evidence:
        return field, issues
    if any(not quote_is_located(span.existence) for span in field.evidence):
        return field, issues
    if task is FieldTask.CLAUSE_PRESENCE:
        return field, issues

    updated = [_retag(span, field.value, field.field_id) for span in field.evidence]
    supported = _value_supported(field.field_id, field.value, updated)
    kept = [
        issue
        for issue in issues
        if not (
            supported
            and issue.field_id == field.field_id
            and issue.category is FailureCategory.VALUE_NOT_IN_EVIDENCE
        )
    ]
    if not supported and not any(
        issue.field_id == field.field_id and issue.category is FailureCategory.VALUE_NOT_IN_EVIDENCE
        for issue in kept
    ):
        kept.append(
            ValidationIssue(
                category=FailureCategory.VALUE_NOT_IN_EVIDENCE,
                field_id=field.field_id,
                detail="the quote was found and the value is not supported by a deterministic check",
            )
        )
    return field.model_copy(update={"evidence": updated}), kept


_DATE_FIELDS = frozenset({"Agreement Date", "Effective Date", "Expiration Date"})


def assess_value_support(field_id: str, value: str | list[str], quote: str) -> str:
    """Deterministic value support for one quote.

    Returns `supported`, `not_supported`, or `not_evaluated`. A textual hit is
    not semantic support. Callers leave `semantic_support` at `not_evaluated`.
    Fields without a reliable rule return `not_evaluated` even when the value
    text happens to occur in the quote.
    """
    if field_id in _DATE_FIELDS and isinstance(value, str):
        if quote_supports_date(quote, value):
            return "supported"
        if parse_complete_date(value) is None:
            return "not_evaluated"
        return "not_supported"
    if field_id == "Governing Law" and isinstance(value, str):
        return "supported" if _normalized_contains(quote, value) else "not_supported"
    if field_id == "Parties":
        items = [item for item in (value if isinstance(value, list) else [value]) if item.strip()]
        if any(_normalized_contains(quote, item) for item in items):
            return "supported"
        return "not_supported"
    return "not_evaluated"


def _retag(span: EvidenceSpan, value: str | list[str], field_id: str) -> EvidenceSpan:
    if not quote_is_located(span.existence):
        return span
    verdict = assess_value_support(field_id, value, span.quote)
    if verdict == "supported":
        return span.model_copy(update={"lexical_support": LexicalSupport.SUPPORTED})
    if verdict == "not_supported":
        return span.model_copy(update={"lexical_support": LexicalSupport.NOT_SUPPORTED})
    items = value if isinstance(value, list) else [value]
    if any(_item_in_quote(span.quote, item) or quote_supports_date(span.quote, item) for item in items):
        return span.model_copy(update={"lexical_support": LexicalSupport.SUPPORTED})
    return span


def _value_supported(field_id: str, value: str | list[str], spans: list[EvidenceSpan]) -> bool:
    items = [item for item in (value if isinstance(value, list) else [value])]
    quotes = [span.quote for span in spans if quote_is_located(span.existence)]
    if field_id == "Parties":
        names = [item for item in items if item.strip()]
        return bool(names) and all(any(_normalized_contains(quote, name) for quote in quotes) for name in names)
    if field_id == "Governing Law" and isinstance(value, str):
        return any(_normalized_contains(quote, value) for quote in quotes)
    if field_id in _DATE_FIELDS and isinstance(value, str) and parse_complete_date(value) is not None:
        return any(quote_supports_date(quote, value) for quote in quotes)
    for item in items:
        if not any(_item_in_quote(quote, item) or quote_supports_date(quote, item) for quote in quotes):
            return False
    return True


def _item_in_quote(quote: str, item: str) -> bool:
    collapsed_quote, _ = collapse_whitespace(quote.casefold())
    collapsed_item, _ = collapse_whitespace(item.casefold())
    return bool(collapsed_item) and collapsed_item in collapsed_quote


def _normalized_contains(quote: str, item: str) -> bool:
    if not item.strip():
        return False
    folded_quote = apply_transforms(quote, PRODUCTION_EVIDENCE_STEPS).text.casefold()
    folded_item = apply_transforms(item, PRODUCTION_EVIDENCE_STEPS).text.casefold()
    return bool(folded_item) and folded_item in folded_quote
