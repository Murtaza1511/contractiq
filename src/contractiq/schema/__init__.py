"""Pydantic contracts for documents, fields, evidence, and experiments."""

from contractiq.schema.models import (
    DocumentMetadata,
    EvidenceSpan,
    ExperimentMetadata,
    ExtractedField,
    ExtractionResult,
    ValidationIssue,
    ValidationResult,
)
from contractiq.schema.states import (
    ExistenceStatus,
    FailureCategory,
    FieldState,
    LexicalSupport,
    MatchMethod,
    SemanticSupport,
)

__all__ = [
    "DocumentMetadata",
    "EvidenceSpan",
    "ExistenceStatus",
    "ExperimentMetadata",
    "ExtractedField",
    "ExtractionResult",
    "FailureCategory",
    "FieldState",
    "LexicalSupport",
    "MatchMethod",
    "SemanticSupport",
    "ValidationIssue",
    "ValidationResult",
]
