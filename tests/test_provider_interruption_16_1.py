"""Fake-provider interruption and reservation recovery. No network and no live complete()."""

import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from contractiq.api.errors import ApiError
from contractiq.api.executor import reconcile_job
from contractiq.api.lifecycle import InvalidTransition
from contractiq.api.store import ServingStore
from contractiq.api.worker import run_once
from contractiq.catalog.fields import load_catalog
from contractiq.config import OUTPUT_TOKEN_RESERVE, PRIMARY_MODEL_ID, Settings
from contractiq.cost import estimate_cost
from contractiq.extraction.context import FullDocumentContext
from contractiq.extraction.errors import ProviderError
from contractiq.extraction.openrouter import OpenRouterModel, PreparedRequest
from contractiq.extraction.prompt import load_prompt, render_user
from contractiq.extraction.provider import Completion
from contractiq.extraction.tokens import estimate_tokens
from contractiq.ingestion.store import DocumentRepository
from contractiq.logging import configure_logging
from contractiq.parsing.document import assemble_document
from contractiq.parsing.errors import ParserError

CAP = Decimal("1.00")
SAFETY = Decimal("2")
MANUAL_ESTIMATE = Decimal("0.01")
MANUAL_RESERVED = Decimal("0.02")
PROVIDER_USD = Decimal("0.01")
PAGE = "Governed by Delaware. " * 5
SECRET = "PHASE16_SECRET_PAYLOAD"
DUMMY_KEY = "sk-or-phase16-dummy"
ROOT = Path(__file__).resolve().parents[1]
FAR_FUTURE = datetime(2099, 1, 1, tzinfo=UTC)


class ScriptedModel:
    def __init__(self, actions: list) -> None:
        self.actions = list(actions)
        self.calls = 0

    def complete(self, **kwargs) -> Completion:
        del kwargs
        self.calls += 1
        action = self.actions.pop(0)
        if isinstance(action, Exception):
            raise action
        return action


class CountingModel:
    def __init__(self, path: Path) -> None:
        self.path = path

    def complete(self, **kwargs) -> Completion:
        del kwargs
        current = int(self.path.read_text(encoding="utf-8")) if self.path.exists() else 0
        self.path.write_text(str(current + 1), encoding="utf-8")
        raise AssertionError("recovery issued a provider call")


class FakeParser:
    def parse(self, path: Path):
        del path
        return assemble_document("pypdfium2", "5.15.2", [PAGE])


class FailingParser:
    def parse(self, path: Path):
        del path
        raise ParserError(SECRET)


