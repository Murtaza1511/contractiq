"""Phase 3 extraction tests. The provider is fake. No network and no test labels."""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from contractiq.catalog.fields import FieldSpec, FieldTask, load_catalog
from contractiq.evaluation.dev_gold import load_development_gold
from contractiq.evaluation.metrics import GoldAnswer, ScoreDocument, accepted, score_experiment
from contractiq.extraction.budget import BudgetController
from contractiq.extraction.context import (
    FullDocumentContext,
    LexicalContext,
    SlidingWindowContext,
)
from contractiq.extraction.errors import ProviderError
from contractiq.extraction.normalize import values_match
from contractiq.extraction.openrouter import OpenRouterModel, PreparedRequest, TransportResponse
from contractiq.extraction.pipeline import ExtractionPipeline
from contractiq.extraction.prompt import load_prompt, render_user
from contractiq.extraction.provider import Completion
from contractiq.extraction.response_schema import schema_problems
from contractiq.extraction.store import ExperimentStore
from contractiq.extraction.tokens import estimate_tokens
from contractiq.gold.manifest import pilot_contract_ids
from contractiq.parsing.document import assemble_document
from contractiq.schema.models import EvidenceSpan, ExtractedField
from contractiq.schema.states import ExistenceStatus, FailureCategory, FieldState, LexicalSupport

ROOT = Path(__file__).resolve().parents[1]


class FakeModel:
    def __init__(self, contents: list) -> None:
        self.contents = list(contents)
        self.calls: list[dict] = []

    def complete(self, **kwargs) -> Completion:
        self.calls.append(kwargs)
        item = self.contents.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, str):
            return _completion(item)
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


def _document():
    return assemble_document(
        "fixture",
        "0",
        [
            "This Agreement is dated May 8, 2014.\n",
            'Between Acme Buyer LLC ("Buyer") and Example Seller Inc. ("Seller").\n'
            "Governed by the laws of Delaware.\n",
        ],
    )


def _payload(overrides: dict | None = None) -> str:
    overrides = overrides or {}
    fields = []
    for spec in load_catalog().active_fields:
        fields.append(
            overrides.get(
                spec.field_id,
                {
                    "field_id": spec.field_id,
                    "status": "absent",
                    "values": [],
                    "evidence": [],
                    "confidence": None,
                    "support": "direct",
                },
            )
        )
    return json.dumps({"fields": fields})


def _pipeline(model: FakeModel, cap: str = "5") -> ExtractionPipeline:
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
    )


def _run(model: FakeModel, cap: str = "5"):
    document = _document()
    context = FullDocumentContext().build(document, load_catalog().active_fields, 100_000)
    return _pipeline(model, cap).extract_document(
        document_id="doc",
        contract_id="contract",
        parsed=document,
        context=context,
    )


def test_prompt_v001_loads_catalog_definitions() -> None:
    prompt = load_prompt("v001")
    assert prompt.version == "v001"
    rendered = render_user(prompt, load_catalog().active_fields, "CONTRACT")
    description = load_catalog().by_id("Agreement Date").description
    assert description in rendered
    assert "CONTRACT" in rendered
    source = (ROOT / "src" / "contractiq" / "extraction" / "prompt.py").read_text(encoding="utf-8")
    assert description not in source


def test_response_schema_is_strict() -> None:
    assert schema_problems() == []


def test_invalid_output_repairs_once_and_keeps_structured_schema() -> None:
    valid = _payload()
    model = FakeModel(["not json", valid])
    result = _run(model)
    assert len(model.calls) == 2
    assert all(call["json_schema"]["type"] == "object" for call in model.calls)
    assert result.fields[0].state is FieldState.ABSENT
    assert result.attempts[0].schema_valid is False
    assert result.attempts[1].schema_valid is True


def test_missing_field_stays_invalid_when_the_repair_is_also_incomplete() -> None:
    incomplete = json.dumps({"fields": []})
    model = FakeModel([incomplete, incomplete])
    result = _run(model)
    assert len(model.calls) == 2
    assert all(field.state is FieldState.EXTRACTION_FAILED for field in result.fields)
    assert result.issues[0].category is FailureCategory.SCHEMA_INVALID


def test_multiple_evidence_spans_keep_offsets() -> None:
    payload = _payload(
        {
            "Parties": {
                "field_id": "Parties",
                "status": "present",
                "values": ["Acme Buyer LLC", "Example Seller Inc."],
                "evidence": [
                    {"quote": "Acme Buyer LLC", "page_number": 2},
                    {"quote": "Example Seller Inc.", "page_number": 2},
                ],
                "confidence": 0.4,
                "support": "direct",
            }
        }
    )
    result = _run(FakeModel([payload]))
    parties = next(field for field in result.fields if field.field_id == "Parties")
    assert parties.state is FieldState.PRESENT
    assert parties.value == ["Acme Buyer LLC", "Example Seller Inc."]
    assert len(parties.evidence) == 2
    assert parties.evidence[0].existence is ExistenceStatus.EXACT
    assert parties.evidence[0].document_char_start is not None
    assert parties.model_confidence == 0.4
    assert accepted(parties, result.issues)


