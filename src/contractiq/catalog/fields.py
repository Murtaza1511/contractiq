"""Load the checked-in CUAD field catalog."""

from enum import Enum
from functools import lru_cache
from importlib.resources import files

from pydantic import BaseModel, Field


class FieldTask(str, Enum):
    NORMALIZED_VALUE = "normalized_value"
    CLAUSE_PRESENCE = "clause_presence"


# Approved active set. The JSON catalog must match this tuple.
ACTIVE_FIELD_IDS: tuple[str, ...] = (
    "Document Name",
    "Parties",
    "Agreement Date",
    "Effective Date",
    "Expiration Date",
    "Renewal Term",
    "Notice Period To Terminate Renewal",
    "Governing Law",
    "Anti-Assignment",
    "Cap On Liability",
    "Termination For Convenience",
    "License Grant",
    "Audit Rights",
)


class FieldSpec(BaseModel):
    field_id: str
    task: FieldTask
    description: str
    answer_format: str
    group: str | None = None
    active: bool
    notes: str | None = None


class FieldCatalog(BaseModel):
    version: str
    attribution: str
    fields: list[FieldSpec]

    def by_id(self, field_id: str) -> FieldSpec:
        for spec in self.fields:
            if spec.field_id == field_id:
                return spec
        raise KeyError(field_id)

    @property
    def active_fields(self) -> list[FieldSpec]:
        by_id = {spec.field_id: spec for spec in self.fields}
        return [by_id[field_id] for field_id in ACTIVE_FIELD_IDS]

    def is_active(self, field_id: str) -> bool:
        return self.by_id(field_id).active


class _CatalogFile(BaseModel):
    version: str
    attribution: str
    fields: list[FieldSpec] = Field(min_length=41)


@lru_cache(maxsize=1)
def load_catalog() -> FieldCatalog:
    payload = files("contractiq.catalog").joinpath("fields.json").read_text(encoding="utf-8")
    raw = _CatalogFile.model_validate_json(payload)
    if len(raw.fields) != 41:
        raise ValueError(f"catalog has {len(raw.fields)} fields, expected 41")
    ids = [spec.field_id for spec in raw.fields]
    if len(set(ids)) != 41:
        raise ValueError("catalog field ids are not unique")
    active = {spec.field_id for spec in raw.fields if spec.active}
    if active != set(ACTIVE_FIELD_IDS):
        raise ValueError("catalog active flags do not match ACTIVE_FIELD_IDS")
    return FieldCatalog(version=raw.version, attribution=raw.attribution, fields=raw.fields)
