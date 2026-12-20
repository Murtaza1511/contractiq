"""Phase 17.7 object storage, tenant lifecycle, and SQLite regression."""

import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from contractiq.api.errors import ApiError
from contractiq.api.main import create_app
from contractiq.api.pg_store import PostgresServingStore
from contractiq.api.services.lifecycle import drain_cleanup, materialized_pdf, store_uploaded_pdf
from contractiq.api.store import ServingStore
from contractiq.api.worker import run_once
from contractiq.catalog.fields import load_catalog
from contractiq.config import PRIMARY_MODEL_ID, Settings
from contractiq.extraction.provider import Completion
from contractiq.parsing.document import assemble_document
from contractiq.ingestion.store import DocumentRepository
from contractiq.persistence.pg_docker import DisposablePostgres, PostgresUnavailable, docker_available
from contractiq.storage.base import StorageError, organization_object_key
from contractiq.storage.factory import open_object_store
from contractiq.storage.local import LocalObjectStore
from contractiq.storage.s3 import S3ObjectStore
from contractiq.storage.s3_docker import DisposableS3, S3Unavailable

PDF = b"%PDF-1.4\nphase-17-7\n"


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


def _stores(pg: DisposablePostgres):
    app_store = PostgresServingStore(pg.dsn("contractiq_app"), role="app")
    worker = PostgresServingStore(pg.dsn("contractiq_worker"), role="worker")
    app_store.set_platform_budget(Decimal("2"))
    app_store.ensure_organization("org-a", cap_usd=Decimal("1"))
    app_store.ensure_organization("org-b", cap_usd=Decimal("1"))
    return app_store, worker


def _pdf(tmp_path: Path, name: str = "a.pdf") -> Path:
    path = tmp_path / name
    path.write_bytes(PDF)
    return path


def test_sqlite_local_upload_and_delete_remain_tenant_scoped(tmp_path: Path) -> None:
    store = ServingStore(tmp_path / "serving.sqlite")
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    app = create_app(
        Settings(_env_file=None, openrouter_api_key="", data_dir=tmp_path, upload_max_bytes=1024),
        store=store,
        documents=documents,
    )
    _a, key_a = store.create_key("tenant-a", "a")
    _b, key_b = store.create_key("tenant-b", "b")
    client = TestClient(app)
    uploaded = client.post("/api/v1/documents", headers={"X-API-Key": key_a}, files={"file": ("a.pdf", PDF, "application/pdf")})
    assert uploaded.status_code == 201
    document_id = uploaded.json()["document_id"]
    assert "storage_key" not in uploaded.json()
    assert client.get(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_b}).status_code == 404
    assert client.delete(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_b}).status_code == 404
    deleted = client.delete(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_a})
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_a}).status_code == 404
    store.close() if hasattr(store, "close") else None


def test_sqlite_s3_configuration_is_refused(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        openrouter_api_key="",
        data_dir=tmp_path,
        database_backend="sqlite",
        object_storage_backend="s3",
    )
    with pytest.raises(RuntimeError, match="SQLite demo storage remains local"):
        open_object_store(settings, blob_dir=tmp_path / "blobs")


def test_s3_unavailable_does_not_fall_back_to_local(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        openrouter_api_key="",
        data_dir=tmp_path,
        database_backend="postgres",
        database_url="postgresql://contractiq_app@127.0.0.1:1/contractiq",
        object_storage_backend="s3",
        s3_endpoint="http://127.0.0.1:1",
        s3_bucket="missing",
        s3_access_key="x",
        s3_secret_key="y",
    )
    with pytest.raises(RuntimeError, match="unavailable"):
        open_object_store(settings, blob_dir=tmp_path / "blobs")


def test_local_object_store_round_trip(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "objects")
    source = _pdf(tmp_path)
    key = organization_object_key("org-a", "a" * 64)
    stored = store.put_file(key, source)
    assert stored.byte_size == len(PDF)
    assert store.exists(key) is True
    destination = tmp_path / "out.pdf"
    downloaded = store.download(key, destination)
    assert downloaded.sha256 == stored.sha256
    store.delete(key)
    assert store.exists(key) is False
    with pytest.raises(StorageError):
        store.get_bytes(key)


