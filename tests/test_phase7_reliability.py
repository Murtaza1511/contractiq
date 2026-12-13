"""Reliability tests for ingestion, budget, provider errors, and persistence. No network."""

import json
import sqlite3
import threading
from decimal import Decimal
from pathlib import Path

import pytest
import urllib.error

from contractiq.catalog.fields import load_catalog
from contractiq.extraction.budget import BudgetController
from contractiq.extraction.context import FullDocumentContext
from contractiq.extraction.errors import DuplicateExtraction, ProviderError
from contractiq.extraction.openrouter import (
    ConnectionFailed,
    OpenRouterModel,
    PreparedRequest,
    TransportResponse,
    redact_secrets,
    urllib_transport,
)
from contractiq.extraction.pipeline import ExtractionPipeline
from contractiq.extraction.prompt import load_prompt
from contractiq.extraction.provider import Completion
from contractiq.extraction.store import ExperimentStore
from contractiq.ingestion.store import MAX_PDF_BYTES, DocumentRepository, safe_pdf_filename
from contractiq.parsing.document import assemble_document
from contractiq.parsing.errors import ParserError
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.schema.states import FieldState

ROOT = Path(__file__).resolve().parents[1]
V001_SHA1 = "d4383e7256986c65d8e7a6ab9e2406ee1755b113"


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


def _completion(content: str, *, cost: str = "0.01") -> Completion:
    return Completion(
        requested_model="~openai/gpt-luna-latest",
        actual_model="openai/gpt-test-snapshot",
        generation_id="gen-test",
        provider="TestProvider",
        content=content,
        input_tokens=20,
        output_tokens=10,
        provider_cost_usd=Decimal(cost),
    )


def _payload() -> str:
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


def _document():
    return assemble_document("fixture", "0", ["Governed by the laws of Delaware. " * 5])


def _pipeline(model, store: ExperimentStore | None = None, run_id: str | None = None, cap: str = "5") -> ExtractionPipeline:
    return ExtractionPipeline(
        model=model,
        catalog=load_catalog(),
        prompt=load_prompt("v001"),
        budget=BudgetController(
            pilot_cap_usd=Decimal(cap),
            dev_cap_usd=Decimal("15"),
            safety_multiplier=Decimal("1"),
            output_token_reserve=128,
        ),
        requested_model="~openai/gpt-luna-latest",
        timeout_s=5,
        ocr_min_alnum_chars=1,
        schema_version="1.0.0",
        store=store,
        run_id=run_id,
    )


def _extract(pipeline: ExtractionPipeline, document_id: str = "doc"):
    document = _document()
    context = FullDocumentContext().build(document, load_catalog().active_fields, 100_000)
    return pipeline.extract_document(
        document_id=document_id,
        contract_id="contract",
        parsed=document,
        context=context,
    )


def _pdf(path: Path, payload: bytes = b"%PDF-1.4\n%") -> None:
    path.write_bytes(payload)


def test_prompt_v001_hash_is_recorded_on_the_loaded_template() -> None:
    prompt = load_prompt("v001")
    assert prompt.content_sha1 == V001_SHA1
    assert prompt.content_sha1 == __import__("hashlib").sha1((ROOT / "prompts/extraction/v001.md").read_bytes()).hexdigest()


def test_empty_and_non_pdf_and_oversized_files_are_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repository = DocumentRepository(tmp_path / "docs.sqlite", tmp_path / "blobs")
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    with pytest.raises(ValueError, match="empty"):
        repository.add_pdf(empty)
    notes = tmp_path / "notes.pdf"
    notes.write_bytes(b"not a pdf")
    with pytest.raises(ValueError, match="not a PDF"):
        repository.add_pdf(notes)
    monkeypatch.setattr("contractiq.ingestion.store.MAX_PDF_BYTES", 8)
    huge = tmp_path / "huge.pdf"
    _pdf(huge, b"%PDF-1.4\nhello")
    with pytest.raises(ValueError, match="exceeds"):
        repository.add_pdf(huge)
    assert list((tmp_path / "blobs").glob("*.pdf")) == []
    repository.close()
    assert MAX_PDF_BYTES == 64 * 1024 * 1024


def test_corrupt_pdf_with_a_header_is_stored_and_the_parser_rejects_it(tmp_path: Path) -> None:
    source = tmp_path / "broken.pdf"
    _pdf(source, b"%PDF-1.4\nthis is not a real pdf")
    repository = DocumentRepository(tmp_path / "docs.sqlite", tmp_path / "blobs")
    stored = repository.add_pdf(source)
    assert Path(stored.blob_path).read_bytes() == source.read_bytes()
    repository.close()
    with pytest.raises(ParserError):
        PdfiumParser().parse(Path(stored.blob_path))


