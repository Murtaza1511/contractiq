"""Document upload through the existing ingestion store."""

import os
import shutil
import tempfile
from pathlib import Path

from fastapi import UploadFile

from contractiq.api.errors import ApiError
from contractiq.api.services.lifecycle import store_uploaded_pdf
from contractiq.api.store import OwnedDocument, ServingStore
from contractiq.config import Settings
from contractiq.ingestion.store import MAX_PDF_BYTES, DocumentRepository, safe_pdf_filename
from contractiq.storage.base import ObjectStore, StorageError


def accept_upload(
    upload: UploadFile,
    *,
    tenant_id: str,
    settings: Settings,
    documents: DocumentRepository,
    store: ServingStore,
    objects: ObjectStore | None = None,
) -> tuple[OwnedDocument, bool]:
    filename = _safe_name(upload.filename)
    limit = min(settings.upload_max_bytes, MAX_PDF_BYTES)
    space_target = documents.blob_dir if documents.blob_dir.exists() else documents.blob_dir.parent
    _require_free_space(space_target, settings.min_free_bytes)
    documents.blob_dir.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".upload-", suffix=".pdf", dir=documents.blob_dir)
    os.close(descriptor)
    temporary = Path(name)
    os.chmod(temporary, 0o600)
    try:
        _write_limited(upload, temporary, limit)
        if objects is not None:
            try:
                return store_uploaded_pdf(
                    temporary,
                    tenant_id=tenant_id,
                    filename=filename,
                    store=store,
                    objects=objects,
                    max_documents=settings.tenant_max_documents,
                    max_stored_bytes=settings.tenant_max_stored_bytes,
                )
            except StorageError as exc:
                raise ApiError(503, "storage_unavailable", "Document storage is not available.") from exc
        try:
            stored = documents.add_pdf(temporary)
        except ValueError as exc:
            raise _ingestion_error(exc) from exc
    finally:
        temporary.unlink(missing_ok=True)
    owned, duplicate = store.record_document(
        tenant_id=tenant_id,
        document_id=stored.document_id,
        filename=filename,
        sha256=stored.sha256,
        byte_size=stored.byte_size,
        max_documents=settings.tenant_max_documents,
        max_stored_bytes=settings.tenant_max_stored_bytes,
    )
    return owned, duplicate


def _require_free_space(path: Path, minimum: int) -> None:
    if shutil.disk_usage(path).free < minimum:
        raise ApiError(503, "disk_low", "Document storage does not have enough free space.")


def _safe_name(filename: str | None) -> str:
    try:
        return safe_pdf_filename(filename or "")
    except ValueError as exc:
        raise ApiError(400, "unsafe_filename", "The file name is not a single safe PDF name.") from exc


def _write_limited(upload: UploadFile, destination: Path, limit: int) -> None:
    total = 0
    try:
        with destination.open("wb") as handle:
            while True:
                block = upload.file.read(1024 * 1024)
                if not block:
                    break
                total += len(block)
                if total > limit:
                    raise ApiError(413, "payload_too_large", "The upload exceeds the configured size limit.")
                handle.write(block)
    except ApiError:
        destination.unlink(missing_ok=True)
        raise
    if total == 0:
        destination.unlink(missing_ok=True)
        raise ApiError(400, "invalid_pdf", "The upload is empty.")


def _ingestion_error(exc: ValueError) -> ApiError:
    text = str(exc)
    if "exceeds" in text:
        return ApiError(413, "payload_too_large", "The upload exceeds the configured size limit.")
    if "unsafe" in text:
        return ApiError(400, "unsafe_filename", "The file name is not a single safe PDF name.")
    if "empty" in text:
        return ApiError(400, "invalid_pdf", "The upload is empty.")
    if "symlink" in text or "escaped" in text:
        return ApiError(400, "invalid_pdf", "The upload could not be stored.")
    return ApiError(400, "invalid_pdf", "The upload is not a PDF.")
