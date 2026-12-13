"""Deterministic descriptions of stored evidence cases.

These functions measure text that is already parsed. They do not choose an
evidence offset, do not treat a new pair of strings as equivalent, and do not
compute an expiration date from a duration.
"""

from __future__ import annotations

from contractiq.evaluation.evidence_study import contained, date_candidate_spans
from contractiq.evaluation.normalization import DateStatus, read_date
from contractiq.evaluation.normalization_v21 import annotate_parties, match_collective_label
from contractiq.parsing.document import PAGE_SEPARATOR, ParsedDocument
from contractiq.parsing.textnorm import PRODUCTION_EVIDENCE_STEPS, search_occurrences

_OMITTED = "<omitted>"


def describe_page_split(document: ParsedDocument, span: str) -> dict:
    """Describe one gold span that crosses a page join in the parser text."""
    hits = search_occurrences(document.text, span, PRODUCTION_EVIDENCE_STEPS)
    if not hits:
        hits = search_occurrences(document.text, span, ("whitespace",))
    pages = _pages_for_hits(document, hits)
    joined = _adjacent_pages_contain(document, span)
    before, after, boundary_pages = _boundary_text(document, hits)
    return {
        "matcher_hit_count": len(hits),
        "production_matcher_locates": bool(hits),
        "joining_adjacent_pages_reproduces_span": joined,
        "page_numbers": " ".join(str(number) for number in pages),
        "text_before_marker": _one_line(before),
        "text_after_marker": _one_line(after),
        "boundary_pages": boundary_pages,
        "page_aware_search_possible": "yes",
    }


def describe_omitted_join(span: str, parser_text: str, train_spans: list[str]) -> dict:
    """Describe a CSV span that contains the CUAD `<omitted>` marker.

    The marker is not removed from any stored label. A single contiguous
    evidence span is appropriate only when the pieces are already adjacent
    in the parser text.
    """
    pieces = [piece.strip() for piece in span.split(_OMITTED) if piece.strip()]
    locations = []
    for piece in pieces:
        hits = search_occurrences(parser_text, piece, PRODUCTION_EVIDENCE_STEPS)
        locations.append(hits)
    unique = all(len(hits) == 1 for hits in locations) and len(pieces) >= 2
    ordered = unique and all(locations[index][0][1] <= locations[index + 1][0][0] for index in range(len(locations) - 1))
    gap = ""
    gap_words = 0
    if ordered:
        gap = parser_text[locations[0][0][1] : locations[1][0][0]]
        if len(pieces) > 2:
            gap = gap + " " + parser_text[locations[1][0][1] : locations[-1][0][0]]
        gap_words = len(_words(gap))
    continuous = ordered and gap_words == 0
    intentional = ordered and gap_words > 0
    train_folded = {_one_line(item).casefold() for item in train_spans if item.strip()}
    piece_folded = {_one_line(piece).casefold() for piece in pieces}
    return {
        "piece_count": len(pieces),
        "pieces_located": sum(1 for hits in locations if hits),
        "location_status": "unique_ordered" if ordered else ("ambiguous_or_unordered" if pieces else "empty"),
        "continuous_quotation": "yes" if continuous else ("undetermined" if not ordered else "no"),
        "multiple_independent_spans": "yes" if intentional else ("no" if continuous else "undetermined"),
        "intentional_omission": "yes" if intentional else ("undetermined" if not ordered else "no"),
        "contiguous_evidence_span_appropriate": "yes" if continuous else "no",
        "matches_separate_train_spans": "yes" if piece_folded and piece_folded <= train_folded else "no",
        "intervening_words": gap_words,
        "intervening_preview": _one_line(gap)[:200],
    }


def title_disambiguation(regions: list[str]) -> str:
    """Say whether a section rule would leave one hit. Does not choose that hit."""
    if not regions:
        return "not_reproduced"
    headers = [region for region in regions if region == "header"]
    footers = [region for region in regions if region == "footer"]
    running = headers + footers
    bodyish = [region for region in regions if region not in {"header", "footer", "undetermined"}]
    if len(bodyish) == 1 and len(running) == len(regions) - 1:
        return "section_rule_would_leave_one_body_or_recital_hit"
    if len(bodyish) > 1:
        return "still_ambiguous_in_body"
    if bodyish:
        return "still_ambiguous_across_regions"
    if headers and not footers:
        return "still_ambiguous_among_headers"
    if footers and not headers:
        return "still_ambiguous_among_footers"
    if headers and footers:
        return "still_ambiguous_between_headers_and_footers"
    return "still_ambiguous_across_regions"


def party_class_flags(described: dict) -> dict[str, str]:
    """Separate party-miss kinds. A row may carry more than one."""
    patterns = set(described["patterns"])
    return {
        "missing_entity": "yes" if described["missing_parties"] else "no",
        "incorrect_name_boundary": "yes" if patterns & {"descriptive_text_in_name", "punctuation_difference"} else "no",
        "alias_confusion": "yes" if "alias_instead_of_legal_name" in patterns else "no",
        "evaluation_limitation": "yes" if described["rule"] == "unresolved_parenthetical" else "no",
    }


def parenthetical_classes(value: str | None) -> str:
    """Label each trailing parenthetical. This does not delete it."""
    if not value:
        return "none"
    _spans, groups = annotate_parties(value)
    if not groups:
        return "none"
    labels = []
    for group in groups:
        if group.disposition == "collective_label" or match_collective_label(group.text):
            labels.append("documented_collective_label")
        elif group.disposition == "quoted_defined_term":
            labels.append("quoted_defined_term")
        elif group.disposition == "preserved":
            labels.append("substantive_or_unrecognized")
        else:
            labels.append(group.disposition or "undetermined")
    return " | ".join(labels)


