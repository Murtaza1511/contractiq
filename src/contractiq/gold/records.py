"""In-memory gold records. Original files are never rewritten."""

from pydantic import BaseModel, Field


class GoldSpan(BaseModel):
    text: str
    answer_start: int | None = None


class GoldField(BaseModel):
    field_id: str
    spans: list[GoldSpan] = Field(default_factory=list)
    answer: str | None = None


class GoldDocument(BaseModel):
    contract_id: str
    source_name: str
    source_kind: str
    fields: dict[str, GoldField]
