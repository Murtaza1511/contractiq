"""Open the configured object store. SQLite keeps DocumentRepository by default."""

from __future__ import annotations

from pathlib import Path

from contractiq.config import Settings
from contractiq.security.secrets import SecretError, require_secret
from contractiq.security.tls import TlsConfigError, require_https_endpoint
from contractiq.storage.base import ObjectStore, StorageError
from contractiq.storage.credentials import resolve_s3_credential_provider
from contractiq.storage.local import LocalObjectStore
from contractiq.storage.s3 import S3ObjectStore


def open_object_store(settings: Settings, *, blob_dir: Path) -> ObjectStore | None:
    """Return an object store for PostgreSQL. SQLite returns None and keeps local demo files."""
    if settings.database_backend == "sqlite":
        if settings.object_storage_backend == "s3":
            raise RuntimeError("SQLite demo storage remains local; S3 requires the PostgreSQL backend")
        return None
    if settings.database_backend != "postgres":
        raise RuntimeError("CONTRACTIQ_DATABASE_BACKEND must be sqlite or postgres")
    backend = settings.object_storage_backend
    if backend == "local":
        store = LocalObjectStore(blob_dir)
        store.ping()
        return store
    if backend == "s3":
        try:
            require_https_endpoint(settings.s3_endpoint, require_tls=settings.require_tls)
            endpoint = require_secret(settings.s3_endpoint, "S3 endpoint")
            bucket = require_secret(settings.s3_bucket, "S3 bucket")
            credentials = resolve_s3_credential_provider(
                access_key=settings.s3_access_key,
                secret_key=settings.s3_secret_key,
                region=settings.s3_region,
            )
            store = S3ObjectStore(
                endpoint=endpoint,
                bucket=bucket,
                credential_provider=credentials,
                region=settings.s3_region,
                sse=settings.s3_sse,
                kms_key_id=settings.s3_kms_key_id,
                require_tls=settings.require_tls,
            )
        except (SecretError, TlsConfigError, StorageError) as exc:
            raise RuntimeError(str(exc)) from exc
        try:
            store.ping()
        except StorageError as exc:
            raise RuntimeError("configured S3-compatible storage is unavailable") from exc
        return store
    raise RuntimeError("CONTRACTIQ_OBJECT_STORAGE_BACKEND must be local or s3")
