"""JSON Schema sent as `response_format`. Strict mode, no optional keys.

OpenAI-style strict structured output requires every property to be listed
in `required` and `additionalProperties: false`. Nullable values use a type
array that includes null. The model cannot know character offsets, so those
stay out of this schema and are filled by the evidence check.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RESPONSE_SCHEMA_NAME = "contract_extraction"

EXTRACTION_RESPONSE_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "required": ["fields"],
    "properties": {
        "fields": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["field_id", "status", "values", "evidence", "confidence", "support"],
                "properties": {
                    "field_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["present", "absent"]},
                    "values": {"type": "array", "items": {"type": "string"}},
                    "evidence": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["quote", "page_number"],
                            "properties": {
                                "quote": {"type": "string"},
                                "page_number": {"type": ["integer", "null"]},
                            },
                        },
                    },
                    "confidence": {"type": ["number", "null"]},
                    "support": {"type": "string", "enum": ["direct", "inferred"]},
                },
            },
        }
    },
}


class ModelEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote: str
    page_number: int | None


class ModelField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field_id: str
    status: Literal["present", "absent"]
    values: list[str]
    evidence: list[ModelEvidence]
    confidence: float | None
    support: Literal["direct", "inferred"]


class ModelOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: list[ModelField] = Field(min_length=1)


def schema_problems(schema: dict = EXTRACTION_RESPONSE_SCHEMA) -> list[str]:
    """Return strictness violations. An empty list means the schema is strict."""
    problems: list[str] = []

    def walk(node: dict, path: str) -> None:
        if node.get("type") == "object":
            if node.get("additionalProperties") is not False:
                problems.append(f"{path} allows additional properties")
            properties = node.get("properties") or {}
            required = set(node.get("required") or [])
            missing = set(properties) - required
            if missing:
                problems.append(f"{path} required is missing {sorted(missing)}")
            for name, child in properties.items():
                if isinstance(child, dict):
                    walk(child, f"{path}.{name}")
        items = node.get("items")
        if isinstance(items, dict):
            walk(items, f"{path}[]")

    walk(schema, "$")
    return problems
