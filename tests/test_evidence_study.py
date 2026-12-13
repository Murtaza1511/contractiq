"""Labels for the offline evidence study. No model call and no score change."""

from contractiq.evaluation.evidence_study import (
    classify_missing_span,
    date_inference_reading,
    describe_party_mismatch,
    equivalent_date_surfaces,
    repetition_cause,
)
from contractiq.evaluation.normalization_v21 import compare_values_v21
from contractiq.parsing.document import assemble_document
from contractiq.parsing.textnorm import prepare_strategies


def test_omitted_join_is_a_gold_representation_issue():
    label = classify_missing_span(
        "Alpha <omitted> Beta",
        "Alpha agreed. Beta signed.",
        "Alpha agreed. Beta signed.",
        prepare_strategies("Alpha agreed. Beta signed."),
    )
    assert label is not None
    assert label.category == "gold_annotation_different_representation"
    assert "2 of 2" in label.note


def test_curly_quotes_are_typography_when_the_matcher_locates_them():
    parser = 'the \u201cAgreement\u201d begins'
    span = 'the "Agreement" begins'
    label = classify_missing_span(span, parser, parser, prepare_strategies(parser))
    assert label is not None
    assert label.category == "text_altered_by_encoding_or_typography"
    assert label.evidence_matcher_locates is True


def test_page_marker_split_is_not_called_a_matcher_miss():
    parser = assemble_document("pypdfium2", "0", ["Alpha end", "Beta start"])
    shown = "[page 1]\nAlpha end\n\n[page 2]\nBeta start"
    span = "end Beta"
    label = classify_missing_span(span, shown, parser.text, prepare_strategies(parser.text))
    assert label is not None
    assert label.category == "shown_context_splits_parser_span"
    assert label.evidence_matcher_locates is True


def test_scarce_tokens_stay_unclassified():
    label = classify_missing_span(
        "zzzzqqqq uniquephrase",
        "The parties agree to the following terms.",
        "The parties agree to the following terms.",
        prepare_strategies("The parties agree to the following terms."),
    )
    assert label is not None
    assert label.category == "unclassified"
    assert label.category != "text_absent_from_pdf"
    assert "visual" in label.note


def test_party_parenthetical_is_described_and_still_not_a_match():
    gold = "Acme (together with its subsidiaries)"
    predicted = "Acme"
    comparison = compare_values_v21("Parties", predicted, gold)
    described = describe_party_mismatch(gold, predicted)
    assert comparison.matches is False
    assert described["matches"] is False
    assert "parenthetical_preserved" in described["patterns"]
    assert "subsidiary_language_only_in_gold" in described["patterns"]


def test_single_party_from_a_multi_party_gold_set_is_named():
    described = describe_party_mismatch("Acme LLC; Beta Incorporated", "Acme LLC")
    assert "single_party_from_multi" in described["patterns"]
    assert "omitted_additional_entity" in described["patterns"]
    assert described["matches"] is False


def test_equivalent_date_surface_uses_the_existing_reader():
    text = "This Agreement is dated April 14, 2015 and also mentions 04/05/2015."
    found = equivalent_date_surfaces("2015-04-14", text)
    assert "April 14, 2015" in found
    assert not any("04/05/2015" in item or "4/5/2015" in item for item in found)


def test_term_quote_without_the_date_is_not_accepted():
    reading = date_inference_reading(
        field_id="Expiration Date",
        predicted="2009-12-30",
        quote="The term shall continue for five (5) years from the Effective Date.",
        parser_text="The term shall continue for five (5) years from the Effective Date.",
    )
    assert reading == "quote_discusses_a_term_and_does_not_contain_the_date"


def test_repetition_cause_does_not_collapse_mixed_regions():
    assert repetition_cause(["header", "header", "body"]) == "repeated_across_regions"
    assert repetition_cause(["header", "header"]) == "repeated_running_header"
