"""Tenant export of authorized customer records. Other tenants are never included."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from contractiq.api.errors import ApiError
from contractiq.ingestion.store import DocumentRepository
from contractiq.storage.base import ObjectStore, StorageError


EXPORT_TTL = timedelta(hours=1)


def build_tenant_export(
    *,
    store,
    documents: DocumentRepository,
    objects: ObjectStore | None,
    tenant_id: str,
    actor_id: str,
) -> bytes:
    owned = _owned_documents(store, tenant_id)
    jobs = _jobs(store, tenant_id)
    buffer = io.BytesIO()
    manifest = {
        "organization_id": tenant_id,
        "created_at": datetime.now(UTC).isoformat(),
        "expires_at": (datetime.now(UTC) + EXPORT_TTL).isoformat(),
        "documents": [],
        "jobs": [],
    }
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for document in owned:
            payload = _document_bytes(store, documents, objects, tenant_id, document)
            digest = hashlib.sha256(payload).hexdigest()
            if digest != document["sha256"]:
                raise ApiError(409, "storage_rejected", "The stored object failed integrity checks.")
            name = f"documents/{document['document_id']}.pdf"
            archive.writestr(name, payload)
            manifest["documents"].append(
                {
                    "document_id": document["document_id"],
                    "filename": document["filename"],
                    "sha256": digest,
                    "byte_size": len(payload),
                    "path": name,
                }
            )
        for job in jobs:
            result = store.result_for(tenant_id, job["job_id"]) if job["status"] == "completed" else None
            entry = {
                "job_id": job["job_id"],
                "document_id": job["document_id"],
                "status": job["status"],
                "requested_model": job["requested_model"],
            }
            if result is not None:
                entry["fields"] = json.loads(str(result["fields_json"]))
                entry["issues"] = json.loads(str(result["issues_json"]))
            manifest["jobs"].append(entry)
        archive.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
    if hasattr(store, "record_export_audit"):
        store.record_export_audit(tenant_id, actor_id)
    return buffer.getvalue()


def _owned_documents(store, tenant_id: str) -> list[dict]:
    if hasattr(store, "list_owned_documents"):
        return store.list_owned_documents(tenant_id)
    raise ApiError(501, "export_unavailable", "Tenant export requires the PostgreSQL backend.")


def _jobs(store, tenant_id: str) -> list[dict]:
    if hasattr(store, "list_jobs"):
        return store.list_jobs(tenant_id)
    return []


def _document_bytes(store, documents: DocumentRepository, objects: ObjectStore | None, tenant_id: str, document: dict) -> bytes:
    if objects is None:
        stored = documents.get(str(document["document_id"]))
        if stored is None:
            raise ApiError(404, "not_found", "Document was not found.")
        return documents.contained_blob(stored.blob_path).read_bytes()
    key = store.object_key_for(tenant_id, str(document["document_id"]))
    if not key:
        raise ApiError(404, "not_found", "Document was not found.")
    try:
        return objects.get_bytes(key)
    except StorageError as exc:
        raise ApiError(409, "storage_rejected", "The stored object could not be read.") from exc
