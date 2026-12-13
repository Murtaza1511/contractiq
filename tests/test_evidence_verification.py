"""Production evidence matching. No model and no gold files."""

from contractiq.extraction.normalize import quote_supports_date
from contractiq.extraction.support import assess_value_support
from contractiq.parsing.document import PAGE_SEPARATOR, assemble_document
from contractiq.parsing.textnorm import (
    PRODUCTION_EVIDENCE_STEPS,
    apply_transforms,
    search_occurrences,
)
from contractiq.schema.states import ExistenceStatus, FailureCategory, FieldState, MatchMethod, SemanticSupport
from contractiq.catalog.fields import FieldTask
from contractiq.validation.evidence import judge_field, verify_quote


def test_each_production_transform_is_independent() -> None:
    assert "zero_width" in PRODUCTION_EVIDENCE_STEPS
    assert apply_transforms("con\u200bfidential", ("zero_width",)).text == "confidential"
    assert apply_transforms("caf\u00e9", ("nfc",)).text == "caf\u00e9"
    assert apply_transforms("cafe\u0301", ("nfc",)).text == "caf\u00e9"
    assert apply_transforms("the \u201cCompany\u201d", ("curly_quotes",)).text == 'the "Company"'
    assert apply_transforms("a \u2014 b", ("dashes",)).text == "a - b"
    assert apply_transforms("hereto\u037e provided", ("greek_question_mark",)).text == "hereto; provided"
    assert apply_transforms("Hello   world", ("whitespace",)).text == "Hello world"
    assert "casefold" not in PRODUCTION_EVIDENCE_STEPS
    assert "nfkc" not in PRODUCTION_EVIDENCE_STEPS
    assert "hyphenation" not in PRODUCTION_EVIDENCE_STEPS


def test_curly_quotes_map_back_to_the_original_characters() -> None:
    document = assemble_document("pypdfium2", "0", ["each as a \u201cParty\u201d and collectively."])
    quote = 'each as a "Party" and collectively.'
    check = verify_quote(document, quote, value="Party")
    assert check.match_method is MatchMethod.NORMALIZED_MATCH
    assert check.existence is ExistenceStatus.NORMALIZED
    assert "curly_quotes" in check.transformations
    source = document.text[check.document_char_start : check.document_char_end]
    assert "\u201cParty\u201d" in source
    span = check.to_span(quote)
    assert span.quote == quote
    assert span.semantic_support is SemanticSupport.NOT_EVALUATED


def test_dashes_greek_question_mark_and_zero_width_are_named() -> None:
    dashes = assemble_document("pypdfium2", "0", ["term runs a \u2014 b through closing."])
    dash_check = verify_quote(dashes, "term runs a - b through closing.")
    assert dash_check.match_method is MatchMethod.NORMALIZED_MATCH
    assert "dashes" in dash_check.transformations

    greek = assemble_document("pypdfium2", "0", ["Parties hereto\u037e provided, however, that notice is given."])
    greek_check = verify_quote(greek, "Parties hereto; provided, however, that notice is given.")
    assert greek_check.match_method is MatchMethod.NORMALIZED_MATCH
    assert greek_check.transformations == ("greek_question_mark",)

    hidden = assemble_document("pypdfium2", "0", ["See Section\u200b 12 of this Agreement for the term."])
    hidden_check = verify_quote(hidden, "See Section 12 of this Agreement for the term.")
    assert hidden_check.match_method is MatchMethod.NORMALIZED_MATCH
    assert "zero_width" in hidden_check.transformations
    assert document_slice(hidden, hidden_check).find("\u200b") >= 0


