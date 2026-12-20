"""Security, recovery, and backup checks. No network and no model provider."""

import hashlib
import json
import os
import sqlite3
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from contractiq.api.errors import ApiError
from contractiq.api.executor import reconcile_job
from contractiq.api.main import create_app
from contractiq.api.store import ServingStore
from contractiq.api.worker import run_once
from contractiq.catalog.fields import load_catalog
from contractiq.config import PRIMARY_MODEL_ID, Settings
from contractiq.cost import estimate_cost
from contractiq.extraction.budget import Reservation, settle_reservation
from contractiq.ingestion.store import DocumentRepository, safe_pdf_filename
from contractiq.ops.backup import BackupError, backup_serving, restore_serving
from contractiq.parsing.document import assemble_document

SENTINEL = "UNIQUE_CONTRACT_SENTINEL_991"
PDF = b"%PDF-1.4\n%"


class FakeParser:
    def parse(self, path: Path):
        del path
        return assemble_document("pypdfium2", "5.15.2", ["Governed by Delaware."])


class FakeModel:
    def __init__(self) -> None:
        self.calls = 0

    def complete(self, **kwargs):
        del kwargs
        self.calls += 1
        raise AssertionError("provider was called")


def _settings(tmp_path: Path, **overrides) -> Settings:
    values = {
        "openrouter_api_key": "",
        "data_dir": tmp_path,
        "serving_budget_usd": Decimal("2"),
        "upload_max_bytes": 64,
    }
    values.update(overrides)
    return Settings(**values)


def _layout(tmp_path: Path):
    root = tmp_path / "serving"
    root.mkdir()
    store = ServingStore(root / "serving.sqlite")
    documents = DocumentRepository(root / "documents.sqlite", root / "blobs")
    settings = _settings(tmp_path)
    app = create_app(settings, store=store, documents=documents)
    _key_id, key = store.create_key("tenant-a", "a")
    _other_id, other = store.create_key("tenant-b", "b")
    return settings, store, documents, app, key, other


def _absent() -> str:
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
    return json.dumps({"fields": fields})


def _uncertain(store: ServingStore, document_id: str, *, tenant: str = "tenant-a") -> str:
    start = datetime(2026, 12, 13, tzinfo=UTC)
    job = store.create_job(tenant_id=tenant, document_id=document_id, requested_model=PRIMARY_MODEL_ID)
    store.claim_next("worker", now=start, lease_seconds=5)
    store.try_reserve(
        job_id=job.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("2"),
        now=start,
        lease_owner="worker",
    )
    store.mark_dispatched(job.job_id, now=start, lease_seconds=5, lease_owner="worker")
    return job.job_id


def test_invalid_and_revoked_keys_and_cross_tenant_reads(tmp_path: Path) -> None:
    _settings_obj, store, _documents, app, key, other = _layout(tmp_path)
    client = TestClient(app)
    uploaded = client.post(
        "/api/v1/documents",
        headers={"X-API-Key": key},
        files={"file": ("contract.pdf", PDF, "application/pdf")},
    )
    assert uploaded.status_code == 201
    document_id = uploaded.json()["document_id"]
    created = client.post(
        f"/api/v1/documents/{document_id}/extractions",
        headers={"X-API-Key": key},
        json={"model": PRIMARY_MODEL_ID},
    )
    assert created.status_code == 202
    job_id = created.json()["extraction_id"]

    missing = client.get(f"/api/v1/documents/{document_id}")
    assert missing.status_code == 401 and missing.json()["error"]["code"] == "unauthorized"
    wrong = client.get(f"/api/v1/documents/{document_id}", headers={"X-API-Key": "ciq_not-a-real-key"})
    assert wrong.status_code == 401 and "ciq_not-a-real-key" not in wrong.text
    foreign_doc = client.get(f"/api/v1/documents/{document_id}", headers={"X-API-Key": other})
    foreign_job = client.get(f"/api/v1/extractions/{job_id}", headers={"X-API-Key": other})
    foreign_result = client.get(f"/api/v1/extractions/{job_id}/result", headers={"X-API-Key": other})
    assert foreign_doc.status_code == foreign_job.status_code == foreign_result.status_code == 404
    assert document_id not in foreign_doc.text

    key_id = store.authenticate(key).key_id
    store.revoke_key(key_id)
    revoked = client.get(f"/api/v1/extractions/{job_id}/result", headers={"X-API-Key": key})
    assert revoked.status_code == 401 and revoked.json()["error"]["code"] == "revoked"
    assert key not in revoked.text


