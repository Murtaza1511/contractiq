"""Open the configured serving store. SQLite remains the default demo backend."""

from __future__ import annotations

from pathlib import Path

from contractiq.api.pg_store import PostgresServingStore
from contractiq.api.store import ServingStore
from contractiq.config import Settings
from contractiq.security.staging import require_cloud_runtime
from contractiq.security.tls import require_postgres_tls


def open_serving_store(settings: Settings, *, role: str = "app") -> ServingStore | PostgresServingStore:
    backend = settings.database_backend
    if backend == "sqlite":
        return ServingStore(settings.data_dir / "serving" / "serving.sqlite")
    if backend == "postgres":
        if not settings.database_url:
            raise RuntimeError("CONTRACTIQ_DATABASE_URL is required when CONTRACTIQ_DATABASE_BACKEND=postgres")
        require_postgres_tls(settings.database_url, require_tls=settings.require_tls)
        return PostgresServingStore(settings.database_url, role=role)
    raise RuntimeError("CONTRACTIQ_DATABASE_BACKEND must be sqlite or postgres")


def require_backend(settings: Settings) -> str:
    require_cloud_runtime(settings, process="operator")
    backend = settings.database_backend
    if backend not in {"sqlite", "postgres"}:
        raise RuntimeError("CONTRACTIQ_DATABASE_BACKEND must be sqlite or postgres")
    if backend == "postgres" and not settings.database_url:
        raise RuntimeError("CONTRACTIQ_DATABASE_URL is required when CONTRACTIQ_DATABASE_BACKEND=postgres")
    if backend == "postgres":
        require_postgres_tls(settings.database_url, require_tls=settings.require_tls)
    return backend


def serving_sqlite_path(data_dir: Path) -> Path:
    return data_dir / "serving" / "serving.sqlite"
