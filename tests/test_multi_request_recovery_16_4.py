"""Each serving request keeps its own reservation, response, and settlement. No network."""

import json
import os
import signal
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pytest

from contractiq.api.errors import ApiError
from contractiq.api.executor import ServingRetryError, execute_job, reconcile_job
from contractiq.api.lifecycle import InvalidTransition
from contractiq.api.store import ServingStore
from contractiq.api.worker import run_once, serving_client
from contractiq.catalog.fields import load_catalog
from contractiq.config import OUTPUT_TOKEN_RESERVE, PRIMARY_MODEL_ID, Settings
from contractiq.cost import estimate_cost
from contractiq.extraction.budget import BudgetController
from contractiq.extraction.context import FullDocumentContext
from contractiq.extraction.errors import BudgetExhausted, ProviderError
from contractiq.extraction.openrouter import OpenRouterModel, PreparedRequest, TransportResponse
from contractiq.extraction.pipeline import ExtractionPipeline
from contractiq.extraction.prompt import load_prompt, render_user
from contractiq.extraction.tokens import estimate_tokens
from contractiq.ingestion.store import DocumentRepository
from contractiq.logging import configure_logging
from contractiq.parsing.document import assemble_document

ROOT = Path(__file__).resolve().parents[1]
CAP = Decimal("1.00")
FIRST_COST = Decimal("0.01")
REPAIR_COST = Decimal("0.02")
DUMMY_KEY = "sk-or-phase16-dummy"
PAGE = "Governed by Delaware. " * 5
SECRET = "PHASE16_SECRET_PAYLOAD"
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


def _chat(content: str, *, cost: object, generation_id: str) -> bytes:
    usage: dict[str, object] = {"prompt_tokens": 20, "completion_tokens": 10}
    if cost is not None:
        usage["cost"] = cost
    return json.dumps(
        {
            "id": generation_id,
            "model": "openai/gpt-test-snapshot",
            "provider": "FakeProvider",
            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            "usage": usage,
        }
    ).encode()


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
    job = store.create_job(tenant_id="tenant-a", document_id=stored.document_id, requested_model=PRIMARY_MODEL_ID)
    return settings, store, documents, job.job_id


def _client(settings: Settings, transport: QueueTransport) -> OpenRouterModel:
    return serving_client(
        settings,
        api_key=DUMMY_KEY,
        base_url="http://provider.invalid/v1",
        transport=transport,
        sleeper=transport.sleep,
        max_retries=4,
    )


def _run(settings, store, documents, transport: QueueTransport):
    return run_once(
        store=store,
        documents=documents,
        settings=settings,
        model=_client(settings, transport),
        parser=FakeParser(),
    )


def _rows(store: ServingStore, job_id: str) -> tuple[list[sqlite3.Row], list[sqlite3.Row]]:
    connection = sqlite3.connect(store.path)
    connection.row_factory = sqlite3.Row
    reservations = list(
        connection.execute(
            """
            SELECT reservation_id, state, reserved_usd, debited_usd, provider_usd, note, dispatched
            FROM budget_reservations WHERE job_id = ? ORDER BY created_at
            """,
            (job_id,),
        )
    )
    responses = list(
        connection.execute(
            """
            SELECT request_id, reservation_id, generation_id, provider_usd, content, document_sha256
            FROM provider_responses WHERE job_id = ? ORDER BY created_at, request_id
            """,
            (job_id,),
        )
    )
    connection.close()
    return reservations, responses


def _result(store: ServingStore, job_id: str) -> sqlite3.Row | None:
    connection = sqlite3.connect(store.path)
    connection.row_factory = sqlite3.Row
    row = connection.execute(
        "SELECT generation_id, fields_json, debited_usd FROM job_results WHERE job_id = ?",
        (job_id,),
    ).fetchone()
    connection.close()
    return row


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


def _invalid(cost: str = "0.01") -> TransportResponse:
    return TransportResponse(200, {}, _chat('{"fields":[]}', cost=cost, generation_id="gen-initial"))


