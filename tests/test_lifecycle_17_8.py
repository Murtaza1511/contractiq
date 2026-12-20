"""Phase 17.8 deletion, cleanup, backup, and tenant export."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from contractiq.api.errors import ApiError
from contractiq.api.main import create_app
from contractiq.api.pg_store import PostgresServingStore
from contractiq.api.services.lifecycle import drain_cleanup, process_deletion, reconcile_objects, store_uploaded_pdf
from contractiq.api.store import ServingStore
from contractiq.config import PRIMARY_MODEL_ID, Settings
from contractiq.ingestion.store import DocumentRepository
from contractiq.ops.backup import BackupError, backup_postgres_objects, restore_postgres_objects
from contractiq.persistence.pg_docker import DisposablePostgres, PostgresUnavailable, docker_available
from contractiq.storage.local import LocalObjectStore
from contractiq.storage.s3 import S3ObjectStore
from contractiq.storage.s3_docker import DisposableS3, S3Unavailable

PDF = b"%PDF-1.4\nphase-17-8\n"
START = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)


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
    operator = PostgresServingStore(pg.dsn("contractiq_operator"), role="operator")
    app_store.set_platform_budget(Decimal("2"))
    app_store.ensure_organization("org-a", cap_usd=Decimal("1"))
    app_store.ensure_organization("org-b", cap_usd=Decimal("1"))
    return app_store, worker, operator


def _pdf(tmp_path: Path) -> Path:
    path = tmp_path / "a.pdf"
    path.write_bytes(PDF)
    return path


def _upload(app_store, objects, tmp_path: Path, tenant_id: str = "org-a"):
    owned, _duplicate = store_uploaded_pdf(
        _pdf(tmp_path),
        tenant_id=tenant_id,
        filename="a.pdf",
        store=app_store,
        objects=objects,
        max_documents=10,
        max_stored_bytes=10_000,
    )
    return owned


def test_sqlite_delete_without_jobs_still_works(tmp_path: Path) -> None:
    store = ServingStore(tmp_path / "serving.sqlite")
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    app = create_app(
        Settings(_env_file=None, openrouter_api_key="", data_dir=tmp_path, upload_max_bytes=1024),
        store=store,
        documents=documents,
    )
    _a, key_a = store.create_key("tenant-a", "a")
    client = TestClient(app)
    uploaded = client.post("/api/v1/documents", headers={"X-API-Key": key_a}, files={"file": ("a.pdf", PDF, "application/pdf")})
    document_id = uploaded.json()["document_id"]
    assert client.delete(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_a}).status_code == 204
    exported = client.post("/api/v1/export", headers={"X-API-Key": key_a})
    assert exported.status_code == 501


def test_deletion_cancels_queued_job_and_blocks_new_jobs(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, _worker, _operator = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    owned = _upload(app_store, objects, tmp_path)
    job = app_store.create_job(tenant_id="org-a", document_id=owned.document_id, requested_model=PRIMARY_MODEL_ID)
    app_store.request_deletion("org-a", owned.document_id, actor_id="a")
    with pytest.raises(ApiError) as blocked:
        app_store.create_job(tenant_id="org-a", document_id=owned.document_id, requested_model=PRIMARY_MODEL_ID)
    assert blocked.value.code == "deletion_pending"
    result = process_deletion(app_store, objects, "org-a", owned.document_id, owner="api-a")
    assert result["status"] == "completed"
    finished = app_store.job_for("org-a", job.job_id)
    assert finished is not None and finished.status == "failed"
    assert finished.error_code == "document_deleted"
    assert app_store.document_for("org-a", owned.document_id) is None
    key = f"org/org-a/sha256/{owned.sha256}"
    assert objects.exists(key) is False
    app_store.close()


def test_deletion_waits_for_running_lease_then_completes(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, worker, _operator = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    owned = _upload(app_store, objects, tmp_path)
    job = app_store.create_job(tenant_id="org-a", document_id=owned.document_id, requested_model=PRIMARY_MODEL_ID)
    now = datetime.now(UTC)
    claimed = worker.claim_next("worker-a", now=now, lease_seconds=30)
    assert claimed is not None and claimed.job_id == job.job_id
    app_store.request_deletion("org-a", owned.document_id, actor_id="a")
    waiting = process_deletion(app_store, objects, "org-a", owned.document_id, owner="api-a")
    assert waiting["status"] == "waiting_jobs"
    worker.recover(now=now + timedelta(seconds=31))
    completed = process_deletion(app_store, objects, "org-a", owned.document_id, owner="api-a")
    assert completed["status"] == "completed"
    app_store.close()
    worker.close()


def test_deletion_after_dispatch_does_not_retry_uncertain_outcome(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, worker, _operator = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    owned = _upload(app_store, objects, tmp_path)
    job = app_store.create_job(tenant_id="org-a", document_id=owned.document_id, requested_model=PRIMARY_MODEL_ID)
    now = datetime.now(UTC)
    claimed = worker.claim_next("worker-a", now=now, lease_seconds=5)
    assert claimed is not None
    worker.try_reserve(
        job_id=job.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("2"),
        now=now,
        lease_owner="worker-a",
    )
    worker.mark_dispatched(job.job_id, now=now, lease_seconds=5, lease_owner="worker-a")
    app_store.request_deletion("org-a", owned.document_id, actor_id="a")
    waiting = process_deletion(app_store, objects, "org-a", owned.document_id, owner="api-a")
    assert waiting["status"] == "waiting_jobs"
    worker.recover(now=now + timedelta(seconds=6))
    uncertain = worker.job(job.job_id)
    assert uncertain is not None and uncertain.status == "outcome_unknown"
    completed = process_deletion(app_store, objects, "org-a", owned.document_id, owner="api-a")
    assert completed["status"] == "completed"
    still = worker.job(job.job_id)
    assert still is not None and still.status == "outcome_unknown"
    app_store.close()
    worker.close()


def test_derived_data_is_anonymized_and_usage_rows_remain(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, worker, operator = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    owned = _upload(app_store, objects, tmp_path)
    job = app_store.create_job(tenant_id="org-a", document_id=owned.document_id, requested_model=PRIMARY_MODEL_ID)
    now = datetime.now(UTC)
    claimed = worker.claim_next("worker-a", now=now, lease_seconds=30)
    assert claimed is not None
    reservation = worker.try_reserve(
        job_id=job.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("2"),
        now=now,
        lease_owner="worker-a",
    )
    worker.mark_dispatched(job.job_id, now=now, lease_seconds=30, lease_owner="worker-a")
    worker.save_provider_response(
        job_id=job.job_id,
        request_id="req-1",
        reservation_id=reservation,
        generation_id="gen-1",
        actual_model="model",
        provider="test",
        input_tokens=1,
        output_tokens=1,
        provider_usd="0.01",
        content="SECRET_CONTRACT_TEXT",
        document_sha256=owned.document_id,
        lease_owner="worker-a",
        now=now,
    )
    worker.complete_job(
        job.job_id,
        {
            "job_id": job.job_id,
            "prompt_sha1": "p",
            "schema_version": "1.0.0",
            "parser_name": "pypdfium2",
            "parser_version": "5.15.2",
            "requested_model": PRIMARY_MODEL_ID,
            "actual_model": "model",
            "generation_id": "gen-1",
            "input_tokens": 1,
            "output_tokens": 1,
            "estimated_usd": "0.01",
            "provider_usd": "0.01",
            "debited_usd": "0.01",
            "fields_json": '[{"quote":"SECRET_CONTRACT_TEXT"}]',
            "issues_json": "[]",
        },
        now=now,
        lease_owner="worker-a",
    )
    app_store.request_deletion("org-a", owned.document_id, actor_id="a")
    process_deletion(app_store, objects, "org-a", owned.document_id, owner="api-a")
    responses = worker.provider_responses(job.job_id)
    assert responses and responses[0]["content"] == ""
    remaining = operator.list_jobs("org-a") if hasattr(operator, "list_jobs") else app_store.list_jobs("org-a")
    assert remaining
    result = app_store.result_for("org-a", job.job_id)
    assert result is None or result["fields_json"] == "[]"
    app_store.close()
    worker.close()
    operator.close()


def test_concurrent_deletion_requests_are_idempotent(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, _worker, _operator = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    owned = _upload(app_store, objects, tmp_path)

    def _delete(_label: str) -> str:
        helper = PostgresServingStore(postgres.dsn("contractiq_app"), role="app")
        try:
            helper.request_deletion("org-a", owned.document_id, actor_id="a")
            result = process_deletion(helper, objects, "org-a", owned.document_id, owner=_label)
            return str(result["status"])
        finally:
            helper.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(_delete, ("one", "two")))
    assert "completed" in outcomes
    assert app_store.document_for("org-a", owned.document_id) is None
    app_store.close()


def test_cleanup_lease_expiry_crash_and_referenced_protection(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, worker, _operator = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    owned = _upload(app_store, objects, tmp_path)
    key = app_store.object_key_for("org-a", owned.document_id)
    assert key is not None
    cleanup_id = app_store.enqueue_cleanup("org-a", key, "document_deleted")
    claimed = worker.claim_cleanup("org-a", cleanup_id, owner="cleaner-a", now=START, lease_seconds=5)
    assert claimed is not None
    blocked = worker.claim_cleanup("org-a", cleanup_id, owner="cleaner-b", now=START, lease_seconds=5)
    assert blocked is None
    reclaimed = worker.claim_cleanup("org-a", cleanup_id, owner="cleaner-b", now=START + timedelta(seconds=6), lease_seconds=5)
    assert reclaimed is not None
    drain_cleanup(app_store, objects, "org-a", owner="cleaner-c")
    assert objects.exists(key) is True
    app_store.close()
    worker.close()


def test_orphan_reconciliation_and_missing_object_detection(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, _worker, _operator = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    owned = _upload(app_store, objects, tmp_path)
    orphan = tmp_path / "orphan.pdf"
    orphan.write_bytes(PDF)
    objects.put_file("org/org-a/sha256/" + ("c" * 64), orphan)
    report = reconcile_objects(app_store, objects, "org-a")
    assert "org/org-a/sha256/" + ("c" * 64) in report["orphans"]
    drain_cleanup(app_store, objects, "org-a")
    assert objects.exists("org/org-a/sha256/" + ("c" * 64)) is False
    key = app_store.object_key_for("org-a", owned.document_id)
    assert key is not None
    objects.delete(key)
    missing = reconcile_objects(app_store, objects, "org-a")
    assert key in missing["missing"]
    app_store.close()


def test_cleanup_retry_limit_becomes_failed(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, _worker, _operator = _stores(postgres)
    cleanup_id = app_store.enqueue_cleanup("org-a", "org/org-a/staging/missing", "staging_upload")
    for attempt in range(5):
        claimed = app_store.claim_cleanup("org-a", cleanup_id, owner=f"c{attempt}", now=START + timedelta(seconds=attempt * 10), lease_seconds=1)
        assert claimed is not None
        app_store.fail_cleanup("org-a", cleanup_id, "boom", owner=f"c{attempt}")
    exhausted = app_store.claim_cleanup("org-a", cleanup_id, owner="final", now=START + timedelta(seconds=60), lease_seconds=1)
    assert exhausted is None
    stats = app_store.cleanup_stats("org-a")
    assert stats["failed"] == 1
    app_store.close()


def test_backup_restore_integrity_and_missing_object_report(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, _worker, operator = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    owned = _upload(app_store, objects, tmp_path)
    inventory = operator.list_blob_objects()
    backup = tmp_path / "coord-backup"
    manifest = backup_postgres_objects(
        backup,
        dump_sql=postgres.dump_sql(),
        objects=objects,
        inventory=inventory,
        dsn_label="disposable",
    )
    assert manifest["status"] == "complete"
    assert manifest["pitr"] is False
    assert manifest["consistent_recovery_point"] is False
    restored_objects = LocalObjectStore(tmp_path / "restored-objects")
    postgres.restore_sql((backup / "contractiq.sql").read_text(encoding="utf-8"))
    report = restore_postgres_objects(
        backup,
        apply_sql=lambda _sql: None,
        objects=restored_objects,
        confirm_target="disposable",
        expected_target="disposable",
    )
    assert report["status"] == "complete"
    key = f"org/org-a/sha256/{owned.sha256}"
    assert restored_objects.exists(key) is True
    objects.delete(key)
    broken = tmp_path / "broken-backup"
    with pytest.raises(BackupError, match="incomplete"):
        backup_postgres_objects(
            broken,
            dump_sql=postgres.dump_sql(),
            objects=objects,
            inventory=inventory,
            dsn_label="disposable",
        )
    app_store.close()
    operator.close()


def test_export_includes_only_the_caller_tenant(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, _worker, _operator = _stores(postgres)
    objects = LocalObjectStore(tmp_path / "objects")
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    app = create_app(
        Settings(_env_file=None, openrouter_api_key="", data_dir=tmp_path, database_backend="postgres", database_url=postgres.dsn("contractiq_app")),
        store=app_store,
        documents=documents,
        objects=objects,
    )
    owned_a = _upload(app_store, objects, tmp_path, "org-a")
    other = tmp_path / "b.pdf"
    other.write_bytes(b"%PDF-1.4\nphase-17-8-b\n")
    store_uploaded_pdf(other, tenant_id="org-b", filename="b.pdf", store=app_store, objects=objects, max_documents=10, max_stored_bytes=10_000)
    _a, key_a = app_store.create_key("org-a", "a")
    _b, key_b = app_store.create_key("org-b", "b")
    client = TestClient(app)
    exported = client.post("/api/v1/export", headers={"X-API-Key": key_a})
    assert exported.status_code == 200
    archive = ZipFile(BytesIO(exported.content))
    names = archive.namelist()
    assert f"documents/{owned_a.document_id}.pdf" in names
    manifest = archive.read("manifest.json").decode()
    assert "org-a" in manifest
    assert "org-b" not in manifest
    other_export = client.post("/api/v1/export", headers={"X-API-Key": key_b})
    other_manifest = ZipFile(BytesIO(other_export.content)).read("manifest.json").decode()
    assert owned_a.document_id not in other_manifest
    app_store.close()


def test_s3_backup_and_missing_object(postgres: DisposablePostgres, s3_service: DisposableS3, tmp_path: Path) -> None:
    app_store, _worker, operator = _stores(postgres)
    objects = S3ObjectStore(
        endpoint=s3_service.endpoint,
        bucket=s3_service.bucket,
        access_key=s3_service.access_key,
        secret_key=s3_service.secret_key,
        region=s3_service.region,
    )
    objects.ensure_bucket()
    owned = _upload(app_store, objects, tmp_path)
    inventory = operator.list_blob_objects()
    backup = tmp_path / "s3-backup"
    manifest = backup_postgres_objects(
        backup,
        dump_sql=postgres.dump_sql(),
        objects=objects,
        inventory=inventory,
        dsn_label="disposable",
    )
    assert manifest["status"] == "complete"
    key = f"org/org-a/sha256/{owned.sha256}"
    objects.delete(key)
    report = reconcile_objects(app_store, objects, "org-a")
    assert key in report["missing"]
    app_store.close()
    operator.close()
