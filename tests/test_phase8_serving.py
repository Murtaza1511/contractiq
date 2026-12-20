"""Serving API, tenant isolation, durable jobs, and the budget ledger. No network."""

import json
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from contractiq.api.admin import main as admin_main
from contractiq.api.executor import reconcile_job
from contractiq.api.budget_ledger import LedgerBudget
from contractiq.api.lifecycle import InvalidTransition, assert_transition
from contractiq.api.main import create_app
from contractiq.api.store import ServingStore
from contractiq.api.worker import main as worker_main
from contractiq.api.worker import run_once
from contractiq.catalog.fields import load_catalog
from contractiq.config import PRIMARY_MODEL_ID, SCHEMA_VERSION, Settings
from contractiq.extraction.errors import BudgetExhausted
from contractiq.extraction.prompt import load_prompt
from contractiq.extraction.provider import Completion
from contractiq.ingestion.store import DocumentRepository
from contractiq.parsing.document import assemble_document

V001_SHA1 = "d4383e7256986c65d8e7a6ab9e2406ee1755b113"
SENTINEL = "UNIQUE_CONTRACT_SENTINEL_991"


class FakeModel:
    def __init__(self, contents: list) -> None:
        self.contents = list(contents)
        self.calls: list[dict] = []

    def complete(self, **kwargs) -> Completion:
        self.calls.append(kwargs)
        item = self.contents.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeParser:
    def parse(self, path: Path):
        del path
        return assemble_document("pypdfium2", "5.15.2", [f"Governed by Delaware. {SENTINEL} " * 5])


def _settings(tmp_path: Path, **overrides) -> Settings:
    values = {
        "openrouter_api_key": "",
        "data_dir": tmp_path,
        "serving_lease_seconds": 60,
        "serving_budget_usd": Decimal("5"),
    }
    values.update(overrides)
    return Settings(**values)


def _world(tmp_path: Path, **overrides):
    settings = _settings(tmp_path, **overrides)
    store = ServingStore(tmp_path / "serving.sqlite")
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    app = create_app(settings, store=store, documents=documents)
    _key_id, key = store.create_key("tenant-a", "local")
    return settings, store, documents, app, key


def _client(app) -> TestClient:
    return TestClient(app)


def _headers(key: str) -> dict[str, str]:
    return {"X-API-Key": key}


def _upload(client: TestClient, key: str, name: str = "contract.pdf", payload: bytes = b"%PDF-1.4\n%"):
    return client.post(
        "/api/v1/documents",
        headers=_headers(key),
        files={"file": (name, payload, "application/pdf")},
    )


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


def _completion(content: str, *, cost: str = "0.01") -> Completion:
    return Completion(
        requested_model=PRIMARY_MODEL_ID,
        actual_model="openai/gpt-test-snapshot",
        generation_id="gen-test",
        provider="TestProvider",
        content=content,
        input_tokens=20,
        output_tokens=10,
        provider_cost_usd=Decimal(cost),
    )


def test_health_is_open_and_ready_checks_storage(tmp_path: Path) -> None:
    _settings_obj, store, documents, app, key = _world(tmp_path)
    del store, key
    client = _client(app)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    ready = client.get("/ready")
    assert ready.status_code == 200
    documents.blob_dir.rmdir()
    documents.blob_dir.write_text("not a directory")
    blocked = client.get("/ready")
    assert blocked.status_code == 503
    assert blocked.json()["error"]["code"] == "not_ready"


def test_authentication_revocation_and_tenant_isolation(tmp_path: Path) -> None:
    _settings_obj, store, _documents, app, key = _world(tmp_path)
    client = _client(app)
    missing = client.post("/api/v1/documents", files={"file": ("a.pdf", b"%PDF-1.4\n%", "application/pdf")})
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "unauthorized"
    created = _upload(client, key)
    assert created.status_code == 201
    document_id = created.json()["document_id"]
    _other_id, other = store.create_key("tenant-b", "other")
    foreign = client.get(f"/api/v1/documents/{document_id}", headers=_headers(other))
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "not_found"
    store.revoke_key(store.authenticate(key).key_id)
    revoked = client.get(f"/api/v1/documents/{document_id}", headers=_headers(key))
    assert revoked.status_code == 401
    assert revoked.json()["error"]["code"] == "revoked"
    database = (tmp_path / "serving.sqlite").read_bytes()
    assert key.encode() not in database
    wal = tmp_path / "serving.sqlite-wal"
    if wal.exists():
        assert key.encode() not in wal.read_bytes()


