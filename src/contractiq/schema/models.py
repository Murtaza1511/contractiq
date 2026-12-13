"""Extraction and experiment records."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from contractiq.schema.states import (
    ExistenceStatus,
    FailureCategory,
    FieldState,
    LexicalSupport,
    MatchMethod,
    SemanticSupport,
    quote_is_located,
)


class EvidenceSpan(BaseModel):
    """A quote located in parser text.

    Offsets are Python indexes into the parser's page string and into the
    assembled document string. They are not PDF glyph positions.
    """

    quote: str
    page_number: int | None = Field(default=None, ge=1)
    page_char_start: int | None = Field(default=None, ge=0)
    page_char_end: int | None = Field(default=None, ge=0)
    document_char_start: int | None = Field(default=None, ge=0)
    document_char_end: int | None = Field(default=None, ge=0)
    existence: ExistenceStatus
    lexical_support: LexicalSupport
    semantic_support: SemanticSupport = SemanticSupport.NOT_EVALUATED
    crosses_page_boundary: bool = False
    # The caller's quote is `quote`. These fields describe the search. They
    # are not a rewritten copy of the evidence.
    match_method: MatchMethod | None = None
    transformations: list[str] = Field(default_factory=list)
    match_count: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _offsets_match_existence(self) -> "EvidenceSpan":
        located = quote_is_located(self.existence)
        has_offsets = None not in (
            self.page_number,
            self.page_char_start,
            self.page_char_end,
            self.document_char_start,
            self.document_char_end,
        )
        if located and not has_offsets:
            raise ValueError("a located quote requires page and document offsets")
        if not located and has_offsets:
            if self.existence is ExistenceStatus.AMBIGUOUS:
                raise ValueError("an ambiguous match does not select an offset")
            raise ValueError("a missing quote does not carry offsets")
        if (
            self.page_char_start is not None
            and self.page_char_end is not None
            and self.page_char_end < self.page_char_start
        ):
            raise ValueError("page offsets are reversed")
        if (
            self.document_char_start is not None
            and self.document_char_end is not None
            and self.document_char_end < self.document_char_start
        ):
            raise ValueError("document offsets are reversed")
        if self.semantic_support is not SemanticSupport.NOT_EVALUATED:
            raise ValueError("semantic support is not evaluated in this phase")
        return self


class ExtractedField(BaseModel):
    field_id: str
    state: FieldState
    value: str | list[str] | None = None
    evidence: list[EvidenceSpan] = Field(default_factory=list)
    failure_detail: str | None = None
    # Supplied by the model when it returns one. Never treated as correctness.
    model_confidence: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def _state_is_specific(self) -> "ExtractedField":
        if self.state is FieldState.PRESENT and self.value is None:
            raise ValueError("a present field requires a value")
        if self.state is FieldState.ABSENT and (self.value is not None or self.evidence):
            raise ValueError("an absent field has no value and no evidence")
        if self.state is FieldState.NOT_EVALUATED and (self.value is not None or self.evidence):
            raise ValueError("a field that was not evaluated has no value and no evidence")
        if self.state is FieldState.EVIDENCE_UNSUPPORTED and not self.evidence:
            raise ValueError("evidence_unsupported requires the rejected evidence")
        if self.state is FieldState.EXTRACTION_FAILED and not self.failure_detail:
            raise ValueError("extraction_failed requires failure_detail")
        return self


class DocumentMetadata(BaseModel):
    document_id: str
    sha256: str
    filename: str
    byte_size: int = Field(ge=0)
    blob_path: str
    cuad_contract_id: str | None = None
    created_at: datetime


class ValidationIssue(BaseModel):
    category: FailureCategory
    field_id: str | None = None
    detail: str


class ValidationResult(BaseModel):
    """Outcome of deterministic checks. Independent issues are a list, not one status."""

    document_id: str
    issues: list[ValidationIssue] = Field(default_factory=list)

    @property
    def categories(self) -> set[FailureCategory]:
        return {issue.category for issue in self.issues}


class ExtractionResult(BaseModel):
    extraction_id: str
    document_id: str
    parser_name: str
    parser_version: str
    schema_version: str
    prompt_version: str
    model_id: str | None = None
    fields: list[ExtractedField]
    validation: ValidationResult


class TokenUsage(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    estimated_usd: Decimal | None = None
    provider_usd: Decimal | None = None
    pricing_source: str | None = None


class ExperimentMetadata(BaseModel):
    """Reproducible description of one run. It does not contain gold labels."""

    experiment_id: str
    dataset_version: str
    dataset_sha256: dict[str, str]
    split_id: str
    split_manifest_sha256: str
    contract_ids: list[str]
    model_id: str
    prompt_version: str
    schema_version: str
    parser_name: str
    parser_version: str
    seed: int | None = None
    usage: TokenUsage | None = None
    pilot_budget_usd: Decimal
    dev_eval_budget_usd: Decimal
