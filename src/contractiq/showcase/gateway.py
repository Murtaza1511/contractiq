"""Loopback showcase gateway. The browser never receives the API key."""

from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.datastructures import Headers

from contractiq.api.errors import ApiError
from contractiq.api.schemas.models import (
    DocumentCreated,
    DocumentRecord,
    ExtractionAccepted,
    ExtractionResult,
    ExtractionStatus,
    FieldResult,
    IssueResult,
)
from contractiq.api.services.documents import accept_upload
from contractiq.api.services.extractions import request_extraction
from contractiq.api.store import JobRecord, OwnedDocument, ServingStore, Tenant
from contractiq.catalog.fields import ACTIVE_FIELD_IDS
from contractiq.config import Settings
from contractiq.extraction.offline import OFFLINE_MODEL_NAME
from contractiq.showcase.paths import SAMPLE_PDF

STATIC_DIR = Path(__file__).resolve().parent / "static"
KEY_NAME = ".demo-api-key"
SHOWCASE_HEADER = "x-contractiq-showcase"
LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}
ACTIVE_STATUSES = {"queued", "reserved", "running"}
RETRYABLE_STATUSES = {"completed", "failed"}

router = APIRouter()


def showcase_ui_enabled(settings: Settings) -> bool:
    """The UI gateway is a local SQLite demonstration surface, never a TLS deployment."""
    return (
        settings.showcase_ui
        and not settings.require_tls
        and settings.database_backend == "sqlite"
        and settings.object_storage_backend == "local"
    )


def client_is_local(host: str | None) -> bool:
    return (host or "") in LOCAL_HOSTS


def mount_showcase_ui(app) -> None:
    settings: Settings = app.state.settings
    if not showcase_ui_enabled(settings):
        return
    app.include_router(router)


def _require_local(request: Request) -> None:
    host = None if request.client is None else request.client.host
    if not client_is_local(host):
        raise ApiError(403, "showcase_local_only", "The showcase interface is available only on the local machine.")


def _require_showcase_header(request: Request) -> None:
    if request.headers.get(SHOWCASE_HEADER) != "1":
        raise ApiError(403, "showcase_header_required", "The showcase request is missing its local interface header.")


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _store(request: Request) -> ServingStore:
    store = request.app.state.store
    if not hasattr(store, "list_documents"):
        raise ApiError(503, "showcase_unavailable", "The showcase interface requires the local SQLite store.")
    return store


def _tenant(request: Request) -> Tenant:
    settings = _settings(request)
    path = settings.data_dir / KEY_NAME
    if not path.is_file():
        raise ApiError(503, "showcase_unready", "The local showcase key file is not available.")
    plaintext = path.read_text(encoding="utf-8").strip()
    if not plaintext:
        raise ApiError(503, "showcase_unready", "The local showcase key file is not available.")
    return _store(request).authenticate(plaintext)


def _job_payload(job: JobRecord | None) -> dict | None:
    if job is None:
        return None
    return {
        "extraction_id": job.job_id,
        "document_id": job.document_id,
        "status": job.status,
        "requested_model": job.requested_model,
        "error_code": job.error_code,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "can_start_extraction": job.status in RETRYABLE_STATUSES,
        "retry_blocked_reason": _retry_blocked_reason(job.status),
    }


def _retry_blocked_reason(status: str) -> str | None:
    if status == "outcome_unknown":
        return "The provider outcome is uncertain and is not retried."
    if status in ACTIVE_STATUSES:
        return "An extraction is already in progress."
    return None


def _document_payload(document: OwnedDocument, job: JobRecord | None) -> dict:
    payload = {
        "document_id": document.document_id,
        "filename": document.filename,
        "sha256": document.sha256,
        "byte_size": document.byte_size,
        "created_at": document.created_at,
        "extraction": _job_payload(job),
        "can_start_extraction": job is None or job.status in RETRYABLE_STATUSES,
        "retry_blocked_reason": None if job is None else _retry_blocked_reason(job.status),
    }
    return payload


def _result_payload(job: JobRecord, row: dict) -> dict:
    actual_model = None if row["actual_model"] is None else str(row["actual_model"])
    simulated = actual_model == OFFLINE_MODEL_NAME
    fields = [FieldResult.model_validate(item) for item in json.loads(row["fields_json"])]
    by_id = {field.field_id: field for field in fields}
    ordered = [by_id[field_id] for field_id in ACTIVE_FIELD_IDS if field_id in by_id]
    ordered.extend(field for field in fields if field.field_id not in ACTIVE_FIELD_IDS)
    result = ExtractionResult(
        extraction_id=job.job_id,
        document_id=job.document_id,
        status=job.status,
        prompt_sha1=str(row["prompt_sha1"]),
        schema_version=str(row["schema_version"]),
        parser_name=str(row["parser_name"]),
        parser_version=str(row["parser_version"]),
        requested_model=str(row["requested_model"]),
        actual_model=actual_model,
        generation_id=None,
        input_tokens=None if row["input_tokens"] is None else int(row["input_tokens"]),
        output_tokens=None if row["output_tokens"] is None else int(row["output_tokens"]),
        estimated_usd=None if row["estimated_usd"] is None else str(row["estimated_usd"]),
        provider_usd=None if row["provider_usd"] is None else str(row["provider_usd"]),
        debited_usd=None if row["debited_usd"] is None else str(row["debited_usd"]),
        fields=ordered,
        issues=[IssueResult.model_validate(item) for item in json.loads(row["issues_json"])],
    )
    payload = result.model_dump()
    payload["simulated"] = simulated
    payload["provider_label"] = "offline-demo" if simulated else "openrouter"
    return payload


