"""Tenant-safe object upload, materialize, delete, and cleanup. No client-supplied keys."""

from __future__ import annotations

import hashlib
import os
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from contractiq.api.errors import ApiError
from contractiq.api.store import OwnedDocument
from contractiq.ingestion.store import MAX_PDF_BYTES, DocumentRepository, safe_pdf_filename
from contractiq.storage.base import ObjectStore, StorageError, sha256_file
from contractiq.storage.base import organization_object_key, staging_object_key


def store_uploaded_pdf(
    source: Path,
    *,
    tenant_id: str,
    filename: str,
    store,
    objects: ObjectStore,
    max_documents: int | None,
    max_stored_bytes: int | None,
) -> tuple[OwnedDocument, bool]:
    digest, size, safe_name = _inspect_pdf(source, filename)
    existing = store.document_for(tenant_id, digest)
    final_key = organization_object_key(tenant_id, digest)
    if existing is not None:
        if not objects.exists(final_key):
            objects.put_file(final_key, source)
            _verify_object(objects, final_key, digest, size)
        return existing, True
    staging = staging_object_key(tenant_id, uuid.uuid4().hex)
    store.enqueue_cleanup(tenant_id, staging, "staging_upload")
    try:
        objects.put_file(staging, source)
        _verify_object(objects, staging, digest, size)
        store.enqueue_cleanup(tenant_id, final_key, "uncommitted_object")
        objects.put_file(final_key, source)
        _verify_object(objects, final_key, digest, size)
        owned, duplicate = store.record_document(
            tenant_id=tenant_id,
            document_id=digest,
            filename=safe_name,
            sha256=digest,
            byte_size=size,
            max_documents=max_documents,
            max_stored_bytes=max_stored_bytes,
        )
    except Exception:
        objects.delete(staging)
        if store.document_for(tenant_id, digest) is None:
            objects.delete(final_key)
        drain_cleanup(store, objects, tenant_id)
        raise
    drain_cleanup(store, objects, tenant_id)
    return owned, duplicate


@contextmanager
def materialized_pdf(
    *,
    store,
    documents: DocumentRepository,
    objects: ObjectStore | None,
    tenant_id: str,
    document_id: str,
) -> Iterator[Path]:
    owned = store.document_for(tenant_id, document_id)
    if owned is None:
        raise ApiError(404, "not_found", "Document was not found.")
    if objects is None:
        stored = documents.get(document_id)
        if stored is None:
            raise ApiError(404, "not_found", "Document was not found.")
        try:
            yield documents.contained_blob(stored.blob_path)
        except ValueError as exc:
            raise ApiError(409, "storage_rejected", "The document blob is not inside document storage.") from exc
        return
    key = store.object_key_for(tenant_id, document_id)
    if not key:
        raise ApiError(404, "not_found", "Document was not found.")
    descriptor, name = tempfile.mkstemp(prefix="contractiq-", suffix=".pdf")
    os.close(descriptor)
    temporary = Path(name)
    os.chmod(temporary, 0o600)
    try:
        stat = objects.download(key, temporary)
        digest, size = sha256_file(temporary)
        if size != owned.byte_size or digest != owned.sha256 or (stat.sha256 and stat.sha256 != owned.sha256):
            raise ApiError(409, "storage_rejected", "The stored object failed integrity checks.")
        yield temporary
    except StorageError as exc:
        raise ApiError(409, "storage_rejected", "The stored object could not be read.") from exc
    finally:
        temporary.unlink(missing_ok=True)


def delete_owned_document(
    *,
    store,
    objects: ObjectStore | None,
    documents: DocumentRepository | None,
    tenant_id: str,
    document_id: str,
    actor_id: str,
) -> str:
    if hasattr(store, "request_deletion"):
        store.request_deletion(tenant_id, document_id, actor_id=actor_id)
        result = process_deletion(store, objects, tenant_id, document_id, owner=f"api-{actor_id}")
        return str(result["status"])
    owned = store.document_for(tenant_id, document_id)
    if owned is None:
        raise ApiError(404, "not_found", "Document was not found.")
    storage_key = store.delete_document(tenant_id, document_id, actor_id=actor_id)
    if storage_key is None:
        return "completed"
    if objects is not None:
        key = storage_key if "/" in str(storage_key) else organization_object_key(tenant_id, owned.sha256)
        objects.delete(key)
        return "completed"
    if documents is not None:
        blob = documents.blob_dir / f"{owned.sha256}.pdf"
        if blob.is_file() and not blob.is_symlink():
            blob.unlink()
    return "completed"


