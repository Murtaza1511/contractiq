"""Phase 17.9 secrets, TLS, object encryption configuration, and backup encryption."""

from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path

import pytest

from contractiq.api.backend import open_serving_store, require_backend
from contractiq.api.store import ServingStore
from contractiq.api.worker import main as worker_main
from contractiq.config import Settings
from contractiq.ingestion.store import DocumentRepository
from contractiq.logging import configure_logging, get_logger
from contractiq.ops.backup import BackupError, backup_postgres_objects, backup_serving, restore_postgres_objects, restore_serving
from contractiq.ops.backup_crypto import decrypt_backup_directory, encrypt_backup_directory
from contractiq.persistence.pg_docker import DisposablePostgres, PostgresUnavailable, docker_available
from contractiq.security.keys import BackupKey, key_id_for, load_backup_key, parse_key_material
from contractiq.security.secrets import SecretError, redact_secrets, require_secret
from contractiq.security.tls import TlsConfigError, require_https_endpoint, require_postgres_tls
from contractiq.storage.factory import open_object_store
from contractiq.storage.base import StorageError
from contractiq.storage.local import LocalObjectStore
from contractiq.storage.s3 import S3ObjectStore
from contractiq.storage.s3_docker import DisposableS3, S3Unavailable
from contractiq.api.pg_store import PostgresServingStore
from contractiq.api.services.lifecycle import store_uploaded_pdf

PDF = b"%PDF-1.4\nphase-17-9\n"
TEST_KEY = bytes.fromhex("11" * 32)
OTHER_KEY = bytes.fromhex("22" * 32)
PREVIOUS_KEY = bytes.fromhex("33" * 32)


@pytest.fixture
def postgres():
    if not docker_available():
        pytest.skip("Docker is unavailable, so PostgreSQL integration tests were not run")
    pg = DisposablePostgres()
    try:
        pg.start()
        pg.apply_schema()
    except PostgresUnavailable as exc:
        pg.stop()
        pytest.skip(f"PostgreSQL integration tests were not run: {exc}")
    except Exception:
        pg.stop()
        raise
    yield pg
    pg.stop()


@pytest.fixture
def s3_service():
    if not docker_available():
        pytest.skip("Docker is unavailable, so S3-compatible tests were not run")
    service = DisposableS3()
    try:
        service.start()
    except S3Unavailable as exc:
        service.stop()
        pytest.skip(f"S3-compatible tests were not run: {exc}")
    except Exception:
        service.stop()
        raise
    yield service
    service.stop()


def _backup_key(material: bytes = TEST_KEY) -> BackupKey:
    return BackupKey(key_id=key_id_for(material), material=material)


def _serving_with_pdf(tmp_path: Path) -> Path:
    serving = tmp_path / "serving"
    serving.mkdir()
    (serving / "blobs").mkdir()
    ServingStore(serving / "serving.sqlite")
    documents = DocumentRepository(serving / "documents.sqlite", serving / "blobs")
    source = tmp_path / "contract.pdf"
    source.write_bytes(PDF)
    documents.add_pdf(source)
    documents.close()
    return serving


def test_secret_redaction_covers_provider_keys_and_database_passwords() -> None:
    cleaned = redact_secrets(
        "Authorization: Bearer sk-or-v1-abc.def postgresql://app:s3cret@db/contractiq password=hunter2"
    )
    assert "sk-or-v1-abc.def" not in cleaned
    assert "s3cret" not in cleaned
    assert "hunter2" not in cleaned
    assert "Bearer [redacted]" in cleaned
    assert "[redacted]" in cleaned


def test_settings_repr_does_not_include_secret_values() -> None:
    settings = Settings(
        _env_file=None,
        openrouter_api_key="sk-or-secret",
        database_url="postgresql://app:dummy-pass@127.0.0.1/contractiq",
        s3_secret_key="dummy-storage-secret",
    )
    rendered = repr(settings)
    assert "sk-or-secret" not in rendered
    assert "dummy-pass" not in rendered
    assert "dummy-storage-secret" not in rendered
    assert "[redacted]" in rendered


