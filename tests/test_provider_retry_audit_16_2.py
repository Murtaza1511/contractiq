"""Fake-transport audit of provider retries and budget debits. No network."""

import json
import os
import signal
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, UTC
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pytest

from contractiq.api.executor import reconcile_job
from contractiq.api.store import ServingStore
from contractiq.api.worker import run_once
from contractiq.catalog.fields import load_catalog
from contractiq.config import Settings
from contractiq.extraction.errors import ProviderError
from contractiq.extraction.openrouter import ConnectionFailed, OpenRouterModel, PreparedRequest, TransportResponse
from contractiq.ingestion.store import DocumentRepository
from contractiq.logging import configure_logging
from contractiq.parsing.document import assemble_document

CAP = Decimal("1.00")
SAFETY = Decimal("2")
RESERVE = Decimal("0.0044304")
PAGE = "Governed by Delaware. " * 5
DUMMY_KEY = "sk-or-phase16-dummy"
ROOT = Path(__file__).resolve().parents[1]
FAR_FUTURE = datetime(2099, 1, 1, tzinfo=UTC)
MAX_RETRIES = 2


class FakeParser:
    def parse(self, path: Path):
        del path
        return assemble_document("pypdfium2", "5.15.2", [PAGE])


class QueueTransport:
    def __init__(self, events: list, database: Path) -> None:
        self.events = list(events)
        self.database = database
        self.calls: list[PreparedRequest] = []
        self.sleeps: list[float] = []
        self.states: list[tuple[str, ...]] = []

    def __call__(self, request: PreparedRequest) -> TransportResponse:
        connection = sqlite3.connect(self.database)
        job = connection.execute("SELECT status, provider_dispatched FROM jobs").fetchone()
        states = tuple(
            str(row[0])
            for row in connection.execute("SELECT state FROM budget_reservations ORDER BY created_at")
        )
        connection.close()
        assert job is not None
        assert job[0] == "running"
        assert job[1] == 1
        assert request.body is not None and request.url.startswith("http://provider.invalid/")
        self.states.append(states)
        self.calls.append(request)
        if not self.events:
            raise AssertionError("the client made an attempt that was not scripted")
        event = self.events.pop(0)
        if isinstance(event, BaseException):
            raise event
        return event

    def sleep(self, delay: float) -> None:
        self.sleeps.append(delay)


def _settings(root: Path, *, cap: Decimal = CAP) -> Settings:
    return Settings(
        _env_file=None,
        openrouter_api_key="",
        data_dir=root,
        serving_budget_usd=cap,
        serving_lease_seconds=30,
        cost_safety_multiplier=SAFETY,
        max_retries=MAX_RETRIES,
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


def _chat(content: str, *, cost: object = "0.01", generation_id: str | None = "gen-16-2") -> bytes:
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


def _prepare(root: Path, *, cap: Decimal = CAP) -> tuple[Settings, ServingStore, DocumentRepository, str]:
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
        requested_model="~openai/gpt-luna-latest",
    )
    return settings, store, documents, job.job_id


