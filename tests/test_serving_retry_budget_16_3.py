"""Serving retries stay off. Research retries stay on the shared setting. No network."""

import json
import os
import signal
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from contractiq.api.errors import ApiError
from contractiq.api.executor import reconcile_job
from contractiq.api.lifecycle import InvalidTransition
from contractiq.api.store import ServingStore
from contractiq.api.worker import run_once, serving_client
from contractiq.catalog.fields import load_catalog
from contractiq.config import OUTPUT_TOKEN_RESERVE, PRIMARY_MODEL_ID, Settings
from contractiq.cost import estimate_cost
from contractiq.extraction.budget import BudgetController
from contractiq.extraction.context import FullDocumentContext
from contractiq.extraction.errors import BudgetExhausted, ProviderError
from contractiq.extraction.openrouter import ConnectionFailed, OpenRouterModel, PreparedRequest, TransportResponse
from contractiq.extraction.pipeline import ExtractionPipeline
from contractiq.extraction.prompt import load_prompt, render_user
from contractiq.extraction.provider import Completion
from contractiq.extraction.tokens import estimate_tokens
from contractiq.ingestion.store import DocumentRepository
from contractiq.logging import configure_logging
from contractiq.parsing.document import assemble_document

ROOT = Path(__file__).resolve().parents[1]
CAP = Decimal("1.00")
FAKE_COST = Decimal("0.01")
DUMMY_KEY = "sk-or-phase16-dummy"
PAGE = "Governed by Delaware. " * 5
FAR_FUTURE = datetime(2099, 1, 1, tzinfo=UTC)


class FakeParser:
    def parse(self, path: Path):
        del path
        return assemble_document("pypdfium2", "5.15.2", [PAGE])


class QueueTransport:
    def __init__(self, events: list) -> None:
        self.events = list(events)
        self.calls: list[PreparedRequest] = []

    def __call__(self, request: PreparedRequest) -> TransportResponse:
        self.calls.append(request)
        if not self.events:
            raise AssertionError("unscripted provider attempt")
        event = self.events.pop(0)
        if isinstance(event, BaseException):
            raise event
        return event

    def sleep(self, delay: float) -> None:
        raise AssertionError(f"serving client slept {delay}")