def process_deletion(store, objects: ObjectStore | None, tenant_id: str, document_id: str, *, owner: str) -> dict:
    result = store.process_deletion(tenant_id, document_id, owner=owner)
    if str(result.get("status")) == "completed" and objects is not None:
        drain_cleanup(store, objects, tenant_id, owner=owner)
    return result


def drain_deletions(store, objects: ObjectStore | None, tenant_id: str, *, owner: str) -> int:
    if not hasattr(store, "list_open_deletions"):
        return 0
    processed = 0
    for item in store.list_open_deletions(tenant_id):
        process_deletion(store, objects, tenant_id, str(item["document_id"]), owner=owner)
        processed += 1
    return processed


def drain_cleanup(store, objects: ObjectStore, tenant_id: str, *, owner: str = "cleanup") -> int:
    removed = 0
    for item in store.list_cleanup(tenant_id):
        cleanup_id = str(item["cleanup_id"])
        claimed = item
        if hasattr(store, "claim_cleanup"):
            claimed = store.claim_cleanup(tenant_id, cleanup_id, owner=owner)
            if claimed is None:
                continue
        key = str(claimed["storage_key"])
        try:
            referenced = False
            if hasattr(store, "object_key_referenced"):
                referenced = store.object_key_referenced(tenant_id, key)
            elif store.document_for(tenant_id, key.rsplit("/", 1)[-1]) is not None and "/sha256/" in key:
                referenced = True
            if referenced:
                store.finish_cleanup(tenant_id, cleanup_id)
                continue
            objects.delete(key)
            store.finish_cleanup(tenant_id, cleanup_id)
            removed += 1
        except Exception as exc:
            if hasattr(store, "fail_cleanup"):
                store.fail_cleanup(tenant_id, cleanup_id, type(exc).__name__, owner=owner)
            raise
    return removed


def reconcile_objects(store, objects: ObjectStore, tenant_id: str) -> dict[str, list[str]]:
    referenced = {str(row["storage_key"]) for row in store.list_blob_objects(tenant_id)}
    present = set(objects.list_keys(f"org/{tenant_id}/"))
    missing = sorted(key for key in referenced if key not in present and not objects.exists(key))
    orphans = sorted(key for key in present if key not in referenced)
    for key in orphans:
        store.enqueue_cleanup(tenant_id, key, "orphan_object")
    return {"missing": missing, "orphans": orphans}


def _inspect_pdf(source: Path, filename: str) -> tuple[str, int, str]:
    safe_name = safe_pdf_filename(filename)
    size = source.stat().st_size
    if size == 0:
        raise ApiError(400, "invalid_pdf", "The upload is empty.")
    if size > MAX_PDF_BYTES:
        raise ApiError(413, "payload_too_large", "The upload exceeds the configured size limit.")
    digest = hashlib.sha256()
    header = b""
    with source.open("rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            if not header:
                header = block[:8]
            digest.update(block)
    if not header.startswith(b"%PDF-"):
        raise ApiError(400, "invalid_pdf", "The upload is not a PDF.")
    return digest.hexdigest(), size, safe_name


def _verify_object(objects: ObjectStore, key: str, digest: str, size: int) -> None:
    stat = objects.head(key)
    if stat is None or stat.byte_size != size:
        raise StorageError("stored object size does not match the upload")
    descriptor, name = tempfile.mkstemp(prefix="contractiq-verify-", suffix=".pdf")
    os.close(descriptor)
    temporary = Path(name)
    os.chmod(temporary, 0o600)
    try:
        objects.download(key, temporary)
        stored_digest, stored_size = sha256_file(temporary)
        if stored_size != size or stored_digest != digest:
            raise StorageError("stored object hash does not match the upload")
    finally:
        temporary.unlink(missing_ok=True)