def _ledger(store: ServingStore, job_id: str) -> dict:
    connection = sqlite3.connect(store.path)
    connection.row_factory = sqlite3.Row
    rows = list(
        connection.execute(
            """
            SELECT state, reserved_usd, debited_usd, provider_usd, note
            FROM budget_reservations WHERE job_id = ? ORDER BY created_at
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

    return {
        "rows": rows,
        "states": [str(row["state"]) for row in rows],
        "notes": [row["note"] for row in rows],
        "reserved": _sum("reserved", "reserved_usd"),
        "uncertain": _sum("uncertain", "reserved_usd"),
        "committed": _sum("committed", "debited_usd"),
        "released": _sum("released", "reserved_usd"),
        "holds": store.holds(),
    }


def _responses(store: ServingStore, job_id: str) -> list[sqlite3.Row]:
    connection = sqlite3.connect(store.path)
    connection.row_factory = sqlite3.Row
    rows = list(
        connection.execute(
            "SELECT request_id, generation_id, provider_usd, content FROM provider_responses WHERE job_id = ? ORDER BY created_at",
            (job_id,),
        )
    )
    connection.close()
    return rows


def _client(transport: QueueTransport) -> OpenRouterModel:
    return OpenRouterModel(
        api_key=DUMMY_KEY,
        base_url="http://provider.invalid/v1",
        max_retries=0,
        transport=transport,
        sleeper=transport.sleep,
    )


def _status(code: int) -> TransportResponse:
    return TransportResponse(code, {}, b'{"id":"gen-hidden"}')


def _post_ids(transport: QueueTransport) -> list[str]:
    return [
        call.headers["X-Request-Id"]
        for call in transport.calls
        if call.url.endswith("/chat/completions")
    ]


@dataclass(frozen=True)
class Case:
    name: str
    events: tuple
    http_attempts: int
    logical_requests: int
    sleeps: tuple[float, ...]
    states_at_calls: tuple[tuple[str, ...], ...]
    job_status: str
    error_code: str | None
    response_rows: int
    debit: Decimal
    note: str


def _cases() -> list[Case]:
    held = ("reserved",)
    single = Case(
        name="",
        events=(),
        http_attempts=1,
        logical_requests=1,
        sleeps=(),
        states_at_calls=(held,),
        job_status="outcome_unknown",
        error_code="provider_outcome_unconfirmed",
        response_rows=0,
        debit=RESERVE,
        note="",
    )

    def _copy(base: Case, name: str, events: tuple, **changes) -> Case:
        data = base.__dict__ | {"name": name, "events": events} | changes
        return Case(**data)

    return [
        _copy(single, "connection_before_transmission", (ConnectionFailed("before transmission"),)),
        _copy(single, "connection_reset_after_transmission", (ConnectionFailed("after transmission"),)),
        _copy(single, "read_timeout", (TimeoutError("read timeout"),)),
        _copy(single, "http_408", (_status(408),)),
        _copy(single, "http_429", (_status(429),)),
        _copy(single, "http_500", (_status(500),)),
        _copy(single, "http_502", (_status(502),)),
        _copy(single, "http_503", (_status(503),)),
        _copy(single, "http_504", (_status(504),)),
        _copy(single, "auth_401", (TransportResponse(401, {}, b"unauthorized"),)),
        _copy(single, "malformed_json", (TransportResponse(200, {}, b"not-json"),)),
        _copy(
            single,
            "schema_invalid",
            (
                TransportResponse(200, {}, _chat('{"fields":[]}', cost="0.01", generation_id="gen-bad")),
                TransportResponse(200, {}, _chat(_absent(), cost="0.02", generation_id="gen-repair")),
            ),
            http_attempts=2,
            logical_requests=2,
            states_at_calls=(("reserved",), ("committed", "reserved")),
            job_status="completed",
            error_code=None,
            response_rows=2,
            debit=Decimal("0.03"),
            note="provider cost exceeded the reserve; debited the provider usage cost",
        ),
        _copy(
            single,
            "success",
            (TransportResponse(200, {}, _chat(_absent(), cost="0.01", generation_id="gen-ok")),),
            job_status="completed",
            error_code=None,
            response_rows=1,
            debit=Decimal("0.01"),
            note="provider cost exceeded the reserve; debited the provider usage cost",
        ),
    ]


@pytest.mark.parametrize("case", _cases(), ids=lambda case: case.name)
def test_retry_matrix(case: Case, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    settings, store, documents, job_id = _prepare(tmp_path)
    transport = QueueTransport(list(case.events), store.path)
    if case.job_status == "outcome_unknown":
        with pytest.raises(ProviderError):
            run_once(
                store=store,
                documents=documents,
                settings=settings,
                model=_client(transport),
                parser=FakeParser(),
            )
    else:
        run_once(
            store=store,
            documents=documents,
            settings=settings,
            model=_client(transport),
            parser=FakeParser(),
        )
    assert transport.events == []
    assert len(transport.calls) == case.http_attempts
    assert transport.sleeps == list(case.sleeps)
    assert transport.states == list(case.states_at_calls)
    post_ids = _post_ids(transport)
    assert len(post_ids) == case.http_attempts
    assert len(set(post_ids)) == case.logical_requests
    assert all(call.headers.get("Idempotency-Key") is None for call in transport.calls)
    job = store.job(job_id)
    assert job is not None
    assert job.status == case.job_status
    assert job.error_code == case.error_code
    assert job.provider_dispatched is True
    ledger = _ledger(store, job_id)
    if case.job_status == "outcome_unknown":
        assert ledger["states"] == ["uncertain"]
        assert ledger["uncertain"] == case.debit
        assert ledger["committed"] == 0
        assert ledger["notes"] == [None]
    else:
        assert ledger["states"] == ["committed"] * (2 if case.name == "schema_invalid" else 1)
        assert ledger["committed"] == case.debit
        assert ledger["uncertain"] == 0
        assert ledger["notes"] == [case.note] * len(ledger["notes"])
    assert ledger["released"] == 0
    assert ledger["reserved"] == 0
    assert ledger["holds"] == case.debit
    reserved_amounts = [Decimal(str(row["reserved_usd"])) for row in ledger["rows"]]
    if case.name == "schema_invalid":
        assert reserved_amounts == [RESERVE, _repair_reserve()]
    else:
        assert reserved_amounts == [RESERVE]
    stored = _responses(store, job_id)
    assert len(stored) == case.response_rows
    assert "gen-hidden" not in capsys.readouterr().out
    assert DUMMY_KEY not in capsys.readouterr().out
    assert PAGE not in capsys.readouterr().out


def test_retries_reuse_one_request_id_and_do_not_read_an_error_generation_id(tmp_path: Path) -> None:
    _settings_obj, store, documents, job_id = _prepare(tmp_path)
    transport = QueueTransport([_status(500), _status(500), _status(500)], store.path)
    with pytest.raises(ProviderError):
        run_once(store=store, documents=documents, settings=_settings_obj, model=_client(transport), parser=FakeParser())
    assert len(transport.calls) == 1
    body = json.loads(transport.calls[0].body.decode())
    assert "idempotency" not in body
    assert body["seed"] == 20261211
    assert len({call.headers["X-Request-Id"] for call in transport.calls}) == 1
    assert _responses(store, job_id) == []
    source = (ROOT / "src" / "contractiq" / "extraction" / "openrouter.py").read_text(encoding="utf-8")
    assert "Idempotency-Key" not in source
    assert "idempotency" not in source.casefold()


def test_retry_after_header_sets_the_delay_without_a_network_call() -> None:
    calls = {"n": 0}

    def transport(request: PreparedRequest) -> TransportResponse:
        del request
        calls["n"] += 1
        if calls["n"] == 1:
            return TransportResponse(429, {"Retry-After": "4"}, b"slow")
        return TransportResponse(200, {}, _chat("{}", cost="0.01"))

    sleeps: list[float] = []
    client = OpenRouterModel(
        api_key=DUMMY_KEY,
        base_url="http://provider.invalid/v1",
        max_retries=1,
        transport=transport,
        sleeper=sleeps.append,
    )
    completion = client.complete(
        model="~openai/gpt-luna-latest",
        system="s",
        user="u",
        json_schema={"type": "object"},
        schema_name="contract_extraction",
        timeout_s=1,
        request_id="req-retry-after",
    )
    assert calls["n"] == 2
    assert sleeps == [4.0]
    assert completion.transport_retries == 1


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (401, b"unauthorized"),
        (403, b"forbidden"),
        (402, b"payment"),
        (400, b"bad request"),
        (404, b"unknown parameter"),
    ],
)
def test_classified_rejections_hold_the_reserve_after_dispatch(status: int, body: bytes, tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path)
    transport = QueueTransport([TransportResponse(status, {}, body)], store.path)
    with pytest.raises(ProviderError):
        run_once(store=store, documents=documents, settings=settings, model=_client(transport), parser=FakeParser())
    assert len(transport.calls) == 1
    assert transport.sleeps == []
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["uncertain"]
    assert ledger["uncertain"] == RESERVE
    assert ledger["committed"] == 0
    assert ledger["released"] == 0
    assert store.job(job_id).status == "outcome_unknown"
    assert _responses(store, job_id) == []


def test_plain_404_debits_the_reserve(tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path)
    transport = QueueTransport([TransportResponse(404, {}, b"missing")], store.path)
    with pytest.raises(ProviderError):
        run_once(store=store, documents=documents, settings=settings, model=_client(transport), parser=FakeParser())
    assert len(transport.calls) == 1
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["uncertain"]
    assert ledger["uncertain"] == RESERVE
    assert ledger["committed"] == 0


def test_missing_cost_without_a_generation_id_debits_the_reserve(tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path)
    event = TransportResponse(200, {}, _chat(_absent(), cost=None, generation_id=None))
    transport = QueueTransport([event], store.path)
    run_once(store=store, documents=documents, settings=settings, model=_client(transport), parser=FakeParser())
    assert len(transport.calls) == 1
    assert store.job(job_id).status == "completed"
    ledger = _ledger(store, job_id)
    assert ledger["committed"] == RESERVE
    assert ledger["notes"] == ["provider omitted cost; debited the reserve"]
    assert _responses(store, job_id)[0]["provider_usd"] is None


def test_serving_does_not_look_up_a_missing_cost(tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path)
    events = [
        TransportResponse(200, {}, _chat(_absent(), cost=None, generation_id="gen-lookup")),
        TransportResponse(200, {}, json.dumps({"data": {"total_cost": "0.03"}}).encode()),
    ]
    transport = QueueTransport(events, store.path)
    run_once(store=store, documents=documents, settings=settings, model=_client(transport), parser=FakeParser())
    assert [call.method for call in transport.calls] == ["POST"]
    assert store.job(job_id).status == "completed"
    ledger = _ledger(store, job_id)
    assert ledger["committed"] == RESERVE
    assert ledger["notes"] == ["provider omitted cost; debited the reserve"]
    seen: list[PreparedRequest] = []

    def lookup(request: PreparedRequest) -> TransportResponse:
        seen.append(request)
        return TransportResponse(200, {}, json.dumps({"data": {"total_cost": "0.03"}}).encode())

    client = OpenRouterModel(
        api_key=DUMMY_KEY,
        base_url="http://provider.invalid/v1",
        max_retries=MAX_RETRIES,
        transport=lookup,
        sleeper=lambda _delay: None,
    )
    assert client.reported_cost("gen-lookup", timeout_s=1) == Decimal("0.03")
    assert seen[0].method == "GET"
    assert seen[0].url.endswith("/generation?id=gen-lookup")

    def broken(_request: PreparedRequest) -> TransportResponse:
        return TransportResponse(200, {}, json.dumps({"data": {"total_cost": "not-a-decimal"}}).encode())

    with pytest.raises(InvalidOperation):
        OpenRouterModel(
            api_key=DUMMY_KEY,
            base_url="http://provider.invalid/v1",
            max_retries=MAX_RETRIES,
            transport=broken,
            sleeper=lambda _delay: None,
        ).reported_cost("gen-lookup", timeout_s=1)


def test_negative_provider_cost_debits_the_reserve(tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path)
    event = TransportResponse(200, {}, _chat(_absent(), cost="-1", generation_id="gen-negative"))
    transport = QueueTransport([event], store.path)
    run_once(store=store, documents=documents, settings=settings, model=_client(transport), parser=FakeParser())
    ledger = _ledger(store, job_id)
    assert store.job(job_id).status == "completed"
    assert ledger["committed"] == RESERVE
    assert ledger["notes"] == ["provider cost was negative; debited the reserve"]
    assert _responses(store, job_id)[0]["provider_usd"] == "-1"


def test_malformed_usage_cost_keeps_the_response_and_debits_the_reserve(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO")
    settings, store, documents, job_id = _prepare(tmp_path)
    event = TransportResponse(200, {}, _chat(_absent(), cost="not-a-decimal", generation_id="gen-bad-cost"))
    transport = QueueTransport([event], store.path)
    run_once(store=store, documents=documents, settings=settings, model=_client(transport), parser=FakeParser())
    assert len(transport.calls) == 1
    job = store.job(job_id)
    assert job is not None
    assert job.status == "completed"
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["committed"]
    assert ledger["committed"] == RESERVE
    assert ledger["notes"] == ["provider cost was malformed; debited the reserve"]
    stored = _responses(store, job_id)
    assert len(stored) == 1
    assert stored[0]["provider_usd"] == "not-a-decimal"
    assert stored[0]["generation_id"] == "gen-bad-cost"
    assert "not-a-decimal" not in capsys.readouterr().out


def _repair_reserve() -> Decimal:
    from contractiq.cost import estimate_cost
    from contractiq.extraction.context import FullDocumentContext
    from contractiq.extraction.prompt import load_prompt, render_user
    from contractiq.extraction.tokens import estimate_tokens
    from contractiq.config import OUTPUT_TOKEN_RESERVE

    parsed = FakeParser().parse(Path("."))
    catalog = load_catalog()
    context = FullDocumentContext().build(parsed, catalog.active_fields, 180_000)
    prompt = load_prompt("v001")
    user = render_user(prompt, catalog.active_fields, context.windows[0].shown_text)
    detail = "schema validation failed: 1 errors"
    repair_user = (
        user
        + "\n\nThe previous response failed schema validation: "
        + detail
        + "\nReturn one JSON object that matches the schema. Do not switch to prose."
    )
    tokens = estimate_tokens(prompt.system) + estimate_tokens(repair_user)
    estimate = estimate_cost("~openai/gpt-luna-latest", tokens, OUTPUT_TOKEN_RESERVE)
    assert estimate.estimated_usd is not None
    return estimate.estimated_usd * SAFETY


def test_one_reserve_does_not_cover_a_repair_when_the_cap_is_one_reserve(tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path, cap=RESERVE)
    event = TransportResponse(200, {}, _chat('{"fields":[]}', cost="0.01", generation_id="gen-bad"))
    transport = QueueTransport([event], store.path)
    run_once(store=store, documents=documents, settings=settings, model=_client(transport), parser=FakeParser())
    assert len(transport.calls) == 1
    job = store.job(job_id)
    assert job is not None
    assert job.status == "failed"
    assert job.error_code == "budget_exhausted"
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["committed"]
    assert ledger["committed"] == Decimal("0.01")
    assert ledger["holds"] == Decimal("0.01")
    assert len(_responses(store, job_id)) == 1
    assert store.result_for("tenant-a", job_id) is None


def test_crash_after_the_response_is_stored_debits_only_on_reconcile(tmp_path: Path) -> None:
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
    job = store.job(job_id)
    assert job is not None
    assert job.status == "running"
    assert job.provider_dispatched is True
    ledger = _ledger(store, job_id)
    assert ledger["states"] == ["reserved"]
    assert ledger["reserved"] == RESERVE
    assert ledger["committed"] == 0
    stored = _responses(store, job_id)
    assert len(stored) == 1
    assert stored[0]["provider_usd"] == "0.01"
    assert stored[0]["generation_id"] == "gen-ok"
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
    assert json.loads(recovered.stdout)["calls"] == 1
    assert store.job(job_id).status == "outcome_unknown"
    held = _ledger(store, job_id)
    assert held["states"] == ["uncertain"]
    assert held["uncertain"] == RESERVE
    assert held["committed"] == 0
    reconcile_job(
        job_id,
        store=store,
        documents=DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs"),
        settings=_settings(tmp_path),
        parser=FakeParser(),
    )
    finished = _ledger(store, job_id)
    assert store.job(job_id).status == "completed"
    assert finished["states"] == ["committed"]
    assert finished["committed"] == Decimal("0.01")
    assert finished["uncertain"] == 0
    assert len(_responses(store, job_id)) == 1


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
            model=_client_for_child(_Once()),
            parser=FakeParser(),
        )
        return
    model_calls = {"n": 0}

    class _Refuse:
        def __call__(self, request: PreparedRequest) -> TransportResponse:
            del request
            model_calls["n"] += 1
            raise AssertionError("recovery issued a provider call")

    run_once(
        store=store,
        documents=documents,
        settings=settings,
        model=_client_for_child(_Refuse()),
        parser=FakeParser(),
        now=FAR_FUTURE,
    )
    print(json.dumps({"calls": int(calls.read_text(encoding="utf-8")), "recover_calls": model_calls["n"]}))


def _client_for_child(transport) -> OpenRouterModel:
    return OpenRouterModel(
        api_key=DUMMY_KEY,
        base_url="http://provider.invalid/v1",
        max_retries=0,
        transport=transport,
        sleeper=lambda _delay: None,
    )


if __name__ == "__main__":
    _child_main(sys.argv[1])