def clause_layout(offsets: list[int]) -> str:
    """One clause when every located name sits within 500 characters."""
    if len(offsets) < 2:
        return "not_fully_located"
    ordered = sorted(offsets)
    if ordered[-1] - ordered[0] <= 500:
        return "one_clause"
    return "separate_clauses"


def section_labels(page_number: int, page_count: int, page_text: str, start: int, end: int) -> str:
    """Name the clauses a date mention sits near, when the wording is explicit."""
    del page_count
    window = page_text[max(0, start - 400) : min(len(page_text), end + 400)].casefold()
    labels = []
    if "effective date" in window or "becomes effective" in window:
        labels.append("effective_date_clause")
    if any(token in window for token in ("expir", "initial term", "shall continue until", "termination date")):
        labels.append("expiration_provision")
    if page_number == 1 and any(token in window for token in ("dated", "made as of", "entered into", "as of")):
        labels.append("introductory_paragraph")
    if "in witness" in window or "signature page" in window or "authorized signature" in window:
        labels.append("signature_block")
    return "|".join(labels) if labels else "undetermined"


def classify_date_case(
    *,
    row_kind: str,
    field_is_date: bool,
    gold: str,
    gold_reading: str,
    gold_literal_found: bool,
    gold_equivalent_found: bool,
    explicit_date_in_quote: bool,
    term_quote_without_date: bool,
    gold_span_present: bool = False,
) -> str:
    """Separate absent, explicit, and inferred dates. Does not derive a date."""
    if not field_is_date:
        return "not_a_date_field"
    if row_kind == "absent_date" and not gold.strip():
        return "no_gold_answer"
    if row_kind == "absent_date" and (gold_literal_found or gold_equivalent_found):
        return "missed_by_extraction"
    if row_kind == "absent_date" and gold_reading == "ambiguous":
        return "ambiguous_gold_date"
    if row_kind == "absent_date" and gold_reading == "incomplete":
        return "incomplete_gold_date"
    if row_kind == "absent_date" and gold_reading == "not_a_date":
        return "gold_is_not_a_calendar_date"
    if row_kind == "absent_date" and gold_reading == "invalid":
        return "invalid_gold_date"
    if row_kind == "absent_date" and gold_span_present:
        return "gold_clause_present_date_surface_absent"
    if row_kind == "absent_date":
        return "truly_absent_from_parser_text"
    if explicit_date_in_quote or gold_equivalent_found:
        return "explicit_date_marked_inferred"
    if term_quote_without_date:
        return "inferred_from_provision"
    if gold_literal_found:
        return "explicit_gold_date_present"
    return "inferred_date_not_in_parser_text"


def gold_date_reading(value: str) -> str:
    if not value.strip():
        return "empty"
    status = read_date(value).status
    if status is DateStatus.RESOLVED:
        return "resolved"
    if status is DateStatus.AMBIGUOUS:
        return "ambiguous"
    if status is DateStatus.INCOMPLETE:
        return "incomplete"
    if status is DateStatus.INVALID:
        return "invalid"
    return "not_a_date"


def resolved_mentions(text: str) -> list[tuple[int, int, str]]:
    """Mentions whose existing date reader resolves one calendar date."""
    found = []
    for start, end, surface in date_candidate_spans(text):
        reading = read_date(surface)
        if reading.status is DateStatus.RESOLVED and reading.canonical is not None:
            found.append((start, end, surface))
    return found


def literal_found(value: str, text: str) -> bool:
    return bool(value.strip()) and contained(value, text)


def _pages_for_hits(document: ParsedDocument, hits: list[tuple[int, int]]) -> list[int]:
    numbers: list[int] = []
    for start, end in hits:
        for page in document.pages:
            if page.document_char_end > start and page.document_char_start < end and page.number not in numbers:
                numbers.append(page.number)
    return numbers


def _adjacent_pages_contain(document: ParsedDocument, span: str) -> bool:
    pages = document.pages
    for index in range(len(pages) - 1):
        joined = pages[index].text + "\n" + pages[index + 1].text
        if contained(span, joined):
            return True
    return contained(span, document.text)


def _boundary_text(document: ParsedDocument, hits: list[tuple[int, int]]) -> tuple[str, str, str]:
    if len(hits) != 1:
        return "", "", "ambiguous" if hits else "not_found"
    start, end = hits[0]
    separator = document.text.find(PAGE_SEPARATOR, start, end)
    if separator < 0:
        return "", "", "no_separator_inside_match"
    before = document.text[max(start, separator - 120) : separator]
    after = document.text[separator + len(PAGE_SEPARATOR) : min(end, separator + len(PAGE_SEPARATOR) + 120)]
    earlier = document.page_for_document_offset(separator - 1)
    later = document.page_for_document_offset(separator + len(PAGE_SEPARATOR))
    earlier_number = "" if earlier is None else str(earlier.number)
    later_number = "" if later is None else str(later.number)
    return before, after, f"{earlier_number}-{later_number}"


def _words(text: str) -> list[str]:
    folded = "".join(character.casefold() if character.isalnum() else " " for character in text)
    return [token for token in folded.split() if len(token) >= 3]


def _one_line(text: str, limit: int = 180) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1] + "…"