def test_nfc_offset_covers_the_combining_mark() -> None:
    document = assemble_document("pypdfium2", "0", ["The caf\u00e9 e\u0301 license remains in force today."])
    # The composed character is already NFC. The decomposed pair must be covered.
    decomposed = "The cafe\u0301 license remains in force today."
    # Build a document whose text actually contains the decomposed pair.
    document = assemble_document("pypdfium2", "0", ["The cafe\u0301 license remains in force today."])
    check = verify_quote(document, "The caf\u00e9 license remains in force today.")
    assert check.match_method is MatchMethod.NORMALIZED_MATCH
    assert "nfc" in check.transformations
    assert document.text[check.document_char_start : check.document_char_end] == "The cafe\u0301 license remains in force today."
    assert decomposed.startswith("The cafe")


def test_repeated_quotation_stays_ambiguous() -> None:
    document = assemble_document("pypdfium2", "0", ["Alpha clause. Later the Alpha clause appears again."])
    check = verify_quote(document, "Alpha clause")
    assert check.match_method is MatchMethod.AMBIGUOUS_MATCH
    assert check.existence is ExistenceStatus.AMBIGUOUS
    assert check.match_count == 2
    assert check.document_char_start is None
    span = check.to_span("Alpha clause")
    assert span.quote == "Alpha clause"
    field, issues = judge_field(
        field_id="Document Name",
        active=True,
        task=FieldTask.NORMALIZED_VALUE,
        value="Alpha clause",
        quotes=["Alpha clause"],
        document=document,
    )
    assert field.state is FieldState.EVIDENCE_UNSUPPORTED
    assert issues[0].category is FailureCategory.EVIDENCE_MISSING
    assert "more than one" in issues[0].detail


def test_multi_page_quote_keeps_the_original_separator() -> None:
    document = assemble_document("pypdfium2", "0", ["end of the first page", "start of the second page"])
    quote = "first page" + PAGE_SEPARATOR + "start of"
    check = verify_quote(document, quote)
    assert check.match_method is MatchMethod.EXACT_MATCH
    assert check.crosses_page_boundary is True
    assert check.page_number == 1
    assert document.text[check.document_char_start : check.document_char_end] == quote
    assert check.to_span(quote).quote == quote


def test_casefold_and_inner_hyphen_are_not_accepted() -> None:
    document = assemble_document("pypdfium2", "0", ["Governed by Delaware law, including a well-known venue."])
    assert verify_quote(document, "governed by delaware law, including a well-known venue.").existence is ExistenceStatus.MISSING
    assert verify_quote(document, "a wellknown venue").existence is ExistenceStatus.MISSING
    assert search_occurrences(document.text, "wellknown", PRODUCTION_EVIDENCE_STEPS) == []


def test_ordinal_date_support_does_not_repair_the_spaced_ordinal() -> None:
    prose = "dated the 14th day of April, 2015."
    assert quote_supports_date(prose, "2015-04-14") is True
    assert quote_supports_date("14t h day of April, 2015", "2015-04-14") is False
    assert assess_value_support("Agreement Date", "2015-04-14", prose) == "supported"
    assert assess_value_support("Agreement Date", "2015-04-14", "14t h day of April, 2015") == "not_supported"
    document = assemble_document("pypdfium2", "0", ["made this 14th day of April, 2015 (the Effective Date)."])
    check = verify_quote(document, "14t h day of April, 2015")
    assert check.match_method is MatchMethod.NOT_FOUND
    assert check.existence is ExistenceStatus.MISSING


def test_party_and_governing_law_support_are_textual() -> None:
    quote = "between Buyer LLC (\u201cBuyer\u201d) and the laws of New York."
    assert assess_value_support("Parties", ["Buyer LLC"], quote) == "supported"
    assert assess_value_support("Parties", ["Missing LLC"], quote) == "not_supported"
    assert assess_value_support("Governing Law", "New York", quote) == "supported"
    assert assess_value_support("Governing Law", "Delaware", quote) == "not_supported"
    assert assess_value_support("Cap On Liability", "unlimited", quote) == "not_evaluated"


def document_slice(document, check) -> str:
    return document.text[check.document_char_start : check.document_char_end]