def test_api_has_no_admin_routes_and_hides_docs(tmp_path: Path) -> None:
    _settings_obj, _store, _documents, app, key, _other = _layout(tmp_path)
    client = TestClient(app)
    for path in ("/docs", "/redoc", "/openapi.json", "/api/v1/admin/reconcile", "/api/v1/keys"):
        assert client.get(path).status_code == 404
        posted = client.post(path, headers={"X-API-Key": key})
        assert posted.status_code == 404


def test_path_traversal_oversized_and_malformed_uploads(tmp_path: Path) -> None:
    _settings_obj, _store, documents, app, key, _other = _layout(tmp_path)
    client = TestClient(app)
    outside = tmp_path / "outside.txt"
    outside.write_text("SECRET")
    with pytest.raises(ValueError, match="unsafe"):
        safe_pdf_filename("bad\x00.pdf")
    for name in ("../outside.txt", "..", "/tmp/outside.pdf", "a\\b.pdf", "nested/contract.pdf"):
        response = client.post(
            "/api/v1/documents",
            headers={"X-API-Key": key},
            files={"file": (name, PDF, "application/pdf")},
        )
        assert response.status_code == 400, name
        assert "SECRET" not in response.text
    assert outside.read_text() == "SECRET"
    large = client.post(
        "/api/v1/documents",
        headers={"X-API-Key": key},
        files={"file": ("big.pdf", b"%PDF-1.4\n" + b"x" * 80, "application/pdf")},
    )
    assert large.status_code == 413
    malformed = client.post(
        "/api/v1/documents",
        headers={"X-API-Key": key},
        files={"file": ("notes.pdf", b"this is not a pdf", "application/pdf")},
    )
    assert malformed.status_code == 400
    assert list(documents.blob_dir.glob("*.pdf")) == []