def test_duplicate_ingestion_is_idempotent_and_repairs_a_truncated_blob(tmp_path: Path) -> None:
    source = tmp_path / "contract.pdf"
    _pdf(source)
    repository = DocumentRepository(tmp_path / "docs.sqlite", tmp_path / "blobs")
    first = repository.add_pdf(source, cuad_contract_id="kept")
    Path(first.blob_path).write_bytes(b"truncated")
    second = repository.add_pdf(source, cuad_contract_id="ignored")
    assert second.document_id == first.document_id
    assert second.cuad_contract_id == "kept"
    assert Path(second.blob_path).read_bytes() == source.read_bytes()
    assert len(list((tmp_path / "blobs").glob("*.pdf"))) == 1
    repository.close()


def test_unsafe_filenames_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsafe"):
        safe_pdf_filename("../escape.pdf")
    with pytest.raises(ValueError, match="unsafe"):
        safe_pdf_filename("..")
    with pytest.raises(ValueError, match="unsafe"):
        safe_pdf_filename("a\\b.pdf")
    source = tmp_path / "ok.pdf"
    _pdf(source)
    repository = DocumentRepository(tmp_path / "docs.sqlite", tmp_path / "blobs")
    stored = repository.add_pdf(source)
    assert stored.filename == "ok.pdf"
    assert Path(stored.blob_path).name == f"{stored.sha256}.pdf"
    repository.close()


def test_failed_insert_removes_the_blob_and_the_row(tmp_path: Path) -> None:
    source = tmp_path / "contract.pdf"
    _pdf(source)
    repository = DocumentRepository(tmp_path / "docs.sqlite", tmp_path / "blobs")
    repository._conn.execute(
        "CREATE TRIGGER fail_insert BEFORE INSERT ON documents "
        "BEGIN SELECT RAISE(ABORT, 'disk full'); END"
    )
    with pytest.raises(sqlite3.IntegrityError, match="disk full"):
        repository.add_pdf(source)
    assert list((tmp_path / "blobs").glob("*.pdf")) == []
    assert repository._conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
    repository.close()


def test_document_and_fields_roll_back_together(tmp_path: Path) -> None:
    store = ExperimentStore(tmp_path / "runs.sqlite")
    store.create_run(_run("run-1"))
    document = _document_row("run-1")
    field = _field_row("run-1")
    with pytest.raises(sqlite3.IntegrityError):
        store.save_document_result(document, [field, field])
    assert store.document_status("run-1", "doc") is None
    assert store.fields_for("run-1") == []
    store.close()


def test_new_database_stores_prompt_hash_and_old_database_is_not_altered(tmp_path: Path) -> None:
    fresh = ExperimentStore(tmp_path / "fresh.sqlite")
    row = _run("run-1")
    row["prompt_sha1"] = V001_SHA1
    fresh.create_run(row)
    assert fresh.run("run-1")["prompt_sha1"] == V001_SHA1
    fresh.close()

    legacy_path = tmp_path / "legacy.sqlite"
    legacy = sqlite3.connect(legacy_path)
    legacy.execute(
        """
        CREATE TABLE runs (
            run_id TEXT PRIMARY KEY,
            requested_model TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            schema_version TEXT NOT NULL,
            parser_name TEXT NOT NULL,
            parser_version TEXT NOT NULL,
            context_strategy TEXT NOT NULL,
            pilot_budget_usd TEXT NOT NULL,
            dev_budget_usd TEXT NOT NULL,
            status TEXT NOT NULL,
            spent_usd TEXT,
            started_at TEXT NOT NULL,
            finished_at TEXT
        )
        """
    )
    legacy.commit()
    legacy.close()
    before = legacy_path.read_bytes()
    opened = ExperimentStore(legacy_path)
    opened.create_run(_run("run-old"))
    columns = {item[1] for item in opened._conn.execute("PRAGMA table_info(runs)")}
    assert "prompt_sha1" not in columns
    assert opened.run("run-old")["status"] == "running"
    opened.close()
    assert b"prompt_sha1" not in legacy_path.read_bytes()
    assert before != legacy_path.read_bytes()


