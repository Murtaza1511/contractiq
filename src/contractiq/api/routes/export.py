"""Tenant export. The archive contains only the caller's organization."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from contractiq.api.dependencies import get_documents, get_objects, get_store, require_tenant
from contractiq.api.services.export import build_tenant_export
from contractiq.api.store import ServingStore, Tenant
from contractiq.ingestion.store import DocumentRepository
from contractiq.storage.base import ObjectStore

router = APIRouter(prefix="/api/v1")


@router.post("/export")
def create_export(
    tenant: Annotated[Tenant, Depends(require_tenant)],
    store: Annotated[ServingStore, Depends(get_store)],
    documents: Annotated[DocumentRepository, Depends(get_documents)],
    objects: Annotated[ObjectStore | None, Depends(get_objects)],
) -> Response:
    payload = build_tenant_export(
        store=store,
        documents=documents,
        objects=objects,
        tenant_id=tenant.tenant_id,
        actor_id=tenant.key_id,
    )
    return Response(
        content=payload,
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=contractiq-export.zip"},
    )