def test_logs_redact_secret_fields(capsys) -> None:
    configure_logging("INFO")
    get_logger().info(
        "probe",
        openrouter_api_key="sk-or-secret",
        detail="Bearer abc.def postgresql://app:dummy-db-pass@db/contractiq",
    )
    captured = capsys.readouterr().out
    assert "sk-or-secret" not in captured
    assert "dummy-db-pass" not in captured
    assert "abc.def" not in captured
    assert "probe" in captured


def test_missing_secrets_fail_closed(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY", raising=False)
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_CONTAINER_CREDENTIALS_RELATIVE_URI", raising=False)
    monkeypatch.delenv("AWS_CONTAINER_CREDENTIALS_FULL_URI", raising=False)
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "missing-aws-credentials"))
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "missing-aws-config"))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    with pytest.raises(SecretError, match="OPENROUTER_API_KEY"):
        require_secret("", "OPENROUTER_API_KEY")
    settings = Settings(_env_file=None, openrouter_api_key="", data_dir=tmp_path, database_backend="postgres")
    with pytest.raises(RuntimeError, match="CONTRACTIQ_DATABASE_URL"):
        require_backend(settings)
    with pytest.raises(RuntimeError, match="CONTRACTIQ_DATABASE_URL"):
        open_serving_store(settings)
    s3 = Settings(
        _env_file=None,
        openrouter_api_key="",
        data_dir=tmp_path,
        database_backend="postgres",
        database_url="postgresql://contractiq_app@127.0.0.1:1/contractiq",
        object_storage_backend="s3",
        s3_endpoint="http://127.0.0.1:1",
        s3_bucket="contractiq",
    )
    with pytest.raises(RuntimeError, match="S3 credentials could not be resolved"):
        open_object_store(s3, blob_dir=tmp_path / "blobs")
    monkeypatch.setattr(
        "contractiq.api.worker.load_settings",
        lambda: Settings(_env_file=None, openrouter_api_key="", serving_budget_usd=Decimal("1")),
    )
    with pytest.raises(SystemExit, match="OPENROUTER_API_KEY"):
        worker_main([])


def test_tls_requirements_for_non_loopback_endpoints() -> None:
    require_https_endpoint("http://127.0.0.1:9000", require_tls=True)
    require_postgres_tls("postgresql://app@127.0.0.1/contractiq", require_tls=True)
    with pytest.raises(TlsConfigError, match="TLS is required"):
        require_https_endpoint("http://objects.example.invalid", require_tls=True)
    with pytest.raises(TlsConfigError, match="PostgreSQL TLS"):
        require_postgres_tls("postgresql://app@db.example.invalid/contractiq", require_tls=True)
    require_https_endpoint("https://objects.example.invalid", require_tls=True)
    require_postgres_tls("postgresql://app@db.example.invalid/contractiq?sslmode=require", require_tls=True)
    settings = Settings(
        _env_file=None,
        database_backend="postgres",
        database_url="postgresql://app@db.example.invalid/contractiq",
        object_storage_backend="s3",
        s3_sse="aws:kms",
        s3_kms_key_id="alias/contractiq-staging-s3",
        backup_encrypt=True,
        require_tls=True,
    )
    with pytest.raises(TlsConfigError, match="PostgreSQL TLS"):
        require_backend(settings)


def test_object_encryption_headers_are_signed_when_configured() -> None:
    store = S3ObjectStore(
        endpoint="https://objects.example.invalid",
        bucket="contractiq",
        access_key="access",
        secret_key="secret",
        sse="AES256",
    )
    headers = store._signed_headers(
        "PUT",
        "https://objects.example.invalid/contractiq/org/a/sha256/" + ("a" * 64),
        payload_hash="a" * 64,
        content_type="application/pdf",
        content_length=4,
        private_acl=True,
        sse=True,
    )
    assert headers["x-amz-server-side-encryption"] == "AES256"
    assert headers["x-amz-acl"] == "private"
    assert "x-amz-server-side-encryption" in headers["authorization"]
    plain = S3ObjectStore(
        endpoint="https://objects.example.invalid",
        bucket="contractiq",
        access_key="access",
        secret_key="secret",
    )
    unsigned = plain._signed_headers(
        "PUT",
        "https://objects.example.invalid/contractiq/org/a/sha256/" + ("a" * 64),
        payload_hash="a" * 64,
        private_acl=True,
        sse=True,
    )
    assert "x-amz-server-side-encryption" not in unsigned


