"""Phase 17.6 worker fencing, crash recovery, and operational tooling."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from contractiq.api.backend import open_serving_store, require_backend
from contractiq.api.errors import ApiError
from contractiq.api.pg_store import PostgresServingStore
from contractiq.api.store import ServingStore
from contractiq.config import PRIMARY_MODEL_ID, Settings
from contractiq.ops.backup import BackupError, backup_postgres, restore_postgres
from contractiq.ops.health import diagnose_postgres
from contractiq.persistence.live_guard import LiveDataRefused, assert_not_live_path
from contractiq.persistence.pg_docker import DisposablePostgres, PostgresUnavailable, docker_available

START = datetime(2026, 12, 19, tzinfo=UTC)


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
    worker = PostgresServingStore(pg.dsn("contractiq_worker"), role="worker")
    operator = PostgresServingStore(pg.dsn("contractiq_operator"), role="operator")
    app_store.set_platform_budget(Decimal("2"))
    app_store.ensure_organization("org-a", cap_usd=Decimal("1"))
    app_store.record_document(
        tenant_id="org-a",
        document_id="a" * 64,
        filename="a.pdf",
        sha256="a" * 64,
        byte_size=12,
    )
    return app_store, worker, operator


def _claimed_job(worker: PostgresServingStore, app_store: PostgresServingStore, owner: str, *, lease_seconds: int = 5):
    job = app_store.create_job(tenant_id="org-a", document_id="a" * 64, requested_model=PRIMARY_MODEL_ID)
    claimed = worker.claim_next(owner, now=START, lease_seconds=lease_seconds)
    assert claimed is not None and claimed.job_id == job.job_id
    worker.try_reserve(
        job_id=job.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("2"),
        now=START,
        lease_owner=owner,
    )
    return job


def test_stale_worker_cannot_mutate_after_reclaim(postgres: DisposablePostgres) -> None:
    app_store, worker, _operator = _stores(postgres)
    job = _claimed_job(worker, app_store, "worker-a")
    worker.recover(now=START + timedelta(seconds=6))
    reclaimed = worker.claim_next("worker-b", now=START + timedelta(seconds=6), lease_seconds=30)
    assert reclaimed is not None and reclaimed.job_id == job.job_id
    worker.try_reserve(
        job_id=job.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("2"),
        now=START + timedelta(seconds=6),
        lease_owner="worker-b",
    )
    stale = START + timedelta(seconds=6)
    for action in (
        lambda: worker.mark_dispatched(job.job_id, now=stale, lease_seconds=30, lease_owner="worker-a"),
        lambda: worker.save_provider_response(
            request_id="stale",
            job_id=job.job_id,
            reservation_id=worker.open_reservation_id(job.job_id),
            generation_id="gen-stale",
            actual_model="model",
            provider="Fake",
            input_tokens=1,
            output_tokens=1,
            provider_usd=Decimal("0.01"),
            content="{}",
            document_sha256="a" * 64,
            now=stale,
            lease_owner="worker-a",
        ),
        lambda: worker.complete_job(job.job_id, {"job_id": job.job_id}, now=stale, lease_owner="worker-a"),
        lambda: worker.fail_job(job.job_id, "unexpected", now=stale, lease_owner="worker-a"),
        lambda: worker.try_reserve(
            job_id=job.job_id,
            estimated_usd=Decimal("0.01"),
            reserved_usd=Decimal("0.02"),
            cap_usd=Decimal("2"),
            now=stale,
            lease_owner="worker-a",
        ),
        lambda: worker.commit_reservation(
            worker.open_reservation_id(job.job_id),
            provider_usd=Decimal("0.01"),
            input_tokens=1,
            output_tokens=1,
            rejected_before_work=False,
            now=stale,
            lease_owner="worker-a",
        ),
    ):
        with pytest.raises(ApiError) as lost:
            action()
        assert lost.value.code == "lease_lost"
    worker.mark_dispatched(job.job_id, now=stale, lease_seconds=30, lease_owner="worker-b")
    reservation = worker.open_reservation_id(job.job_id)
    assert reservation is not None
    worker.save_provider_response(
        request_id="fresh",
        job_id=job.job_id,
        reservation_id=reservation,
        generation_id="gen-fresh",
        actual_model="model",
        provider="Fake",
        input_tokens=1,
        output_tokens=1,
        provider_usd=Decimal("0.01"),
        content="{}",
        document_sha256="a" * 64,
        now=stale,
        lease_owner="worker-b",
    )
    worker.commit_reservation(
        reservation,
        provider_usd=Decimal("0.01"),
        input_tokens=1,
        output_tokens=1,
        rejected_before_work=False,
        now=stale,
        lease_owner="worker-b",
    )
    worker.complete_job(
        job.job_id,
        {
            "job_id": job.job_id,
            "prompt_sha1": "p",
            "schema_version": "1.0.0",
            "parser_name": "parser",
            "parser_version": "1",
            "requested_model": PRIMARY_MODEL_ID,
            "actual_model": "model",
            "generation_id": "gen-fresh",
            "input_tokens": 1,
            "output_tokens": 1,
            "estimated_usd": "0.01",
            "provider_usd": "0.01",
            "debited_usd": "0.01",
            "fields_json": "[]",
            "issues_json": "[]",
        },
        now=stale,
        lease_owner="worker-b",
    )
    finished = worker.job(job.job_id)
    assert finished is not None and finished.status == "completed"
    app_store.close()
    worker.close()


def test_crash_before_dispatch_requeues_and_releases(postgres: DisposablePostgres) -> None:
    app_store, worker, _operator = _stores(postgres)
    job = _claimed_job(worker, app_store, "worker-a")
    actions = worker.recover(now=START + timedelta(seconds=6))
    assert any(item.endswith("requeued") for item in actions)
    current = worker.job(job.job_id)
    assert current is not None
    assert current.status == "queued"
    assert current.provider_dispatched is False
    assert worker.reservation_states(job.job_id) == ["released"]
    app_store.close()
    worker.close()


def test_crash_after_dispatch_holds_uncertain_and_does_not_requeue(postgres: DisposablePostgres) -> None:
    app_store, worker, _operator = _stores(postgres)
    job = _claimed_job(worker, app_store, "worker-a")
    worker.mark_dispatched(job.job_id, now=START, lease_seconds=5, lease_owner="worker-a")
    worker.recover(now=START + timedelta(seconds=6))
    current = worker.job(job.job_id)
    assert current is not None
    assert current.status == "outcome_unknown"
    assert worker.reservation_states(job.job_id) == ["uncertain"]
    assert worker.claim_next("worker-b", now=START + timedelta(seconds=7), lease_seconds=5) is None
    app_store.close()
    worker.close()


def test_response_lost_before_persistence_stays_uncertain(postgres: DisposablePostgres) -> None:
    app_store, worker, _operator = _stores(postgres)
    job = _claimed_job(worker, app_store, "worker-a")
    worker.mark_dispatched(job.job_id, now=START, lease_seconds=5, lease_owner="worker-a")
    worker.recover(now=START + timedelta(seconds=6))
    assert worker.has_provider_response(job.job_id) is False
    assert worker.job(job.job_id).status == "outcome_unknown"
    app_store.close()
    worker.close()


def test_duplicate_and_concurrent_recovery_are_idempotent(postgres: DisposablePostgres) -> None:
    app_store, worker, operator = _stores(postgres)
    job = _claimed_job(worker, app_store, "worker-a")
    first = worker.recover(now=START + timedelta(seconds=6))
    second = worker.recover(now=START + timedelta(seconds=6))
    assert first
    assert second == []

    app_store.record_document(
        tenant_id="org-a",
        document_id="b" * 64,
        filename="b.pdf",
        sha256="b" * 64,
        byte_size=12,
    )
    other = app_store.create_job(tenant_id="org-a", document_id="b" * 64, requested_model=PRIMARY_MODEL_ID)
    reclaimed = worker.claim_next("worker-a", now=START + timedelta(seconds=6), lease_seconds=30)
    assert reclaimed is not None and reclaimed.job_id == job.job_id
    claimed_other = worker.claim_next("worker-a", now=START, lease_seconds=5)
    assert claimed_other is not None and claimed_other.job_id == other.job_id
    worker.try_reserve(
        job_id=other.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("2"),
        now=START,
        lease_owner="worker-a",
    )

    def _recover(_label: str) -> list[str]:
        helper = PostgresServingStore(postgres.dsn("contractiq_worker"), role="worker")
        try:
            return helper.recover(now=START + timedelta(seconds=6))
        finally:
            helper.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(_recover, ("one", "two")))
    recovered = [item for batch in outcomes for item in batch]
    assert recovered.count(f"{other.job_id} requeued") == 1
    current = worker.job(other.job_id)
    assert current is not None and current.status == "queued"
    operator.close()
    app_store.close()
    worker.close()


def test_expired_lease_blocks_completion_during_long_processing(postgres: DisposablePostgres) -> None:
    app_store, worker, _operator = _stores(postgres)
    job = _claimed_job(worker, app_store, "worker-a", lease_seconds=5)
    with pytest.raises(ApiError) as lost:
        worker.complete_job(
            job.job_id,
            {"job_id": job.job_id},
            now=START + timedelta(seconds=6),
            lease_owner="worker-a",
        )
    assert lost.value.code == "lease_lost"
    with pytest.raises(ApiError) as missing:
        worker.renew_lease("missing", lease_owner="worker-a", now=START, lease_seconds=5)
    assert missing.value.code == "not_found"
    app_store.close()
    worker.close()


def test_postgres_backup_restore_and_backend_health(postgres: DisposablePostgres, tmp_path: Path) -> None:
    app_store, worker, operator = _stores(postgres)
    job = app_store.create_job(tenant_id="org-a", document_id="a" * 64, requested_model=PRIMARY_MODEL_ID)
    blobs = tmp_path / "blobs"
    blobs.mkdir()
    backup = tmp_path / "pg-backup"
    backup_postgres(
        backup,
        dump_sql=postgres.dump_sql(),
        blob_dir=blobs,
        dsn_label="disposable",
    )
    manifest = (backup / "manifest.json").read_text(encoding="utf-8")
    assert '"backend": "postgres"' in manifest
    assert '"pitr": false' in manifest
    restored_blobs = tmp_path / "restored-blobs"
    postgres.restore_sql((backup / "contractiq.sql").read_text(encoding="utf-8"))
    restore_postgres(
        backup,
        apply_sql=lambda _sql: None,
        blob_dir=restored_blobs,
        confirm_target="disposable-restore",
        expected_target="disposable-restore",
    )
    restored = PostgresServingStore(postgres.dsn("contractiq_app"), role="app")
    found = restored.job_for("org-a", job.job_id)
    assert found is not None and found.document_id == "a" * 64
    settings = Settings(
        _env_file=None,
        openrouter_api_key="",
        data_dir=tmp_path,
        database_backend="postgres",
        database_url=postgres.dsn("contractiq_operator"),
        serving_budget_usd=Decimal("2"),
    )
    report = diagnose_postgres(
        tmp_path,
        settings=settings,
        budget_usd="2",
        min_free_bytes=1,
    )
    assert report["backend"] == "postgres"
    assert report["database"] == "ok"
    with pytest.raises(BackupError, match="confirmation"):
        restore_postgres(
            backup,
            apply_sql=lambda _sql: None,
            blob_dir=restored_blobs,
            confirm_target="wrong",
            expected_target="disposable-restore",
        )
    restored.close()
    app_store.close()
    worker.close()
    operator.close()


def test_postgres_backend_does_not_fall_back_to_sqlite(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        openrouter_api_key="",
        data_dir=tmp_path,
        database_backend="postgres",
        database_url="",
    )
    with pytest.raises(RuntimeError, match="CONTRACTIQ_DATABASE_URL"):
        require_backend(settings)
    with pytest.raises(RuntimeError, match="CONTRACTIQ_DATABASE_URL"):
        open_serving_store(settings, role="operator")
    sqlite = Settings(_env_file=None, openrouter_api_key="", data_dir=tmp_path)
    store = open_serving_store(sqlite)
    assert isinstance(store, ServingStore)


def test_live_demo_paths_remain_refused_for_backup(tmp_path: Path) -> None:
    from contractiq.ops.backup import backup_serving

    with pytest.raises(LiveDataRefused):
        assert_not_live_path(tmp_path / "data" / "serving" / "serving.sqlite")
    live = Path(__file__).resolve().parents[1] / "data" / "serving"
    with pytest.raises(BackupError, match="live serving"):
        backup_serving(live, tmp_path / "should-not-write")
    with pytest.raises(BackupError, match="live serving"):
        backup_serving(tmp_path / "fixture-serving", live / "backups" / "copy")
