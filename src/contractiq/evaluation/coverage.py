"""Gold-span coverage and a failure label for spans no conservative match can find.

Coverage counts a span when its text occurs in the parser output. It does not
score the extracted value. The failure label is used only after every
normalization step has failed. A case the rules cannot explain stays `unknown`.
"""

from dataclasses import dataclass

from contractiq.parsing.document import ParsedDocument
from contractiq.parsing.textnorm import (
    LADDER,
    MatchStrategy,
    SpanMatch,
    match_prepared,
    match_span,
    prepare_strategies,
)

_OMITTED = "<omitted>"


@dataclass(frozen=True)
class GoldSpanRef:
    contract_id: str
    field_id: str
    text: str


@dataclass(frozen=True)
class SpanCoverage:
    ref: GoldSpanRef
    match: SpanMatch | None


@dataclass(frozen=True)
class FailureRow:
    contract_id: str
    field_id: str
    category: str
    span_preview: str
    note: str


def cover_spans(document_text: str, spans: list[GoldSpanRef]) -> list[SpanCoverage]:
    prepared = prepare_strategies(document_text)
    return [
        SpanCoverage(ref=ref, match=match_prepared(document_text, prepared, ref.text))
        for ref in spans
    ]


def covered_by(rows: list[SpanCoverage], strategy: MatchStrategy) -> int:
    """Spans matched by `strategy` or by any weaker strategy."""
    allowed = set(LADDER[: LADDER.index(strategy) + 1])
    return sum(1 for row in rows if row.match is not None and row.match.strategy in allowed)


def rate(matched: int, total: int) -> float | None:
    if total == 0:
        return None
    return matched / total


_RECOVERY_CATEGORY = {
    MatchStrategy.UNICODE_FORMAT: "unicode_mismatch",
    MatchStrategy.UNICODE_NFC: "unicode_mismatch",
    MatchStrategy.UNICODE_NFKC: "unicode_mismatch",
    MatchStrategy.PUNCTUATION: "punctuation",
    MatchStrategy.HYPHENATION: "hyphenation",
    MatchStrategy.CASE: "case",
}


def explain_whitespace_miss(
    span: str,
    primary: ParsedDocument,
    secondary: ParsedDocument | None,
    *,
    primary_prepared: dict | None = None,
    secondary_prepared: dict | None = None,
) -> tuple[str, str] | None:
    """Why a span is outside the exact/whitespace evidence check.

    Returns None when exact or whitespace already covers the span. A later
    normalization that succeeds is named. A span that still misses is labeled
    by `categorize_miss`, which leaves the case `unknown` when no rule applies.
    """
    prepared = primary_prepared if primary_prepared is not None else prepare_strategies(primary.text)
    found = match_prepared(primary.text, prepared, span)
    if found is not None and found.strategy in (MatchStrategy.EXACT, MatchStrategy.WHITESPACE):
        return None
    if found is not None:
        return (
            _RECOVERY_CATEGORY[found.strategy],
            f"recovered by {found.strategy.value} at offsets {found.start}:{found.end}",
        )
    secondary_hit = False
    if secondary is not None:
        other = secondary_prepared if secondary_prepared is not None else prepare_strategies(secondary.text)
        secondary_hit = match_prepared(secondary.text, other, span) is not None
    return categorize_miss(span, primary, secondary, secondary_hit=secondary_hit)


def categorize_miss(
    span: str,
    primary: ParsedDocument,
    secondary: ParsedDocument | None,
    *,
    secondary_hit: bool | None = None,
) -> tuple[str, str]:
    """Return a category and a short note. Does not guess a cause it cannot see."""
    if _OMITTED in span:
        return "multi_span_annotation", "span contains the CUAD <omitted> join marker"
    primary_tokens = _token_set(primary.text)
    span_tokens = _token_list(span)
    if not span_tokens:
        return "unknown", "span has no tokens of length 3 or more"
    present = [token for token in span_tokens if token in primary_tokens]
    hit_rate = len(present) / len(span_tokens)
    if secondary_hit is None:
        secondary_hit = secondary is not None and match_span(secondary.text, span) is not None
    if _encoding_noise(primary.text) and hit_rate < 0.5:
        return "encoding_problem", f"token hit rate {hit_rate:.2f}; the parse contains encoding noise"
    if _document_is_thin(primary) and (secondary is None or _document_is_thin(secondary)):
        return "missing_text_layer", f"token hit rate {hit_rate:.2f}; both parses are below the text floor"
    if secondary_hit:
        return "parser_limitation", f"the other parser contains this span; token hit rate {hit_rate:.2f}"
    if hit_rate >= 0.8 and _in_order(span_tokens, _token_list(primary.text)):
        return (
            "line_break_issue",
            f"token hit rate {hit_rate:.2f}; the words occur in order but not as a contiguous span",
        )
    if hit_rate >= 0.8:
        return (
            "column_ordering",
            f"token hit rate {hit_rate:.2f}; the words occur, but not in span order",
        )
    if hit_rate < 0.2 and not _document_is_thin(primary):
        return (
            "pdf_content_unavailable",
            f"token hit rate {hit_rate:.2f}; the text layer does not contain these words",
        )
    return "unknown", f"token hit rate {hit_rate:.2f}; no rule matched"


def preview(text: str, limit: int = 160) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1] + "…"


def _token_set(text: str) -> set[str]:
    return set(_token_list(text))


def _token_list(text: str) -> list[str]:
    folded = "".join(character.casefold() if character.isalnum() else " " for character in text)
    return [token for token in folded.split() if len(token) >= 3]


def _in_order(span_tokens: list[str], document_tokens: list[str]) -> bool:
    position = 0
    for token in span_tokens:
        while position < len(document_tokens) and document_tokens[position] != token:
            position += 1
        if position >= len(document_tokens):
            return False
        position += 1
    return True


def _encoding_noise(text: str) -> bool:
    if "(cid:" in text:
        return True
    if not text:
        return False
    return text.count("\ufffd") / len(text) > 0.01


def _document_is_thin(document: ParsedDocument) -> bool:
    from contractiq.parsing.quality import alphanumeric_count

    return alphanumeric_count(document.text) < 40
