"""Response and request models. These are not the database rows."""

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class HealthResponse(BaseModel):
    status: str


class DocumentCreated(BaseModel):
    document_id: str
    filename: str
    sha256: str
    byte_size: int
    created_at: str
    duplicate: bool


class DocumentRecord(BaseModel):
    document_id: str
    filename: str
    sha256: str
    byte_size: int
    created_at: str


class ExtractionCreate(BaseModel):
    model: str | None = None


class ExtractionAccepted(BaseModel):
    extraction_id: str
    document_id: str
    status: str
    requested_model: str


class ExtractionStatus(BaseModel):
    extraction_id: str
    document_id: str
    status: str
    requested_model: str
    error_code: str | None
    created_at: str
    updated_at: str


class EvidenceResult(BaseModel):
    quote: str
    page_number: int | None = None
    existence: str
    lexical_support: str
    semantic_support: str


class FieldResult(BaseModel):
    field_id: str
    state: str
    value: str | list[str] | None = None
    failure_detail: str | None = None
    evidence: list[EvidenceResult] = Field(default_factory=list)


class IssueResult(BaseModel):
    category: str
    field_id: str | None = None


class ExtractionResult(BaseModel):
    extraction_id: str
    document_id: str
    status: str
    prompt_sha1: str
    schema_version: str
    parser_name: str
    parser_version: str
    requested_model: str
    actual_model: str | None
    generation_id: str | None
    input_tokens: int | None
    output_tokens: int | None
    estimated_usd: str | None
    provider_usd: str | None
    debited_usd: str | None
    fields: list[FieldResult]
    issues: list[IssueResult]