def _valid(cost: str = "0.02") -> TransportResponse:
    return TransportResponse(200, {}, _chat(_absent(), cost=cost, generation_id="gen-repair"))


def test_repair_timeout_keeps_the_initial_response_and_the_repair_hold(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging("INFO")
    settings, store, documents, job_id = _prepare(tmp_path)
    transport = QueueTransport([_invalid(), TimeoutError(f"{SECRET} {DUMMY_KEY} {PAGE}")])
    with pytest.raises(ProviderError):
        _run(settings, store, documents, transport)
    assert len(transport.calls) == 2
    assert len({call.headers["X-Request-Id"] for call in transport.calls}) == 2
    job = store.job(job_id)
    assert job is not None
    assert job.status == "outcome_unknown"
    assert job.error_code == "repair_outcome_unconfirmed"
    reservations, responses = _rows(store, job_id)
    assert [str(row["state"]) for row in reservations] == ["committed", "uncertain"]
    assert Decimal(str(reservations[0]["debited_usd"])) == FIRST_COST
    assert reservations[1]["debited_usd"] is None
    assert int(reservations[1]["dispatched"]) == 1
    assert Decimal(str(reservations[1]["reserved_usd"])) > Decimal(str(reservations[0]["reserved_usd"]))
    assert len(responses) == 1
    assert responses[0]["generation_id"] == "gen-initial"
    assert responses[0]["content"] == '{"fields":[]}'
    assert responses[0]["reservation_id"] == reservations[0]["reservation_id"]
    initial = responses[0]["content"]
    documents.close()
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
    assert json.loads(recovered.stdout) == {"recover_calls": 0}
    assert store.job(job_id).status == "outcome_unknown"
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    with pytest.raises(ApiError, match="no stored response"):
        reconcile_job(job_id, store=store, documents=documents, settings=settings, parser=FakeParser())
    again, stored = _rows(store, job_id)
    assert [str(row["state"]) for row in again] == ["committed", "uncertain"]
    assert Decimal(str(again[0]["debited_usd"])) == FIRST_COST
    assert again[1]["debited_usd"] is None
    assert stored[0]["content"] == initial
    assert store.holds() == FIRST_COST + Decimal(str(again[1]["reserved_usd"]))
    captured = capsys.readouterr().out
    assert SECRET not in captured
    assert DUMMY_KEY not in captured
    assert PAGE not in captured
    assert '{"fields":[]}' not in captured


def test_stored_repair_reconciles_once_and_does_not_replace_the_initial_response(tmp_path: Path) -> None:
    _settings_obj, store, documents, job_id = _prepare(tmp_path)
    documents.close()
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "crash-repair"],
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
    reservations, responses = _rows(store, job_id)
    assert [str(row["state"]) for row in reservations] == ["committed", "reserved"]
    assert Decimal(str(reservations[0]["debited_usd"])) == FIRST_COST
    assert reservations[1]["debited_usd"] is None
    assert [row["generation_id"] for row in responses] == ["gen-initial", "gen-repair"]
    assert responses[0]["content"] == '{"fields":[]}'
    assert responses[0]["request_id"] != responses[1]["request_id"]
    initial_content = responses[0]["content"]
    repair_content = responses[1]["content"]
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
    assert json.loads(recovered.stdout) == {"calls": 2, "recover_calls": 0}
    assert store.job(job_id).error_code == "repair_response_not_finalized"
    held, stored = _rows(store, job_id)
    assert [str(row["state"]) for row in held] == ["committed", "uncertain"]
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    settings = _settings(tmp_path)
    with pytest.raises(ApiError, match="generation id"):
        reconcile_job(
            job_id,
            store=store,
            documents=documents,
            settings=settings,
            parser=FakeParser(),
            expected_generation_id="gen-initial",
        )
    connection = sqlite3.connect(store.path)
    connection.execute(
        "UPDATE provider_responses SET document_sha256 = ? WHERE generation_id = 'gen-repair'",
        ("not-this-document",),
    )
    connection.commit()
    connection.close()
    with pytest.raises(ApiError, match="document"):
        reconcile_job(
            job_id,
            store=store,
            documents=documents,
            settings=settings,
            parser=FakeParser(),
            expected_generation_id="gen-repair",
        )
    connection = sqlite3.connect(store.path)
    connection.execute(
        "UPDATE provider_responses SET document_sha256 = ? WHERE generation_id = 'gen-repair'",
        (store.job(job_id).document_id,),
    )
    connection.commit()
    connection.close()
    unchanged, still = _rows(store, job_id)
    assert Decimal(str(unchanged[0]["debited_usd"])) == FIRST_COST
    assert unchanged[1]["debited_usd"] is None
    assert still[0]["content"] == initial_content
    reconcile_job(
        job_id,
        store=store,
        documents=documents,
        settings=settings,
        parser=FakeParser(),
        expected_generation_id="gen-repair",
    )
    assert store.job(job_id).status == "completed"
    finished, final_responses = _rows(store, job_id)
    assert [Decimal(str(row["debited_usd"])) for row in finished] == [FIRST_COST, REPAIR_COST]
    assert final_responses[0]["content"] == initial_content
    assert final_responses[1]["content"] == repair_content
    result = _result(store, job_id)
    assert result is not None
    assert result["generation_id"] == "gen-repair"
    body = result["fields_json"]
    with pytest.raises(ApiError, match="uncertain"):
        reconcile_job(job_id, store=store, documents=documents, settings=settings, parser=FakeParser())
    with pytest.raises(InvalidTransition):
        store.complete_job(job_id, {"job_id": job_id, "fields_json": "rewritten"})
    assert _result(store, job_id)["fields_json"] == body
    assert [Decimal(str(row["debited_usd"])) for row in _rows(store, job_id)[0]] == [FIRST_COST, REPAIR_COST]