def test_symlink_destinations_are_not_followed(tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("SECRET")
    blobs = tmp_path / "blobs"
    repository = DocumentRepository(tmp_path / "documents.sqlite", blobs)
    digest = hashlib.sha256(PDF).hexdigest()
    (blobs / f"{digest}.pdf").symlink_to(outside)
    source = tmp_path / "contract.pdf"
    source.write_bytes(PDF)
    with pytest.raises(ValueError, match="symlink"):
        repository.add_pdf(source)
    assert outside.read_text() == "SECRET"
    repository.close()

    blobs2 = tmp_path / "blobs2"
    repository2 = DocumentRepository(tmp_path / "documents2.sqlite", blobs2)
    partial = blobs2 / f".{digest}.pdf.partial"
    partial.symlink_to(outside)
    with pytest.raises(ValueError, match="symlink"):
        repository2.add_pdf(source)
    assert outside.read_text() == "SECRET"
    repository2.close()


def test_stored_blob_path_outside_the_directory_is_refused(tmp_path: Path) -> None:
    settings, store, documents, _app, _key, _other = _layout(tmp_path)
    source = tmp_path / "contract.pdf"
    source.write_bytes(PDF)
    stored = documents.add_pdf(source)
    store.record_document(
        tenant_id="tenant-a",
        document_id=stored.document_id,
        filename=stored.filename,
        sha256=stored.sha256,
        byte_size=stored.byte_size,
    )
    outside = tmp_path / "secret.pdf"
    outside.write_bytes(PDF)
    documents._conn.execute("UPDATE documents SET blob_path = ?", (str(outside),))
    job_id = store.create_job(tenant_id="tenant-a", document_id=stored.document_id, requested_model=PRIMARY_MODEL_ID)
    model = FakeModel()
    finished = run_once(store=store, documents=documents, settings=settings, model=model, parser=FakeParser())
    assert finished is not None and finished.job_id == job_id.job_id
    assert store.job(job_id.job_id).status == "failed"
    assert store.job(job_id.job_id).error_code == "storage_rejected"
    assert model.calls == 0
    with pytest.raises(ValueError, match="escaped"):
        documents.contained_blob(str(outside))


def test_database_rejects_a_reservation_for_a_missing_job(tmp_path: Path) -> None:
    _settings_obj, store, _documents, _app, _key, _other = _layout(tmp_path)
    with pytest.raises(sqlite3.IntegrityError):
        with store._tx() as connection:
            connection.execute(
                """
                INSERT INTO budget_reservations (
                    reservation_id, job_id, estimated_usd, reserved_usd, provider_usd,
                    debited_usd, state, note, created_at, updated_at
                ) VALUES ('r', 'missing-job', '0.01', '0.02', NULL, NULL, 'reserved', NULL, 't', 't')
                """
            )


def test_secret_text_is_not_returned_from_an_internal_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings = _settings(tmp_path)
    store = ServingStore(tmp_path / "serving.sqlite")

    class Exploding:
        def __init__(self) -> None:
            self.blob_dir = tmp_path / "blobs"
            self.blob_dir.mkdir()

        def add_pdf(self, source: Path):
            del source
            raise RuntimeError("sk-or-secret Bearer ciq_livekey " + SENTINEL)

    app = create_app(settings, store=store, documents=Exploding())  # type: ignore[arg-type]
    _key_id, key = store.create_key("tenant-a", "local")
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post(
        "/api/v1/documents",
        headers={"X-API-Key": key},
        files={"file": ("contract.pdf", PDF, "application/pdf")},
    )
    captured = capsys.readouterr().out
    assert response.status_code == 500
    for secret in ("sk-or-secret", "ciq_livekey", SENTINEL, key):
        assert secret not in response.text
        assert secret not in captured


def test_reconciliation_rejects_the_wrong_generation_job_and_a_second_pass(tmp_path: Path) -> None:
    settings, store, documents, _app, _key, _other = _layout(tmp_path)
    source = tmp_path / "contract.pdf"
    source.write_bytes(PDF)
    stored = documents.add_pdf(source)
    store.record_document(
        tenant_id="tenant-a",
        document_id=stored.document_id,
        filename=stored.filename,
        sha256=stored.sha256,
        byte_size=stored.byte_size,
    )
    job_id = _uncertain(store, stored.document_id)
    other = _uncertain(store, "d" * 64)
    store.save_provider_response(
        request_id="req-1",
        job_id=job_id,
        reservation_id=store.open_reservation_id(job_id),
        generation_id="gen-stored",
        actual_model="openai/gpt-test-snapshot",
        provider="TestProvider",
        input_tokens=4,
        output_tokens=2,
        provider_usd=Decimal("0.01"),
        content=_absent(),
        document_sha256=stored.document_id,
        now=datetime(2026, 12, 13, tzinfo=UTC),
        lease_owner="worker",
    )
    store.mark_outcome_unknown(job_id, "response_not_finalized", now=datetime(2026, 12, 13, tzinfo=UTC), lease_owner="worker")
    holds = store.holds()
    with pytest.raises(ApiError, match="generation id"):
        reconcile_job(
            job_id,
            store=store,
            documents=documents,
            settings=settings,
            parser=FakeParser(),
            expected_generation_id="gen-other",
        )
    assert store.holds() == holds
    assert store.job(job_id).status == "outcome_unknown"

    connection = sqlite3.connect(store.path)
    connection.execute(
        "UPDATE provider_responses SET job_id = ? WHERE job_id = ?",
        (other, job_id),
    )
    connection.commit()
    connection.close()
    store.mark_outcome_unknown(other, "response_not_finalized", now=datetime(2026, 12, 13, tzinfo=UTC), lease_owner="worker")
    with pytest.raises(ApiError, match="no stored response"):
        reconcile_job(other, store=store, documents=documents, settings=settings, parser=FakeParser())
    assert store.job(other).status == "outcome_unknown"

    connection = sqlite3.connect(store.path)
    connection.execute("UPDATE provider_responses SET job_id = ? WHERE job_id = ?", (job_id, other))
    connection.commit()
    connection.close()
    reconcile_job(
        job_id,
        store=store,
        documents=documents,
        settings=settings,
        parser=FakeParser(),
        expected_generation_id="gen-stored",
    )
    assert store.job(job_id).status == "completed"
    with pytest.raises(ApiError, match="uncertain"):
        reconcile_job(
            job_id,
            store=store,
            documents=documents,
            settings=settings,
            parser=FakeParser(),
            expected_generation_id="gen-stored",
        )
    assert store.reservation_states(job_id) == ["committed"]


def test_malformed_response_does_not_complete_or_leak(tmp_path: Path) -> None:
    settings, store, documents, _app, _key, _other = _layout(tmp_path)
    source = tmp_path / "contract.pdf"
    source.write_bytes(PDF)
    stored = documents.add_pdf(source)
    store.record_document(
        tenant_id="tenant-a",
        document_id=stored.document_id,
        filename=stored.filename,
        sha256=stored.sha256,
        byte_size=stored.byte_size,
    )
    job_id = _uncertain(store, stored.document_id)
    store.save_provider_response(
        request_id="req-bad",
        job_id=job_id,
        reservation_id=store.open_reservation_id(job_id),
        generation_id="gen-bad",
        actual_model=None,
        provider=None,
        input_tokens=1,
        output_tokens=1,
        provider_usd=Decimal("0.01"),
        content="not-json " + SENTINEL,
        document_sha256=stored.document_id,
        now=datetime(2026, 12, 13, tzinfo=UTC),
        lease_owner="worker",
    )
    store.mark_outcome_unknown(job_id, "response_not_finalized", now=datetime(2026, 12, 13, tzinfo=UTC), lease_owner="worker")
    with pytest.raises(ApiError, match="assembled") as caught:
        reconcile_job(job_id, store=store, documents=documents, settings=settings, parser=FakeParser())
    assert SENTINEL not in str(caught.value)
    assert store.job(job_id).status == "outcome_unknown"
    assert store.reservation_states(job_id) == ["uncertain"]


def test_missing_cost_debits_the_reserve_and_a_second_commit_is_refused(tmp_path: Path) -> None:
    _settings_obj, store, _documents, _app, _key, _other = _layout(tmp_path)
    estimate = estimate_cost(PRIMARY_MODEL_ID, 10, 10)
    reservation = Reservation(estimate=estimate, reserved_usd=estimate.estimated_usd * 2, token="local")
    debited, note = settle_reservation(
        reservation,
        provider_usd=None,
        input_tokens=10,
        output_tokens=4,
        rejected_before_work=False,
    )
    assert debited == reservation.reserved_usd
    assert "omitted" in note
    job = store.create_job(tenant_id="tenant-a", document_id="a" * 64, requested_model=PRIMARY_MODEL_ID)
    start = datetime(2026, 12, 13, tzinfo=UTC)
    store.claim_next("worker", now=start, lease_seconds=30)
    reservation_id = store.try_reserve(
        job_id=job.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("2"),
        now=start,
        lease_owner="worker",
    )
    store.commit_reservation(
        reservation_id,
        provider_usd=None,
        input_tokens=3,
        output_tokens=1,
        rejected_before_work=False,
        now=start,
        lease_owner="worker",
    )
    assert store.holds() == Decimal("0.02")
    with pytest.raises(RuntimeError, match="already committed"):
        store.commit_reservation(
            reservation_id,
            provider_usd=Decimal("0.01"),
            input_tokens=3,
            output_tokens=1,
            rejected_before_work=False,
            now=start,
            lease_owner="worker",
        )
    assert store.holds() == Decimal("0.02")
    with pytest.raises(ApiError, match="reservation"):
        store.save_provider_response(
            request_id="cross",
            job_id=store.create_job(tenant_id="tenant-a", document_id="b" * 64, requested_model=PRIMARY_MODEL_ID).job_id,
            reservation_id=reservation_id,
            generation_id="gen-cross",
            actual_model=None,
            provider=None,
            input_tokens=1,
            output_tokens=1,
            provider_usd=None,
            content="{}",
        )


def test_expired_dispatched_job_stays_uncertain_and_is_not_claimed(tmp_path: Path) -> None:
    _settings_obj, store, _documents, _app, _key, _other = _layout(tmp_path)
    start = datetime(2026, 12, 13, tzinfo=UTC)
    job_id = _uncertain(store, "c" * 64)
    store.recover(now=start + timedelta(seconds=6))
    row = store.job(job_id)
    assert row.status == "outcome_unknown"
    assert row.error_code == "provider_outcome_unconfirmed"
    assert store.reservation_states(job_id) == ["uncertain"]
    assert store.holds() == Decimal("0.02")
    assert store.claim_next("other", now=start + timedelta(seconds=7), lease_seconds=5) is None


def test_backup_and_restore_preserve_bytes_and_jobs(tmp_path: Path) -> None:
    _settings_obj, store, documents, _app, _key, _other = _layout(tmp_path)
    source = tmp_path / "contract.pdf"
    source.write_bytes(PDF)
    stored = documents.add_pdf(source)
    job = store.create_job(tenant_id="tenant-a", document_id=stored.document_id, requested_model=PRIMARY_MODEL_ID)
    backup = tmp_path / "backup"
    backup_serving(tmp_path / "serving", backup)
    restored = tmp_path / "restored"
    restore_serving(backup, restored)
    restored_blob = restored / "blobs" / f"{stored.sha256}.pdf"
    assert restored_blob.read_bytes() == PDF
    assert hashlib.sha256(restored_blob.read_bytes()).hexdigest() == stored.sha256
    restored_store = ServingStore(restored / "serving.sqlite")
    assert restored_store.job(job.job_id).document_id == stored.document_id
    mode = os.stat(documents.blob_dir / f"{stored.sha256}.pdf").st_mode & 0o777
    assert mode == 0o600
    with pytest.raises(BackupError, match="already exists"):
        backup_serving(tmp_path / "serving", backup)