@router.get("/")
def showcase_index(request: Request) -> FileResponse:
    _require_local(request)
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html")


@router.get("/showcase/assets/{name}")
def showcase_asset(name: str, request: Request) -> FileResponse:
    _require_local(request)
    if name not in {"app.css", "app.js"}:
        raise ApiError(404, "not_found", "The requested asset was not found.")
    media = "text/css" if name.endswith(".css") else "text/javascript"
    return FileResponse(STATIC_DIR / name, media_type=media)


@router.get("/showcase/session")
def showcase_session(request: Request) -> dict:
    _require_local(request)
    settings = _settings(request)
    _tenant(request)
    store = _store(request)
    store.ping()
    simulated = settings.extraction_provider == "offline"
    return {
        "product": "ContractIQ",
        "mode": "offline" if simulated else "live",
        "simulated": simulated,
        "extraction_provider": settings.extraction_provider,
        "sample_filename": SAMPLE_PDF.name,
        "schema_version": settings.schema_version,
        "field_count": len(ACTIVE_FIELD_IDS),
        "health": "ok",
    }


@router.get("/showcase/documents")
def showcase_documents(request: Request) -> dict:
    _require_local(request)
    tenant = _tenant(request)
    store = _store(request)
    documents = []
    for document in store.list_documents(tenant.tenant_id):
        job = store.latest_job_for_document(tenant.tenant_id, document.document_id)
        documents.append(_document_payload(document, job))
    return {"documents": documents}


@router.get("/showcase/documents/{document_id}")
def showcase_document(document_id: str, request: Request) -> dict:
    _require_local(request)
    tenant = _tenant(request)
    store = _store(request)
    owned = store.document_for(tenant.tenant_id, document_id)
    if owned is None:
        raise ApiError(404, "not_found", "Document was not found.")
    job = store.latest_job_for_document(tenant.tenant_id, document_id)
    return _document_payload(owned, job)


@router.post("/showcase/documents", response_model=DocumentCreated)
def showcase_upload(
    request: Request,
    file: UploadFile = File(),
) -> Response:
    _require_local(request)
    _require_showcase_header(request)
    tenant = _tenant(request)
    owned, duplicate = accept_upload(
        file,
        tenant_id=tenant.tenant_id,
        settings=_settings(request),
        documents=request.app.state.documents,
        store=_store(request),
        objects=getattr(request.app.state, "objects", None),
    )
    payload = DocumentCreated(
        document_id=owned.document_id,
        filename=owned.filename,
        sha256=owned.sha256,
        byte_size=owned.byte_size,
        created_at=owned.created_at,
        duplicate=duplicate,
    )
    return JSONResponse(payload.model_dump(), status_code=200 if duplicate else 201)


@router.post("/showcase/sample", response_model=DocumentCreated)
def showcase_sample(request: Request) -> Response:
    _require_local(request)
    _require_showcase_header(request)
    if not SAMPLE_PDF.is_file():
        raise ApiError(503, "sample_missing", "The fictional showcase PDF is missing.")
    upload = UploadFile(
        file=BytesIO(SAMPLE_PDF.read_bytes()),
        filename=SAMPLE_PDF.name,
        headers=Headers({"content-type": "application/pdf"}),
    )
    return showcase_upload(request, upload)


@router.post("/showcase/documents/{document_id}/extractions", response_model=ExtractionAccepted, status_code=202)
def showcase_extract(document_id: str, request: Request) -> ExtractionAccepted:
    _require_local(request)
    _require_showcase_header(request)
    tenant = _tenant(request)
    store = _store(request)
    latest = store.latest_job_for_document(tenant.tenant_id, document_id)
    if latest is not None and latest.status == "outcome_unknown":
        raise ApiError(409, "outcome_unknown", "The provider outcome is uncertain and was not retried.")
    if latest is not None and latest.status in ACTIVE_STATUSES:
        raise ApiError(409, "extraction_in_progress", "An extraction is already in progress.")
    job = request_extraction(
        tenant_id=tenant.tenant_id,
        document_id=document_id,
        model=None,
        settings=_settings(request),
        store=store,
    )
    return ExtractionAccepted(
        extraction_id=job.job_id,
        document_id=job.document_id,
        status=job.status,
        requested_model=job.requested_model,
    )


@router.get("/showcase/extractions/{extraction_id}", response_model=ExtractionStatus)
def showcase_extraction(extraction_id: str, request: Request) -> ExtractionStatus:
    _require_local(request)
    tenant = _tenant(request)
    job = _store(request).job_for(tenant.tenant_id, extraction_id)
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


@router.get("/showcase/extractions/{extraction_id}/result")
def showcase_result(extraction_id: str, request: Request) -> dict:
    _require_local(request)
    tenant = _tenant(request)
    store = _store(request)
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
    return _result_payload(job, row)


@router.get("/showcase/documents/{document_id}/record", response_model=DocumentRecord)
def showcase_document_record(document_id: str, request: Request) -> DocumentRecord:
    _require_local(request)
    tenant = _tenant(request)
    owned = _store(request).document_for(tenant.tenant_id, document_id)
    if owned is None:
        raise ApiError(404, "not_found", "Document was not found.")
    return DocumentRecord(
        document_id=owned.document_id,
        filename=owned.filename,
        sha256=owned.sha256,
        byte_size=owned.byte_size,
        created_at=owned.created_at,
    )
