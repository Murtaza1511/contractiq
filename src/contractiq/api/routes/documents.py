"""Document upload and lookup. Ownership is the tenant on the API key."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Response, UploadFile

from contractiq.api.dependencies import get_documents, get_objects, get_settings, get_store, require_tenant
from contractiq.api.errors import ApiError
from contractiq.api.schemas.models import DocumentCreated, DocumentRecord
from contractiq.api.services.documents import accept_upload
from contractiq.api.services.lifecycle import delete_owned_document
from contractiq.api.store import ServingStore, Tenant
from contractiq.config import Settings
from contractiq.ingestion.store import DocumentRepository
from contractiq.storage.base import ObjectStore

router = APIRouter(prefix="/api/v1")


@router.post("/documents", response_model=DocumentCreated, status_code=201)
def create_document(
    tenant: Annotated[Tenant, Depends(require_tenant)],
    settings: Annotated[Settings, Depends(get_settings)],
    documents: Annotated[DocumentRepository, Depends(get_documents)],
    store: Annotated[ServingStore, Depends(get_store)],
    objects: Annotated[ObjectStore | None, Depends(get_objects)],
    response: Response,
    file: Annotated[UploadFile, File()],
) -> DocumentCreated:
    owned, duplicate = accept_upload(
        file,
        tenant_id=tenant.tenant_id,
        settings=settings,
        documents=documents,
        store=store,
        objects=objects,
    )
    if duplicate:
        response.status_code = 200
    return DocumentCreated(
        document_id=owned.document_id,
        filename=owned.filename,
        sha256=owned.sha256,
        byte_size=owned.byte_size,
        created_at=owned.created_at,
        duplicate=duplicate,
    )


@router.get("/documents/{document_id}", response_model=DocumentRecord)
def read_document(
    document_id: str,
    tenant: Annotated[Tenant, Depends(require_tenant)],
    store: Annotated[ServingStore, Depends(get_store)],
) -> DocumentRecord:
    owned = store.document_for(tenant.tenant_id, document_id)
    if owned is None:
        raise ApiError(404, "not_found", "Document was not found.")
    return DocumentRecord(
        document_id=owned.document_id,
        filename=owned.filename,
        sha256=owned.sha256,
        byte_size=owned.byte_size,
        created_at=owned.created_at,
    )


@router.delete("/documents/{document_id}", status_code=204)
def remove_document(
    document_id: str,
    tenant: Annotated[Tenant, Depends(require_tenant)],
    store: Annotated[ServingStore, Depends(get_store)],
    documents: Annotated[DocumentRepository, Depends(get_documents)],
    objects: Annotated[ObjectStore | None, Depends(get_objects)],
) -> Response:
    status = delete_owned_document(
        store=store,
        objects=objects,
        documents=documents,
        tenant_id=tenant.tenant_id,
        document_id=document_id,
        actor_id=tenant.key_id,
    )
    if status == "waiting_jobs" or status == "processing" or status == "pending":
        return Response(status_code=202)
    return Response(status_code=204)
