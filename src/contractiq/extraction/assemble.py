"""Validation stages A through F for one model payload.

A JSON parse. B Pydantic and the active field-id set. C deterministic
normalization. D and E quote existence, exact then whitespace-normalized,
via the existing evidence checker. F field-specific value support.

A schema failure does not become an absent field. Absence is only what the
model claimed with an empty value and an empty quote list. An inferred value
is not stored as a successful extraction.
"""

import json

from pydantic import ValidationError

from contractiq.catalog.fields import FieldSpec, FieldTask
from contractiq.extraction.normalize import normalize_model_value
from contractiq.extraction.response_schema import ModelOutput
from contractiq.extraction.support import apply_field_support
from contractiq.parsing.document import ParsedDocument
from contractiq.schema.models import ExtractedField, ValidationIssue
from contractiq.schema.states import FailureCategory, FieldState
from contractiq.validation.evidence import judge_field


def assemble_output(
    content: str,
    *,
    document: ParsedDocument,
    active_fields: list[FieldSpec],
) -> tuple[list[ExtractedField], list[ValidationIssue], bool]:
    expected = [spec.field_id for spec in active_fields]
    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        detail = "JSON parse failed"
        return _failed(expected, detail), [
            ValidationIssue(category=FailureCategory.SCHEMA_INVALID, detail=detail)
        ], False
    try:
        parsed = ModelOutput.model_validate(payload)
    except ValidationError as exc:
        detail = f"schema validation failed: {exc.error_count()} errors"
        return _failed(expected, detail), [
            ValidationIssue(category=FailureCategory.SCHEMA_INVALID, detail=detail)
        ], False
    returned = [field.field_id for field in parsed.fields]
    if sorted(returned) != sorted(expected) or len(returned) != len(set(returned)):
        detail = "response did not contain each requested field exactly once"
        return _failed(expected, detail), [
            ValidationIssue(category=FailureCategory.SCHEMA_INVALID, detail=detail)
        ], False

    by_id = {field.field_id: field for field in parsed.fields}
    specs = {spec.field_id: spec for spec in active_fields}
    fields: list[ExtractedField] = []
    issues: list[ValidationIssue] = []
    for field_id in expected:
        raw = by_id[field_id]
        spec = specs[field_id]
        built, field_issues = _one_field(raw, spec, document)
        fields.append(built)
        issues.extend(field_issues)
    return fields, issues, True


def _one_field(raw, spec: FieldSpec, document: ParsedDocument):
    confidence = raw.confidence if raw.confidence is not None and 0 <= raw.confidence <= 1 else None
    quotes = [item.quote for item in raw.evidence if item.quote.strip()]
    if raw.status == "absent":
        if raw.values or quotes:
            field = ExtractedField(
                field_id=spec.field_id,
                state=FieldState.EXTRACTION_FAILED,
                failure_detail="status absent contradicted a value or a quote",
                model_confidence=confidence,
            )
            return field, [
                ValidationIssue(
                    category=FailureCategory.SCHEMA_INVALID,
                    field_id=spec.field_id,
                    detail=field.failure_detail or "",
                )
            ]
        return (
            ExtractedField(field_id=spec.field_id, state=FieldState.ABSENT, model_confidence=confidence),
            [],
        )
    if not raw.values:
        field = ExtractedField(
            field_id=spec.field_id,
            state=FieldState.EXTRACTION_FAILED,
            failure_detail="status present without a value",
            model_confidence=confidence,
        )
        return field, [
            ValidationIssue(
                category=FailureCategory.SCHEMA_INVALID,
                field_id=spec.field_id,
                detail=field.failure_detail or "",
            )
        ]
    normalized = [normalize_model_value(item, task=spec.task.value) for item in raw.values]
    value: str | list[str] = normalized[0] if len(normalized) == 1 else normalized
    judged, issues = judge_field(
        field_id=spec.field_id,
        active=True,
        task=spec.task,
        value=value,
        quotes=quotes,
        document=document,
    )
    judged = judged.model_copy(update={"model_confidence": confidence})
    if spec.task is FieldTask.NORMALIZED_VALUE:
        judged, issues = apply_field_support(judged, issues, task=spec.task)
    if raw.support == "inferred" and judged.state is not FieldState.ABSENT:
        issues.append(
            ValidationIssue(
                category=FailureCategory.INFERRED,
                field_id=spec.field_id,
                detail="model marked the value as inferred rather than directly quoted",
            )
        )
        if judged.state is FieldState.PRESENT:
            judged = judged.model_copy(
                update={
                    "state": FieldState.EXTRACTION_FAILED,
                    "failure_detail": "model marked the value as inferred rather than directly quoted",
                }
            )
    return judged, issues


def _failed(field_ids: list[str], detail: str) -> list[ExtractedField]:
    return [
        ExtractedField(field_id=field_id, state=FieldState.EXTRACTION_FAILED, failure_detail=detail)
        for field_id in field_ids
    ]