def _settings(root: Path, *, cap: Decimal = CAP) -> Settings:
    return Settings(
        _env_file=None,
        openrouter_api_key="",
        data_dir=root,
        serving_budget_usd=cap,
        serving_lease_seconds=30,
        cost_safety_multiplier=Decimal("2"),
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


def _chat(content: str, *, cost: object = "0.01", generation_id: str | None = "gen-16-3") -> bytes:
    usage: dict[str, object] = {"prompt_tokens": 20, "completion_tokens": 10}
    if cost is not None:
        usage["cost"] = cost
    payload: dict[str, object] = {
        "model": "openai/gpt-test-snapshot",
        "provider": "FakeProvider",
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": usage,
    }
    if generation_id is not None:
        payload["id"] = generation_id
    return json.dumps(payload).encode()


def _prepare(root: Path, *, cap: Decimal = CAP):
    settings = _settings(root, cap=cap)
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


def _client(settings: Settings, transport: QueueTransport) -> OpenRouterModel:
    return serving_client(
        settings,
        api_key=DUMMY_KEY,
        base_url="http://provider.invalid/v1",
        transport=transport,
        sleeper=transport.sleep,
        max_retries=5,
    )


def _ledger(store: ServingStore, job_id: str) -> dict:
    connection = sqlite3.connect(store.path)
    connection.row_factory = sqlite3.Row
    rows = list(
        connection.execute(
            """
            SELECT reservation_id, state, reserved_usd, debited_usd, provider_usd, note
            FROM budget_reservations WHERE job_id = ? ORDER BY created_at
            """,
            (job_id,),
        )
    )
    connection.close()
    return {"rows": rows, "states": [str(row["state"]) for row in rows], "holds": store.holds()}


def _responses(store: ServingStore, job_id: str) -> int:
    connection = sqlite3.connect(store.path)
    count = connection.execute(
        "SELECT COUNT(*) FROM provider_responses WHERE job_id = ?",
        (job_id,),
    ).fetchone()[0]
    connection.close()
    return int(count)


def _result_json(store: ServingStore, job_id: str) -> str | None:
    connection = sqlite3.connect(store.path)
    row = connection.execute("SELECT fields_json FROM job_results WHERE job_id = ?", (job_id,)).fetchone()
    connection.close()
    if row is None:
        return None
    return str(row[0])


def _first_reserve(settings: Settings) -> Decimal:
    parsed = FakeParser().parse(Path("."))
    catalog = load_catalog()
    context = FullDocumentContext().build(parsed, catalog.active_fields, settings.context_token_budget)
    prompt = load_prompt(settings.prompt_version)
    user = render_user(prompt, catalog.active_fields, context.windows[0].shown_text)
    tokens = estimate_tokens(prompt.system) + estimate_tokens(user)
    estimate = estimate_cost(PRIMARY_MODEL_ID, tokens, OUTPUT_TOKEN_RESERVE)
    assert estimate.estimated_usd is not None
    return estimate.estimated_usd * settings.cost_safety_multiplier


def _run(settings, store, documents, transport: QueueTransport):
    return run_once(
        store=store,
        documents=documents,
        settings=settings,
        model=_client(settings, transport),
        parser=FakeParser(),
    )


def test_serving_and_research_clients_use_different_retry_settings() -> None:
    settings = _settings(Path("."))
    assert settings.max_retries == 2
    serving = serving_client(
        settings,
        api_key=DUMMY_KEY,
        base_url="http://provider.invalid/v1",
        max_retries=5,
        transport=lambda _request: (_ for _ in ()).throw(AssertionError("not called")),
        sleeper=lambda _delay: None,
    )
    assert serving._max_retries == 0
    research_attempts = {"n": 0}

    def research_transport(_request: PreparedRequest) -> TransportResponse:
        research_attempts["n"] += 1
        raise TimeoutError("research timeout")

    research = OpenRouterModel(
        api_key=DUMMY_KEY,
        base_url="http://provider.invalid/v1",
        max_retries=settings.max_retries,
        transport=research_transport,
        sleeper=lambda _delay: None,
    )
    with pytest.raises(ProviderError) as caught:
        research.complete(
            model=PRIMARY_MODEL_ID,
            system="s",
            user="u",
            json_schema={"type": "object"},
            schema_name="contract_extraction",
            timeout_s=1,
            request_id="research-req",
        )
    assert research_attempts["n"] == 3
    assert caught.value.classification == "timeout"
    for name in ("run_pilot.py", "run_dev_eval.py", "run_experiment_6a.py", "run_experiment_6b.py"):
        source = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert "max_retries=settings.max_retries" in source
    worker = (ROOT / "src" / "contractiq" / "api" / "worker.py").read_text(encoding="utf-8")
    assert 'arguments["max_retries"] = 0' in worker
    assert "max_retries=settings.max_retries" not in worker


def test_research_auth_failure_still_debits_zero() -> None:
    class Once:
        def __init__(self) -> None:
            self.calls = 0

        def complete(self, **kwargs) -> Completion:
            del kwargs
            self.calls += 1
            raise ProviderError("auth", "rejected", retryable=False)

    model = Once()
    pipeline = ExtractionPipeline(
        model=model,
        catalog=load_catalog(),
        prompt=load_prompt("v001"),
        budget=BudgetController(
            pilot_cap_usd=Decimal("5"),
            dev_cap_usd=Decimal("15"),
            safety_multiplier=Decimal("1"),
            output_token_reserve=128,
        ),
        requested_model=PRIMARY_MODEL_ID,
        timeout_s=5,
        ocr_min_alnum_chars=1,
        schema_version="1.0.0",
    )
    document = FakeParser().parse(Path("."))
    context = FullDocumentContext().build(document, load_catalog().active_fields, 180_000)
    result = pipeline.extract_document(
        document_id="doc",
        contract_id=None,
        parsed=document,
        context=context,
    )
    assert model.calls == 1
    assert result.status == "provider_error"
    assert pipeline.budget.spent_usd == 0
    assert pipeline.budget.entries[0].note == "provider rejected the request before work; debited 0"


@pytest.mark.parametrize(
    ("name", "event"),
    [
        ("timeout", TimeoutError("read timeout")),
        ("http_408", TransportResponse(408, {}, b"timeout")),
        ("http_429", TransportResponse(429, {}, b"slow")),
        ("http_500", TransportResponse(500, {}, b"down")),
        ("http_502", TransportResponse(502, {}, b"bad-gateway")),
        ("http_503", TransportResponse(503, {}, b"unavailable")),
        ("http_504", TransportResponse(504, {}, b"gateway-timeout")),
        ("connection_reset", ConnectionFailed("reset")),
    ],
)
def test_serving_post_dispatch_failure_is_one_post_and_holds_the_reserve(name: str, event, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    del name
    configure_logging("INFO")
    settings, store, documents, job_id = _prepare(tmp_path)
    transport = QueueTransport([event, event, event])
    with pytest.raises(ProviderError):
        _run(settings, store, documents, transport)
    assert len(transport.calls) == 1
    assert transport.calls[0].method == "POST"
    assert transport.calls[0].url.endswith("/chat/completions")
    job = store.job(job_id)
    assert job is not None
    assert job.status == "outcome_unknown"
    assert job.error_code == "provider_outcome_unconfirmed"
    assert job.provider_dispatched is True
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["uncertain"]
    reserved = Decimal(str(ledger["rows"][0]["reserved_usd"]))
    assert reserved == _first_reserve(settings)
    assert ledger["rows"][0]["debited_usd"] is None
    assert ledger["holds"] == reserved
    assert _responses(store, job_id) == 0
    captured = capsys.readouterr().out
    assert DUMMY_KEY not in captured
    assert PAGE not in captured


def test_serving_authentication_does_not_debit_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    settings, store, documents, job_id = _prepare(tmp_path)
    transport = QueueTransport([TransportResponse(401, {}, DUMMY_KEY.encode())])
    with pytest.raises(ProviderError):
        _run(settings, store, documents, transport)
    assert len(transport.calls) == 1
    job = store.job(job_id)
    assert job is not None
    assert job.status == "outcome_unknown"
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["uncertain"]
    assert Decimal(str(ledger["rows"][0]["reserved_usd"])) == ledger["holds"]
    assert ledger["rows"][0]["debited_usd"] is None
    assert DUMMY_KEY not in capsys.readouterr().out


def test_schema_repair_has_its_own_reservation(tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path)
    transport = QueueTransport(
        [
            TransportResponse(200, {}, _chat('{"fields":[]}', cost="0.01", generation_id="gen-bad")),
            TransportResponse(200, {}, _chat(_absent(), cost="0.02", generation_id="gen-repair")),
        ]
    )
    _run(settings, store, documents, transport)
    assert len(transport.calls) == 2
    assert len({call.headers["X-Request-Id"] for call in transport.calls}) == 2
    assert store.job(job_id).status == "completed"
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["committed", "committed"]
    reserved = [Decimal(str(row["reserved_usd"])) for row in ledger["rows"]]
    debited = [Decimal(str(row["debited_usd"])) for row in ledger["rows"]]
    assert reserved[0] == _first_reserve(settings)
    assert reserved[1] > reserved[0]
    assert debited == [Decimal("0.01"), Decimal("0.02")]
    assert all(debit > hold for debit, hold in zip(debited, reserved, strict=True))
    assert ledger["holds"] == Decimal("0.03")
    assert [row["note"] for row in ledger["rows"]] == [
        "provider cost exceeded the reserve; debited the provider usage cost",
        "provider cost exceeded the reserve; debited the provider usage cost",
    ]
    assert _responses(store, job_id) == 2


def test_repair_is_not_sent_when_its_reserve_does_not_fit(tmp_path: Path) -> None:
    probe = _settings(tmp_path)
    cap = _first_reserve(probe)
    settings, store, documents, job_id = _prepare(tmp_path, cap=cap)
    transport = QueueTransport(
        [TransportResponse(200, {}, _chat('{"fields":[]}', cost="0.0000001", generation_id="gen-bad"))]
    )
    _run(settings, store, documents, transport)
    assert len(transport.calls) == 1
    assert store.job(job_id).status == "failed"
    assert store.job(job_id).error_code == "budget_exhausted"
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["committed"]
    assert Decimal(str(ledger["rows"][0]["debited_usd"])) == Decimal("0.0000001")
    assert Decimal(str(ledger["rows"][0]["reserved_usd"])) > Decimal(str(ledger["rows"][0]["debited_usd"]))
    assert _responses(store, job_id) == 1


def test_cost_above_the_reserve_is_recorded_and_blocks_the_next_reserve(tmp_path: Path) -> None:
    probe = _settings(tmp_path)
    cap = _first_reserve(probe)
    assert cap < FAKE_COST
    settings, store, documents, job_id = _prepare(tmp_path, cap=cap)
    transport = QueueTransport(
        [TransportResponse(200, {}, _chat('{"fields":[]}', cost="0.01", generation_id="gen-over"))]
    )
    _run(settings, store, documents, transport)
    assert len(transport.calls) == 1
    job = store.job(job_id)
    assert job is not None
    assert job.status == "failed"
    assert job.error_code == "budget_exhausted"
    ledger = _ledger(store, job_id)
    reserved = Decimal(str(ledger["rows"][0]["reserved_usd"]))
    debited = Decimal(str(ledger["rows"][0]["debited_usd"]))
    assert debited == FAKE_COST
    assert debited > reserved
    assert debited > cap
    assert ledger["holds"] == FAKE_COST
    assert "exceeded the reserve" in str(ledger["rows"][0]["note"])
    other = store.create_job(tenant_id="tenant-a", document_id="b" * 64, requested_model=PRIMARY_MODEL_ID)
    with pytest.raises(BudgetExhausted):
        store.try_reserve(
            job_id=other.job_id,
            estimated_usd=Decimal("0.0000001"),
            reserved_usd=Decimal("0.0000001"),
            cap_usd=cap,
        )


def test_missing_and_negative_costs_do_not_reduce_the_hold(tmp_path: Path) -> None:
    settings, store, documents, missing_id = _prepare(tmp_path)
    missing = QueueTransport([TransportResponse(200, {}, _chat(_absent(), cost=None, generation_id=None))])
    _run(settings, store, documents, missing)
    missing_row = _ledger(store, missing_id)["rows"][0]
    assert store.job(missing_id).status == "completed"
    assert Decimal(str(missing_row["debited_usd"])) == Decimal(str(missing_row["reserved_usd"]))
    assert missing_row["note"] == "provider omitted cost; debited the reserve"
    assert missing_row["provider_usd"] is None

    negative_settings, negative_store, negative_documents, negative_id = _prepare(tmp_path / "negative")
    negative = QueueTransport([TransportResponse(200, {}, _chat(_absent(), cost="-1", generation_id="gen-negative"))])
    _run(negative_settings, negative_store, negative_documents, negative)
    row = _ledger(negative_store, negative_id)["rows"][0]
    assert Decimal(str(row["debited_usd"])) == Decimal(str(row["reserved_usd"]))
    assert Decimal(str(row["debited_usd"])) > 0
    assert row["provider_usd"] == "-1"
    assert row["note"] == "provider cost was negative; debited the reserve"
    with pytest.raises(RuntimeError, match="already committed"):
        negative_store.commit_reservation(
            str(row["reservation_id"]),
            provider_usd=Decimal("0"),
            input_tokens=1,
            output_tokens=1,
            rejected_before_work=False,
        )


def test_malformed_cost_stays_uncertain_and_is_not_released(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    settings, store, documents, job_id = _prepare(tmp_path)
    transport = QueueTransport([TransportResponse(200, {}, _chat(_absent(), cost="not-a-decimal"))])
    _run(settings, store, documents, transport)
    assert len(transport.calls) == 1
    assert store.job(job_id).status == "completed"
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["committed"]
    assert Decimal(str(ledger["rows"][0]["debited_usd"])) == Decimal(str(ledger["rows"][0]["reserved_usd"]))
    assert ledger["rows"][0]["note"] == "provider cost was malformed; debited the reserve"
    assert ledger["rows"][0]["provider_usd"] == "not-a-decimal"
    assert _responses(store, job_id) == 1
    assert "not-a-decimal" not in capsys.readouterr().out


def test_pre_dispatch_lease_expiry_still_releases(tmp_path: Path) -> None:
    _settings_obj, store, _documents, job_id = _prepare(tmp_path)
    start = datetime(2026, 12, 13, tzinfo=UTC)
    assert store.claim_next("worker-a", now=start, lease_seconds=10) is not None
    store.try_reserve(
        job_id=job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=CAP,
        now=start,
        lease_owner="worker-a",
    )
    store.recover(now=start.replace(minute=1))
    job = store.job(job_id)
    assert job is not None
    assert job.status == "queued"
    assert job.provider_dispatched is False
    assert _ledger(store, job_id)["states"] == ["released"]
    assert store.holds() == 0


def test_stored_response_reconciles_once_and_a_restart_does_not_call_again(tmp_path: Path) -> None:
    _settings_obj, store, documents, job_id = _prepare(tmp_path)
    documents.close()
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "crash"],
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
    assert store.job(job_id).status == "running"
    assert _ledger(store, job_id)["states"] == ["reserved"]
    recovered = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "recover"],
        cwd=ROOT,
        env=_child_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert recovered.returncode == 0, recovered.stderr
    summary = json.loads(recovered.stdout)
    assert summary == {"calls": 1, "recover_calls": 0}
    assert store.job(job_id).status == "outcome_unknown"
    held = _ledger(store, job_id)
    assert held["states"] == ["uncertain"]
    assert held["rows"][0]["debited_usd"] is None
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    reconcile_job(job_id, store=store, documents=documents, settings=_settings(tmp_path), parser=FakeParser())
    finished = _ledger(store, job_id)
    body = _result_json(store, job_id)
    assert store.job(job_id).status == "completed"
    assert finished["states"] == ["committed"]
    assert Decimal(str(finished["rows"][0]["debited_usd"])) == FAKE_COST
    with pytest.raises(ApiError, match="uncertain"):
        reconcile_job(job_id, store=store, documents=documents, settings=_settings(tmp_path), parser=FakeParser())
    with pytest.raises(InvalidTransition):
        store.complete_job(job_id, {"job_id": job_id, "fields_json": "rewritten"})
    assert _result_json(store, job_id) == body
    assert _ledger(store, job_id)["rows"][0]["debited_usd"] == finished["rows"][0]["debited_usd"]
    assert _responses(store, job_id) == 1


def test_uncertain_timeout_is_not_claimed_by_a_new_process(tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path)
    transport = QueueTransport([TimeoutError("read timeout")])
    with pytest.raises(ProviderError):
        _run(settings, store, documents, transport)
    documents.close()
    assert len(transport.calls) == 1
    before = _ledger(store, job_id)
    recovered = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "recover-timeout"],
        cwd=ROOT,
        env=_child_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert recovered.returncode == 0, recovered.stderr
    assert json.loads(recovered.stdout) == {"recover_calls": 0}
    assert store.job(job_id).status == "outcome_unknown"
    after = _ledger(store, job_id)
    assert after["states"] == ["uncertain"]
    assert after["holds"] == before["holds"]
    assert after["rows"][0]["debited_usd"] is None


