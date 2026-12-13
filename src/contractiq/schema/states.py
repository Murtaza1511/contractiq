"""Field and evidence states. These are not interchangeable with a null value."""

from enum import Enum


class FieldState(str, Enum):
    """What the pipeline claims about one field. Each value is a different outcome."""

    ABSENT = "absent"
    PRESENT = "present"
    EXTRACTION_FAILED = "extraction_failed"
    EVIDENCE_UNSUPPORTED = "evidence_unsupported"
    NOT_EVALUATED = "not_evaluated"


class ExistenceStatus(str, Enum):
    """Whether the quote string occurs in the parsed document. Deterministic."""

    EXACT = "exact"
    WHITESPACE_NORMALIZED = "whitespace_normalized"
    NORMALIZED = "normalized"
    AMBIGUOUS = "ambiguous"
    MISSING = "missing"


class MatchMethod(str, Enum):
    """How a quote was located. Ambiguous means more than one offset was possible."""

    EXACT_MATCH = "exact_match"
    WHITESPACE_MATCH = "whitespace_match"
    NORMALIZED_MATCH = "normalized_match"
    NOT_FOUND = "not_found"
    AMBIGUOUS_MATCH = "ambiguous_match"


def quote_is_located(status: ExistenceStatus) -> bool:
    """True when one original offset range was chosen.

    An ambiguous match is not located: choosing the first hit would hide the
    other occurrence. A missing quote is not located either.
    """
    return status in {
        ExistenceStatus.EXACT,
        ExistenceStatus.WHITESPACE_NORMALIZED,
        ExistenceStatus.NORMALIZED,
    }


class LexicalSupport(str, Enum):
    """Whether the value's text occurs inside the quote. This is not entailment."""

    SUPPORTED = "supported"
    NOT_SUPPORTED = "not_supported"
    NOT_APPLICABLE = "not_applicable"


class SemanticSupport(str, Enum):
    """Meaning-level support. This phase does not judge it."""

    NOT_EVALUATED = "not_evaluated"


class FailureCategory(str, Enum):
    """Independent failure classes. A run may record more than one."""

    PARSER_ERROR = "parser_error"
    NEEDS_OCR = "needs_ocr"
    UNREADABLE = "unreadable"
    EXTRACTION_FAILED = "extraction_failed"
    SCHEMA_INVALID = "schema_invalid"
    EVIDENCE_MISSING = "evidence_missing"
    VALUE_NOT_IN_EVIDENCE = "value_not_in_evidence"
    INFERRED = "inferred"
    NOT_EVALUATED = "not_evaluated"
