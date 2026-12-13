"""Quote existence and lexical value support.

Existence is a string search with an offset map. It does not use a model.
Lexical support asks whether the value's own text sits inside the quote.
Semantic support is always `not_evaluated` in this phase: a date written as
prose can support an ISO value without sharing characters, and that judgment
is not guessed here.
"""

from dataclasses import dataclass

from contractiq.catalog.fields import FieldTask
from contractiq.parsing.document import ParsedDocument
from contractiq.parsing.textnorm import (
    PRODUCTION_EVIDENCE_STEPS,
    WHITESPACE_EVIDENCE_STEPS,
    apply_transforms,
    closing_transforms,
    search_occurrences,
)
from contractiq.schema.models import EvidenceSpan, ExtractedField, ValidationIssue, ValidationResult
from contractiq.schema.states import (
    ExistenceStatus,
    FailureCategory,
    FieldState,
    LexicalSupport,
    MatchMethod,
    SemanticSupport,
    quote_is_located,
)


@dataclass(frozen=True)
class EvidenceCheck:
    existence: ExistenceStatus
    page_number: int | None
    page_char_start: int | None
    page_char_end: int | None
    document_char_start: int | None
    document_char_end: int | None
    crosses_page_boundary: bool
    lexical_support: LexicalSupport
    semantic_support: SemanticSupport = SemanticSupport.NOT_EVALUATED
    match_method: MatchMethod | None = None
    transformations: tuple[str, ...] = ()
    match_count: int = 0

    def to_span(self, quote: str) -> EvidenceSpan:
        return EvidenceSpan(
            quote=quote,
            page_number=self.page_number,
            page_char_start=self.page_char_start,
            page_char_end=self.page_char_end,
            document_char_start=self.document_char_start,
            document_char_end=self.document_char_end,
            existence=self.existence,
            lexical_support=self.lexical_support,
            semantic_support=self.semantic_support,
            crosses_page_boundary=self.crosses_page_boundary,
            match_method=self.match_method,
            transformations=list(self.transformations),
            match_count=self.match_count,
        )


def collapse_whitespace(text: str) -> tuple[str, list[int]]:
    """Collapse whitespace to single spaces and map each output index to the source.

    Leading and trailing whitespace are removed. Internal runs become one space,
    and that space maps to the first whitespace character of the run.
    """
    characters: list[str] = []
    index_map: list[int] = []
    index = 0
    length = len(text)
    while index < length and text[index].isspace():
        index += 1
    pending_space: int | None = None
    while index < length:
        character = text[index]
        if character.isspace():
            if pending_space is None and characters:
                pending_space = index
            index += 1
            continue
        if pending_space is not None:
            characters.append(" ")
            index_map.append(pending_space)
            pending_space = None
        characters.append(character)
        index_map.append(index)
        index += 1
    return "".join(characters), index_map


def verify_quote(
    document: ParsedDocument,
    quote: str,
    *,
    value: str | list[str] | None = None,
    lexical: bool = True,
) -> EvidenceCheck:
    """Find `quote` in parser text and, when asked, check lexical support.

    The stored quote is the caller's original string. Offsets index the
    original parser text. A second occurrence is `ambiguous_match` and does
    not pick an offset. Case-folding is not used to locate a quote.
    """
    if quote == "":
        return _missing(LexicalSupport.NOT_APPLICABLE)
    hit = _search_quote(document.text, quote)
    if hit.method is MatchMethod.NOT_FOUND:
        return _missing(LexicalSupport.NOT_APPLICABLE)
    if hit.method is MatchMethod.AMBIGUOUS_MATCH or hit.start is None or hit.end is None:
        return EvidenceCheck(
            existence=ExistenceStatus.AMBIGUOUS,
            page_number=None,
            page_char_start=None,
            page_char_end=None,
            document_char_start=None,
            document_char_end=None,
            crosses_page_boundary=False,
            lexical_support=LexicalSupport.NOT_APPLICABLE,
            match_method=MatchMethod.AMBIGUOUS_MATCH,
            transformations=hit.transformations,
            match_count=hit.count,
        )
    located = _locate(document, hit.start, hit.end)
    support = _lexical(quote, value) if lexical else LexicalSupport.NOT_APPLICABLE
    return EvidenceCheck(
        hit.existence,
        *located,
        support,
        match_method=hit.method,
        transformations=hit.transformations,
        match_count=hit.count,
    )


