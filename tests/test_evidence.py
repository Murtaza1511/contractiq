from contractiq.catalog.fields import FieldTask
from contractiq.parsing.document import assemble_document
from contractiq.schema.states import ExistenceStatus, FailureCategory, FieldState, LexicalSupport, SemanticSupport
from contractiq.validation.evidence import judge_field, verify_quote


def _document() -> object:
    return assemble_document(
        "fixture",
        "0",
        ["Governed by the laws of New York.\n", "Hello   world stays here."],
    )


def test_exact_quote_keeps_page_and_document_offsets() -> None:
    document = _document()
    quote = "New York"
    check = verify_quote(document, quote, value="New York")
    assert check.existence is ExistenceStatus.EXACT
    assert check.page_number == 1
    assert document.text[check.document_char_start : check.document_char_end] == quote
    page = document.pages[0]
    assert page.text[check.page_char_start : check.page_char_end] == quote
    assert check.lexical_support is LexicalSupport.SUPPORTED
    assert check.semantic_support is SemanticSupport.NOT_EVALUATED


def test_whitespace_normalization_maps_back_to_source_offsets() -> None:
    document = _document()
    check = verify_quote(document, "Hello world", value="world")
    assert check.existence is ExistenceStatus.WHITESPACE_NORMALIZED
    assert check.page_number == 2
    source = document.text[check.document_char_start : check.document_char_end]
    assert "Hello" in source and "world" in source
    assert check.lexical_support is LexicalSupport.SUPPORTED


def test_missing_quote_is_not_a_semantic_judgment() -> None:
    document = _document()
    check = verify_quote(document, "Delaware", value="Delaware")
    assert check.existence is ExistenceStatus.MISSING
    assert check.document_char_start is None
    assert check.lexical_support is LexicalSupport.NOT_APPLICABLE
    assert check.semantic_support is SemanticSupport.NOT_EVALUATED


def test_lexical_failure_is_separate_from_existence() -> None:
    document = _document()
    check = verify_quote(document, "New York", value="Delaware")
    assert check.existence is ExistenceStatus.EXACT
    assert check.lexical_support is LexicalSupport.NOT_SUPPORTED


def test_field_states() -> None:
    document = _document()
    absent, issues = judge_field(
        field_id="Governing Law",
        active=True,
        task=FieldTask.NORMALIZED_VALUE,
        value=None,
        quotes=[],
        document=document,
    )
    assert absent.state is FieldState.ABSENT and issues == []

    skipped, skipped_issues = judge_field(
        field_id="Source Code Escrow",
        active=False,
        task=FieldTask.CLAUSE_PRESENCE,
        value=None,
        quotes=[],
        document=document,
    )
    assert skipped.state is FieldState.NOT_EVALUATED
    assert skipped_issues[0].category is FailureCategory.NOT_EVALUATED

    failed, failed_issues = judge_field(
        field_id="Governing Law",
        active=True,
        task=FieldTask.NORMALIZED_VALUE,
        value=None,
        quotes=[],
        document=document,
        failure_detail="provider timeout",
    )
    assert failed.state is FieldState.EXTRACTION_FAILED
    assert failed_issues[0].category is FailureCategory.EXTRACTION_FAILED

    unsupported, unsupported_issues = judge_field(
        field_id="Governing Law",
        active=True,
        task=FieldTask.NORMALIZED_VALUE,
        value="Delaware",
        quotes=["Delaware"],
        document=document,
    )
    assert unsupported.state is FieldState.EVIDENCE_UNSUPPORTED
    assert unsupported_issues[0].category is FailureCategory.EVIDENCE_MISSING

    present, present_issues = judge_field(
        field_id="Audit Rights",
        active=True,
        task=FieldTask.CLAUSE_PRESENCE,
        value="yes",
        quotes=["New York"],
        document=document,
    )
    assert present.state is FieldState.PRESENT
    assert present.evidence[0].lexical_support is LexicalSupport.NOT_APPLICABLE
    assert present_issues == []

    lexical, lexical_issues = judge_field(
        field_id="Governing Law",
        active=True,
        task=FieldTask.NORMALIZED_VALUE,
        value="Delaware",
        quotes=["New York"],
        document=document,
    )
    assert lexical.state is FieldState.PRESENT
    assert lexical_issues[0].category is FailureCategory.VALUE_NOT_IN_EVIDENCE