def test_upload_validation_and_duplicate_ingestion(tmp_path: Path) -> None:
    settings, _store, documents, app, key = _world(tmp_path, upload_max_bytes=32)
    del settings
    client = _client(app)
    empty = _upload(client, key, payload=b"")
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "invalid_pdf"
    notes = _upload(client, key, payload=b"not a pdf")
    assert notes.status_code == 400
    assert notes.json()["error"]["code"] == "invalid_pdf"
    unsafe = _upload(client, key, name="../escape.pdf")
    assert unsafe.status_code == 400
    assert unsafe.json()["error"]["code"] == "unsafe_filename"
    huge = _upload(client, key, payload=b"%PDF-1.4\n" + b"x" * 64)
    assert huge.status_code == 413
    assert huge.json()["error"]["code"] == "payload_too_large"
    first = _upload(client, key)
    assert first.status_code == 201
    second = _upload(client, key)
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert second.json()["document_id"] == first.json()["document_id"]
    assert len(list(documents.blob_dir.glob("*.pdf"))) == 1


def test_extraction_job_result_and_log_redaction(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings, store, documents, app, key = _world(tmp_path)
    client = _client(app)
    uploaded = _upload(client, key)
    document_id = uploaded.json()["document_id"]
    rejected = client.post(
        f"/api/v1/documents/{document_id}/extractions",
        headers=_headers(key),
        json={"model": "other/model"},
    )
    assert rejected.status_code == 400
    assert rejected.json()["error"]["code"] == "model_not_allowed"
    accepted = client.post(
        f"/api/v1/documents/{document_id}/extractions",
        headers=_headers(key),
        json={},
    )
    assert accepted.status_code == 202
    body = accepted.json()
    assert body["status"] == "queued"
    assert body["requested_model"] == PRIMARY_MODEL_ID
    extraction_id = body["extraction_id"]
    early = client.get(f"/api/v1/extractions/{extraction_id}/result", headers=_headers(key))
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "result_not_ready"
    _other_id, other = store.create_key("tenant-b", "other")
    hidden = client.get(f"/api/v1/extractions/{extraction_id}", headers=_headers(other))
    assert hidden.status_code == 404
    model = FakeModel([_completion(_absent())])
    run_once(store=store, documents=documents, settings=settings, model=model, parser=FakeParser(), owner="worker-a")
    assert len(model.calls) == 1
    status = client.get(f"/api/v1/extractions/{extraction_id}", headers=_headers(key))
    assert status.json()["status"] == "completed"
    result = client.get(f"/api/v1/extractions/{extraction_id}/result", headers=_headers(key))
    assert result.status_code == 200
    payload = result.json()
    assert payload["prompt_sha1"] == V001_SHA1
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["parser_name"] == "pypdfium2"
    assert payload["actual_model"] == "openai/gpt-test-snapshot"
    assert payload["generation_id"] == "gen-test"
    assert payload["provider_usd"] == "0.01"
    assert Decimal(payload["debited_usd"]) == Decimal("0.01")
    assert Decimal(payload["estimated_usd"]) > 0
    assert payload["estimated_usd"] != payload["provider_usd"]
    assert all(field["state"] == "absent" for field in payload["fields"])
    assert SENTINEL not in result.text
    rendered = capsys.readouterr().out
    assert SENTINEL not in rendered
    assert key not in rendered
    again = FakeModel([_completion(_absent())])
    assert run_once(store=store, documents=documents, settings=settings, model=again, parser=FakeParser()) is None
    assert again.calls == []


def test_corrupt_pdf_fails_the_job_without_a_model_call(tmp_path: Path) -> None:
    settings, store, documents, app, key = _world(tmp_path)
    client = _client(app)
    document_id = _upload(client, key).json()["document_id"]
    extraction_id = client.post(
        f"/api/v1/documents/{document_id}/extractions",
        headers=_headers(key),
        json={},
    ).json()["extraction_id"]
    model = FakeModel([_completion(_absent())])
    run_once(store=store, documents=documents, settings=settings, model=model, parser=None)
    assert model.calls == []
    status = client.get(f"/api/v1/extractions/{extraction_id}", headers=_headers(key)).json()
    assert status["status"] == "failed"
    assert status["error_code"] == "invalid_pdf"


def test_budget_submission_refusal_and_ledger_accounting(tmp_path: Path) -> None:
    settings, store, _documents, app, key = _world(tmp_path, serving_budget_usd=Decimal("0.0000001"))
    client = _client(app)
    document_id = _upload(client, key).json()["document_id"]
    refused = client.post(
        f"/api/v1/documents/{document_id}/extractions",
        headers=_headers(key),
        json={},
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "budget_exhausted"
    with sqlite3.connect(store.path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0

    room = ServingStore(tmp_path / "ledger.sqlite")
    job = room.create_job(tenant_id="tenant-a", document_id="a" * 64, requested_model=PRIMARY_MODEL_ID)
    ledger = LedgerBudget(
        room,
        job.job_id,
        cap_usd=Decimal("1"),
        safety_multiplier=Decimal("1"),
        output_token_reserve=1,
    )
    first = ledger.reserve(PRIMARY_MODEL_ID, 10)
    tight = LedgerBudget(
        room,
        job.job_id,
        cap_usd=first.reserved_usd,
        safety_multiplier=Decimal("1"),
        output_token_reserve=1,
    )
    # The first reservation already holds the whole cap on `room`. A second job cannot reserve.
    other = room.create_job(tenant_id="tenant-a", document_id="b" * 64, requested_model=PRIMARY_MODEL_ID)
    other_ledger = LedgerBudget(
        room,
        other.job_id,
        cap_usd=first.reserved_usd,
        safety_multiplier=Decimal("1"),
        output_token_reserve=1,
    )
    with pytest.raises(BudgetExhausted):
        other_ledger.reserve(PRIMARY_MODEL_ID, 10)
    reconciliation = ledger.commit(
        first,
        provider_usd=Decimal("-5"),
        input_tokens=10,
        output_tokens=1,
        rejected_before_work=False,
    )
    assert reconciliation.provider_usd == Decimal("-5")
    assert reconciliation.debited_usd == first.reserved_usd
    assert room.holds() == first.reserved_usd
    with pytest.raises(RuntimeError, match="already committed"):
        ledger.commit(first, provider_usd=Decimal("0"), input_tokens=1, output_tokens=1, rejected_before_work=False)
    del tight


def test_concurrent_reservations_cannot_exceed_the_cap(tmp_path: Path) -> None:
    store = ServingStore(tmp_path / "serving.sqlite")
    probe = store.create_job(tenant_id="tenant-a", document_id="c" * 64, requested_model=PRIMARY_MODEL_ID)
    sample = LedgerBudget(
        store,
        probe.job_id,
        cap_usd=Decimal("100"),
        safety_multiplier=Decimal("1"),
        output_token_reserve=1,
    ).reserve(PRIMARY_MODEL_ID, 10)
    store2 = ServingStore(tmp_path / "fresh.sqlite")
    left = store2.create_job(tenant_id="tenant-a", document_id="d" * 64, requested_model=PRIMARY_MODEL_ID)
    right = store2.create_job(tenant_id="tenant-a", document_id="e" * 64, requested_model=PRIMARY_MODEL_ID)
    gate = threading.Barrier(2)
    results: list[str] = []

    def attempt(job_id: str) -> None:
        gate.wait()
        ledger = LedgerBudget(
            store2,
            job_id,
            cap_usd=sample.reserved_usd,
            safety_multiplier=Decimal("1"),
            output_token_reserve=1,
        )
        try:
            ledger.reserve(PRIMARY_MODEL_ID, 10)
        except BudgetExhausted:
            results.append("blocked")
        else:
            results.append("reserved")

    threads = [threading.Thread(target=attempt, args=(job_id,)) for job_id in (left.job_id, right.job_id)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["blocked", "reserved"]
    assert store2.holds() == sample.reserved_usd


def test_lease_recovery_requeues_only_when_the_provider_was_not_contacted(tmp_path: Path) -> None:
    store = ServingStore(tmp_path / "serving.sqlite")
    start = datetime(2026, 12, 13, tzinfo=UTC)
    quiet = store.create_job(tenant_id="tenant-a", document_id="a" * 64, requested_model=PRIMARY_MODEL_ID)
    claimed = store.claim_next("worker", now=start, lease_seconds=10)
    assert claimed is not None and claimed.job_id == quiet.job_id
    store.try_reserve(
        job_id=quiet.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("1"),
        now=start,
        lease_owner="worker",
    )
    store.recover(now=start + timedelta(seconds=11))
    restored = store.job(quiet.job_id)
    assert restored is not None
    assert restored.status == "queued"
    assert restored.provider_dispatched is False
    assert store.reservation_states(quiet.job_id) == ["released"]
    assert store.holds() == 0

    noisy = store.create_job(tenant_id="tenant-a", document_id="b" * 64, requested_model=PRIMARY_MODEL_ID)
    claimed_quiet = store.claim_next("worker", now=start, lease_seconds=10)
    assert claimed_quiet is not None and claimed_quiet.job_id == quiet.job_id
    store.fail_job(quiet.job_id, "invalid_pdf", now=start, lease_owner="worker")
    assert store.claim_next("worker", now=start, lease_seconds=10) is not None
    store.try_reserve(
        job_id=noisy.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("1"),
        now=start,
        lease_owner="worker",
    )
    store.mark_dispatched(noisy.job_id, now=start, lease_seconds=10, lease_owner="worker")
    store.recover(now=start + timedelta(seconds=11))
    uncertain = store.job(noisy.job_id)
    assert uncertain is not None
    assert uncertain.status == "outcome_unknown"
    assert uncertain.error_code == "provider_outcome_unconfirmed"
    assert store.reservation_states(noisy.job_id) == ["uncertain"]
    assert store.holds() == Decimal("0.02")
    with pytest.raises(BudgetExhausted):
        store.try_reserve(
            job_id=store.create_job(tenant_id="tenant-a", document_id="c" * 64, requested_model=PRIMARY_MODEL_ID).job_id,
            estimated_usd=Decimal("0.01"),
            reserved_usd=Decimal("0.02"),
            cap_usd=Decimal("0.02"),
            now=start,
        )


def test_outcome_unknown_is_not_retried_and_can_be_reconciled_locally(tmp_path: Path) -> None:
    settings, store, documents, app, key = _world(tmp_path)
    client = _client(app)
    document_id = _upload(client, key).json()["document_id"]
    extraction_id = client.post(
        f"/api/v1/documents/{document_id}/extractions",
        headers=_headers(key),
        json={},
    ).json()["extraction_id"]
    failing = FakeModel([RuntimeError("SECRET CONTRACT TEXT")])
    with pytest.raises(RuntimeError):
        run_once(store=store, documents=documents, settings=settings, model=failing, parser=FakeParser())
    assert len(failing.calls) == 1
    observed = client.get(f"/api/v1/extractions/{extraction_id}", headers=_headers(key)).json()
    assert observed["status"] == "outcome_unknown"
    blocked = client.get(f"/api/v1/extractions/{extraction_id}/result", headers=_headers(key))
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "outcome_unknown"
    assert "SECRET CONTRACT TEXT" not in blocked.text
    follower = FakeModel([_completion(_absent())])
    assert run_once(store=store, documents=documents, settings=settings, model=follower, parser=FakeParser()) is None
    assert follower.calls == []

    stored = store.job(extraction_id)
    assert stored is not None
    # A stored response lets an operator finish the job without another provider call.
    store.save_provider_response(
        request_id="req-local",
        job_id=extraction_id,
        reservation_id=None,
        generation_id="gen-stored",
        actual_model="openai/gpt-test-snapshot",
        provider="TestProvider",
        input_tokens=4,
        output_tokens=2,
        provider_usd=Decimal("0.01"),
        content=_absent(),
    )
    # The exception path may already have committed the reservation. Reconcile still must not call a model.
    reconcile_job(extraction_id, store=store, documents=documents, settings=settings, parser=FakeParser())
    finished = client.get(f"/api/v1/extractions/{extraction_id}/result", headers=_headers(key))
    assert finished.status_code == 200
    assert finished.json()["generation_id"] == "gen-stored"
    assert SENTINEL not in finished.text
    assert load_prompt("v001").content_sha1 == V001_SHA1


def test_invalid_transition_is_rejected(tmp_path: Path) -> None:
    store = ServingStore(tmp_path / "serving.sqlite")
    job = store.create_job(tenant_id="tenant-a", document_id="a" * 64, requested_model=PRIMARY_MODEL_ID)
    with pytest.raises(InvalidTransition):
        store.complete_job(job.job_id, {"job_id": job.job_id})
    assert store.job(job.job_id).status == "queued"
    with pytest.raises(InvalidTransition):
        assert_transition("completed", "queued")


def test_worker_does_not_start_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "contractiq.api.worker.get_settings",
        lambda: Settings(openrouter_api_key=""),
    )

    def refuse(*_args, **_kwargs):
        raise AssertionError("the provider client must not be constructed")

    monkeypatch.setattr("contractiq.extraction.openrouter.OpenRouterModel", refuse)
    with pytest.raises(SystemExit, match="OPENROUTER_API_KEY"):
        worker_main(["--once"])


def test_admin_create_key_prints_plaintext_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(
        "contractiq.api.admin.get_settings",
        lambda: Settings(openrouter_api_key="", data_dir=tmp_path),
    )
    admin_main(["create-key", "--tenant", "acme", "--label", "dev"])
    printed = capsys.readouterr().out
    plaintext = next(line.removeprefix("api_key=") for line in printed.splitlines() if line.startswith("api_key="))
    database = (tmp_path / "serving" / "serving.sqlite").read_bytes()
    assert plaintext.encode() not in database
    store = ServingStore(tmp_path / "serving" / "serving.sqlite")
    assert store.authenticate(plaintext).tenant_id == "acme"


def test_internal_errors_hide_exception_text(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings = _settings(tmp_path)
    store = ServingStore(tmp_path / "serving.sqlite")

    class Exploding:
        def __init__(self) -> None:
            self.blob_dir = tmp_path / "blobs"
            self.blob_dir.mkdir()

        def add_pdf(self, source: Path):
            del source
            raise RuntimeError("SECRET CONTRACT TEXT")

    app = create_app(settings, store=store, documents=Exploding())  # type: ignore[arg-type]
    _key_id, key = store.create_key("tenant-a", "local")
    client = TestClient(app, raise_server_exceptions=False)
    response = _upload(client, key)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "SECRET CONTRACT TEXT" not in response.text
    assert "SECRET CONTRACT TEXT" not in capsys.readouterr().out


def test_two_workers_cannot_claim_the_same_job(tmp_path: Path) -> None:
    store = ServingStore(tmp_path / "serving.sqlite")
    store.create_job(tenant_id="tenant-a", document_id="a" * 64, requested_model=PRIMARY_MODEL_ID)
    gate = threading.Barrier(2)
    found: list[str] = []
    moment = datetime(2026, 12, 13, tzinfo=UTC)

    def claim() -> None:
        gate.wait()
        job = store.claim_next("worker", now=moment, lease_seconds=30)
        found.append("none" if job is None else job.job_id)

    threads = [threading.Thread(target=claim) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert found.count("none") == 1
    assert len(set(found)) == 2
