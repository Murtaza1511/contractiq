"""Parser normalization, hybrid selection, and span coverage. No network calls."""

from contractiq.evaluation.coverage import (
    GoldSpanRef,
    categorize_miss,
    cover_spans,
    covered_by,
    explain_whitespace_miss,
)
from contractiq.parsing.document import assemble_document
from contractiq.parsing.hybrid import (
    PAGE_FLOOR,
    build_hybrid,
    disagreeing_pages,
    empty_pages,
    ocr_candidate_pages,
    page_is_thin,
)
from contractiq.parsing.textnorm import MatchStrategy, match_span, normalize


def test_exact_match_preserves_offsets():
    document = "The parties agree."
    found = match_span(document, "parties agree")
    assert found is not None
    assert found.strategy is MatchStrategy.EXACT
    assert found.source_slice(document) == "parties agree"
    assert document[found.start : found.end] == "parties agree"


def test_whitespace_collapse_maps_back_to_the_original_run():
    document = "Hello   world"
    found = match_span(document, "Hello world")
    assert found is not None
    assert found.strategy is MatchStrategy.WHITESPACE
    assert document[found.start : found.end] == "Hello   world"
    normalized = normalize(document, MatchStrategy.WHITESPACE)
    assert normalized.text == "Hello world"
    assert normalized.starts[0] == 0
    assert normalized.ends[-1] == len(document)


def test_line_break_is_whitespace_not_hyphenation():
    document = "Hello\nworld"
    found = match_span(document, "Hello world")
    assert found is not None
    assert found.strategy is MatchStrategy.WHITESPACE


def test_zero_width_space_is_a_unicode_format_difference():
    found = match_span("Section 12 of this Agreement.", "Section\u200b 12 of this Agreement.")
    assert found is not None
    assert found.strategy is MatchStrategy.UNICODE_FORMAT
    assert found.source_slice("Section 12 of this Agreement.").startswith("Section 12")


def test_nfc_composed_and_decomposed_match_with_full_source_span():
    document = "caf" + "e\u0301"
    found = match_span(document, "caf\u00e9")
    assert found is not None
    assert found.strategy is MatchStrategy.UNICODE_NFC
    assert document[found.start : found.end] == document


def test_nfkc_ligature_expands_and_keeps_the_source_offset():
    document = "the \ufb01le name"
    found = match_span(document, "the file name")
    assert found is not None
    assert found.strategy is MatchStrategy.UNICODE_NFKC
    assert document[found.start : found.end] == "the \ufb01le name"


def test_punctuation_curly_quotes_are_not_an_exact_match():
    document = "the \u201cCompany\u201d shall"
    found = match_span(document, 'the "Company" shall')
    assert found is not None
    assert found.strategy is MatchStrategy.PUNCTUATION


def test_hyphenation_joins_only_a_line_break_hyphen():
    document = "The ex-\ntract is confidential."
    found = match_span(document, "The extract is confidential.")
    assert found is not None
    assert found.strategy is MatchStrategy.HYPHENATION
    assert document[found.start : found.end].replace("\n", "") == "The ex-tract is confidential."
    intact = match_span("a non-renewal clause", "a nonrenewal clause")
    assert intact is None


def test_soft_hyphen_is_hyphenation():
    document = "con\u00adfidential information"
    found = match_span(document, "confidential information")
    assert found is not None
    assert found.strategy is MatchStrategy.HYPHENATION


def test_casefold_is_the_last_strategy_and_rejects_a_short_infix():
    found = match_span("Governed by Delaware law.", "delaware")
    assert found is not None
    assert found.strategy is MatchStrategy.CASE
    assert match_span("lawsuit filed", "law") is None


def test_casefold_expansion_keeps_a_single_source_character():
    document = "Stra\u00dfe"
    normalized = normalize(document, MatchStrategy.CASE)
    assert normalized.text == "strasse"
    assert normalized.starts[4] == normalized.starts[5] == 4
    assert normalized.ends[4] == normalized.ends[5] == 5


def test_multi_span_evidence_is_scored_independently():
    document = assemble_document("fixture", "0", ["Alpha clause. Beta clause."])
    spans = [
        GoldSpanRef("c", "Parties", "Alpha clause."),
        GoldSpanRef("c", "Parties", "Missing clause."),
    ]
    rows = cover_spans(document.text, spans)
    assert covered_by(rows, MatchStrategy.EXACT) == 1
    assert rows[1].match is None


def test_empty_page_and_ocr_candidate_selection():
    body = "A real page of contract text with enough words to clear the alphanumeric floor."
    primary = assemble_document("pypdfium2", "0", ["", body])
    secondary = assemble_document("pdfplumber", "0", ["", body])
    assert len(empty_pages(primary)) == 1
    assert page_is_thin("", floor=PAGE_FLOOR)
    assert ocr_candidate_pages(primary, secondary) == (1,)
    rich = assemble_document("pdfplumber", "0", ["Readable secondary text that clears the floor easily.", "x"])
    assert ocr_candidate_pages(primary, rich) == ()