def test_missing_quote_is_unsupported_evidence() -> None:
    payload = _payload(
        {
            "Governing Law": {
                "field_id": "Governing Law",
                "status": "present",
                "values": ["Delaware"],
                "evidence": [{"quote": "this quote is not in the contract", "page_number": 1}],
                "confidence": 0.9,
                "support": "direct",
            }
        }
    )
    result = _run(FakeModel([payload]))
    field = next(item for item in result.fields if item.field_id == "Governing Law")
    assert field.state is FieldState.EVIDENCE_UNSUPPORTED
    assert not accepted(field, result.issues)
    assert field.model_confidence == 0.9


def test_normalized_date_is_supported_without_an_exact_string_match() -> None:
    payload = _payload(
        {
            "Agreement Date": {
                "field_id": "Agreement Date",
                "status": "present",
                "values": ["May 8, 2014"],
                "evidence": [{"quote": "This Agreement is dated May 8, 2014.", "page_number": 1}],
                "confidence": None,
                "support": "direct",
            }
        }
    )
    result = _run(FakeModel([payload]))
    field = next(item for item in result.fields if item.field_id == "Agreement Date")
    assert field.value == "2014-05-08"
    assert field.state is FieldState.PRESENT
    assert field.evidence[0].lexical_support is LexicalSupport.SUPPORTED
    assert not any(issue.category is FailureCategory.VALUE_NOT_IN_EVIDENCE for issue in result.issues)
    assert values_match("Agreement Date", field.value, "5/8/2014")
    assert values_match("Agreement Date", "5/8/2014", "[]/[]/2014") is False


def test_inferred_value_is_not_a_successful_extraction() -> None:
    payload = _payload(
        {
            "Governing Law": {
                "field_id": "Governing Law",
                "status": "present",
                "values": ["Delaware"],
                "evidence": [{"quote": "laws of Delaware", "page_number": 2}],
                "confidence": 0.2,
                "support": "inferred",
            }
        }
    )
    result = _run(FakeModel([payload]))
    field = next(item for item in result.fields if item.field_id == "Governing Law")
    assert field.state is FieldState.EXTRACTION_FAILED
    assert any(issue.category is FailureCategory.INFERRED for issue in result.issues)
    assert not accepted(field, result.issues)


def test_timeout_is_classified_and_retried() -> None:
    calls = {"count": 0}

    def transport(request: PreparedRequest) -> TransportResponse:
        del request
        calls["count"] += 1
        raise TimeoutError("timed out")

    slept: list[float] = []
    client = OpenRouterModel(api_key="test-key", max_retries=1, transport=transport, sleeper=slept.append)
    with pytest.raises(ProviderError) as caught:
        client.complete(
            model="~openai/gpt-luna-latest",
            system="s",
            user="u",
            json_schema={"type": "object"},
            schema_name="contract_extraction",
            timeout_s=1,
            request_id="req-1",
        )
    assert caught.value.classification == "timeout"
    assert calls["count"] == 2
    assert slept


def test_rate_limit_retries_then_returns_the_structured_call() -> None:
    calls: list[PreparedRequest] = []

    def transport(request: PreparedRequest) -> TransportResponse:
        calls.append(request)
        if len(calls) == 1:
            return TransportResponse(429, {"Retry-After": "0"}, b"slow down")
        body = {
            "id": "gen-1",
            "model": "openai/gpt-test-snapshot",
            "provider": "TestProvider",
            "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4, "cost": 0.02},
        }
        return TransportResponse(200, {}, json.dumps(body).encode())

    client = OpenRouterModel(api_key="test-key", max_retries=1, transport=transport, sleeper=lambda _: None)
    completion = client.complete(
        model="~openai/gpt-luna-latest",
        system="s",
        user="u",
        json_schema={"type": "object", "additionalProperties": False},
        schema_name="contract_extraction",
        timeout_s=1,
        request_id="req-2",
    )
    assert completion.generation_id == "gen-1"
    assert completion.actual_model == "openai/gpt-test-snapshot"
    assert completion.provider_cost_usd == Decimal("0.02")
    sent = json.loads(calls[0].body.decode())
    assert sent["response_format"]["type"] == "json_schema"
    assert sent["provider"]["require_parameters"] is True
    assert "temperature" not in sent
    assert sent["seed"] == 20261211
    assert len(calls) == 2


