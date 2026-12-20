"""Fail-closed checks for cloud staging. Local demo defaults stay unchanged."""

from __future__ import annotations

from contractiq.config import Settings

_PROCESSES = {"api", "worker", "operator"}


class CloudStagingError(RuntimeError):
    """Cloud staging configuration is incomplete or unsafe. The process must stop."""


def require_cloud_runtime(settings: Settings, *, process: str) -> None:
    """Refuse a TLS-required process that would fall back to local demo storage.

    `CONTRACTIQ_REQUIRE_TLS` remains false for the local demo. When it is true,
    the process must use PostgreSQL, S3-compatible storage, object SSE, and
    backup encryption. The API process must not receive the provider key.
    """
    if process not in _PROCESSES:
        raise ValueError("process must be api, worker, or operator")
    if not settings.require_tls:
        return
    if settings.database_backend != "postgres":
        raise CloudStagingError(
            "CONTRACTIQ_REQUIRE_TLS requires CONTRACTIQ_DATABASE_BACKEND=postgres"
        )
    if not settings.database_url:
        raise CloudStagingError(
            "CONTRACTIQ_DATABASE_URL is required when CONTRACTIQ_DATABASE_BACKEND=postgres"
        )
    if settings.object_storage_backend != "s3":
        raise CloudStagingError(
            "CONTRACTIQ_REQUIRE_TLS requires CONTRACTIQ_OBJECT_STORAGE_BACKEND=s3"
        )
    if not settings.s3_sse:
        raise CloudStagingError("CONTRACTIQ_REQUIRE_TLS requires CONTRACTIQ_S3_SSE")
    if settings.s3_sse == "aws:kms" and not settings.s3_kms_key_id:
        raise CloudStagingError("SSE-KMS requires CONTRACTIQ_S3_KMS_KEY_ID")
    if not settings.backup_encrypt:
        raise CloudStagingError("CONTRACTIQ_REQUIRE_TLS requires CONTRACTIQ_BACKUP_ENCRYPT=true")
    if settings.extraction_provider != "openrouter":
        raise CloudStagingError("CONTRACTIQ_REQUIRE_TLS refuses the offline demonstration provider")
    if settings.showcase_ui:
        raise CloudStagingError("CONTRACTIQ_REQUIRE_TLS refuses the local showcase UI")
    if process == "api" and settings.openrouter_api_key:
        raise CloudStagingError("API process must not receive OPENROUTER_API_KEY")
    if process == "worker" and not settings.openrouter_api_key:
        raise CloudStagingError("OPENROUTER_API_KEY is required to run the worker")
