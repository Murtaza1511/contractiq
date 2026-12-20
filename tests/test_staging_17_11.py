"""Phase 17.11 cloud staging fail-closed configuration."""

from __future__ import annotations

from pathlib import Path

import pytest

from contractiq.api.backend import require_backend
from contractiq.api.main import create_app
from contractiq.api.store import ServingStore
from contractiq.api.worker import main as worker_main
from contractiq.config import Settings
from contractiq.ingestion.store import DocumentRepository
from contractiq.security.staging import CloudStagingError, require_cloud_runtime


def _cloud_settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "data_dir": tmp_path,
        "database_backend": "postgres",
        "database_url": "postgresql://app@db.example.invalid/contractiq?sslmode=require",
        "object_storage_backend": "s3",
        "s3_endpoint": "https://s3.us-east-1.amazonaws.com",
        "s3_bucket": "contractiq-staging-objects",
        "s3_access_key": "staging-access",
        "s3_secret_key": "staging-secret",
        "s3_sse": "aws:kms",
        "s3_kms_key_id": "alias/contractiq-staging-s3",
        "require_tls": True,
        "backup_encrypt": True,
        "openrouter_api_key": "",
        "serving_budget_usd": "1",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def test_local_demo_defaults_do_not_require_cloud_backends(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path, openrouter_api_key="")
    assert settings.database_backend == "sqlite"
    assert settings.object_storage_backend == "local"
    assert settings.require_tls is False
    assert settings.backup_encrypt is False
    require_cloud_runtime(settings, process="api")
    require_cloud_runtime(settings, process="worker")
    assert require_backend(settings) == "sqlite"


def test_tls_required_refuses_sqlite_fallback(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path, require_tls=True, backup_encrypt=True)
    with pytest.raises(CloudStagingError, match="CONTRACTIQ_DATABASE_BACKEND=postgres"):
        require_cloud_runtime(settings, process="api")
    with pytest.raises(CloudStagingError, match="CONTRACTIQ_DATABASE_BACKEND=postgres"):
        create_app(settings)


def test_tls_required_refuses_local_object_storage(tmp_path: Path) -> None:
    settings = _cloud_settings(tmp_path, object_storage_backend="local")
    with pytest.raises(CloudStagingError, match="CONTRACTIQ_OBJECT_STORAGE_BACKEND=s3"):
        require_backend(settings)


def test_tls_required_refuses_missing_sse_and_backup_encryption(tmp_path: Path) -> None:
    missing_sse = _cloud_settings(tmp_path, s3_sse="")
    with pytest.raises(CloudStagingError, match="CONTRACTIQ_S3_SSE"):
        require_cloud_runtime(missing_sse, process="api")
    missing_encrypt = _cloud_settings(tmp_path, backup_encrypt=False)
    with pytest.raises(CloudStagingError, match="CONTRACTIQ_BACKUP_ENCRYPT"):
        require_cloud_runtime(missing_encrypt, process="operator")


def test_api_refuses_provider_key_when_tls_is_required(tmp_path: Path) -> None:
    settings = _cloud_settings(tmp_path, openrouter_api_key="must-not-be-on-api")
    with pytest.raises(CloudStagingError, match="API process must not receive OPENROUTER_API_KEY"):
        create_app(settings)


def test_worker_refuses_sqlite_when_tls_is_required(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "contractiq.api.worker.load_settings",
        lambda: Settings(
            _env_file=None,
            data_dir=tmp_path,
            openrouter_api_key="worker-key",
            serving_budget_usd="1",
            require_tls=True,
            backup_encrypt=True,
        ),
    )
    with pytest.raises(SystemExit, match="CONTRACTIQ_DATABASE_BACKEND=postgres"):
        worker_main(["--once"])


def test_complete_cloud_settings_pass_role_checks(tmp_path: Path) -> None:
    api = _cloud_settings(tmp_path)
    worker = _cloud_settings(tmp_path, openrouter_api_key="worker-key")
    require_cloud_runtime(api, process="api")
    require_cloud_runtime(worker, process="worker")
    require_cloud_runtime(api, process="operator")
    store = ServingStore(tmp_path / "serving" / "serving.sqlite")
    documents = DocumentRepository(tmp_path / "serving" / "documents.sqlite", tmp_path / "serving" / "blobs")
    app = create_app(api, store=store, documents=documents)
    assert app.state.settings.database_backend == "postgres"
    assert app.state.settings.openrouter_api_key == ""
