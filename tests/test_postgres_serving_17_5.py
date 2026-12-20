"""Phase 17.5 PostgreSQL serving integration. Live demo data is not used."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from contractiq.api.errors import ApiError
from contractiq.api.main import create_app
from contractiq.api.pg_store import PostgresServingStore
from contractiq.api.store import ServingStore
from contractiq.api.worker import run_once
from contractiq.config import PRIMARY_MODEL_ID, Settings
from contractiq.extraction.errors import BudgetExhausted
from contractiq.ingestion.store import DocumentRepository
from contractiq.persistence.pg_docker import DisposablePostgres, PostgresUnavailable, docker_available

PDF = b"%PDF-1.4\n%"


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        openrouter_api_key="",
        data_dir=tmp_path,
        serving_budget_usd=Decimal("2"),
        upload_max_bytes=64,
        database_backend="sqlite",
    )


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


def _stores(pg: DisposablePostgres):
    app_store = PostgresServingStore(pg.dsn("contractiq_app"), role="app")
    worker_store = PostgresServingStore(pg.dsn("contractiq_worker"), role="worker")
    app_store.set_platform_budget(Decimal("2"))
    app_store.ensure_organization("org-a", cap_usd=Decimal("1"))
    app_store.ensure_organization("org-b", cap_usd=Decimal("1"))
    return app_store, worker_store


def test_sqlite_demo_backend_still_authenticates_and_isolates_tenants(tmp_path: Path) -> None:
    store = ServingStore(tmp_path / "serving.sqlite")
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    app = create_app(_settings(tmp_path), store=store, documents=documents)
    _key_id, key = store.create_key("tenant-a", "a")
    _other_id, other = store.create_key("tenant-b", "b")
    client = TestClient(app)
    uploaded = client.post("/api/v1/documents", headers={"X-API-Key": key}, files={"file": ("a.pdf", PDF, "application/pdf")})
    assert uploaded.status_code == 201
    document_id = uploaded.json()["document_id"]
    foreign = client.get(f"/api/v1/documents/{document_id}", headers={"X-API-Key": other})
    assert foreign.status_code == 404
    own = client.get(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key})
    assert own.status_code == 200


def test_sqlite_stale_worker_cannot_dispatch_after_lease_expires(tmp_path: Path) -> None:
    store = ServingStore(tmp_path / "serving.sqlite")
    start = datetime(2026, 12, 19, tzinfo=UTC)
    store.record_document(
        tenant_id="tenant-a",
        document_id="a" * 64,
        filename="a.pdf",
        sha256="a" * 64,
        byte_size=12,
    )
    job = store.create_job(tenant_id="tenant-a", document_id="a" * 64, requested_model=PRIMARY_MODEL_ID)
    claimed = store.claim_next("worker-a", now=start, lease_seconds=5)
    assert claimed is not None and claimed.job_id == job.job_id
    store.try_reserve(
        job_id=job.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("2"),
        now=start,
        lease_owner="worker-a",
    )
    store.recover(now=start + timedelta(seconds=6))
    reclaimed = store.claim_next("worker-b", now=start + timedelta(seconds=6), lease_seconds=5)
    assert reclaimed is not None
    store.try_reserve(
        job_id=job.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("2"),
        now=start + timedelta(seconds=6),
        lease_owner="worker-b",
    )
    with pytest.raises(ApiError) as lost:
        store.mark_dispatched(job.job_id, now=start + timedelta(seconds=6), lease_seconds=5, lease_owner="worker-a")
    assert lost.value.code == "lease_lost"
    store.mark_dispatched(job.job_id, now=start + timedelta(seconds=6), lease_seconds=5, lease_owner="worker-b")
    dispatched = store.job(job.job_id)
    assert dispatched is not None and dispatched.provider_dispatched is True


def test_postgres_api_auth_documents_jobs_and_cross_tenant_reads(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, _worker = _stores(postgres)
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    app = create_app(_settings(tmp_path), store=app_store, documents=documents)
    _a_id, key_a = app_store.create_key("org-a", "a")
    _b_id, key_b = app_store.create_key("org-b", "b")
    client = TestClient(app)
    uploaded = client.post("/api/v1/documents", headers={"X-API-Key": key_a}, files={"file": ("a.pdf", PDF, "application/pdf")})
    assert uploaded.status_code == 201
    document_id = uploaded.json()["document_id"]
    assert client.get(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_a}).status_code == 200
    assert client.get(f"/api/v1/documents/{document_id}", headers={"X-API-Key": key_b}).status_code == 404
    created = client.post(
        f"/api/v1/documents/{document_id}/extractions",
        headers={"X-API-Key": key_a},
        json={"model": PRIMARY_MODEL_ID},
    )
    assert created.status_code == 202
    extraction_id = created.json()["extraction_id"]
    assert client.get(f"/api/v1/extractions/{extraction_id}", headers={"X-API-Key": key_b}).status_code == 404
    assert client.get(f"/api/v1/extractions/{extraction_id}/result", headers={"X-API-Key": key_b}).status_code == 404
    app_store.close()


def test_postgres_revocation_expiry_and_suspension_fail_closed(postgres: DisposablePostgres) -> None:
    app_store, _worker = _stores(postgres)
    key_id, plaintext = app_store.create_key("org-a", "revoke")
    tenant = app_store.authenticate(plaintext)
    assert tenant.tenant_id == "org-a"
    app_store.revoke_key(key_id)
    with pytest.raises(ApiError) as revoked:
        app_store.authenticate(plaintext)
    assert revoked.value.code == "revoked"

    expired_id, expired_key = app_store.create_key("org-a", "expired")
    app_store.authenticate(expired_key)
    app_store.expire_credential(expired_id, datetime.now(UTC) - timedelta(minutes=1))
    with pytest.raises(ApiError) as expired:
        app_store.authenticate(expired_key)
    assert expired.value.code == "expired"

    _sid, suspended_key = app_store.create_key("org-b", "suspend")
    app_store.suspend_organization("org-b")
    with pytest.raises(ApiError) as suspended:
        app_store.authenticate(suspended_key)
    assert suspended.value.code == "organization_disabled"
    app_store.close()


def test_postgres_rls_missing_context_and_pool_reuse(postgres: DisposablePostgres) -> None:
    app_store, _worker = _stores(postgres)
    app_store.record_document(
        tenant_id="org-a",
        document_id="a" * 64,
        filename="a.pdf",
        sha256="a" * 64,
        byte_size=12,
    )
    with app_store.pool.connection() as connection:
        with connection.transaction():
            missing = connection.execute("SELECT COUNT(*) AS n FROM owned_documents").fetchone()
            assert int(missing["n"]) == 0
    visible = app_store.document_for("org-a", "a" * 64)
    assert visible is not None
    with app_store.pool.connection() as connection:
        with connection.transaction():
            leaked = connection.execute("SELECT COUNT(*) AS n FROM owned_documents").fetchone()
            assert int(leaked["n"]) == 0
    app_store.close()


def test_postgres_claim_concurrency_ownership_and_lease_fencing(postgres: DisposablePostgres) -> None:
    app_store, worker = _stores(postgres)
    app_store.record_document(
        tenant_id="org-a",
        document_id="c" * 64,
        filename="c.pdf",
        sha256="c" * 64,
        byte_size=12,
    )
    job = app_store.create_job(tenant_id="org-a", document_id="c" * 64, requested_model=PRIMARY_MODEL_ID)
    start = datetime(2026, 12, 19, tzinfo=UTC)
    first = worker.claim_next("worker-a", now=start, lease_seconds=5)
    second = worker.claim_next("worker-b", now=start, lease_seconds=5)
    claimed = [item for item in (first, second) if item is not None]
    assert len(claimed) == 1
    assert claimed[0].job_id == job.job_id
    assert claimed[0].tenant_id == "org-a"
    assert worker.document_for("org-a", "c" * 64) is not None
    assert worker.document_for("org-b", "c" * 64) is None
    worker.try_reserve(
        job_id=job.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("2"),
        now=start,
        lease_owner="worker-a",
    )
    worker.recover(now=start + timedelta(seconds=6))
    reclaimed = worker.claim_next("worker-b", now=start + timedelta(seconds=6), lease_seconds=30)
    assert reclaimed is not None and reclaimed.job_id == job.job_id
    worker.try_reserve(
        job_id=job.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("2"),
        now=start + timedelta(seconds=6),
        lease_owner="worker-b",
    )
    with pytest.raises(ApiError) as lost:
        worker.mark_dispatched(
            job.job_id,
            now=start + timedelta(seconds=6),
            lease_seconds=30,
            lease_owner="worker-a",
        )
    assert lost.value.code == "lease_lost"
    worker.mark_dispatched(
        job.job_id,
        now=start + timedelta(seconds=6),
        lease_seconds=30,
        lease_owner="worker-b",
    )
    app_store.close()
    worker.close()


def test_postgres_reservation_concurrency_respects_the_organization_cap(postgres: DisposablePostgres) -> None:
    app_store, worker = _stores(postgres)
    app_store.record_document(
        tenant_id="org-a",
        document_id="f" * 64,
        filename="f.pdf",
        sha256="f" * 64,
        byte_size=12,
    )
    app_store.record_document(
        tenant_id="org-a",
        document_id="1" * 64,
        filename="g.pdf",
        sha256="1" * 64,
        byte_size=12,
    )
    start = datetime(2026, 12, 19, tzinfo=UTC)
    first = app_store.create_job(tenant_id="org-a", document_id="f" * 64, requested_model=PRIMARY_MODEL_ID)
    second = app_store.create_job(tenant_id="org-a", document_id="1" * 64, requested_model=PRIMARY_MODEL_ID)
    worker.claim_next("worker-a", now=start, lease_seconds=30)
    worker.claim_next("worker-b", now=start, lease_seconds=30)

    def _reserve(job_id: str) -> str:
        try:
            return worker.try_reserve(
                job_id=job_id,
                estimated_usd=Decimal("0.40"),
                reserved_usd=Decimal("0.80"),
                cap_usd=Decimal("2"),
                now=start,
                lease_owner="worker-a" if job_id == first.job_id else "worker-b",
            )
        except BudgetExhausted:
            return "exhausted"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(_reserve, (first.job_id, second.job_id)))
    assert outcomes.count("exhausted") == 1
    assert sum(item != "exhausted" for item in outcomes) == 1
    assert worker.organization_holds("org-a") == Decimal("0.80")
    app_store.close()
    worker.close()


def test_sqlite_worker_refuses_a_job_without_matching_ownership(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = ServingStore(tmp_path / "serving.sqlite")
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    source = tmp_path / "contract.pdf"
    source.write_bytes(PDF)
    stored = documents.add_pdf(source)
    job = store.create_job(tenant_id="tenant-a", document_id=stored.document_id, requested_model=PRIMARY_MODEL_ID)

    class Forbidden:
        calls = 0

        def complete(self, **kwargs):
            del kwargs
            self.calls += 1
            raise AssertionError("provider must not be called")

    model = Forbidden()
    finished = run_once(store=store, documents=documents, settings=settings, model=model, parser=None)
    assert finished is not None and finished.job_id == job.job_id
    current = store.job(job.job_id)
    assert current is not None
    assert current.status == "failed"
    assert current.error_code == "not_found"
    assert model.calls == 0


def test_postgres_job_create_requires_matching_ownership(postgres: DisposablePostgres) -> None:
    app_store, _worker = _stores(postgres)
    with pytest.raises(ApiError) as missing:
        app_store.create_job(tenant_id="org-a", document_id="9" * 64, requested_model=PRIMARY_MODEL_ID)
    assert missing.value.code == "not_found"
    app_store.close()


def test_postgres_organization_budget_commit_release_and_uncertain_hold(postgres: DisposablePostgres) -> None:
    app_store, worker = _stores(postgres)
    app_store.record_document(
        tenant_id="org-a",
        document_id="d" * 64,
        filename="d.pdf",
        sha256="d" * 64,
        byte_size=12,
    )
    app_store.record_document(
        tenant_id="org-b",
        document_id="e" * 64,
        filename="e.pdf",
        sha256="e" * 64,
        byte_size=12,
    )
    start = datetime(2026, 12, 19, tzinfo=UTC)
    job_a = app_store.create_job(tenant_id="org-a", document_id="d" * 64, requested_model=PRIMARY_MODEL_ID)
    worker.claim_next("worker-a", now=start, lease_seconds=30)
    worker.try_reserve(
        job_id=job_a.job_id,
        estimated_usd=Decimal("0.40"),
        reserved_usd=Decimal("0.80"),
        cap_usd=Decimal("2"),
        now=start,
        lease_owner="worker-a",
    )
    job_b = app_store.create_job(tenant_id="org-b", document_id="e" * 64, requested_model=PRIMARY_MODEL_ID)
    worker.claim_next("worker-b", now=start, lease_seconds=30)
    worker.try_reserve(
        job_id=job_b.job_id,
        estimated_usd=Decimal("0.10"),
        reserved_usd=Decimal("0.20"),
        cap_usd=Decimal("2"),
        now=start,
        lease_owner="worker-b",
    )
    with pytest.raises(BudgetExhausted):
        worker.try_reserve(
            job_id=job_a.job_id,
            estimated_usd=Decimal("0.20"),
            reserved_usd=Decimal("0.30"),
            cap_usd=Decimal("2"),
            now=start,
            lease_owner="worker-a",
        )
    reservation = worker.open_reservation_id(job_b.job_id)
    assert reservation is not None
    worker.commit_reservation(
        reservation,
        provider_usd=Decimal("0.05"),
        input_tokens=1,
        output_tokens=1,
        rejected_before_work=False,
        now=start,
        lease_owner="worker-b",
    )
    worker.mark_dispatched(job_a.job_id, now=start, lease_seconds=30, lease_owner="worker-a")
    worker.mark_outcome_unknown(job_a.job_id, "provider_outcome_unconfirmed", now=start, lease_owner="worker-a")
    assert worker.reservation_states(job_a.job_id) == ["uncertain"]
    assert worker.organization_holds("org-a") == Decimal("0.80")
    app_store.set_organization_budget("org-a", Decimal("1.50"), actor_id="operator-1")
    app_store.close()
    worker.close()