def test_both_requests_settle_independently(tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path)
    transport = QueueTransport([_invalid(), _valid()])
    _run(settings, store, documents, transport)
    assert len(transport.calls) == 2
    assert store.job(job_id).status == "completed"
    reservations, responses = _rows(store, job_id)
    assert [str(row["state"]) for row in reservations] == ["committed", "committed"]
    assert [int(row["dispatched"]) for row in reservations] == [1, 1]
    assert [Decimal(str(row["debited_usd"])) for row in reservations] == [FIRST_COST, REPAIR_COST]
    assert reservations[0]["reservation_id"] != reservations[1]["reservation_id"]
    assert [row["generation_id"] for row in responses] == ["gen-initial", "gen-repair"]
    assert responses[0]["reservation_id"] == reservations[0]["reservation_id"]
    assert responses[1]["reservation_id"] == reservations[1]["reservation_id"]
    assert responses[0]["request_id"] != responses[1]["request_id"]
    assert Decimal(str(reservations[1]["reserved_usd"])) > Decimal(str(reservations[0]["reserved_usd"]))
    assert _result(store, job_id)["generation_id"] == "gen-repair"


def test_repair_is_not_sent_when_its_reservation_is_rejected(tmp_path: Path) -> None:
    cap = _first_reserve(_settings(tmp_path))
    settings, store, documents, job_id = _prepare(tmp_path, cap=cap)
    transport = QueueTransport([_invalid("0.0000001"), _valid()])
    _run(settings, store, documents, transport)
    assert len(transport.calls) == 1
    assert store.job(job_id).status == "failed"
    assert store.job(job_id).error_code == "budget_exhausted"
    reservations, responses = _rows(store, job_id)
    assert len(reservations) == 1
    assert reservations[0]["state"] == "committed"
    assert Decimal(str(reservations[0]["debited_usd"])) == Decimal("0.0000001")
    assert responses[0]["content"] == '{"fields":[]}'