def test_sqlite_backup_encrypt_restore_and_key_failures(tmp_path: Path, monkeypatch) -> None:
    serving = _serving_with_pdf(tmp_path)
    backup = tmp_path / "backup"
    backup_serving(serving, backup)
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["encrypted"] is False
    monkeypatch.delenv("CONTRACTIQ_BACKUP_KEY", raising=False)
    monkeypatch.delenv("CONTRACTIQ_BACKUP_KEY_FILE", raising=False)
    with pytest.raises(BackupError, match="CONTRACTIQ_BACKUP_KEY"):
        encrypt_backup_directory(backup)
    encrypted = encrypt_backup_directory(backup, keys=[_backup_key()])
    assert encrypted["encrypted"] is True
    assert encrypted["encryption"]["algorithm"] == "AES-256-GCM"
    blob = json.dumps(encrypted)
    assert TEST_KEY.hex() not in blob
    assert TEST_KEY.hex() not in (backup / "manifest.json").read_text(encoding="utf-8")
    restored = tmp_path / "restored"
    monkeypatch.setenv("CONTRACTIQ_BACKUP_KEY", TEST_KEY.hex())
    restore_serving(backup, restored)
    assert (restored / "serving.sqlite").is_file()
    wrong = tmp_path / "wrong"
    backup_serving(serving, wrong)
    encrypt_backup_directory(wrong, keys=[_backup_key()])
    monkeypatch.setenv("CONTRACTIQ_BACKUP_KEY", OTHER_KEY.hex())
    with pytest.raises(BackupError, match="decryption failed"):
        restore_serving(wrong, tmp_path / "wrong-restore")
    missing = tmp_path / "missing-key"
    backup_serving(serving, missing)
    encrypt_backup_directory(missing, keys=[_backup_key()])
    monkeypatch.delenv("CONTRACTIQ_BACKUP_KEY", raising=False)
    with pytest.raises(BackupError, match="CONTRACTIQ_BACKUP_KEY"):
        restore_serving(missing, tmp_path / "missing-restore")
    corrupt = tmp_path / "corrupt"
    backup_serving(serving, corrupt)
    encrypt_backup_directory(corrupt, keys=[_backup_key()])
    dump = corrupt / "serving.sqlite"
    data = bytearray(dump.read_bytes())
    data[-1] ^= 0xFF
    dump.write_bytes(bytes(data))
    monkeypatch.setenv("CONTRACTIQ_BACKUP_KEY", TEST_KEY.hex())
    with pytest.raises(BackupError, match="integrity|decryption"):
        restore_serving(corrupt, tmp_path / "corrupt-restore")


def test_backup_key_rotation_and_key_not_beside_backup(tmp_path: Path, monkeypatch) -> None:
    serving = _serving_with_pdf(tmp_path)
    backup = tmp_path / "rotate"
    backup_serving(serving, backup)
    encrypt_backup_directory(backup, keys=[_backup_key(PREVIOUS_KEY)])
    decrypted = decrypt_backup_directory(
        backup,
        tmp_path / "rotated-plain",
        keys=[_backup_key(TEST_KEY), _backup_key(PREVIOUS_KEY)],
    )
    assert (decrypted / "serving.sqlite").is_file()
    key_file = backup / "backup.key"
    key_file.write_text(TEST_KEY.hex(), encoding="utf-8")
    os.chmod(key_file, 0o600)
    monkeypatch.setenv("CONTRACTIQ_BACKUP_KEY_FILE", str(key_file))
    monkeypatch.delenv("CONTRACTIQ_BACKUP_KEY", raising=False)
    with pytest.raises(SecretError, match="beside"):
        load_backup_key(backup_dir=backup)