def test_budget_exhaustion_does_not_call_the_model() -> None:
    model = FakeModel([_completion(_payload())])
    result = _run(model, cap="0.0000001")
    assert model.calls == []
    assert result.status == "budget_exhausted"
    assert result.attempts[0].error_class == "budget_exhausted"
    assert all(field.state is FieldState.EXTRACTION_FAILED for field in result.fields)


def test_cost_reconciliation_debits_the_provider_cost() -> None:
    model = FakeModel([_completion(_payload(), cost="0.02")])
    pipeline = _pipeline(model)
    document = _document()
    context = FullDocumentContext().build(document, load_catalog().active_fields, 100_000)
    result = pipeline.extract_document(
        document_id="doc",
        contract_id="contract",
        parsed=document,
        context=context,
    )
    attempt = result.attempts[0]
    assert attempt.provider_usd == Decimal("0.02")
    assert attempt.estimated_usd is not None
    assert attempt.estimated_usd != attempt.provider_usd
    assert attempt.debited_usd == Decimal("0.02")
    assert pipeline.budget.spent_usd == Decimal("0.02")
    assert "provider usage cost" in attempt.reconciliation_note


def test_experiment_rows_round_trip(tmp_path: Path) -> None:
    store = ExperimentStore(tmp_path / "runs.sqlite")
    store.create_run(
        {
            "run_id": "run-1",
            "requested_model": "~openai/gpt-luna-latest",
            "prompt_version": "v001",
            "schema_version": "1.0.0",
            "parser_name": "pypdfium2",
            "parser_version": "5",
            "context_strategy": "full",
            "pilot_budget_usd": "5",
            "dev_budget_usd": "15",
            "status": "running",
            "spent_usd": None,
            "started_at": "2026-12-11T00:00:00+00:00",
            "finished_at": None,
        }
    )
    store.save_request(
        {
            "request_id": "req",
            "run_id": "run-1",
            "document_id": "doc",
            "window_index": 0,
            "repair": 0,
            "status": "success",
            "error_class": None,
            "error_detail": None,
            "requested_model": "~openai/gpt-luna-latest",
            "actual_model": "openai/gpt-test-snapshot",
            "generation_id": "gen-1",
            "provider": "TestProvider",
            "input_tokens": 20,
            "output_tokens": 10,
            "estimated_usd": "0.001",
            "reserved_usd": "0.002",
            "provider_usd": "0.02",
            "debited_usd": "0.02",
            "duration_ms": 15,
            "schema_valid": 1,
            "context_token_estimate": 40,
            "context_coverage": 1,
        }
    )
    store.save_field(
        {
            "run_id": "run-1",
            "document_id": "doc",
            "field_id": "Governing Law",
            "state": "absent",
            "value_json": "null",
            "model_confidence": None,
            "failure_detail": None,
            "evidence_json": "[]",
        }
    )
    store.finish_run("run-1", status="finished", spent_usd="0.02", finished_at="2026-12-11T00:01:00+00:00")
    assert store.run("run-1")["actual_model"] if False else store.run("run-1")["status"] == "finished"
    assert store.requests_for("run-1")[0]["generation_id"] == "gen-1"
    assert store.requests_for("run-1")[0]["actual_model"] == "openai/gpt-test-snapshot"
    assert store.fields_for("run-1")[0]["field_id"] == "Governing Law"
    store.close()