def test_repeated_extraction_does_not_call_the_model_again(tmp_path: Path) -> None:
    store = ExperimentStore(tmp_path / "runs.sqlite")
    store.create_run(_run("run-1", prompt_sha1=V001_SHA1))
    model = FakeModel([_completion(_payload())])
    pipeline = _pipeline(model, store, "run-1")
    first = _extract(pipeline)
    assert first.status == "completed"
    with pytest.raises(DuplicateExtraction):
        _extract(pipeline)
    assert len(model.calls) == 1
    assert store.document_status("run-1", "doc") == "completed"
    store.close()


def test_connection_failure_is_not_retried() -> None:
    calls = {"count": 0}

    def transport(request: PreparedRequest) -> TransportResponse:
        del request
        calls["count"] += 1
        raise ConnectionFailed("Bearer sk-or-secret down")

    client = OpenRouterModel(api_key="sk-or-secret", max_retries=2, transport=transport, sleeper=lambda _: None)
    with pytest.raises(ProviderError) as caught:
        client.complete(
            model="~openai/gpt-luna-latest",
            system="s",
            user="u",
            json_schema={"type": "object"},
            schema_name="contract_extraction",
            timeout_s=1,
            request_id="req",
        )
    assert caught.value.classification == "connection"
    assert caught.value.retryable is False
    assert calls["count"] == 1
    assert "sk-or-secret" not in str(caught.value)
    assert "Bearer [redacted]" in str(caught.value)


def test_malformed_completion_and_http_retry_limit() -> None:
    def malformed(request: PreparedRequest) -> TransportResponse:
        del request
        return TransportResponse(200, {}, b"not-json")

    client = OpenRouterModel(api_key="test-key", max_retries=2, transport=malformed, sleeper=lambda _: None)
    with pytest.raises(ProviderError) as caught:
        client.complete(
            model="~openai/gpt-luna-latest",
            system="s",
            user="u",
            json_schema={"type": "object"},
            schema_name="contract_extraction",
            timeout_s=1,
            request_id="req",
        )
    assert caught.value.classification == "provider_error"

    calls = {"count": 0}

    def failing(request: PreparedRequest) -> TransportResponse:
        del request
        calls["count"] += 1
        return TransportResponse(500, {}, b"Bearer sk-or-secret")

    limited = OpenRouterModel(api_key="test-key", max_retries=1, transport=failing, sleeper=lambda _: None)
    with pytest.raises(ProviderError) as http_error:
        limited.complete(
            model="~openai/gpt-luna-latest",
            system="s",
            user="u",
            json_schema={"type": "object"},
            schema_name="contract_extraction",
            timeout_s=1,
            request_id="req",
        )
    assert calls["count"] == 2
    assert http_error.value.classification == "provider_error"
    assert "sk-or-secret" not in str(http_error.value)


def test_urllib_timeout_and_connection_are_classified(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args, **kwargs):
        del args, kwargs
        raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.setattr("contractiq.extraction.openrouter.urllib.request.urlopen", boom)
    with pytest.raises(TimeoutError):
        urllib_transport(PreparedRequest("GET", "https://example.invalid", {}, None, 1))

    def down(*args, **kwargs):
        del args, kwargs
        raise urllib.error.URLError(OSError("Bearer sk-or-secret refused"))

    monkeypatch.setattr("contractiq.extraction.openrouter.urllib.request.urlopen", down)
    with pytest.raises(ConnectionFailed) as caught:
        urllib_transport(PreparedRequest("GET", "https://example.invalid", {}, None, 1))
    assert "sk-or-secret" not in str(caught.value)