def test_backup_key_file_must_be_private(tmp_path: Path, monkeypatch) -> None:
    key_file = tmp_path / "keys" / "backup.key"
    key_file.parent.mkdir()
    key_file.write_text(TEST_KEY.hex(), encoding="utf-8")
    os.chmod(key_file, 0o644)
    monkeypatch.setenv("CONTRACTIQ_BACKUP_KEY_FILE", str(key_file))
    monkeypatch.delenv("CONTRACTIQ_BACKUP_KEY", raising=False)
    with pytest.raises(SecretError, match="group or world"):
        load_backup_key()
    os.chmod(key_file, 0o600)
    loaded = load_backup_key()
    assert loaded is not None
    assert loaded.material == parse_key_material(TEST_KEY.hex())


def test_postgres_encrypted_object_backup_restore(postgres: DisposablePostgres, tmp_path: Path, monkeypatch) -> None:
    app_store = PostgresServingStore(postgres.dsn("contractiq_app"), role="app")
    operator = PostgresServingStore(postgres.dsn("contractiq_operator"), role="operator")
    app_store.set_platform_budget(Decimal("2"))
    app_store.ensure_organization("org-a", cap_usd=Decimal("1"))
    objects = LocalObjectStore(tmp_path / "objects")
    source = tmp_path / "a.pdf"
    source.write_bytes(PDF)
    owned, _duplicate = store_uploaded_pdf(
        source,
        tenant_id="org-a",
        filename="a.pdf",
        store=app_store,
        objects=objects,
        max_documents=10,
        max_stored_bytes=10_000,
    )
    inventory = operator.list_blob_objects()
    backup = tmp_path / "pg-backup"
    manifest = backup_postgres_objects(
        backup,
        dump_sql=postgres.dump_sql(),
        objects=objects,
        inventory=inventory,
        dsn_label="disposable",
    )
    assert manifest["encrypted"] is False
    encrypted = encrypt_backup_directory(backup, keys=[_backup_key()])
    assert encrypted["encrypted"] is True
    assert encrypted["encryption"]["key_id"] == key_id_for(TEST_KEY)
    monkeypatch.setenv("CONTRACTIQ_BACKUP_KEY", TEST_KEY.hex())
    restored_objects = LocalObjectStore(tmp_path / "restored-objects")
    applied: list[str] = []

    def _apply(sql: str) -> None:
        applied.append(sql)
        postgres.restore_sql(sql)

    report = restore_postgres_objects(
        backup,
        apply_sql=_apply,
        objects=restored_objects,
        confirm_target="disposable",
        expected_target="disposable",
    )
    assert report["status"] == "complete"
    key = f"org/org-a/sha256/{owned.sha256}"
    assert restored_objects.exists(key) is True
    assert applied and "CREATE" in applied[0]
    app_store.close()
    operator.close()


def test_s3_sse_request_against_disposable_service(s3_service: DisposableS3, tmp_path: Path) -> None:
    store = S3ObjectStore(
        endpoint=s3_service.endpoint,
        bucket=s3_service.bucket,
        access_key=s3_service.access_key,
        secret_key=s3_service.secret_key,
        region=s3_service.region,
        sse="AES256",
    )
    store.ensure_bucket()
    source = tmp_path / "a.pdf"
    source.write_bytes(PDF)
    key = "org/org-a/sha256/" + ("b" * 64)
    with pytest.raises(StorageError, match="upload failed"):
        store.put_file(key, source)
    plain = S3ObjectStore(
        endpoint=s3_service.endpoint,
        bucket=s3_service.bucket,
        access_key=s3_service.access_key,
        secret_key=s3_service.secret_key,
        region=s3_service.region,
    )
    stored = plain.put_file(key, source)
    assert stored.byte_size == len(PDF)
    assert plain.get_bytes(key) == PDF
    assert plain.unsigned_get_status(key) in {401, 403}
    # Scality returned no encryption header. A header would still not prove bucket-policy enforcement.
    assert plain.encryption_status(key) is None
    plain.delete(key)


def test_sqlite_default_backend_still_opens(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path, database_backend="sqlite")
    store = open_serving_store(settings)
    assert isinstance(store, ServingStore)
    assert open_object_store(settings, blob_dir=tmp_path / "blobs") is None
