"""Deterministic diagnostic labels. No model call and no score change."""

from contractiq.evaluation.evidence_diagnostics import (
    classify_date_case,
    clause_layout,
    describe_omitted_join,
    describe_page_split,
    parenthetical_classes,
    section_labels,
    title_disambiguation,
)
from contractiq.evaluation.normalization_v21 import compare_values_v21
from contractiq.parsing.document import assemble_document


def test_adjacent_page_join_reproduces_a_cross_page_span_and_the_matcher_locates_it():
    document = assemble_document("pypdfium2", "0", ["Alpha end", "Beta start"])
    described = describe_page_split(document, "end Beta")
    assert described["joining_adjacent_pages_reproduces_span"] is True
    assert described["production_matcher_locates"] is True
    assert described["page_aware_search_possible"] == "yes"
    assert "end" in described["text_before_marker"]
    assert "Beta" in described["text_after_marker"]


def test_omitted_words_are_not_one_contiguous_quote():
    text = "Alpha agreed yesterday. Beta signed."
    described = describe_omitted_join(
        "Alpha agreed <omitted> Beta signed.",
        text,
        ["Alpha agreed", "Beta signed."],
    )
    assert described["multiple_independent_spans"] == "yes"
    assert described["intentional_omission"] == "yes"
    assert described["contiguous_evidence_span_appropriate"] == "no"
    assert described["intervening_words"] >= 1
    assert described["matches_separate_train_spans"] == "yes"


def test_omitted_whitespace_can_be_one_quote():
    text = "Alpha agreed Beta signed."
    described = describe_omitted_join("Alpha agreed <omitted> Beta signed.", text, ["Alpha agreed", "Beta signed."])
    assert described["continuous_quotation"] == "yes"
    assert described["multiple_independent_spans"] == "no"
    assert described["contiguous_evidence_span_appropriate"] == "yes"
    assert described["intentional_omission"] == "no"


def test_title_rule_does_not_choose_an_occurrence():
    assert title_disambiguation(["header", "header", "body"]) == "section_rule_would_leave_one_body_or_recital_hit"
    assert title_disambiguation(["header", "header"]) == "still_ambiguous_among_headers"
    assert title_disambiguation(["footer", "footer"]) == "still_ambiguous_among_footers"
    assert title_disambiguation(["header", "footer"]) == "still_ambiguous_between_headers_and_footers"
    assert title_disambiguation(["body", "body"]) == "still_ambiguous_in_body"


def test_section_label_requires_explicit_wording():
    text = "This Agreement shall have an effective date of April 14, 2015."
    start = text.index("April")
    assert "effective_date_clause" in section_labels(1, 3, text, start, start + 5)
    assert section_labels(3, 3, "The term ends April 14, 2015.", 14, 28) == "undetermined"


def test_substantive_parenthetical_stays_unmatched():
    gold = "Acme (together with its subsidiaries)"
    assert compare_values_v21("Parties", "Acme", gold).matches is False
    assert parenthetical_classes(gold) == "substantive_or_unrecognized"


def test_clause_layout_separates_distant_names():
    assert clause_layout([10, 40]) == "one_clause"
    assert clause_layout([10, 800]) == "separate_clauses"
    assert clause_layout([10]) == "not_fully_located"


def test_absent_date_with_a_resolved_surface_is_an_extraction_miss_and_is_not_derived():
    assert (
        classify_date_case(
            row_kind="absent_date",
            field_is_date=True,
            gold="April 14, 2015",
            gold_reading="resolved",
            gold_literal_found=False,
            gold_equivalent_found=True,
            explicit_date_in_quote=False,
            term_quote_without_date=False,
        )
        == "missed_by_extraction"
    )
    assert (
        classify_date_case(
            row_kind="inferred",
            field_is_date=True,
            gold="December 30, 2009",
            gold_reading="resolved",
            gold_literal_found=False,
            gold_equivalent_found=False,
            explicit_date_in_quote=False,
            term_quote_without_date=True,
        )
        == "inferred_from_provision"
    )
    assert (
        classify_date_case(
            row_kind="absent_date",
            field_is_date=True,
            gold="2/1/21",
            gold_reading="ambiguous",
            gold_literal_found=False,
            gold_equivalent_found=False,
            explicit_date_in_quote=False,
            term_quote_without_date=False,
        )
        == "ambiguous_gold_date"
    )
    assert (
        classify_date_case(
            row_kind="absent_date",
            field_is_date=True,
            gold="[]/[]/2000",
            gold_reading="incomplete",
            gold_literal_found=False,
            gold_equivalent_found=False,
            explicit_date_in_quote=False,
            term_quote_without_date=False,
            gold_span_present=True,
        )
        == "incomplete_gold_date"
    )
