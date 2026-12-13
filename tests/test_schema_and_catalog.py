import pytest
from pydantic import ValidationError

from contractiq.catalog.fields import ACTIVE_FIELD_IDS, FieldTask, load_catalog
from contractiq.schema.models import EvidenceSpan, ExtractedField
from contractiq.schema.states import ExistenceStatus, FieldState, LexicalSupport, SemanticSupport


def test_catalog_has_41_fields_and_13_active() -> None:
    catalog = load_catalog()
    assert len(catalog.fields) == 41
    assert len(catalog.active_fields) == 13
    assert tuple(spec.field_id for spec in catalog.active_fields) == ACTIVE_FIELD_IDS
    assert catalog.by_id("Governing Law").task is FieldTask.NORMALIZED_VALUE
    assert catalog.by_id("Audit Rights").task is FieldTask.CLAUSE_PRESENCE
    assert catalog.by_id("Warranty Duration").task is FieldTask.CLAUSE_PRESENCE
    assert catalog.by_id("Source Code Escrow").active is False


def test_field_states_are_not_a_single_null() -> None:
    absent = ExtractedField(field_id="Governing Law", state=FieldState.ABSENT)
    assert absent.value is None
    present = ExtractedField(field_id="Governing Law", state=FieldState.PRESENT, value="New York")
    assert present.state is not absent.state
    with pytest.raises(ValidationError):
        ExtractedField(field_id="Governing Law", state=FieldState.PRESENT, value=None)
    with pytest.raises(ValidationError):
        ExtractedField(field_id="Governing Law", state=FieldState.ABSENT, value="New York")
    with pytest.raises(ValidationError):
        ExtractedField(field_id="Governing Law", state=FieldState.EXTRACTION_FAILED)
    skipped = ExtractedField(field_id="Source Code Escrow", state=FieldState.NOT_EVALUATED)
    assert skipped.evidence == []


def test_missing_quote_cannot_pretend_to_have_offsets() -> None:
    with pytest.raises(ValidationError):
        EvidenceSpan(
            quote="missing",
            existence=ExistenceStatus.MISSING,
            page_number=1,
            page_char_start=0,
            page_char_end=1,
            document_char_start=0,
            document_char_end=1,
            lexical_support=LexicalSupport.NOT_APPLICABLE,
            semantic_support=SemanticSupport.NOT_EVALUATED,
        )


def test_semantic_support_cannot_be_marked_done() -> None:
    with pytest.raises(ValidationError):
        EvidenceSpan(
            quote="New York",
            existence=ExistenceStatus.EXACT,
            page_number=1,
            page_char_start=0,
            page_char_end=8,
            document_char_start=0,
            document_char_end=8,
            lexical_support=LexicalSupport.SUPPORTED,
            semantic_support="supported",  # type: ignore[arg-type]
        )
