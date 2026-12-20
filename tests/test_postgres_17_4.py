"""Phase 17.4 PostgreSQL foundation. Live serving data is not opened."""

import sqlite3
from pathlib import Path

import pytest

from contractiq.api.keys import hash_api_key
from contractiq.api.store import ServingStore
from contractiq.persistence.live_guard import LiveDataRefused, assert_not_live_path
from contractiq.persistence.migrate_plan import plan_from_sqlite
from contractiq.persistence.pg_docker import DisposablePostgres, PostgresUnavailable, docker_available
from contractiq.persistence.schema import TENANT_TABLES, schema_sql, validate_schema_text

ROOT = Path(__file__).resolve().parents[1]


def test_schema_files_encode_tenant_rls_and_restrictive_deletes() -> None:
    problems = validate_schema_text()
    assert problems == []
    sql = schema_sql()
    for table in TENANT_TABLES:
        assert f"CREATE TABLE {table}" in sql or table == "organizations"
        assert "FORCE ROW LEVEL SECURITY" in sql
    assert "NOBYPASSRLS" in sql
    assert "contractiq_app" in sql
    assert "contractiq_migrator" in sql
    assert "legacy_migrated" in sql
    assert "claim_next_job" in sql
    assert "p_organization" not in sql


def test_live_serving_paths_are_refused(tmp_path: Path) -> None:
    with pytest.raises(LiveDataRefused):
        assert_not_live_path(Path("/tmp/contractiq-demo-14-2/serving/serving.sqlite"))
    with pytest.raises(LiveDataRefused):
        assert_not_live_path(tmp_path / "data" / "serving" / "serving.sqlite")
    allowed = tmp_path / "fixture" / "serving-copy.sqlite"
    allowed.parent.mkdir()
    allowed.write_bytes(b"")
    assert assert_not_live_path(allowed) == allowed.resolve()


