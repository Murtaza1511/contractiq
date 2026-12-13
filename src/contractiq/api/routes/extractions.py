"""Extraction jobs. Creating a job does not call a model."""

import json
from typing import Annotated

from fastapi import APIRouter, Depends

from contractiq.api.dependencies import get_settings, get_store, require_tenant
from contractiq.api.errors import ApiError
from contractiq.api.schemas.models import (
    ExtractionAccepted,
    ExtractionCreate,
    ExtractionResult,
    ExtractionStatus,
    FieldResult,
    IssueResult,
)
from contractiq.api.services.extractions import request_extraction
from contractiq.api.store import ServingStore, Tenant
from contractiq.config import Settings

router = APIRouter(prefix="/api/v1")


@router.post("/documents/{document_id}/extractions", response_model=ExtractionAccepted, status_code=202)
def create_extraction(
    document_id: str,
    tenant: Annotated[Tenant, Depends(require_tenant)],
    settings: Annotated[Settings, Depends(get_settings)],
    store: Annotated[ServingStore, Depends(get_store)],
    body: ExtractionCreate | None = None,
) -> ExtractionAccepted:
    requested = None if body is None else body.model
    job = request_extraction(
        tenant_id=tenant.tenant_id,
        document_id=document_id,
        model=requested,
        settings=settings,
        store=store,
    )
    return ExtractionAccepted(
        extraction_id=job.job_id,
        document_id=job.document_id,
        status=job.status,
        requested_model=job.requested_model,
    )


@router.get("/extractions/{extraction_id}", response_model=ExtractionStatus)
def read_extraction(
    extraction_id: str,
    tenant: Annotated[Tenant, Depends(require_tenant)],
    store: Annotated[ServingStore, Depends(get_store)],
) -> ExtractionStatus:
    job = store.job_for(tenant.tenant_id, extraction_id)
    if job is None:
        raise ApiError(404, "not_found", "Extraction was not found.")
    return ExtractionStatus(
        extraction_id=job.job_id,
        document_id=job.document_id,
        status=job.status,
        requested_model=job.requested_model,
        error_code=job.error_code,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@router.get("/extractions/{extraction_id}/result", response_model=ExtractionResult)
def read_result(
    extraction_id: str,
    tenant: Annotated[Tenant, Depends(require_tenant)],
    store: Annotated[ServingStore, Depends(get_store)],
) -> ExtractionResult:
    job = store.job_for(tenant.tenant_id, extraction_id)
    if job is None:
        raise ApiError(404, "not_found", "Extraction was not found.")
    if job.status == "outcome_unknown":
        raise ApiError(409, "outcome_unknown", "The provider outcome is uncertain and was not retried.")
    if job.status != "completed":
        raise ApiError(409, "result_not_ready", "The extraction result is not ready.")
    row = store.result_for(tenant.tenant_id, extraction_id)
    if row is None:
        raise ApiError(409, "result_not_ready", "The extraction result is not ready.")
    return ExtractionResult(
        extraction_id=extraction_id,
        document_id=job.document_id,
        status=job.status,
        prompt_sha1=str(row["prompt_sha1"]),
        schema_version=str(row["schema_version"]),
        parser_name=str(row["parser_name"]),
        parser_version=str(row["parser_version"]),
        requested_model=str(row["requested_model"]),
        actual_model=None if row["actual_model"] is None else str(row["actual_model"]),
        generation_id=None if row["generation_id"] is None else str(row["generation_id"]),
        input_tokens=None if row["input_tokens"] is None else int(row["input_tokens"]),
        output_tokens=None if row["output_tokens"] is None else int(row["output_tokens"]),
        estimated_usd=None if row["estimated_usd"] is None else str(row["estimated_usd"]),
        provider_usd=None if row["provider_usd"] is None else str(row["provider_usd"]),
        debited_usd=None if row["debited_usd"] is None else str(row["debited_usd"]),
        fields=[FieldResult.model_validate(item) for item in json.loads(row["fields_json"])],
        issues=[IssueResult.model_validate(item) for item in json.loads(row["issues_json"])],
    )
