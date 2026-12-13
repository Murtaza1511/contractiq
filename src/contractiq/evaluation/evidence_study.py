"""Offline labels for the 82-contract evidence study.

These functions describe stored text. They do not score a field, do not write
an offset back onto a prediction, and do not treat a new string pair as
equivalent. Semantic support is not judged here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from contractiq.evaluation.normalization import (
    DATE_FIELDS,
    DateStatus,
    _legal_names,
    read_date,
)
from contractiq.evaluation.normalization_v21 import annotate_parties, compare_values_v21
from contractiq.parsing.textnorm import (
    PRODUCTION_EVIDENCE_STEPS,
    MatchStrategy,
    match_prepared,
    search_occurrences,
)
from contractiq.validation.evidence import collapse_whitespace

_OMITTED = "<omitted>"
_ALTERING = {
    MatchStrategy.UNICODE_FORMAT,
    MatchStrategy.UNICODE_NFC,
    MatchStrategy.UNICODE_NFKC,
    MatchStrategy.PUNCTUATION,
    MatchStrategy.HYPHENATION,
    MatchStrategy.CASE,
}
_MONTH = (
    r"january|february|march|april|may|june|july|august|september|october|november|december|"
    r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
)
_DATE_CANDIDATE = re.compile(
    rf"\b(?:\d{{4}}-\d{{2}}-\d{{2}}"
    rf"|\d{{1,2}}[/-]\d{{1,2}}[/-](?:\d{{4}}|\d{{2}})"
    rf"|(?:{_MONTH})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH})\.?,?\s+\d{{4}}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)\s+day\s+of\s+(?:{_MONTH})\.?,?\s+\d{{4}})\b",
    re.IGNORECASE,
)
_TERM_HINTS = ("year", "month", "term", "commenc", "period", "anniversary", "renew")


@dataclass(frozen=True)
class CoverageLabel:
    category: str
    evidence_matcher_locates: bool
    recovery_strategy: str
    note: str
    parser_comparison: str
    page_hint_offset: int | None
    token_hit_rate: float | None


def contained(span: str, text: str) -> bool:
    """Whitespace-collapsed substring test used by context recall."""
    collapsed, _ = collapse_whitespace(span)
    if not collapsed:
        return False
    shown, _ = collapse_whitespace(text)
    return collapsed in shown


def classify_missing_span(
    span: str,
    shown_text: str,
    parser_text: str,
    prepared: dict,
) -> CoverageLabel | None:
    """Label one gold span that context recall did not find in the shown text.

    Returns None when the span is blank or the shown text already contains it.
    Categories 1 and 2 are not returned: this function cannot see the page
    image, so it does not call a span absent from the PDF or present only visually.
    """
    if not span.strip() or contained(span, shown_text):
        return None
    if _OMITTED in span:
        pieces = [piece.strip() for piece in span.split(_OMITTED)]
        present = sum(1 for piece in pieces if piece and contained(piece, shown_text))
        return CoverageLabel(
            category="gold_annotation_different_representation",
            evidence_matcher_locates=False,
            recovery_strategy="",
            note=(
                "The gold span contains the CUAD <omitted> join. That marker is not "
                f"document text. {present} of {len([piece for piece in pieces if piece])} "
                "pieces occur on their own in the shown text."
            ),
            parser_comparison="",
            page_hint_offset=None,
            token_hit_rate=None,
        )
    matcher_hits = search_occurrences(parser_text, span, PRODUCTION_EVIDENCE_STEPS)
    in_parser = contained(span, parser_text)
    if in_parser and matcher_hits:
        return CoverageLabel(
            category="shown_context_splits_parser_span",
            evidence_matcher_locates=True,
            recovery_strategy="whitespace",
            note=(
                "The whitespace-collapsed span occurs in the parser text. The shown "
                "context inserts a page marker between pages, so context recall misses "
                "a span that crosses that join. The production evidence matcher locates it. "
                "No evidence offset is stored from this check."
            ),
            parser_comparison=_preview(parser_text[matcher_hits[0][0] : matcher_hits[0][1]]),
            page_hint_offset=matcher_hits[0][0],
            token_hit_rate=None,
        )
    if matcher_hits:
        return CoverageLabel(
            category="text_altered_by_encoding_or_typography",
            evidence_matcher_locates=True,
            recovery_strategy="production_evidence",
            note=(
                "The production evidence search locates this span. Whitespace collapse "
                "alone does not. The difference is inside the production transform list."
            ),
            parser_comparison=_preview(parser_text[matcher_hits[0][0] : matcher_hits[0][1]]),
            page_hint_offset=matcher_hits[0][0],
            token_hit_rate=None,
        )
    found = match_prepared(parser_text, prepared, span)
    if found is not None and found.strategy in _ALTERING:
        return CoverageLabel(
            category="text_altered_by_encoding_or_typography",
            evidence_matcher_locates=False,
            recovery_strategy=found.strategy.value,
            note=(
                f"A measurement transform ({found.strategy.value}) locates the span. "
                "That transform is outside the production evidence profile, so the "
                "evidence matcher does not locate it."
            ),
            parser_comparison=_preview(found.source_slice(parser_text)),
            page_hint_offset=found.start,
            token_hit_rate=None,
        )
    if in_parser:
        return CoverageLabel(
            category="text_present_not_located_by_evidence_matcher",
            evidence_matcher_locates=False,
            recovery_strategy="whitespace",
            note=(
                "The whitespace-collapsed span is in the parser text and the production "
                "evidence search did not return an occurrence."
            ),
            parser_comparison="",
            page_hint_offset=None,
            token_hit_rate=None,
        )
    alnum = _alnum_slice(span, parser_text)
    if alnum is not None:
        offset, slice_text = alnum
        return CoverageLabel(
            category="gold_annotation_different_representation",
            evidence_matcher_locates=False,
            recovery_strategy="alphanumeric_sequence",
            note=(
                "The gold span's letters and digits occur contiguously in the parser "
                "text. The gold string and that parser slice are not the same character "
                "sequence. This study does not decide which string is the annotation error."
            ),
            parser_comparison=_preview(slice_text),
            page_hint_offset=offset,
            token_hit_rate=None,
        )
    hit_rate, in_order = _token_overlap(span, parser_text)
    if hit_rate is not None and hit_rate >= 0.8 and in_order:
        return CoverageLabel(
            category="text_present_not_located_by_evidence_matcher",
            evidence_matcher_locates=False,
            recovery_strategy="",
            note=(
                f"Token hit rate {hit_rate:.2f}. The words occur in order in the parser "
                "text and not as a contiguous span the matcher accepts."
            ),
            parser_comparison="",
            page_hint_offset=None,
            token_hit_rate=hit_rate,
        )
    if hit_rate is not None and hit_rate < 0.2:
        note = (
            f"Token hit rate {hit_rate:.2f}. These words are scarce in the parser text. "
            "The page image was not inspected, so absence from the PDF and a visual-only "
            "span stay unresolved."
        )
    elif hit_rate is None:
        note = "The span has no tokens of length 3 or more. No cause is assigned."
    else:
        note = (
            f"Token hit rate {hit_rate:.2f}. Some words occur in the parser text. "
            "That overlap does not identify encoding, a matcher miss, or a gold-form difference."
        )
    return CoverageLabel(
        category="unclassified",
        evidence_matcher_locates=False,
        recovery_strategy="",
        note=note,
        parser_comparison="",
        page_hint_offset=None,
        token_hit_rate=hit_rate,
    )


def repetition_cause(regions: list[str]) -> str:
    """Describe where repeated title text sits. Does not choose one occurrence."""
    if not regions:
        return "undetermined"
    counts: dict[str, int] = {}
    for region in regions:
        counts[region] = counts.get(region, 0) + 1
    if len(counts) > 1:
        return "repeated_across_regions"
    only = next(iter(counts))
    return {
        "header": "repeated_running_header",
        "footer": "repeated_running_footer",
        "recital": "repeated_in_recitals",
        "body": "repeated_in_body",
    }.get(only, "undetermined")


def page_region(page_text: str, start: int, end: int) -> str:
    """Header, footer, recital, or body from the character position on one page."""
    length = len(page_text)
    if length <= 0 or start < 0 or end > length or start >= end:
        return "undetermined"
    margin = min(400, max(80, length // 8))
    if start < margin:
        region = "header"
    elif end > length - margin:
        region = "footer"
    else:
        region = "body"
    window = page_text[max(0, start - 500) : start].casefold()
    if region == "body" and ("whereas" in window or "recital" in window):
        return "recital"
    return region


def describe_party_mismatch(gold: str | None, predicted: str | list[str] | None) -> dict:
    """Describe a v2.1 party miss. The comparison result is left unchanged."""
    comparison = compare_values_v21("Parties", predicted, gold)
    gold_spans, gold_groups = annotate_parties(gold)
    predicted_spans, predicted_groups = annotate_parties(predicted)
    gold_names = sorted(_legal_names(gold_spans))
    predicted_names = sorted(_legal_names(predicted_spans))
    gold_terms = sorted({term.casefold() for span in gold_spans for term in span.defined_terms})
    predicted_terms = sorted({term.casefold() for span in predicted_spans for term in span.defined_terms})
    missing = sorted(set(gold_names) - set(predicted_names))
    extra = sorted(set(predicted_names) - set(gold_names))
    preserved = [item.text for item in (*gold_groups, *predicted_groups) if item.disposition == "preserved"]
    patterns: list[str] = []
    if predicted is None or (isinstance(predicted, str) and not predicted.strip()):
        patterns.append("abstention")
    if len(gold_names) > 1 and len(predicted_names) == 1 and set(predicted_names) <= set(gold_names):
        patterns.append("single_party_from_multi")
    if missing:
        patterns.append("omitted_additional_entity")
    if extra and any(name in gold_terms for name in extra):
        patterns.append("alias_instead_of_legal_name")
    if any(_contains_name(longer, shorter) for longer in predicted_names for shorter in gold_names if longer != shorter):
        patterns.append("descriptive_text_in_name")
    if preserved:
        patterns.append("parenthetical_preserved")
    if _subsidiary_language(gold or "") and not _subsidiary_language(_display_party(predicted)):
        patterns.append("subsidiary_language_only_in_gold")
    if _punctuation_only(gold_names, predicted_names):
        patterns.append("punctuation_difference")
    if not patterns:
        patterns.append("value_mismatch")
    return {
        "equivalence": comparison.equivalence.value,
        "rule": comparison.rule,
        "reason": comparison.reason,
        "matches": comparison.matches,
        "gold_legal_names": gold_names,
        "predicted_legal_names": predicted_names,
        "gold_defined_terms": gold_terms,
        "predicted_defined_terms": predicted_terms,
        "missing_parties": missing,
        "extra_parties": extra,
        "parentheticals": preserved,
        "patterns": patterns,
    }


def date_candidate_spans(text: str) -> list[tuple[int, int, str]]:
    """Date-like spans in `text`, with offsets into `text`. This does not resolve them."""
    return [
        (match.start(), match.end(), " ".join(match.group(0).split()))
        for match in _DATE_CANDIDATE.finditer(text)
    ]


def equivalent_date_surfaces(value: str, text: str) -> list[str]:
    """Surface forms in `text` that resolve to the same calendar date as `value`.

    Ambiguous numeric dates are not treated as that calendar date. The date
    policy is `read_date`.
    """
    reading = read_date(value)
    if reading.status is not DateStatus.RESOLVED or reading.canonical is None:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for match in _DATE_CANDIDATE.finditer(text):
        surface = " ".join(match.group(0).split())
        key = surface.casefold()
        if key in seen:
            continue
        other = read_date(surface)
        if other.status is DateStatus.RESOLVED and other.canonical == reading.canonical:
            seen.add(key)
            found.append(surface)
    return found


def date_inference_reading(
    *,
    field_id: str,
    predicted: str | None,
    quote: str,
    parser_text: str,
) -> str:
    """How the predicted date sits in the parser text. This does not accept it."""
    if field_id not in DATE_FIELDS:
        return "not_a_date_field"
    if predicted is None or not str(predicted).strip():
        return "no_predicted_value"
    if contained(str(predicted), quote):
        return "literal_predicted_value_inside_quote"
    surfaces_quote = equivalent_date_surfaces(str(predicted), quote)
    if surfaces_quote:
        return "equivalent_date_inside_quote"
    surfaces_doc = equivalent_date_surfaces(str(predicted), parser_text)
    if surfaces_doc:
        return "equivalent_date_elsewhere_in_document"
    folded = quote.casefold()
    if quote.strip() and any(hint in folded for hint in _TERM_HINTS):
        return "quote_discusses_a_term_and_does_not_contain_the_date"
    if read_date(str(predicted)).status is not DateStatus.RESOLVED:
        return "predicted_value_is_not_a_resolved_date"
    return "resolved_date_not_found_in_parser_text"


def _display_party(value: str | list[str] | None) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return "; ".join(value)
    return value


def _subsidiary_language(text: str) -> bool:
    return "subsidiar" in text.casefold()


def _contains_name(longer: str, shorter: str) -> bool:
    if len(longer) <= len(shorter) + 3:
        return False
    return shorter in longer


def _punctuation_only(gold_names: list[str], predicted_names: list[str]) -> bool:
    if not gold_names or not predicted_names or gold_names == predicted_names:
        return False

    def stripped(names: list[str]) -> set[str]:
        return {"".join(character for character in name if character.isalnum()) for name in names}

    return stripped(gold_names) == stripped(predicted_names)


def _alnum_slice(span: str, document: str) -> tuple[int, str] | None:
    span_key, _ = _alnum_index(span)
    if len(span_key) < 12:
        return None
    doc_key, indexes = _alnum_index(document)
    start = doc_key.find(span_key)
    if start < 0:
        return None
    offset = indexes[start]
    end = indexes[start + len(span_key) - 1] + 1
    return offset, document[offset:end]


def _alnum_index(text: str) -> tuple[str, list[int]]:
    characters: list[str] = []
    indexes: list[int] = []
    for index, character in enumerate(text):
        if character.isalnum():
            characters.append(character.casefold())
            indexes.append(index)
    return "".join(characters), indexes


def _token_overlap(span: str, document: str) -> tuple[float | None, bool]:
    span_tokens = _tokens(span)
    if not span_tokens:
        return None, False
    document_tokens = _tokens(document)
    present = sum(1 for token in span_tokens if token in set(document_tokens))
    return present / len(span_tokens), _in_order(span_tokens, document_tokens)


def _tokens(text: str) -> list[str]:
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


def _preview(text: str, limit: int = 160) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1] + "…"