def _settings(root: Path) -> Settings:
    return Settings(
        _env_file=None,
        openrouter_api_key="",
        data_dir=root,
        serving_budget_usd=CAP,
        serving_lease_seconds=30,
        cost_safety_multiplier=SAFETY,
        glyph_recovery="off",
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


def _completion(content: str, *, cost: Decimal = PROVIDER_USD) -> Completion:
    return Completion(
        requested_model=PRIMARY_MODEL_ID,
        actual_model="openai/gpt-test-snapshot",
        generation_id="gen-phase16",
        provider="FakeProvider",
        content=content,
        input_tokens=20,
        output_tokens=10,
        provider_cost_usd=cost,
    )


def _prepare(root: Path) -> tuple[Settings, ServingStore, DocumentRepository, str]:
    settings = _settings(root)
    store = ServingStore(root / "serving.sqlite")
    documents = DocumentRepository(root / "documents.sqlite", root / "blobs")
    source = root / "contract.pdf"
    source.write_bytes(b"%PDF-1.4\n%")
    stored = documents.add_pdf(source)
    store.record_document(
        tenant_id="tenant-a",
        document_id=stored.document_id,
        filename=stored.filename,
        sha256=stored.sha256,
        byte_size=stored.byte_size,
    )
    job = store.create_job(
        tenant_id="tenant-a",
        document_id=stored.document_id,
        requested_model=PRIMARY_MODEL_ID,
    )
    return settings, store, documents, job.job_id


def _pipeline_reserve(settings: Settings) -> tuple[Decimal, Decimal]:
    parsed = FakeParser().parse(Path("."))
    catalog = load_catalog()
    context = FullDocumentContext().build(parsed, catalog.active_fields, settings.context_token_budget)
    prompt = load_prompt(settings.prompt_version)
    user = render_user(prompt, catalog.active_fields, context.windows[0].shown_text)
    tokens = estimate_tokens(prompt.system) + estimate_tokens(user)
    estimate = estimate_cost(PRIMARY_MODEL_ID, tokens, OUTPUT_TOKEN_RESERVE)
    assert estimate.estimated_usd is not None
    return estimate.estimated_usd, estimate.estimated_usd * settings.cost_safety_multiplier


def _ledger(store: ServingStore, job_id: str) -> dict[str, Decimal | int | list]:
    connection = sqlite3.connect(store.path)
    connection.row_factory = sqlite3.Row
    rows = list(
        connection.execute(
            """
            SELECT state, reserved_usd, debited_usd, note
            FROM budget_reservations
            WHERE job_id = ?
            ORDER BY created_at
            """,
            (job_id,),
        )
    )
    connection.close()

    def _sum(state: str, column: str) -> Decimal:
        total = Decimal("0")
        for row in rows:
            if str(row["state"]) == state and row[column] is not None:
                total += Decimal(str(row[column]))
        return total

    reserved = _sum("reserved", "reserved_usd")
    uncertain = _sum("uncertain", "reserved_usd")
    committed = _sum("committed", "debited_usd")
    released = _sum("released", "reserved_usd")
    holds = store.holds()
    assert holds == reserved + uncertain + committed
    return {
        "rows": len(rows),
        "reserved": reserved,
        "uncertain": uncertain,
        "committed": committed,
        "released": released,
        "holds": holds,
        "available": CAP - holds,
        "states": [str(row["state"]) for row in rows],
        "notes": [row["note"] for row in rows],
    }


def _response_count(store: ServingStore, job_id: str) -> int:
    connection = sqlite3.connect(store.path)
    row = connection.execute(
        "SELECT COUNT(*) FROM provider_responses WHERE job_id = ?",
        (job_id,),
    ).fetchone()
    connection.close()
    return int(row[0])


def _result_json(store: ServingStore, job_id: str) -> str | None:
    connection = sqlite3.connect(store.path)
    row = connection.execute(
        "SELECT fields_json FROM job_results WHERE job_id = ?",
        (job_id,),
    ).fetchone()
    connection.close()
    if row is None:
        return None
    return str(row[0])


def _assert_clean(text: str) -> None:
    assert SECRET not in text
    assert DUMMY_KEY not in text
    assert PAGE not in text
    assert "sk-or-" not in text


def _child_env(root: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    env["CONTRACTIQ_PHASE16_ROOT"] = str(root)
    env.pop("OPENROUTER_API_KEY", None)
    return env


def _run_child(root: Path, mode: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), mode],
        cwd=ROOT,
        env=_child_env(root),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _summary(completed: subprocess.CompletedProcess[str]) -> dict:
    found = [
        json.loads(line)
        for line in completed.stdout.splitlines()
        if line.startswith("{") and '"phase16"' in line
    ]
    assert found, completed.stderr
    return found[-1]


def test_scenario_a_parser_failure_never_dispatches(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    settings, store, documents, job_id = _prepare(tmp_path)
    model = ScriptedModel([AssertionError("provider must not be called")])
    initial = _ledger(store, job_id)
    assert initial["available"] == CAP
    assert initial["rows"] == 0
    run_once(
        store=store,
        documents=documents,
        settings=settings,
        model=model,
        parser=FailingParser(),
    )
    job = store.job(job_id)
    assert job is not None
    assert job.status == "failed"
    assert job.error_code == "invalid_pdf"
    assert job.provider_dispatched is False
    assert model.calls == 0
    ledger = _ledger(store, job_id)
    assert ledger["reserved"] == 0
    assert ledger["committed"] == 0
    assert ledger["released"] == 0
    assert ledger["uncertain"] == 0
    assert ledger["available"] == CAP
    _assert_clean(capsys.readouterr().out)


def test_scenario_a_expired_lease_releases_and_one_retry_is_allowed(tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path)
    start = datetime(2026, 12, 13, tzinfo=UTC)
    assert store.claim_next("worker-a", now=start, lease_seconds=10) is not None
    store.try_reserve(
        job_id=job_id,
        estimated_usd=MANUAL_ESTIMATE,
        reserved_usd=MANUAL_RESERVED,
        cap_usd=CAP,
        now=start,
        lease_owner="worker-a",
    )
    held = _ledger(store, job_id)
    assert held["reserved"] == MANUAL_RESERVED
    assert held["available"] == CAP - MANUAL_RESERVED
    store.recover(now=start + timedelta(seconds=11))
    released = _ledger(store, job_id)
    job = store.job(job_id)
    assert job is not None
    assert job.status == "queued"
    assert job.provider_dispatched is False
    assert released["states"] == ["released"]
    assert released["released"] == MANUAL_RESERVED
    assert released["committed"] == 0
    assert released["uncertain"] == 0
    assert released["available"] == CAP
    assert released["notes"] == ["released before dispatch"]
    model = ScriptedModel([_completion(_absent())])
    finished = run_once(
        store=store,
        documents=documents,
        settings=settings,
        model=model,
        parser=FakeParser(),
        now=start + timedelta(seconds=12),
    )
    assert finished is not None
    assert model.calls == 1
    assert store.job(job_id).status == "completed"
    estimate, reserved = _pipeline_reserve(settings)
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["released", "committed"]
    assert ledger["released"] == MANUAL_RESERVED
    assert ledger["committed"] == PROVIDER_USD
    assert ledger["uncertain"] == 0
    assert ledger["reserved"] == 0
    assert ledger["available"] == CAP - PROVIDER_USD
    assert Decimal(str(ledger["holds"])) == PROVIDER_USD
    connection = sqlite3.connect(store.path)
    row = connection.execute(
        "SELECT estimated_usd, reserved_usd, debited_usd FROM budget_reservations WHERE job_id = ? AND state = 'committed'",
        (job_id,),
    ).fetchone()
    connection.close()
    assert Decimal(str(row[0])) == estimate
    assert Decimal(str(row[1])) == reserved
    assert Decimal(str(row[2])) == PROVIDER_USD
    assert _response_count(store, job_id) == 1


def test_scenario_b_killed_worker_is_not_claimed_by_a_new_process(tmp_path: Path) -> None:
    _settings_obj, store, documents, job_id = _prepare(tmp_path)
    documents.close()
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "block"],
        cwd=ROOT,
        env=_child_env(tmp_path),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    flag = tmp_path / "entered"
    deadline = time.time() + 30
    try:
        while time.time() < deadline:
            if flag.exists():
                break
            if process.poll() is not None:
                raise AssertionError(process.stderr.read() if process.stderr else "child exited")
            time.sleep(0.05)
        else:
            raise AssertionError("dispatch was not reached")
        process.kill()
        process.wait(timeout=5)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
    assert process.returncode == -signal.SIGKILL
    killed = store.job(job_id)
    assert killed is not None
    assert killed.status == "running"
    assert killed.provider_dispatched is True
    assert _response_count(store, job_id) == 0
    before = _ledger(store, job_id)
    assert before["states"] == ["reserved"]
    assert before["uncertain"] == 0
    assert before["committed"] == 0
    recovered = _run_child(tmp_path, "recover")
    assert recovered.returncode == 0, recovered.stderr
    _assert_clean(recovered.stdout)
    _assert_clean(recovered.stderr)
    summary = _summary(recovered)
    estimate, reserved = _pipeline_reserve(_settings(tmp_path))
    assert summary["claimed"] is False
    assert summary["calls"] == 1
    assert summary["responses"] == 0
    assert summary["status"] == "outcome_unknown"
    assert summary["error_code"] == "provider_outcome_unconfirmed"
    job = store.job(job_id)
    assert job is not None
    assert job.status == "outcome_unknown"
    assert job.provider_dispatched is True
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["uncertain"]
    assert ledger["uncertain"] == reserved
    assert ledger["reserved"] == 0
    assert ledger["committed"] == 0
    assert ledger["released"] == 0
    assert ledger["available"] == CAP - reserved
    assert before["reserved"] == reserved
    assert estimate > 0
    again = _run_child(tmp_path, "recover")
    assert again.returncode == 0, again.stderr
    assert _summary(again)["claimed"] is False
    assert _summary(again)["calls"] == 1
    assert store.job(job_id).status == "outcome_unknown"
    assert _ledger(store, job_id)["uncertain"] == reserved


def test_scenario_c_saved_response_reconciles_without_a_second_call(tmp_path: Path) -> None:
    _settings_obj, store, documents, job_id = _prepare(tmp_path)
    documents.close()
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "save-kill"],
        cwd=ROOT,
        env=_child_env(tmp_path),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        process.wait(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
    assert process.returncode == -signal.SIGKILL
    interrupted = store.job(job_id)
    assert interrupted is not None
    assert interrupted.status == "running"
    assert interrupted.provider_dispatched is True
    assert _response_count(store, job_id) == 1
    assert _result_json(store, job_id) is None
    _estimate, reserved = _pipeline_reserve(_settings(tmp_path))
    held = _ledger(store, job_id)
    assert held["states"] == ["reserved"]
    assert held["reserved"] == reserved
    assert held["committed"] == 0
    recovered = _run_child(tmp_path, "recover-reconcile")
    assert recovered.returncode == 0, recovered.stderr
    _assert_clean(recovered.stdout)
    _assert_clean(recovered.stderr)
    summary = _summary(recovered)
    assert summary["claimed"] is False
    assert summary["calls"] == 1
    assert summary["responses"] == 1
    assert summary["status"] == "completed"
    job = store.job(job_id)
    assert job is not None
    assert job.status == "completed"
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["committed"]
    assert ledger["committed"] == PROVIDER_USD
    assert ledger["uncertain"] == 0
    assert ledger["released"] == 0
    assert ledger["reserved"] == 0
    assert ledger["available"] == CAP - PROVIDER_USD
    assert ledger["notes"] == ["provider cost exceeded the reserve; debited the provider usage cost"]
    stored = _result_json(store, job_id)
    assert stored is not None
    with pytest.raises(ApiError, match="uncertain"):
        reconcile_job(
            job_id,
            store=store,
            documents=DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs"),
            settings=_settings(tmp_path),
            parser=FakeParser(),
        )
    assert _result_json(store, job_id) == stored
    assert _ledger(store, job_id)["committed"] == PROVIDER_USD
    assert _response_count(store, job_id) == 1


def test_scenario_d_unclassified_interruption_holds_the_reserve(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO")
    settings, store, documents, job_id = _prepare(tmp_path)
    model = ScriptedModel([TimeoutError(f"{SECRET} {DUMMY_KEY} {PAGE}")])
    with pytest.raises(TimeoutError):
        run_once(store=store, documents=documents, settings=settings, model=model, parser=FakeParser())
    assert model.calls == 1
    job = store.job(job_id)
    assert job is not None
    assert job.status == "outcome_unknown"
    assert job.error_code == "provider_outcome_unconfirmed"
    assert job.provider_dispatched is True
    assert _response_count(store, job_id) == 0
    _estimate, reserved = _pipeline_reserve(settings)
    ledger = _ledger(store, job_id)
    assert ledger["rows"] == 1
    assert ledger["states"] == ["uncertain"]
    assert ledger["uncertain"] == reserved
    assert ledger["committed"] == 0
    assert ledger["released"] == 0
    assert ledger["reserved"] == 0
    assert ledger["available"] == CAP - reserved
    assert ledger["notes"] == [None]
    follower = ScriptedModel([_completion(_absent())])
    assert run_once(store=store, documents=documents, settings=settings, model=follower, parser=FakeParser()) is None
    assert follower.calls == 0
    assert _ledger(store, job_id)["uncertain"] == reserved
    _assert_clean(capsys.readouterr().out)


def test_classified_connection_failure_is_terminal_and_keeps_the_reserve(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    settings, store, documents, job_id = _prepare(tmp_path)
    model = ScriptedModel(
        [ProviderError("connection", f"{SECRET} {DUMMY_KEY}", retryable=False)]
    )
    with pytest.raises(ProviderError):
        run_once(store=store, documents=documents, settings=settings, model=model, parser=FakeParser())
    job = store.job(job_id)
    assert job is not None
    assert job.status == "outcome_unknown"
    assert job.error_code == "provider_outcome_unconfirmed"
    assert job.provider_dispatched is True
    assert model.calls == 1
    assert _response_count(store, job_id) == 0
    _estimate, reserved = _pipeline_reserve(settings)
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["uncertain"]
    assert ledger["uncertain"] == reserved
    assert ledger["committed"] == 0
    assert ledger["released"] == 0
    assert ledger["available"] == CAP - reserved
    follower = ScriptedModel([_completion(_absent())])
    assert run_once(store=store, documents=documents, settings=settings, model=follower, parser=FakeParser()) is None
    assert follower.calls == 0
    _assert_clean(capsys.readouterr().out)


def test_timeout_retries_inside_a_research_client_then_holds_the_serving_reservation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging("INFO")
    settings, store, documents, job_id = _prepare(tmp_path)
    attempts: list[str] = []

    def transport(_request: PreparedRequest):
        attempts.append("timeout")
        raise TimeoutError(SECRET)

    client = OpenRouterModel(
        api_key=DUMMY_KEY,
        base_url="http://provider.invalid/v1",
        max_retries=2,
        transport=transport,
        sleeper=lambda delay: attempts.append(f"sleep:{delay}"),
    )
    from contractiq.api.executor import ServingRetryError

    with pytest.raises(ServingRetryError):
        run_once(store=store, documents=documents, settings=settings, model=client, parser=FakeParser())
    job = store.job(job_id)
    assert job is not None
    assert job.status == "queued"
    assert job.provider_dispatched is False
    assert attempts == []
    assert _response_count(store, job_id) == 0
    assert _ledger(store, job_id)["rows"] == 0
    with pytest.raises(ProviderError):
        client.complete(
            model=PRIMARY_MODEL_ID,
            system="s",
            user="u",
            json_schema={"type": "object"},
            schema_name="contract_extraction",
            timeout_s=1,
            request_id="research-timeout",
        )
    assert attempts.count("timeout") == 3
    assert attempts.count("sleep:1.0") == 1
    assert attempts.count("sleep:2.0") == 1
    _assert_clean(capsys.readouterr().out)


def test_auth_rejection_after_dispatch_keeps_the_reserve(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    settings, store, documents, job_id = _prepare(tmp_path)
    model = ScriptedModel([ProviderError("auth", DUMMY_KEY, retryable=False)])
    with pytest.raises(ProviderError):
        run_once(store=store, documents=documents, settings=settings, model=model, parser=FakeParser())
    job = store.job(job_id)
    assert job is not None
    assert job.status == "outcome_unknown"
    assert job.error_code == "provider_outcome_unconfirmed"
    assert job.provider_dispatched is True
    assert model.calls == 1
    _estimate, reserved = _pipeline_reserve(settings)
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["uncertain"]
    assert ledger["uncertain"] == reserved
    assert ledger["committed"] == 0
    assert ledger["released"] == 0
    assert ledger["available"] == CAP - reserved
    _assert_clean(capsys.readouterr().out)


def test_received_non_json_is_repaired_once_and_can_complete(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    settings, store, documents, job_id = _prepare(tmp_path)
    model = ScriptedModel(
        [
            _completion(f"NOT-JSON {SECRET}"),
            _completion(_absent(), cost=Decimal("0.02")),
        ]
    )
    run_once(store=store, documents=documents, settings=settings, model=model, parser=FakeParser())
    assert model.calls == 2
    assert store.job(job_id).status == "completed"
    assert _response_count(store, job_id) == 2
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["committed", "committed"]
    assert ledger["committed"] == Decimal("0.03")
    assert ledger["uncertain"] == 0
    assert ledger["available"] == CAP - Decimal("0.03")
    _assert_clean(capsys.readouterr().out)


def test_recovery_rejects_a_second_pass_a_wrong_generation_and_a_foreign_hash(tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path)
    start = datetime(2026, 12, 13, tzinfo=UTC)
    assert store.claim_next("worker-a", now=start, lease_seconds=30) is not None
    store.try_reserve(
        job_id=job_id,
        estimated_usd=MANUAL_ESTIMATE,
        reserved_usd=MANUAL_RESERVED,
        cap_usd=CAP,
        now=start,
        lease_owner="worker-a",
    )
    store.mark_dispatched(job_id, now=start, lease_seconds=30, lease_owner="worker-a")
    document_id = store.job(job_id).document_id
    store.save_provider_response(
        request_id="req-phase16",
        job_id=job_id,
        reservation_id=store.open_reservation_id(job_id),
        generation_id="gen-phase16",
        actual_model="openai/gpt-test-snapshot",
        provider="FakeProvider",
        input_tokens=20,
        output_tokens=10,
        provider_usd=PROVIDER_USD,
        content=_absent(),
        document_sha256=document_id,
        now=start,
        lease_owner="worker-a",
    )
    with pytest.raises(sqlite3.IntegrityError):
        store.save_provider_response(
            request_id="req-phase16",
            job_id=job_id,
            reservation_id=None,
            generation_id="gen-other",
            actual_model="openai/gpt-test-snapshot",
            provider="FakeProvider",
            input_tokens=1,
            output_tokens=1,
            provider_usd=PROVIDER_USD,
            content="replacement",
            document_sha256=document_id,
            now=start,
            lease_owner="worker-a",
        )
    assert store.latest_response(job_id)["content"] == _absent()
    store.save_provider_response(
        request_id="req-phase16-extra",
        job_id=job_id,
        reservation_id=None,
        generation_id="gen-phase16",
        actual_model="openai/gpt-test-snapshot",
        provider="FakeProvider",
        input_tokens=20,
        output_tokens=10,
        provider_usd=PROVIDER_USD,
        content=_absent(),
        document_sha256=document_id,
        now=start,
        lease_owner="worker-a",
    )
    connection = sqlite3.connect(store.path)
    stored = connection.execute(
        "SELECT content FROM provider_responses WHERE request_id = 'req-phase16'",
    ).fetchone()
    connection.close()
    assert stored[0] == _absent()
    assert _response_count(store, job_id) == 2
    with pytest.raises(ApiError, match="not bound to this document"):
        store.save_provider_response(
            request_id="req-foreign",
            job_id=job_id,
            reservation_id=None,
            generation_id="gen-phase16",
            actual_model="openai/gpt-test-snapshot",
            provider="FakeProvider",
            input_tokens=1,
            output_tokens=1,
            provider_usd=PROVIDER_USD,
            content=_absent(),
            document_sha256="f" * 64,
            now=start,
            lease_owner="worker-a",
        )
    store.mark_outcome_unknown(job_id, "response_not_finalized", now=start, lease_owner="worker-a")
    assert _ledger(store, job_id)["states"] == ["uncertain"]
    model = ScriptedModel([_completion(_absent())])
    assert run_once(store=store, documents=documents, settings=settings, model=model, now=FAR_FUTURE) is None
    assert model.calls == 0
    assert store.recover(now=FAR_FUTURE) == []
    with pytest.raises(ApiError, match="generation id"):
        reconcile_job(
            job_id,
            store=store,
            documents=documents,
            settings=settings,
            parser=FakeParser(),
            expected_generation_id="gen-other",
        )
    assert store.job(job_id).status == "outcome_unknown"
    assert _ledger(store, job_id)["uncertain"] == MANUAL_RESERVED
    connection = sqlite3.connect(store.path)
    connection.execute(
        "UPDATE provider_responses SET document_sha256 = ? WHERE job_id = ?",
        ("e" * 64, job_id),
    )
    connection.commit()
    connection.close()
    with pytest.raises(ApiError, match="not bound to this document"):
        reconcile_job(job_id, store=store, documents=documents, settings=settings, parser=FakeParser())
    assert store.job(job_id).status == "outcome_unknown"
    assert _ledger(store, job_id)["states"] == ["uncertain"]
    connection = sqlite3.connect(store.path)
    connection.execute(
        "UPDATE provider_responses SET document_sha256 = ? WHERE job_id = ?",
        (document_id, job_id),
    )
    connection.commit()
    connection.close()
    reconcile_job(job_id, store=store, documents=documents, settings=settings, parser=FakeParser())
    assert store.job(job_id).status == "completed"
    finished = _ledger(store, job_id)
    assert finished["states"] == ["committed"]
    assert finished["committed"] == PROVIDER_USD
    assert finished["uncertain"] == 0
    body = _result_json(store, job_id)
    with pytest.raises(ApiError, match="uncertain"):
        reconcile_job(job_id, store=store, documents=documents, settings=settings, parser=FakeParser())
    with pytest.raises(InvalidTransition):
        store.complete_job(job_id, {"job_id": job_id, "fields_json": "rewritten"})
    assert _result_json(store, job_id) == body
    assert _ledger(store, job_id)["committed"] == PROVIDER_USD
    assert model.calls == 0


def _child_main(mode: str) -> None:
    root = Path(os.environ["CONTRACTIQ_PHASE16_ROOT"])
    settings, store, documents = _settings(root), ServingStore(root / "serving.sqlite"), DocumentRepository(
        root / "documents.sqlite",
        root / "blobs",
    )
    calls = root / "provider_calls.txt"
    if mode == "block":
        class Blocking:
            def complete(self, **kwargs) -> Completion:
                del kwargs
                current = int(calls.read_text(encoding="utf-8")) if calls.exists() else 0
                calls.write_text(str(current + 1), encoding="utf-8")
                (root / "entered").write_text("1", encoding="utf-8")
                time.sleep(120)
                raise AssertionError("the worker was not killed")

        run_once(store=store, documents=documents, settings=settings, model=Blocking(), parser=FakeParser())
        return
    if mode == "save-kill":
        class Returning:
            def complete(self, **kwargs) -> Completion:
                del kwargs
                current = int(calls.read_text(encoding="utf-8")) if calls.exists() else 0
                calls.write_text(str(current + 1), encoding="utf-8")
                return _completion(_absent())

        original = store.save_provider_response

        def _save_and_stop(**kwargs) -> None:
            original(**kwargs)
            os.kill(os.getpid(), signal.SIGKILL)

        store.save_provider_response = _save_and_stop  # type: ignore[method-assign]
        run_once(store=store, documents=documents, settings=settings, model=Returning(), parser=FakeParser())
        return
    claimed = run_once(
        store=store,
        documents=documents,
        settings=settings,
        model=CountingModel(calls),
        parser=FakeParser(),
        now=FAR_FUTURE,
    )
    again = run_once(
        store=store,
        documents=documents,
        settings=settings,
        model=CountingModel(calls),
        parser=FakeParser(),
        now=FAR_FUTURE,
    )
    if mode == "recover-reconcile":
        connection = sqlite3.connect(store.path)
        row = connection.execute("SELECT job_id FROM jobs").fetchone()
        connection.close()
        reconcile_job(
            str(row[0]),
            store=store,
            documents=documents,
            settings=settings,
            parser=FakeParser(),
        )
    connection = sqlite3.connect(store.path)
    connection.row_factory = sqlite3.Row
    job_row = connection.execute("SELECT * FROM jobs").fetchone()
    responses = connection.execute(
        "SELECT COUNT(*) FROM provider_responses WHERE job_id = ?",
        (job_row["job_id"],),
    ).fetchone()
    connection.close()
    print(
        json.dumps(
            {
                "phase16": True,
                "claimed": claimed is not None or again is not None,
                "calls": int(calls.read_text(encoding="utf-8")) if calls.exists() else 0,
                "responses": int(responses[0]),
                "status": str(job_row["status"]),
                "error_code": job_row["error_code"],
            }
        )
    )


if __name__ == "__main__":
    _child_main(sys.argv[1])