def test_first_overrun_blocks_the_repair_and_the_next_reserve(tmp_path: Path) -> None:
    cap = _first_reserve(_settings(tmp_path))
    assert cap < FIRST_COST
    settings, store, documents, job_id = _prepare(tmp_path, cap=cap)
    transport = QueueTransport([_invalid("0.01"), _valid()])
    _run(settings, store, documents, transport)
    assert len(transport.calls) == 1
    reservations, _responses = _rows(store, job_id)
    assert Decimal(str(reservations[0]["debited_usd"])) == FIRST_COST
    assert "exceeded the reserve" in str(reservations[0]["note"])
    assert store.holds() == FIRST_COST
    other = store.create_job(tenant_id="tenant-a", document_id="b" * 64, requested_model=PRIMARY_MODEL_ID)
    with pytest.raises(BudgetExhausted):
        store.try_reserve(
            job_id=other.job_id,
            estimated_usd=Decimal("0.0000001"),
            reserved_usd=Decimal("0.0000001"),
            cap_usd=cap,
        )


def test_missing_negative_and_malformed_costs_do_not_become_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    settings, store, documents, missing_id = _prepare(tmp_path)
    missing = QueueTransport([TransportResponse(200, {}, _chat(_absent(), cost=None, generation_id="gen-missing"))])
    _run(settings, store, documents, missing)
    missing_row = _rows(store, missing_id)[0][0]
    assert Decimal(str(missing_row["debited_usd"])) == Decimal(str(missing_row["reserved_usd"]))
    assert missing_row["note"] == "provider omitted cost; debited the reserve"
    assert missing_row["provider_usd"] is None

    negative_settings, negative_store, negative_documents, negative_id = _prepare(tmp_path / "negative")
    negative = QueueTransport([TransportResponse(200, {}, _chat(_absent(), cost="-1", generation_id="gen-negative"))])
    _run(negative_settings, negative_store, negative_documents, negative)
    negative_row, negative_responses = _rows(negative_store, negative_id)
    assert Decimal(str(negative_row[0]["debited_usd"])) == Decimal(str(negative_row[0]["reserved_usd"]))
    assert Decimal(str(negative_row[0]["debited_usd"])) > 0
    assert negative_row[0]["provider_usd"] == "-1"
    assert negative_responses[0]["provider_usd"] == "-1"
    assert negative_row[0]["note"] == "provider cost was negative; debited the reserve"

    bad_settings, bad_store, bad_documents, bad_id = _prepare(tmp_path / "malformed")
    bad = QueueTransport(
        [TransportResponse(200, {}, _chat(_absent(), cost="not-a-decimal", generation_id="gen-bad-cost"))]
    )
    _run(bad_settings, bad_store, bad_documents, bad)
    bad_row, bad_responses = _rows(bad_store, bad_id)
    assert bad_store.job(bad_id).status == "completed"
    assert Decimal(str(bad_row[0]["debited_usd"])) == Decimal(str(bad_row[0]["reserved_usd"]))
    assert bad_row[0]["note"] == "provider cost was malformed; debited the reserve"
    assert bad_responses[0]["provider_usd"] == "not-a-decimal"
    assert bad_responses[0]["content"]

    unsafe_settings, unsafe_store, unsafe_documents, unsafe_id = _prepare(tmp_path / "unsafe")
    unsafe = QueueTransport(
        [TransportResponse(200, {}, _chat(_absent(), cost=PAGE, generation_id="gen-unsafe"))]
    )
    _run(unsafe_settings, unsafe_store, unsafe_documents, unsafe)
    unsafe_row, unsafe_responses = _rows(unsafe_store, unsafe_id)
    assert unsafe_row[0]["note"] == "provider cost was malformed; debited the reserve"
    assert unsafe_row[0]["provider_usd"] is None
    assert unsafe_responses[0]["provider_usd"] is None
    assert Decimal(str(unsafe_row[0]["debited_usd"])) > 0
    captured = capsys.readouterr().out
    assert "not-a-decimal" not in captured
    assert PAGE not in captured
    assert DUMMY_KEY not in captured