def test_in_flight_reservation_blocks_a_second_caller() -> None:
    controller = BudgetController(
        pilot_cap_usd=Decimal("1"),
        dev_cap_usd=Decimal("1"),
        safety_multiplier=Decimal("1"),
        output_token_reserve=1,
    )
    first = controller.reserve("~openai/gpt-luna-latest", 10)
    tight = BudgetController(
        pilot_cap_usd=first.reserved_usd,
        dev_cap_usd=first.reserved_usd,
        safety_multiplier=Decimal("1"),
        output_token_reserve=1,
    )
    held = tight.reserve("~openai/gpt-luna-latest", 10)
    with pytest.raises(Exception, match="budget exhausted"):
        tight.reserve("~openai/gpt-luna-latest", 10)
    assert tight.spent_usd == 0
    tight.commit(held, provider_usd=Decimal("0.01"), input_tokens=10, output_tokens=1, rejected_before_work=False)
    assert tight.spent_usd == Decimal("0.01")
    controller.commit(first, provider_usd=Decimal("0"), input_tokens=1, output_tokens=1, rejected_before_work=False)
    with pytest.raises(RuntimeError, match="already committed"):
        controller.commit(first, provider_usd=Decimal("0"), input_tokens=1, output_tokens=1, rejected_before_work=False)

    gate = threading.Barrier(2)
    results: list[str] = []
    shared = BudgetController(
        pilot_cap_usd=first.reserved_usd,
        dev_cap_usd=first.reserved_usd,
        safety_multiplier=Decimal("1"),
        output_token_reserve=1,
    )
    threads = [threading.Thread(target=lambda: _reserve_shared(shared, gate, results)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["BudgetExhausted", "reserved"]


def _reserve_shared(controller: BudgetController, gate: threading.Barrier, results: list[str]) -> None:
    gate.wait()
    try:
        controller.reserve("~openai/gpt-luna-latest", 10)
    except Exception as exc:
        results.append(type(exc).__name__)
    else:
        results.append("reserved")


def test_negative_provider_cost_debits_the_reserve_and_does_not_go_negative() -> None:
    model = FakeModel([_completion(_payload(), cost="-5")])
    pipeline = _pipeline(model)
    result = _extract(pipeline)
    attempt = result.attempts[0]
    assert attempt.provider_usd == Decimal("-5")
    assert attempt.debited_usd == attempt.reserved_usd
    assert pipeline.budget.spent_usd == attempt.reserved_usd
    assert pipeline.budget.spent_usd > 0
    assert "negative" in attempt.reconciliation_note


def test_unexpected_provider_exception_is_debited_recorded_and_reraised(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = ExperimentStore(tmp_path / "runs.sqlite")
    store.create_run(_run("run-1"))
    model = FakeModel([RuntimeError("SECRET CONTRACT TEXT")])
    pipeline = _pipeline(model, store, "run-1")
    with pytest.raises(RuntimeError, match="SECRET CONTRACT TEXT"):
        _extract(pipeline)
    rendered = capsys.readouterr().out
    assert pipeline.budget.spent_usd > 0
    assert "SECRET CONTRACT TEXT" not in rendered
    assert "unexpected" in rendered
    assert store.requests_for("run-1")[0]["error_class"] == "unexpected"
    assert store.requests_for("run-1")[0]["error_detail"] == "RuntimeError"
    store.close()


def test_provider_failure_is_not_stored_as_success(tmp_path: Path) -> None:
    store = ExperimentStore(tmp_path / "runs.sqlite")
    store.create_run(_run("run-1"))
    model = FakeModel([ProviderError("timeout", "timed out", retryable=True)])
    pipeline = _pipeline(model, store, "run-1")
    result = _extract(pipeline)
    assert len(model.calls) == 1
    assert result.status == "provider_error"
    assert all(field.state is FieldState.EXTRACTION_FAILED for field in result.fields)
    assert store.document_status("run-1", "doc") == "provider_error"
    assert store.requests_for("run-1")[0]["status"] == "failed"
    store.close()


def test_redact_secrets_covers_keys_and_bearer_tokens() -> None:
    cleaned = redact_secrets("Authorization: Bearer sk-or-v1-abc.def failed")
    assert "sk-or-v1-abc" not in cleaned
    assert "Bearer [redacted]" in cleaned


def _run(run_id: str, prompt_sha1: str = "") -> dict:
    row = {
        "run_id": run_id,
        "requested_model": "~openai/gpt-luna-latest",
        "prompt_version": "v001",
        "schema_version": "1.0.0",
        "parser_name": "pypdfium2",
        "parser_version": "5.15.2",
        "context_strategy": "full",
        "pilot_budget_usd": "5",
        "dev_budget_usd": "15",
        "status": "running",
        "spent_usd": None,
        "started_at": "2026-12-13T00:00:00+00:00",
        "finished_at": None,
    }
    if prompt_sha1:
        row["prompt_sha1"] = prompt_sha1
    return row


def _document_row(run_id: str) -> dict:
    return {
        "run_id": run_id,
        "document_id": "doc",
        "contract_id": "contract",
        "status": "completed",
        "context_strategy": "full",
        "context_token_estimate": 10,
        "context_coverage": 1,
        "duration_ms": 1,
        "validation_json": "[]",
    }


def _field_row(run_id: str) -> dict:
    return {
        "run_id": run_id,
        "document_id": "doc",
        "field_id": "Parties",
        "state": "absent",
        "value_json": "null",
        "model_confidence": None,
        "failure_detail": None,
        "evidence_json": "[]",
    }