def test_extraction_package_does_not_name_the_sealed_test_file() -> None:
    root = ROOT / "src" / "contractiq" / "extraction"
    offenders = [
        str(path.relative_to(root))
        for path in root.rglob("*.py")
        if "test.json" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_development_gold_rejects_the_sealed_test_file(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="sealed"):
        load_development_gold(
            tmp_path / "master_clauses.csv",
            tmp_path / "test.json",
            ["contract"],
            {"contract"},
        )


def test_pilot_slice_is_the_first_ten_frozen_development_ids() -> None:
    manifest = json.loads((ROOT / "data" / "manifests" / "dev_split.json").read_text(encoding="utf-8"))
    before = (ROOT / "data" / "manifests" / "dev_split.json").read_bytes()
    selected = pilot_contract_ids([item["contract_id"] for item in manifest["dev"]])
    after = (ROOT / "data" / "manifests" / "dev_split.json").read_bytes()
    assert before == after
    assert selected == [item["contract_id"] for item in manifest["dev"][:10]]
    assert not (set(selected) & {item["contract_id"] for item in manifest["dev_train"]})


def test_context_strategies_share_offsets() -> None:
    document = assemble_document(
        "fixture",
        "0",
        [
            "Cover page.\n",
            "AAAA. " * 40 + "Governed by the laws of Delaware. " + "BBBB. " * 40,
            "Last page of the contract.\n",
        ],
    )
    fields = [
        FieldSpec(
            field_id="Governing Law",
            task=FieldTask.NORMALIZED_VALUE,
            description="Which state's law governs the contract?",
            answer_format="Name of a US State",
            active=True,
        )
    ]
    full = FullDocumentContext().build(document, fields, estimate_tokens(document.text) + 100)
    assert full.fits
    assert full.coverage == 1
    assert "[page 2]" in full.windows[0].shown_text
    assert full.windows[0].ranges[1].page_number == 2
    page = document.pages[1]
    span = full.windows[0].ranges[1]
    assert page.text[span.page_char_start : span.page_char_end] == page.text

    refused = FullDocumentContext().build(document, fields, 1)
    assert refused.fits is False
    assert refused.windows == ()

    sliding = SlidingWindowContext(overlap_pages=1).build(document, fields, 80)
    assert len(sliding.windows) >= 2
    lexical = LexicalContext({"Governing Law": ["governed by"]}).build(document, fields, 100_000)
    assert "Delaware" in lexical.windows[0].shown_text
    assert any(item.page_number == 2 for item in lexical.windows[0].ranges)


def test_ambiguous_evidence_is_not_unique_grounding() -> None:
    from contractiq.schema.models import EvidenceSpan
    from contractiq.schema.states import ExistenceStatus, LexicalSupport, SemanticSupport

    gold = [
        GoldAnswer(
            field_id="Document Name",
            task=FieldTask.NORMALIZED_VALUE,
            answer="Services Agreement",
            spans=["Services Agreement"],
            train_spans=["Services Agreement"],
        )
    ]
    field = ExtractedField(
        field_id="Document Name",
        state=FieldState.EVIDENCE_UNSUPPORTED,
        value="Services Agreement",
        evidence=[
            EvidenceSpan(
                quote="Services Agreement",
                existence=ExistenceStatus.AMBIGUOUS,
                lexical_support=LexicalSupport.NOT_SUPPORTED,
                semantic_support=SemanticSupport.NOT_EVALUATED,
                match_count=2,
            ),
            EvidenceSpan(
                quote="this Services Agreement",
                existence=ExistenceStatus.EXACT,
                page_number=1,
                page_char_start=0,
                page_char_end=24,
                document_char_start=0,
                document_char_end=24,
                lexical_support=LexicalSupport.SUPPORTED,
                semantic_support=SemanticSupport.NOT_EVALUATED,
            ),
        ],
    )
    document = ScoreDocument(
        contract_id="c",
        fields=[field],
        issues=[],
        attempts=[],
        context_recall=None,
        duration_ms=0,
        status="completed",
    )
    score = score_experiment(
        name="luna",
        requested_model="~openai/gpt-luna-latest",
        documents=[document],
        gold_by_contract={"c": gold},
        field_ids=["Document Name"],
    )
    assert score.evidence_unique == 1
    assert score.evidence_ambiguous == 1
    assert score.grounding_quotes == 2
    assert score.evidence_occurrence_rate == 1
    assert score.unique_grounding_rate == 0.5
    assert score.ambiguous_evidence_rate == 0.5
    assert score.grounding_rate == 0.5
    assert score.micro_tp == 0
    assert "ambiguous_evidence" in score.field_failures[0]["reasons"]
    assert score.cost_per_completed_document is None


def test_zero_positive_f1_stays_undefined() -> None:
    gold = [
        GoldAnswer(
            field_id="Audit Rights",
            task=FieldTask.CLAUSE_PRESENCE,
            answer=None,
            spans=[],
            train_spans=[],
        )
    ]
    document = ScoreDocument(
        contract_id="c",
        fields=[ExtractedField(field_id="Audit Rights", state=FieldState.ABSENT)],
        issues=[],
        attempts=[],
        context_recall=None,
        duration_ms=0,
        status="baseline",
    )
    score = score_experiment(
        name="always-no",
        requested_model="baseline:always-no",
        documents=[document],
        gold_by_contract={"c": gold},
        field_ids=["Audit Rights"],
    )
    field = score.field_scores[0]
    assert field.precision is None
    assert field.recall is None
    assert field.f1 is None
    assert field.tn == 1


def test_verify_structured_output_refuses_before_a_completion() -> None:
    def transport(request: PreparedRequest) -> TransportResponse:
        assert request.url.endswith("/models")
        body = {"data": [{"id": "missing-schema", "supported_parameters": ["tools"]}]}
        return TransportResponse(200, {}, json.dumps(body).encode())

    client = OpenRouterModel(api_key="test-key", max_retries=0, transport=transport)
    with pytest.raises(ProviderError) as caught:
        client.verify_structured_output(["missing-schema"], timeout_s=1)
    assert caught.value.classification == "structured_output_unavailable"


def test_token_estimate_is_conservative() -> None:
    assert estimate_tokens("a" * 30) == 10