def test_research_malformed_cost_still_fails_the_extract_and_debits_the_reserve() -> None:
    calls = {"n": 0}

    def transport(_request: PreparedRequest) -> TransportResponse:
        calls["n"] += 1
        return TransportResponse(200, {}, _chat(_absent(), cost="not-a-decimal", generation_id="gen-research"))

    model = OpenRouterModel(
        api_key=DUMMY_KEY,
        base_url="http://provider.invalid/v1",
        max_retries=2,
        transport=transport,
        sleeper=lambda _delay: None,
    )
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
    with pytest.raises(InvalidOperation):
        pipeline.extract_document(document_id="doc", contract_id=None, parsed=document, context=context)
    assert calls["n"] == 1
    assert pipeline.budget.spent_usd > 0
    assert pipeline.budget.entries[0].note == "provider omitted cost; debited the reserve"
    assert pipeline.budget.entries[0].debited_usd != 0


def test_serving_entry_points_reject_a_retrying_client(tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path)
    calls = {"n": 0}

    def transport(_request: PreparedRequest) -> TransportResponse:
        calls["n"] += 1
        raise TimeoutError("serving must not send this")

    retrying = OpenRouterModel(
        api_key=DUMMY_KEY,
        base_url="http://provider.invalid/v1",
        max_retries=2,
        transport=transport,
        sleeper=lambda _delay: None,
    )
    with pytest.raises(ServingRetryError):
        run_once(store=store, documents=documents, settings=settings, model=retrying, parser=FakeParser())
    assert calls["n"] == 0
    assert store.job(job_id).status == "queued"
    assert store.job(job_id).provider_dispatched is False
    claimed = store.claim_next("worker-a", now=datetime(2026, 12, 13, tzinfo=UTC), lease_seconds=30)
    assert claimed is not None
    with pytest.raises(ServingRetryError):
        execute_job(claimed, store=store, documents=documents, settings=settings, model=retrying, parser=FakeParser())
    assert calls["n"] == 0
    assert store.job(job_id).status == "queued"
    assert store.job(job_id).provider_dispatched is False
    forced = serving_client(settings, api_key=DUMMY_KEY, base_url="http://provider.invalid/v1", max_retries=5)
    assert forced._max_retries == 0
    research_calls = {"n": 0}

    def research_transport(_request: PreparedRequest) -> TransportResponse:
        research_calls["n"] += 1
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
    assert settings.max_retries == 2
    assert research_calls["n"] == 3
    assert caught.value.classification == "timeout"
    for name in ("run_pilot.py", "run_dev_eval.py", "run_experiment_6a.py", "run_experiment_6b.py"):
        assert "max_retries=settings.max_retries" in (ROOT / "scripts" / name).read_text(encoding="utf-8")


def test_a_client_without_a_retry_attribute_can_still_run(tmp_path: Path) -> None:
    settings, store, documents, job_id = _prepare(tmp_path)

    class Once:
        def __init__(self) -> None:
            self.calls = 0

        def complete(self, **kwargs) -> None:
            del kwargs
            self.calls += 1
            raise ProviderError("timeout", "down", retryable=True)

    model = Once()
    with pytest.raises(ProviderError):
        run_once(store=store, documents=documents, settings=settings, model=model, parser=FakeParser())
    assert model.calls == 1
    assert store.job(job_id).status == "outcome_unknown"