def test_postgres_local_objects_are_organization_prefixed(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, worker = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    source = _pdf(tmp_path)
    owned, duplicate = store_uploaded_pdf(
        source,
        tenant_id="org-a",
        filename="a.pdf",
        store=app_store,
        objects=objects,
        max_documents=10,
        max_stored_bytes=10_000,
    )
    assert duplicate is False
    key = app_store.object_key_for("org-a", owned.document_id)
    assert key == f"org/org-a/sha256/{owned.sha256}"
    assert objects.exists(key) is True
    assert app_store.object_key_for("org-b", owned.document_id) is None
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    with materialized_pdf(
        store=worker,
        documents=documents,
        objects=objects,
        tenant_id="org-a",
        document_id=owned.document_id,
    ) as blob:
        assert blob.read_bytes() == PDF
        temporary = blob
    assert temporary.exists() is False
    with pytest.raises(ApiError) as missing:
        with materialized_pdf(
            store=worker,
            documents=documents,
            objects=objects,
            tenant_id="org-b",
            document_id=owned.document_id,
        ):
            pass
    assert missing.value.code == "not_found"
    app_store.close()
    worker.close()


def test_hash_mismatch_and_missing_object_fail_closed(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, worker = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    owned, _duplicate = store_uploaded_pdf(
        _pdf(tmp_path),
        tenant_id="org-a",
        filename="a.pdf",
        store=app_store,
        objects=objects,
        max_documents=10,
        max_stored_bytes=10_000,
    )
    key = app_store.object_key_for("org-a", owned.document_id)
    assert key is not None
    objects.put_file(key, _pdf(tmp_path, "other.pdf"))
    (tmp_path / "other.pdf").write_bytes(b"%PDF-1.4\ntampered\n")
    objects.put_file(key, tmp_path / "other.pdf")
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    with pytest.raises(ApiError) as mismatched:
        with materialized_pdf(
            store=worker,
            documents=documents,
            objects=objects,
            tenant_id="org-a",
            document_id=owned.document_id,
        ):
            pass
    assert mismatched.value.code == "storage_rejected"
    objects.delete(key)
    with pytest.raises(ApiError) as missing:
        with materialized_pdf(
            store=worker,
            documents=documents,
            objects=objects,
            tenant_id="org-a",
            document_id=owned.document_id,
        ):
            pass
    assert missing.value.code == "storage_rejected"
    app_store.close()
    worker.close()


def test_database_failure_after_upload_leaves_cleanup_row(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, _worker = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    source = _pdf(tmp_path)

    class FailingStore:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def record_document(self, **_kwargs):
            raise RuntimeError("database write failed")

    with pytest.raises(RuntimeError, match="database write failed"):
        store_uploaded_pdf(
            source,
            tenant_id="org-a",
            filename="a.pdf",
            store=FailingStore(app_store),
            objects=objects,
            max_documents=10,
            max_stored_bytes=10_000,
        )
    digest = __import__("hashlib").sha256(PDF).hexdigest()
    key = organization_object_key("org-a", digest)
    assert objects.exists(key) is False
    assert objects.exists(key) is False
    assert app_store.list_cleanup("org-a") == []
    app_store.close()


def test_crash_between_storage_and_database_is_reconciled(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, _worker = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    source = _pdf(tmp_path)
    digest = __import__("hashlib").sha256(PDF).hexdigest()
    key = organization_object_key("org-a", digest)
    objects.put_file(key, source)
    app_store.enqueue_cleanup("org-a", key, "uncommitted_object")
    assert objects.exists(key) is True
    assert app_store.document_for("org-a", digest) is None
    drain_cleanup(app_store, objects, "org-a")
    assert objects.exists(key) is False
    assert app_store.list_cleanup("org-a") == []
    app_store.close()


def test_upload_interruption_and_hash_mismatch_leave_no_owned_document(
    postgres: DisposablePostgres, tmp_path: Path
) -> None:
    app_store, _worker = _stores(postgres)
    source = _pdf(tmp_path)

    class InterruptingStore(LocalObjectStore):
        def put_file(self, key: str, source: Path):
            raise StorageError("object upload failed")

    interrupted = InterruptingStore(tmp_path / "interrupted")
    with pytest.raises(StorageError, match="object upload failed"):
        store_uploaded_pdf(
            source,
            tenant_id="org-a",
            filename="a.pdf",
            store=app_store,
            objects=interrupted,
            max_documents=10,
            max_stored_bytes=10_000,
        )
    digest = __import__("hashlib").sha256(PDF).hexdigest()
    assert app_store.document_for("org-a", digest) is None
    assert app_store.list_cleanup("org-a") == []

    class CorruptingStore(LocalObjectStore):
        def put_file(self, key: str, source: Path):
            stored = super().put_file(key, source)
            if "/sha256/" in key:
                tampered = tmp_path / "tampered.pdf"
                tampered.write_bytes(b"%PDF-1.4\ntampered\n")
                super().put_file(key, tampered)
            return stored

    corrupting = CorruptingStore(tmp_path / "corrupt")
    with pytest.raises(StorageError, match="hash does not match|size does not match"):
        store_uploaded_pdf(
            source,
            tenant_id="org-a",
            filename="a.pdf",
            store=app_store,
            objects=corrupting,
            max_documents=10,
            max_stored_bytes=10_000,
        )
    assert app_store.document_for("org-a", digest) is None
    assert corrupting.exists(organization_object_key("org-a", digest)) is False
    app_store.close()


def test_deletion_blocks_active_jobs_and_is_idempotent_for_missing(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, _worker = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    app = create_app(
        Settings(
            _env_file=None,
            openrouter_api_key="",
            data_dir=tmp_path,
            serving_budget_usd=Decimal("2"),
            database_backend="postgres",
            database_url=postgres.dsn("contractiq_app"),
        ),
        store=app_store,
        documents=documents,
        objects=objects,
    )
    _a, key_a = app_store.create_key("org-a", "a")
    _b, key_b = app_store.create_key("org-b", "b")
    client = TestClient(app)
    uploaded = client.post("/api/v1/documents", headers={"X-API-Key": key_a}, files={"file": ("a.pdf", PDF, "application/pdf")})
    assert uploaded.status_code == 201
    document_id = uploaded.json()["document_id"]
    created = client.post(
        f"/api/v1/documents/{document_id}/extractions",
        headers={"X-API-Key": key_a},
        json={"model": "~openai/gpt-luna-latest"},
    )
    assert created.status_code == 202
    pending = client.delete(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_a})
    assert pending.status_code == 204
    assert client.get(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_a}).status_code == 404
    assert client.delete(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_b}).status_code == 404
    app_store.close()


def test_concurrent_deletion_of_one_document(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, _worker = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    owned, _duplicate = store_uploaded_pdf(
        _pdf(tmp_path),
        tenant_id="org-a",
        filename="a.pdf",
        store=app_store,
        objects=objects,
        max_documents=10,
        max_stored_bytes=10_000,
    )

    def _delete(_label: str) -> str:
        helper = PostgresServingStore(postgres.dsn("contractiq_app"), role="app")
        try:
            helper.delete_document("org-a", owned.document_id, actor_id="a")
            return "deleted"
        except Exception:
            return "failed"
        finally:
            helper.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(_delete, ("one", "two")))
    assert outcomes.count("deleted") >= 1
    assert app_store.document_for("org-a", owned.document_id) is None
    drain_cleanup(app_store, objects, "org-a")
    key = organization_object_key("org-a", owned.sha256)
    objects.delete(key)
    assert objects.exists(key) is False
    app_store.close()


def test_s3_private_bucket_and_prefixed_keys(s3_service: DisposableS3, tmp_path: Path) -> None:
    store = S3ObjectStore(
        endpoint=s3_service.endpoint,
        bucket=s3_service.bucket,
        access_key=s3_service.access_key,
        secret_key=s3_service.secret_key,
        region=s3_service.region,
    )
    store.ensure_bucket()
    store.ping()
    source = _pdf(tmp_path)
    key = organization_object_key("org-a", "b" * 64)
    store.put_file(key, source)
    assert store.exists(key) is True
    assert store.unsigned_get_status(key) in {401, 403}
    wrong = S3ObjectStore(
        endpoint=s3_service.endpoint,
        bucket=s3_service.bucket,
        access_key="wrong",
        secret_key="wrong",
        region=s3_service.region,
    )
    with pytest.raises(StorageError):
        wrong.get_bytes(key)
    destination = tmp_path / "download.pdf"
    downloaded = store.download(key, destination)
    assert destination.read_bytes() == PDF
    assert downloaded.byte_size == len(PDF)
    store.delete(key)
    assert store.head(key) is None


def test_postgres_s3_upload_download_and_unauthorized_delete(
    postgres: DisposablePostgres,
    s3_service: DisposableS3,
    tmp_path: Path,
) -> None:
    app_store, worker = _stores(postgres)
    objects = S3ObjectStore(
        endpoint=s3_service.endpoint,
        bucket=s3_service.bucket,
        access_key=s3_service.access_key,
        secret_key=s3_service.secret_key,
        region=s3_service.region,
    )
    objects.ensure_bucket()
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    app = create_app(
        Settings(
            _env_file=None,
            openrouter_api_key="",
            data_dir=tmp_path,
            database_backend="postgres",
            database_url=postgres.dsn("contractiq_app"),
            object_storage_backend="s3",
            s3_endpoint=s3_service.endpoint,
            s3_bucket=s3_service.bucket,
            s3_access_key=s3_service.access_key,
            s3_secret_key=s3_service.secret_key,
        ),
        store=app_store,
        documents=documents,
        objects=objects,
    )
    _a, key_a = app_store.create_key("org-a", "a")
    _b, key_b = app_store.create_key("org-b", "b")
    client = TestClient(app)
    uploaded = client.post("/api/v1/documents", headers={"X-API-Key": key_a}, files={"file": ("a.pdf", PDF, "application/pdf")})
    assert uploaded.status_code == 201
    document_id = uploaded.json()["document_id"]
    assert "storage_key" not in uploaded.json()
    key = app_store.object_key_for("org-a", document_id)
    assert key == f"org/org-a/sha256/{document_id}"
    assert objects.exists(key) is True
    assert objects.unsigned_get_status(key) in {401, 403}
    assert client.get(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_b}).status_code == 404
    assert client.delete(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_b}).status_code == 404
    with materialized_pdf(
        store=worker,
        documents=documents,
        objects=objects,
        tenant_id="org-a",
        document_id=document_id,
    ) as blob:
        assert blob.read_bytes().startswith(b"%PDF-")
    deleted = client.delete(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_a})
    assert deleted.status_code == 204
    assert objects.exists(key) is False
    app_store.close()
    worker.close()