def test_hybrid_replaces_only_the_thin_primary_page_and_does_not_concatenate():
    primary = assemble_document(
        "pypdfium2",
        "5",
        ["", "Primary body of the agreement stays and is long enough to clear the floor."],
    )
    secondary = assemble_document(
        "pdfplumber",
        "1",
        [
            "Secondary recovered this page completely and cleared the floor.",
            "Different body that must not be merged into the primary page at all.",
        ],
    )
    hybrid = build_hybrid(primary, secondary)
    assert hybrid.decisions[0].source == "pdfplumber"
    assert hybrid.decisions[1].source == "pypdfium2"
    assert "Secondary recovered" in hybrid.document.text
    assert "Different body" not in hybrid.document.text
    assert hybrid.document.text.count("Primary body") == 1
    assert 2 in hybrid.disagreements


def test_hybrid_keeps_primary_when_both_pages_have_text():
    primary = assemble_document("pypdfium2", "5", ["Alpha text is long enough to clear the floor."])
    secondary = assemble_document("pdfplumber", "1", ["Beta text is long enough to clear the floor."])
    hybrid = build_hybrid(primary, secondary)
    assert hybrid.document.text == primary.text
    assert hybrid.decisions[0].source == "pypdfium2"
    assert disagreeing_pages(primary, secondary) == (1,)


def test_hybrid_uses_ocr_only_on_a_candidate_page():
    body = "Primary body of the agreement stays here and clears the alphanumeric floor."
    primary = assemble_document("pypdfium2", "5", ["", body])
    secondary = assemble_document("pdfplumber", "1", ["", body])
    recovered = "OCR recovered the cover page text and it is long enough to clear the floor."
    hybrid = build_hybrid(primary, secondary, ocr_text_by_page={1: recovered})
    assert hybrid.decisions[0].source == "tesseract"
    assert hybrid.document.pages[0].text.startswith("OCR recovered")
    refused = build_hybrid(
        assemble_document("pypdfium2", "5", [body]),
        assemble_document("pdfplumber", "1", [body]),
        ocr_text_by_page={1: "OCR must not replace a readable page."},
    )
    assert refused.decisions[0].source == "pypdfium2"
    assert "OCR must not" not in refused.document.text


def test_unequal_page_counts_do_not_zip():
    primary = assemble_document("pypdfium2", "5", ["Page one.", "Page two."])
    secondary = assemble_document("pdfplumber", "1", ["Only page."])
    hybrid = build_hybrid(primary, secondary)
    assert hybrid.document.text == primary.text
    assert all(decision.source == "pypdfium2" for decision in hybrid.decisions)


def test_failure_categories_do_not_guess():
    readable = assemble_document(
        "pypdfium2",
        "0",
        ["This document is about shipping and insurance across several commercial routes."],
    )
    other = assemble_document(
        "pdfplumber",
        "0",
        ["The supplier shall deliver goods within thirty days of the written notice."],
    )
    category, note = categorize_miss(
        "The supplier shall deliver goods within thirty days of the written notice.",
        readable,
        other,
    )
    assert category == "parser_limitation"
    assert "other parser" in note
    category, _note = categorize_miss("completely different vocabulary here", readable, readable)
    assert category == "pdf_content_unavailable"
    thin = assemble_document("pypdfium2", "0", [""])
    category, _note = categorize_miss("some missing clause text", thin, thin)
    assert category == "missing_text_layer"
    noisy = assemble_document("pypdfium2", "0", ["(cid:12)(cid:13) lots of text " * 20])
    category, _note = categorize_miss("governing law of delaware", noisy, noisy)
    assert category == "encoding_problem"
    category, _note = categorize_miss("see clause <omitted> remainder", readable, readable)
    assert category == "multi_span_annotation"


def test_words_in_order_are_a_line_break_issue_and_scrambled_words_are_columns():
    ordered = assemble_document(
        "pypdfium2",
        "0",
        ["The supplier shall, subject to section 4, deliver goods within thirty days of written notice today."],
    )
    category, _note = categorize_miss("supplier shall deliver goods within thirty days", ordered, ordered)
    assert category == "line_break_issue"
    columns = assemble_document(
        "pypdfium2",
        "0",
        ["days thirty within goods deliver shall supplier extra words about the agreement"],
    )
    category, _note = categorize_miss("supplier shall deliver goods within thirty days", columns, columns)
    assert category == "column_ordering"


def test_explain_whitespace_miss_names_the_recovering_strategy():
    document = assemble_document(
        "pypdfium2",
        "0",
        ["Governed by DELAWARE law and venue for this commercial agreement."],
    )
    explained = explain_whitespace_miss("delaware", document, document)
    assert explained is not None
    assert explained[0] == "case"
    assert explain_whitespace_miss("DELAWARE", document, document) is None


def test_unicode_normalization_matches_the_full_string_form():
    sample = "caf" + "e\u0301" + " \ufb01le"
    nfc = normalize(sample, MatchStrategy.UNICODE_NFC)
    nfkc = normalize(sample, MatchStrategy.UNICODE_NFKC)
    assert "caf\u00e9" in nfc.text
    assert "file" in nfkc.text
    assert sample[nfc.starts[0] : nfc.ends[3]] == "caf" + "e\u0301"