def test_an_undispatched_repair_reservation_is_released(tmp_path: Path) -> None:
    _settings_obj, store, _documents, job_id = _prepare(tmp_path)
    start = datetime(2026, 12, 13, tzinfo=UTC)
    assert store.claim_next("worker-a", now=start, lease_seconds=10) is not None
    first = store.try_reserve(
        job_id=job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=CAP,
        now=start,
        lease_owner="worker-a",
    )
    store.mark_dispatched(job_id, now=start, lease_seconds=10, lease_owner="worker-a")
    store.commit_reservation(
        first,
        provider_usd=FIRST_COST,
        input_tokens=1,
        output_tokens=1,
        rejected_before_work=False,
        now=start,
        lease_owner="worker-a",
    )
    store.try_reserve(
        job_id=job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.03"),
        cap_usd=CAP,
        now=start,
        lease_owner="worker-a",
    )
    store.recover(now=start.replace(minute=1))
    reservations, _responses = _rows(store, job_id)
    assert store.job(job_id).status == "outcome_unknown"
    assert store.job(job_id).error_code == "repair_outcome_unconfirmed"
    assert [str(row["state"]) for row in reservations] == ["committed", "released"]
    assert Decimal(str(reservations[0]["debited_usd"])) == FIRST_COST
    assert reservations[1]["note"] == "released before dispatch"
    assert store.holds() == FIRST_COST


def test_saving_the_same_request_id_does_not_overwrite_the_first_response(tmp_path: Path) -> None:
    _settings_obj, store, _documents, job_id = _prepare(tmp_path)
    start = datetime(2026, 12, 13, tzinfo=UTC)
    assert store.claim_next("worker-a", now=start, lease_seconds=30) is not None
    reservation_id = store.try_reserve(
        job_id=job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=CAP,
        now=start,
        lease_owner="worker-a",
    )
    store.mark_dispatched(job_id, now=start, lease_seconds=30, lease_owner="worker-a")
    store.save_provider_response(
        request_id="req-initial",
        job_id=job_id,
        reservation_id=reservation_id,
        generation_id="gen-initial",
        actual_model="openai/gpt-test-snapshot",
        provider="FakeProvider",
        input_tokens=1,
        output_tokens=1,
        provider_usd=FIRST_COST,
        content='{"fields":[]}',
        document_sha256=store.job(job_id).document_id,
        now=start,
        lease_owner="worker-a",
    )
    with pytest.raises(sqlite3.IntegrityError):
        store.save_provider_response(
            request_id="req-initial",
            job_id=job_id,
            reservation_id=reservation_id,
            generation_id="gen-repair",
            actual_model="openai/gpt-test-snapshot",
            provider="FakeProvider",
            input_tokens=1,
            output_tokens=1,
            provider_usd=REPAIR_COST,
            content=_absent(),
            document_sha256=store.job(job_id).document_id,
            now=start,
            lease_owner="worker-a",
        )
    _reservations, responses = _rows(store, job_id)
    assert len(responses) == 1
    assert responses[0]["content"] == '{"fields":[]}'
    assert responses[0]["generation_id"] == "gen-initial"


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
    if mode == "crash-repair":
        events = [_invalid(), _valid()]

        class _Sequence:
            def __init__(self) -> None:
                self.index = 0

            def __call__(self, request: PreparedRequest) -> TransportResponse:
                del request
                event = events[self.index]
                self.index += 1
                calls.write_text(str(self.index), encoding="utf-8")
                return event

        original = store.save_provider_response

        def _save_and_maybe_stop(**kwargs) -> None:
            original(**kwargs)
            if kwargs.get("generation_id") == "gen-repair":
                os.kill(os.getpid(), signal.SIGKILL)

        store.save_provider_response = _save_and_maybe_stop  # type: ignore[method-assign]
        run_once(
            store=store,
            documents=documents,
            settings=settings,
            model=serving_client(
                settings,
                api_key=DUMMY_KEY,
                base_url="http://provider.invalid/v1",
                transport=_Sequence(),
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
    if calls.exists():
        print(json.dumps({"calls": int(calls.read_text(encoding="utf-8")), "recover_calls": seen["n"]}))
        return
    print(json.dumps({"recover_calls": seen["n"]}))


if __name__ == "__main__":
    _child_main(sys.argv[1])