def _fixture_serving(tmp_path: Path) -> tuple[Path, Path]:
    serving = tmp_path / "fixture-serving.sqlite"
    documents = tmp_path / "fixture-documents.sqlite"
    store = ServingStore(serving)
    store.create_key("tenant-a", "a")
    store.create_key("tenant-b", "b")
    store.record_document(
        tenant_id="tenant-a",
        document_id="a" * 64,
        filename="a.pdf",
        sha256="a" * 64,
        byte_size=12,
    )
    store.record_document(
        tenant_id="tenant-b",
        document_id="a" * 64,
        filename="b.pdf",
        sha256="a" * 64,
        byte_size=12,
    )
    store.create_job(tenant_id="tenant-a", document_id="a" * 64, requested_model="model")
    connection = sqlite3.connect(documents)
    connection.execute(
        """
        CREATE TABLE documents (
            document_id TEXT PRIMARY KEY,
            sha256 TEXT NOT NULL UNIQUE,
            filename TEXT NOT NULL,
            byte_size INTEGER NOT NULL,
            blob_path TEXT NOT NULL,
            cuad_contract_id TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        "INSERT INTO documents VALUES (?, ?, ?, ?, ?, NULL, ?)",
        ("a" * 64, "a" * 64, "a.pdf", 12, "blobs/a.pdf", "2026-12-19T00:00:00+00:00"),
    )
    connection.commit()
    connection.close()
    return serving, documents


def test_migration_plan_maps_tenants_and_keeps_duplicate_hashes(tmp_path: Path) -> None:
    serving, documents = _fixture_serving(tmp_path)
    plan = plan_from_sqlite(serving_db=serving, documents_db=documents)
    assert plan.blocked is False
    assert {item.organization_id for item in plan.organizations} == {"tenant-a", "tenant-b"}
    assert plan.users_created == 0
    assert all(item.kind == "legacy_migrated" for item in plan.credentials)
    assert all("membership.add" not in item.scopes for item in plan.credentials)
    assert plan.duplicate_hashes_across_organizations == 1
    assert plan.owned_documents == 2
    assert plan.jobs == 1
    assert plan.source_fingerprint


def test_migration_plan_blocks_orphaned_jobs_without_inventing_ownership(tmp_path: Path) -> None:
    serving, documents = _fixture_serving(tmp_path)
    store = ServingStore(serving)
    store.create_job(tenant_id="tenant-a", document_id="b" * 64, requested_model="model")
    plan = plan_from_sqlite(serving_db=serving, documents_db=documents)
    assert plan.blocked is True
    assert any(item.kind == "job" and "no matching owned_documents" in item.detail for item in plan.orphans)


def test_migration_plan_does_not_print_or_require_plaintext_keys(tmp_path: Path) -> None:
    serving, documents = _fixture_serving(tmp_path)
    plan = plan_from_sqlite(serving_db=serving, documents_db=documents)
    blob = " ".join(item.key_hash for item in plan.credentials)
    assert "ciq_" not in blob
    assert all(len(item.key_hash) == 64 for item in plan.credentials)
    assert hash_api_key("unused") not in {item.credential_id for item in plan.credentials}


def test_default_serving_backend_remains_sqlite() -> None:
    """SQLite stays the default. PostgreSQL is an explicit opt-in backend."""
    main = (ROOT / "src" / "contractiq" / "api" / "main.py").read_text(encoding="utf-8")
    worker = (ROOT / "src" / "contractiq" / "api" / "worker.py").read_text(encoding="utf-8")
    store = (ROOT / "src" / "contractiq" / "api" / "store.py").read_text(encoding="utf-8")
    config = (ROOT / "src" / "contractiq" / "config.py").read_text(encoding="utf-8")
    backend = (ROOT / "src" / "contractiq" / "api" / "backend.py").read_text(encoding="utf-8")
    assert "open_serving_store" in main
    assert "open_serving_store" in worker
    assert 'default="sqlite"' in config
    assert 'if backend == "sqlite"' in backend
    assert "postgresql" not in store.lower()
    assert "CREATE TABLE IF NOT EXISTS api_keys" in store


def _seed_two_organizations(pg: DisposablePostgres) -> None:
    pg.execute(
        """
        INSERT INTO organizations (id, name, status, created_at, updated_at) VALUES
            ('org-a', 'A', 'active', NOW(), NOW()),
            ('org-b', 'B', 'active', NOW(), NOW());
        INSERT INTO blob_objects (organization_id, sha256, byte_size, storage_key, created_at) VALUES
            ('org-a', 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 12, 'org/org-a/sha256/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', NOW()),
            ('org-b', 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', 12, 'org/org-b/sha256/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', NOW());
        INSERT INTO owned_documents (organization_id, document_id, blob_sha256, filename, byte_size, created_at) VALUES
            ('org-a', 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
             'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 'a.pdf', 12, NOW()),
            ('org-b', 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',
             'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', 'b.pdf', 12, NOW());
        INSERT INTO jobs (
            job_id, organization_id, document_id, requested_model, status, provider_dispatched, created_at, updated_at
        ) VALUES
            ('job-a', 'org-a', 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 'model', 'queued', FALSE, NOW(), NOW()),
            ('job-b', 'org-b', 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', 'model', 'queued', FALSE, NOW(), NOW());
        INSERT INTO job_results (
            job_id, organization_id, prompt_sha1, schema_version, parser_name, parser_version,
            requested_model, fields_json, issues_json
        ) VALUES
            ('job-a', 'org-a', 'p', '1', 'parser', '1', 'model', '[]', '[]'),
            ('job-b', 'org-b', 'p', '1', 'parser', '1', 'model', '[]', '[]');
        """
    )


@pytest.fixture(scope="module")
def postgres():
    if not docker_available():
        pytest.skip("Docker is unavailable, so PostgreSQL integration tests were not run")
    pg = DisposablePostgres()
    try:
        pg.start()
        pg.apply_schema()
        _seed_two_organizations(pg)
    except PostgresUnavailable as exc:
        pg.stop()
        pytest.skip(f"PostgreSQL integration tests were not run: {exc}")
    except Exception:
        pg.stop()
        raise
    yield pg
    pg.stop()


def test_rls_missing_context_fails_closed(postgres: DisposablePostgres) -> None:
    count = postgres.execute_as_app("SELECT COUNT(*) FROM owned_documents;")
    assert count == "0"
    jobs = postgres.execute_as_app("SELECT COUNT(*) FROM jobs;")
    assert jobs == "0"


def test_rls_isolates_organizations_and_does_not_leak_after_commit(postgres: DisposablePostgres) -> None:
    visible = postgres.execute_as_app(
        """
        BEGIN;
        SELECT set_config('app.organization_id', 'org-a', true);
        SELECT document_id FROM owned_documents ORDER BY document_id;
        COMMIT;
        """
    )
    assert "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" in visible
    assert "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb" not in visible
    leaked = postgres.execute_as_app("SELECT COUNT(*) FROM owned_documents;")
    assert leaked == "0"
    foreign = postgres.execute_as_app(
        """
        BEGIN;
        SELECT set_config('app.organization_id', 'org-a', true);
        SELECT COUNT(*) FROM jobs WHERE job_id = 'job-b';
        COMMIT;
        """
    )
    assert foreign.splitlines()[-1] == "0"


def test_rls_rejects_cross_organization_writes(postgres: DisposablePostgres) -> None:
    with pytest.raises(RuntimeError):
        postgres.execute_as_app(
            """
            BEGIN;
            SELECT set_config('app.organization_id', 'org-a', true);
            INSERT INTO owned_documents (
                organization_id, document_id, blob_sha256, filename, byte_size, created_at
            ) VALUES (
                'org-b', 'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc',
                'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 'x.pdf', 12, NOW()
            );
            COMMIT;
            """
        )


def test_composite_foreign_key_blocks_cross_organization_jobs(postgres: DisposablePostgres) -> None:
    with pytest.raises(RuntimeError):
        postgres.execute(
            """
            INSERT INTO jobs (
                job_id, organization_id, document_id, requested_model, status,
                provider_dispatched, created_at, updated_at
            ) VALUES (
                'job-cross', 'org-a',
                'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',
                'model', 'queued', FALSE, NOW(), NOW()
            );
            """
        )


def test_worker_claim_returns_stored_organization_and_results_stay_isolated(postgres: DisposablePostgres) -> None:
    claimed = postgres.execute_as_worker("SELECT job_id || ',' || organization_id FROM claim_next_job('worker-1', 30, NOW());")
    assert claimed in {"job-a,org-a", "job-b,org-b"}
    job_id, organization_id = claimed.split(",", 1)
    hidden = postgres.execute_as_worker("SELECT COUNT(*) FROM job_results;")
    assert hidden == "0"
    visible = postgres.execute_as_worker(
        f"""
        BEGIN;
        SELECT set_config('app.organization_id', '{organization_id}', true);
        SELECT job_id FROM job_results;
        COMMIT;
        """
    )
    assert job_id in visible
    other = "job-b" if job_id == "job-a" else "job-a"
    assert other not in visible


def test_app_role_cannot_bypass_rls(postgres: DisposablePostgres) -> None:
    row = postgres.execute(
        "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'contractiq_app';"
    )
    assert row == "f|f"