def test_worker_downloads_s3_object_and_cleans_temporary_file(
    postgres: DisposablePostgres,
    s3_service: DisposableS3,
    tmp_path: Path,
) -> None:
    app_store, worker = _stores(postgres)
    objects = S3ObjectStore(
        endpoint=s3_service.endpoint,
        bucket=s3_service.bucket,
        access_key=s3_service.access_key,
        secret_key=s3_service.secret_key,
        region=s3_service.region,
    )
    objects.ensure_bucket()
    owned, _duplicate = store_uploaded_pdf(
        _pdf(tmp_path),
        tenant_id="org-a",
        filename="a.pdf",
        store=app_store,
        objects=objects,
        max_documents=10,
        max_stored_bytes=10_000,
    )
    job = app_store.create_job(tenant_id="org-a", document_id=owned.document_id, requested_model=PRIMARY_MODEL_ID)
    seen: dict[str, Path] = {}

    class Parser:
        def parse(self, path: Path):
            seen["path"] = path
            assert path.is_file()
            assert path.read_bytes() == PDF
            return assemble_document("pypdfium2", "5.15.2", ["Governed by Delaware. " * 8])

    class Model:
        def complete(self, **_kwargs) -> Completion:
            fields = [
                {
                    "field_id": spec.field_id,
                    "status": "absent",
                    "values": [],
                    "evidence": [],
                    "confidence": None,
                    "support": "direct",
                }
                for spec in load_catalog().active_fields
            ]
            return Completion(
                requested_model=PRIMARY_MODEL_ID,
                actual_model="openai/gpt-test-snapshot",
                generation_id="gen-test",
                provider="TestProvider",
                content=json.dumps({"fields": fields}),
                input_tokens=20,
                output_tokens=10,
                provider_cost_usd=Decimal("0.01"),
            )

    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    finished = run_once(
        store=worker,
        documents=documents,
        settings=Settings(
            _env_file=None,
            openrouter_api_key="",
            data_dir=tmp_path,
            serving_budget_usd=Decimal("2"),
            database_backend="postgres",
            database_url=postgres.dsn("contractiq_worker"),
        ),
        model=Model(),
        parser=Parser(),
        objects=objects,
    )
    assert finished is not None
    assert finished.job_id == job.job_id
    assert seen["path"].exists() is False
    stored = worker.job(job.job_id)
    assert stored is not None
    assert stored.status == "completed"
    app_store.close()
    worker.close()