def judge_field(
    *,
    field_id: str,
    active: bool,
    task: FieldTask | None,
    value: str | list[str] | None,
    quotes: list[str],
    document: ParsedDocument | None,
    failure_detail: str | None = None,
) -> tuple[ExtractedField, list[ValidationIssue]]:
    """Turn a candidate into one field state plus independent validation issues."""
    if not active:
        return (
            ExtractedField(field_id=field_id, state=FieldState.NOT_EVALUATED),
            [
                ValidationIssue(
                    category=FailureCategory.NOT_EVALUATED,
                    field_id=field_id,
                    detail="field is in the catalog and outside the active set",
                )
            ],
        )
    if failure_detail:
        return (
            ExtractedField(
                field_id=field_id,
                state=FieldState.EXTRACTION_FAILED,
                failure_detail=failure_detail,
            ),
            [
                ValidationIssue(
                    category=FailureCategory.EXTRACTION_FAILED,
                    field_id=field_id,
                    detail=failure_detail,
                )
            ],
        )
    if value is None and not quotes:
        return ExtractedField(field_id=field_id, state=FieldState.ABSENT), []
    if document is None:
        raise ValueError("a document is required to check evidence")
    if value is not None and not quotes:
        quotes = [""]

    apply_lexical = task is FieldTask.NORMALIZED_VALUE
    checks = [
        verify_quote(document, quote, value=value, lexical=apply_lexical) for quote in quotes
    ]
    spans = [check.to_span(quote) for check, quote in zip(checks, quotes, strict=True)]
    issues: list[ValidationIssue] = []
    if any(not quote_is_located(check.existence) for check in checks) or not checks:
        if value is not None and not quotes:
            issues.append(
                ValidationIssue(
                    category=FailureCategory.EVIDENCE_MISSING,
                    field_id=field_id,
                    detail="a value was proposed without a quote",
                )
            )
        else:
            ambiguous = any(check.existence is ExistenceStatus.AMBIGUOUS for check in checks)
            issues.append(
                ValidationIssue(
                    category=FailureCategory.EVIDENCE_MISSING,
                    field_id=field_id,
                    detail=(
                        "at least one quote matched more than one location"
                        if ambiguous
                        else "at least one quote was not found in the parsed document"
                    ),
                )
            )
        return (
            ExtractedField(
                field_id=field_id,
                state=FieldState.EVIDENCE_UNSUPPORTED,
                value=value,
                evidence=spans,
            ),
            issues,
        )
    if apply_lexical and any(span.lexical_support is LexicalSupport.NOT_SUPPORTED for span in spans):
        issues.append(
            ValidationIssue(
                category=FailureCategory.VALUE_NOT_IN_EVIDENCE,
                field_id=field_id,
                detail="the quote was found and the value text is not inside it",
            )
        )
    return (
        ExtractedField(
            field_id=field_id,
            state=FieldState.PRESENT,
            value=value,
            evidence=spans,
        ),
        issues,
    )


def validation_result(document_id: str, issues: list[ValidationIssue]) -> ValidationResult:
    return ValidationResult(document_id=document_id, issues=issues)


def _missing(lexical_support: LexicalSupport) -> EvidenceCheck:
    return EvidenceCheck(
        existence=ExistenceStatus.MISSING,
        page_number=None,
        page_char_start=None,
        page_char_end=None,
        document_char_start=None,
        document_char_end=None,
        crosses_page_boundary=False,
        lexical_support=lexical_support,
        match_method=MatchMethod.NOT_FOUND,
        transformations=(),
        match_count=0,
    )


def _locate(document: ParsedDocument, start: int, end: int) -> tuple[int, int, int, int, int, bool]:
    start_page = document.page_for_document_offset(start)
    end_page = document.page_for_document_offset(end - 1) if end > start else start_page
    if start_page is None or end_page is None:
        raise ValueError("match offsets fell outside the assembled document")
    crosses = start_page.number != end_page.number
    return (
        start_page.number,
        start - start_page.document_char_start,
        (end - start_page.document_char_start) if not crosses else len(start_page.text),
        start,
        end,
        crosses,
    )


def _lexical(quote: str, value: str | list[str] | None) -> LexicalSupport:
    """Textual containment. This is not a semantic judgment."""
    if value is None:
        return LexicalSupport.NOT_APPLICABLE
    values = value if isinstance(value, list) else [value]
    if any(not item.strip() for item in values):
        return LexicalSupport.NOT_SUPPORTED
    folded_quote = _folded(quote)
    for item in values:
        folded_value = _folded(item)
        if not folded_value or folded_value not in folded_quote:
            return LexicalSupport.NOT_SUPPORTED
    return LexicalSupport.SUPPORTED


def _folded(text: str) -> str:
    return apply_transforms(text, PRODUCTION_EVIDENCE_STEPS).text.casefold()


@dataclass(frozen=True)
class _Hit:
    method: MatchMethod
    existence: ExistenceStatus
    start: int | None
    end: int | None
    transformations: tuple[str, ...]
    count: int


def _search_quote(document: str, quote: str) -> _Hit:
    exact = search_occurrences(document, quote, ())
    if len(exact) == 1:
        start, end = exact[0]
        return _Hit(MatchMethod.EXACT_MATCH, ExistenceStatus.EXACT, start, end, (), 1)
    if len(exact) > 1:
        return _Hit(MatchMethod.AMBIGUOUS_MATCH, ExistenceStatus.AMBIGUOUS, None, None, (), len(exact))
    whitespace = search_occurrences(document, quote, WHITESPACE_EVIDENCE_STEPS)
    if len(whitespace) == 1:
        start, end = whitespace[0]
        return _Hit(
            MatchMethod.WHITESPACE_MATCH,
            ExistenceStatus.WHITESPACE_NORMALIZED,
            start,
            end,
            ("whitespace",),
            1,
        )
    if len(whitespace) > 1:
        return _Hit(
            MatchMethod.AMBIGUOUS_MATCH,
            ExistenceStatus.AMBIGUOUS,
            None,
            None,
            ("whitespace",),
            len(whitespace),
        )
    normalized = search_occurrences(document, quote, PRODUCTION_EVIDENCE_STEPS)
    if len(normalized) == 1:
        start, end = normalized[0]
        transformations = closing_transforms(quote, document[start:end], PRODUCTION_EVIDENCE_STEPS)
        return _Hit(
            MatchMethod.NORMALIZED_MATCH,
            ExistenceStatus.NORMALIZED,
            start,
            end,
            transformations,
            1,
        )
    if len(normalized) > 1:
        return _Hit(
            MatchMethod.AMBIGUOUS_MATCH,
            ExistenceStatus.AMBIGUOUS,
            None,
            None,
            PRODUCTION_EVIDENCE_STEPS,
            len(normalized),
        )
    return _Hit(MatchMethod.NOT_FOUND, ExistenceStatus.MISSING, None, None, (), 0)