def _child_env(root: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    env["CONTRACTIQ_PHASE16_ROOT"] = str(root)
    env.pop("OPENROUTER_API_KEY", None)
    return env


def _child_main(mode: str) -> None:
    root = Path(os.environ["CONTRACTIQ_PHASE16_ROOT"])
    settings = _settings(root)
    store = ServingStore(root / "serving.sqlite")
    documents = DocumentRepository(root / "documents.sqlite", root / "blobs")
    calls = root / "provider_calls.txt"
    if mode == "crash":
        event = TransportResponse(200, {}, _chat(_absent(), cost="0.01", generation_id="gen-ok"))

        class _Once:
            def __call__(self, request: PreparedRequest) -> TransportResponse:
                del request
                current = int(calls.read_text(encoding="utf-8")) if calls.exists() else 0
                calls.write_text(str(current + 1), encoding="utf-8")
                return event

        original = store.save_provider_response

        def _save_and_stop(**kwargs) -> None:
            original(**kwargs)
            os.kill(os.getpid(), signal.SIGKILL)

        store.save_provider_response = _save_and_stop  # type: ignore[method-assign]
        run_once(
            store=store,
            documents=documents,
            settings=settings,
            model=serving_client(
                settings,
                api_key=DUMMY_KEY,
                base_url="http://provider.invalid/v1",
                transport=_Once(),
                sleeper=lambda _delay: None,
            ),
            parser=FakeParser(),
        )
        return

    seen = {"n": 0}

    class _Refuse:
        def __call__(self, request: PreparedRequest) -> TransportResponse:
            del request
            seen["n"] += 1
            raise AssertionError("recovery issued a provider call")

    run_once(
        store=store,
        documents=documents,
        settings=settings,
        model=serving_client(
            settings,
            api_key=DUMMY_KEY,
            base_url="http://provider.invalid/v1",
            transport=_Refuse(),
            sleeper=lambda _delay: None,
        ),
        parser=FakeParser(),
        now=FAR_FUTURE,
    )
    if mode == "recover":
        print(json.dumps({"calls": int(calls.read_text(encoding="utf-8")), "recover_calls": seen["n"]}))
        return
    print(json.dumps({"recover_calls": seen["n"]}))


if __name__ == "__main__":
    _child_main(sys.argv[1])
