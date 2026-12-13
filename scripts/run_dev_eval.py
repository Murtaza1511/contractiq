"""Run the 82-contract development evaluation on Luna, then Terra.

This script calls models only after preflight, and only with --run.
It does not open test.json or CUADv1.json. It does not rewrite the frozen
split, prompt v001, or the historical v1, v2, or v2.1 result files.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contractiq.catalog.fields import ACTIVE_FIELD_IDS, load_catalog
from contractiq.config import (
    COMPARISON_MODEL_ID,
    OUTPUT_TOKEN_RESERVE,
    PRIMARY_MODEL_ID,
    PROMPT_VERSION,
    SCHEMA_VERSION,
    get_settings,
)
from contractiq.cost import estimate_cost
from contractiq.evaluation.context_recall import context_recall
from contractiq.evaluation.dev_gold import load_development_gold
from contractiq.evaluation.metrics import GoldAnswer, ScoreAttempt, ScoreDocument, score_experiment
from contractiq.evaluation.normalization import calibrated_label
from contractiq.evaluation.normalization_v21 import EVALUATION_VERSION, compare_values_v21
from contractiq.extraction.budget import BudgetController
from contractiq.extraction.context import FullDocumentContext
from contractiq.extraction.errors import ProviderError
from contractiq.extraction.openrouter import OpenRouterModel
from contractiq.extraction.pipeline import HALT_CLASSIFICATIONS, ExtractionPipeline
from contractiq.extraction.prompt import load_prompt, render_user
from contractiq.extraction.store import ExperimentStore
from contractiq.extraction.tokens import estimate_tokens
from contractiq.gold.integrity import sha256_file
from contractiq.identity import normalize_contract_id
from contractiq.ingestion.store import DocumentRepository, identify_contract
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.parsing.quality import needs_ocr
from contractiq.parsing.textnorm import PRODUCTION_EVIDENCE_STEPS
from contractiq.schema.models import ExtractedField
from contractiq.schema.states import FieldState
import download_dev_pdfs

MANIFEST = ROOT / "data" / "manifests" / "dev_split.json"
CUAD = ROOT / "data" / "raw" / "cuad"
OUT = ROOT / "experiments" / "model_comparison" / "82_contracts"
LOCK = ROOT / "data" / "processed" / "dev82" / "RUNNING"
HISTORICAL = (
    "experiments/model_comparison/model_comparison.csv",
    "experiments/model_comparison/field_metrics.csv",
    "experiments/model_comparison/failures.csv",
    "experiments/model_comparison/report.json",
    "experiments/model_comparison/v2/report.json",
    "experiments/model_comparison/v2/classification_changes.csv",
    "experiments/model_comparison/v2/field_metrics.csv",
    "experiments/model_comparison/v2/uncertain.csv",
    "experiments/model_comparison/v2_1/model_metrics.json",
    "experiments/model_comparison/v2_1/comparison_report.md",
    "experiments/model_comparison/v2_1/field_metrics.csv",
    "experiments/model_comparison/v2_1/classification_changes.csv",
    "experiments/model_comparison/v2_1/party_matching_audit.csv",
    "prompts/extraction/v001.md",
    "data/manifests/dev_split.json",
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the 82-contract development evaluation.")
    parser.add_argument("--run", action="store_true", help="Send paid extraction requests after preflight.")
    args = parser.parse_args()
    before = _hashes()
    settings = get_settings()
    report = _preflight(settings)
    report["historical_sha1_before"] = before
    OUT.mkdir(parents=True, exist_ok=True)
    _write_preflight(report)
    _write_manifest(report, batch_id=None, status="preflight")
    if not report["passed"]:
        print("preflight failed; no model was called", flush=True)
        for item in report["checks"]:
            if not item["passed"]:
                print(f"  FAIL {item['name']}: {item['detail']}", flush=True)
        raise SystemExit(1)
    print(
        f"snapshot ${report['projection']['snapshot_usd']} "
        f"reserved ${report['projection']['reserved_usd']} "
        f"cap ${report['budget_cap_usd']} "
        f"fitting {report['projection']['fitting_documents']}",
        flush=True,
    )
    if Decimal(report["projection"]["snapshot_usd"]) > Decimal(report["budget_cap_usd"]):
        report["stop"] = "snapshot estimate exceeds the development cap"
        _write_preflight(report)
        print(report["stop"], flush=True)
        raise SystemExit(1)
    if not args.run:
        print("preflight passed. Pass --run to send requests.", flush=True)
        return
    _refuse_overlap()
    if not settings.openrouter_api_key:
        raise SystemExit("OPENROUTER_API_KEY is empty")
    balance = _balance(settings)
    report["balance"] = balance
    _write_preflight(report)
    if balance.get("error"):
        print(f"balance check failed: {balance['error']}", flush=True)
        raise SystemExit(1)
    if Decimal(balance["remaining"]) < Decimal(report["projection"]["snapshot_usd"]):
        report["stop"] = (
            f"remaining credits ${balance['remaining']} are below the snapshot estimate "
            f"${report['projection']['snapshot_usd']}"
        )
        _write_preflight(report)
        print(report["stop"], flush=True)
        raise SystemExit(1)
    _execute(settings, report, before)


def _preflight(settings) -> dict:
    checks = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"name": name, "passed": passed, "detail": detail})

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    dev = manifest["dev"]
    dev_train = manifest["dev_train"]
    dev_ids = [item["contract_id"] for item in dev]
    train_ids = set(dev_ids) | {item["contract_id"] for item in dev_train}
    add("dev count", len(dev_ids) == 82, f"{len(dev_ids)} development contracts")
    add("unique ids", len(dev_ids) == len(set(dev_ids)), f"{len(set(dev_ids))} unique")
    add("dev_train count", len(dev_train) == 326, f"{len(dev_train)} dev_train contracts")
    overlap_train = set(dev_ids) & {item["contract_id"] for item in dev_train}
    add("no dev_train overlap", not overlap_train, f"{len(overlap_train)} shared ids")
    csv_ids = _csv_filename_ids(CUAD / "master_clauses.csv")
    test_ids = csv_ids - train_ids
    add(
        "no official test overlap",
        len(csv_ids) == 510 and len(train_ids) == 408 and len(test_ids) == 102 and not (set(dev_ids) & test_ids),
        f"csv {len(csv_ids)}; train pool {len(train_ids)}; filename remainder {len(test_ids)}; "
        f"dev overlap {len(set(dev_ids) & test_ids)}. test.json was not opened",
    )
    add("prompt v001", settings.prompt_version == PROMPT_VERSION == "v001", settings.prompt_version)
    prompt = load_prompt(settings.prompt_version)
    add("prompt file", prompt.version == "v001", prompt.version)
    add("schema 1.0.0", settings.schema_version == SCHEMA_VERSION == "1.0.0", settings.schema_version)
    parser = PdfiumParser()
    add("parser pypdfium2", parser.name == "pypdfium2", f"{parser.name} {parser.version}")
    add(
        "evidence profile",
        PRODUCTION_EVIDENCE_STEPS
        == ("zero_width", "greek_question_mark", "nfc", "curly_quotes", "dashes", "whitespace"),
        ", ".join(PRODUCTION_EVIDENCE_STEPS),
    )
    add("evaluation v2.1", EVALUATION_VERSION == "v2.1", EVALUATION_VERSION)
    add(
        "context full",
        settings.context_strategy == "full",
        settings.context_strategy,
    )
    add(
        "model aliases",
        settings.primary_model == PRIMARY_MODEL_ID and settings.comparison_model == COMPARISON_MODEL_ID,
        f"{settings.primary_model} | {settings.comparison_model}",
    )
    add(
        "development cap configured",
        settings.dev_eval_budget_usd > 0,
        f"development cap ${settings.dev_eval_budget_usd}; pilot cap ${settings.pilot_budget_usd} is not the binding cap",
    )
    add("no overlapping process", _other_experiment_pids() == [], "checked process list")
    digests: dict[str, str] = {}
    pdf_error = ""
    try:
        digests = download_dev_pdfs.ensure_dev_pdfs()
    except SystemExit as exc:
        pdf_error = str(exc)
    add("pdf sha256", len(digests) == 82 and not pdf_error, pdf_error or f"{len(digests)} digests verified")
    prepared = _prepare(dev, settings) if len(digests) == 82 else []
    projection = {
        "snapshot_usd": "0",
        "reserved_usd": "0",
        "pilot_scaled_actual_usd": "0",
        "fitting_documents": 0,
        "skipped": [],
    }
    if prepared:
        try:
            projection = _project(prepared, [settings.primary_model, settings.comparison_model], prompt, settings)
        except SystemExit as exc:
            add("snapshot price", False, str(exc))
    cap = settings.dev_eval_budget_usd
    add(
        "snapshot within development cap",
        Decimal(projection["snapshot_usd"]) <= cap,
        f"snapshot ${projection['snapshot_usd']}; 2x reserve ${projection['reserved_usd']}; cap ${cap}",
    )
    return {
        "passed": all(item["passed"] for item in checks),
        "checks": checks,
        "contract_ids": dev_ids,
        "prompt_version": prompt.version,
        "schema_version": settings.schema_version,
        "parser": parser.name,
        "parser_version": parser.version,
        "evidence_steps": list(PRODUCTION_EVIDENCE_STEPS),
        "evaluation_version": EVALUATION_VERSION,
        "context_strategy": "full",
        "context_token_budget": settings.context_token_budget,
        "temperature": None,
        "models": [settings.primary_model, settings.comparison_model],
        "budget_cap_usd": str(cap),
        "pilot_cap_usd": str(settings.pilot_budget_usd),
        "budget_note": (
            "The binding cap is the configured development budget. "
            "BudgetController stores min(pilot_cap, dev_cap), so this run passes the development cap as both arguments. "
            "The $5 pilot cap is not raised."
        ),
        "projection": projection,
        "pdf_digests": digests,
        "sealed_test_accessed": False,
        "prepared_count": len(prepared),
    }


def _execute(settings, report: dict, before: dict[str, str]) -> None:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    LOCK.write_text(str(os.getpid()), encoding="utf-8")
    batch = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        prepared = _prepare(manifest["dev"], settings)
        catalog = load_catalog()
        prompt = load_prompt(settings.prompt_version)
        gold = load_development_gold(
            CUAD / "master_clauses.csv",
            CUAD / "train_separate_questions.json",
            [item.contract_id for item in prepared],
            set(report["contract_ids"]),
        )
        gold_by_contract = {item.contract_id: _gold_answers(item, catalog) for item in gold}
        client = OpenRouterModel(
            api_key=settings.openrouter_api_key,
            base_url=settings.openrouter_base_url,
            max_retries=settings.max_retries,
            max_completion_tokens=OUTPUT_TOKEN_RESERVE,
        )
        try:
            support = client.verify_structured_output(
                [settings.primary_model, settings.comparison_model],
                timeout_s=settings.request_timeout_s,
            )
        except ProviderError as exc:
            raise SystemExit(f"structured output check failed: {exc}") from exc
        work = ROOT / "data" / "processed" / "dev82" / batch
        store = ExperimentStore(work / "experiments.sqlite")
        budget = BudgetController(
            pilot_cap_usd=settings.dev_eval_budget_usd,
            dev_cap_usd=settings.dev_eval_budget_usd,
            safety_multiplier=settings.cost_safety_multiplier,
            output_token_reserve=OUTPUT_TOKEN_RESERVE,
        )
        runs = []
        request_rows = []
        skipped = []
        stop_all = False
        for name, model_id in (("luna", settings.primary_model), ("terra", settings.comparison_model)):
            if stop_all:
                skipped.append({"name": name, "requested_model": model_id, "reason": "an earlier halt stopped this model"})
                continue
            print(f"starting {name}", flush=True)
            run_id = f"{batch}-{name}"
            pipeline = ExtractionPipeline(
                model=client,
                catalog=catalog,
                prompt=prompt,
                budget=budget,
                requested_model=model_id,
                timeout_s=settings.request_timeout_s,
                ocr_min_alnum_chars=settings.ocr_min_alnum_chars,
                schema_version=settings.schema_version,
                store=store,
                run_id=run_id,
            )
            store.create_run(
                _run_row(
                    run_id,
                    model_id,
                    settings,
                    prompt.version,
                    prepared[0].parser_name,
                    prepared[0].parser_version,
                    prompt.content_sha1,
                )
            )
            documents = []
            for index, item in enumerate(prepared, start=1):
                print(f"  {name} {index}/{len(prepared)} {item.contract_id}", flush=True)
                if item.skip_status is not None:
                    documents.append(_skipped(item, catalog))
                    continue
                extraction = pipeline.extract_document(
                    document_id=item.document_id,
                    contract_id=item.contract_id,
                    parsed=item.parsed,
                    context=item.bundle,
                )
                _write_raw(work / "raw" / name, extraction.attempts)
                scored = _score_document(item, extraction, gold_by_contract)
                documents.append(scored)
                request_rows.extend(_request_rows(batch, name, item.contract_id, extraction.attempts, settings, prompt.version))
                if extraction.halt and any(attempt.error_class in HALT_CLASSIFICATIONS for attempt in extraction.attempts):
                    stop_all = True
                    print(f"  halted on {extraction.attempts[-1].error_class}", flush=True)
                    break
                if extraction.status == "budget_exhausted":
                    print("  budget exhausted", flush=True)
                    break
            store.finish_run(run_id, status="halted" if stop_all else "finished", spent_usd=str(budget.spent_usd), finished_at=datetime.now(UTC).isoformat())
            runs.append({"name": name, "model_id": model_id, "documents": documents})
        store.close()
        after = _hashes()
        if after != before:
            raise SystemExit("integrity failure: a historical artifact changed during the run")
        _publish(batch, report, runs, request_rows, skipped, support, budget, gold_by_contract, before, after)
        print(f"wrote {OUT}", flush=True)
        print(f"spent ${budget.spent_usd} of development cap ${settings.dev_eval_budget_usd}", flush=True)
    finally:
        if LOCK.is_file() and LOCK.read_text(encoding="utf-8").strip() == str(os.getpid()):
            LOCK.unlink()


def _publish(batch, report, runs, request_rows, skipped, support, budget, gold_by_contract, before, after) -> None:
    paired_ids = _paired_ids(runs)
    v2mod = _load_v2()
    pilot = json.loads((ROOT / "experiments" / "model_comparison" / "v2_1" / "model_metrics.json").read_text(encoding="utf-8"))
    models = {}
    field_rows = []
    document_rows = []
    evidence = {}
    failures = []
    for run in runs:
        paired = [document for document in run["documents"] if document.contract_id in paired_ids and document.status == "completed"]
        v1 = score_experiment(
            name=run["name"],
            requested_model=run["model_id"],
            documents=paired,
            gold_by_contract=gold_by_contract,
            field_ids=list(ACTIVE_FIELD_IDS),
        )
        view_v1, view_v21, doc_rows, fail_rows = _views(v2mod, run["name"], paired, gold_by_contract)
        if (view_v1["tp"], view_v1["fp"], view_v1["fn"]) != (v1.micro_tp, v1.micro_fp, v1.micro_fn):
            raise SystemExit(f"{run['name']} v1 recount does not match score_experiment")
        view_v1["micro_f1"] = v1.micro_f1
        view_v1["macro_f1"] = v1.macro_f1
        models[run["name"]] = {
            "requested_model": run["model_id"],
            "actual_models": v1.actual_model_ids,
            "completed_documents": len(paired),
            "documents_seen": len(run["documents"]),
            "v1": view_v1,
            "v2_1": view_v21,
            "provider_usd": None if v1.provider_usd is None else str(v1.provider_usd),
            "input_tokens": v1.input_tokens,
            "output_tokens": v1.output_tokens,
            "mean_request_latency_ms": v1.mean_request_latency_ms,
            "cost_per_completed_document": None
            if v1.cost_per_completed_document is None
            else str(v1.cost_per_completed_document),
        }
        evidence[run["name"]] = {
            "semantic_support": "not_evaluated",
            **view_v21["evidence"],
        }
        for field in view_v1["field_scores"]:
            field_rows.append({"evaluation_version": EVALUATION_VERSION, "model": run["name"], "view": "v1", **field})
        for field in view_v21["field_scores"]:
            field_rows.append({"evaluation_version": EVALUATION_VERSION, "model": run["name"], "view": "v2.1", **field})
        document_rows.extend(doc_rows)
        failures.extend(fail_rows)
        for document in run["documents"]:
            if document.status != "completed":
                failures.append(
                    {
                        "evaluation_version": EVALUATION_VERSION,
                        "model": run["name"],
                        "contract_id": document.contract_id,
                        "status": document.status,
                        "failure_category": document.status,
                        "detail": document.status,
                    }
                )
    payload = {
        "evaluation_version": EVALUATION_VERSION,
        "experiment_id": batch,
        "paired_contract_ids": paired_ids,
        "paired_count": len(paired_ids),
        "incomplete": _incomplete(runs),
        "skipped_models": skipped,
        "models_verified": {model_id: params for model_id, params in support.items()},
        "temperature": None,
        "spent_usd": str(budget.spent_usd),
        "budget_cap_usd": report["budget_cap_usd"],
        "models": models,
        "sealed_test_accessed": False,
        "historical_sha1_before": before,
        "historical_sha1_after": after,
        "historical_unchanged": before == after,
    }
    (OUT / "model_metrics.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    (OUT / "evidence_metrics.json").write_text(
        json.dumps({"evaluation_version": EVALUATION_VERSION, "experiment_id": batch, "models": evidence}, indent=2) + "\n",
        encoding="utf-8",
    )
    (OUT / "cost_and_latency.json").write_text(
        json.dumps({"evaluation_version": EVALUATION_VERSION, "experiment_id": batch, "models": {
            name: {
                "provider_usd": item["provider_usd"],
                "cost_per_completed_document": item["cost_per_completed_document"],
                "input_tokens": item["input_tokens"],
                "output_tokens": item["output_tokens"],
                "mean_request_latency_ms": item["mean_request_latency_ms"],
                "completed_documents": item["completed_documents"],
            }
            for name, item in models.items()
        }, "spent_usd": str(budget.spent_usd)}, indent=2) + "\n",
        encoding="utf-8",
    )
    _write_csv(OUT / "field_metrics.csv", field_rows)
    _write_csv(OUT / "document_metrics.csv", document_rows)
    _write_csv(OUT / "failure_analysis.csv", failures)
    _write_csv(OUT / "requests.csv", request_rows)
    _write_manifest(report, batch_id=batch, status="finished")
    (OUT / "comparison_report.md").write_text(_comparison_markdown(payload, pilot, report), encoding="utf-8")
    (ROOT / "docs" / "82_CONTRACT_EXPERIMENT.md").write_text(_comparison_markdown(payload, pilot, report), encoding="utf-8")


def _views(v2mod, name: str, documents: list[ScoreDocument], gold_by_contract: dict):
    counts = {
        "v1": defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0, "tn": 0}),
        "v2_1": defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0, "tn": 0}),
    }
    evidence = {"quotes": 0, "unique": 0, "ambiguous": 0, "not_found": 0}
    unsupported = unsupported_denominator = 0
    semantic_other = 0
    doc_rows = []
    failures = []
    for document in documents:
        gold_fields = {item.field_id: item for item in gold_by_contract[document.contract_id]}
        doc_counts = {
            "v1": {"tp": 0, "fp": 0, "fn": 0, "tn": 0},
            "v2_1": {"tp": 0, "fp": 0, "fn": 0, "tn": 0},
        }
        doc_evidence = {"quotes": 0, "unique": 0, "ambiguous": 0, "not_found": 0}
        by_id = {field.field_id: field for field in document.fields}
        for field_id in ACTIVE_FIELD_IDS:
            gold = gold_fields[field_id]
            field = by_id[field_id]
            missing = v2mod._answer_missing(gold)
            positive = False if missing else v2mod._positive(gold)
            predicted = None if field.state is FieldState.ABSENT else field.value
            comparison = None
            if predicted is not None and (gold.answer or "").strip():
                comparison = compare_values_v21(field.field_id, predicted, gold.answer)
            v1_label = v2mod._original_label(gold, field, document.issues)
            v21_label = calibrated_label(
                task=gold.task.value,
                gold_positive=positive,
                gold_answer_missing=missing,
                predicted=predicted,
                comparison=comparison,
            )
            _add(counts["v1"][field_id], v1_label)
            _add(counts["v2_1"][field_id], v21_label)
            _add(doc_counts["v1"], v1_label)
            _add(doc_counts["v2_1"], v21_label)
            unique, ambiguous, not_found, quotes = v2mod._buckets(field)
            for bucket, amount in (("unique", unique), ("ambiguous", ambiguous), ("not_found", not_found), ("quotes", quotes)):
                evidence[bucket] += amount
                doc_evidence[bucket] += amount
            unsupported, unsupported_denominator = v2mod._unsupported(field, document.issues, unsupported, unsupported_denominator)
            for span in field.evidence:
                if span.semantic_support.value != "not_evaluated":
                    semantic_other += 1
            if field.state is not FieldState.PRESENT and field.failure_detail:
                failures.append(
                    {
                        "evaluation_version": EVALUATION_VERSION,
                        "model": name,
                        "contract_id": document.contract_id,
                        "field_id": field_id,
                        "status": field.state.value,
                        "failure_category": field.state.value,
                        "detail": field.failure_detail,
                    }
                )
        provider = sum((attempt.provider_usd or Decimal("0")) for attempt in document.attempts)
        first = next((attempt for attempt in document.attempts if not attempt.repair), None)
        doc_rows.append(
            {
                "evaluation_version": EVALUATION_VERSION,
                "model": name,
                "contract_id": document.contract_id,
                "status": document.status,
                "v1_tp": doc_counts["v1"]["tp"],
                "v1_fp": doc_counts["v1"]["fp"],
                "v1_fn": doc_counts["v1"]["fn"],
                "v2_1_tp": doc_counts["v2_1"]["tp"],
                "v2_1_fp": doc_counts["v2_1"]["fp"],
                "v2_1_fn": doc_counts["v2_1"]["fn"],
                "evidence_quotes": doc_evidence["quotes"],
                "evidence_unique": doc_evidence["unique"],
                "evidence_ambiguous": doc_evidence["ambiguous"],
                "evidence_not_found": doc_evidence["not_found"],
                "schema_valid_first": None if first is None else first.schema_valid,
                "provider_usd": str(provider),
                "latency_ms": document.duration_ms,
                "context_recall": document.context_recall,
            }
        )
    if semantic_other:
        raise SystemExit("semantic support was not left at not_evaluated")
    evidence_block = {
        "quotes": evidence["quotes"],
        "unique": evidence["unique"],
        "ambiguous": evidence["ambiguous"],
        "not_found": evidence["not_found"],
        "occurrence_rate": _ratio(evidence["unique"] + evidence["ambiguous"], evidence["quotes"]),
        "unique_grounding_rate": _ratio(evidence["unique"], evidence["quotes"]),
        "ambiguous_rate": _ratio(evidence["ambiguous"], evidence["quotes"]),
        "unsupported_fields": unsupported,
        "unsupported_denominator": unsupported_denominator,
        "unsupported_value_rate": _ratio(unsupported, unsupported_denominator),
        "semantic_support": "not_evaluated",
    }
    return _view(counts["v1"], evidence_block), _view(counts["v2_1"], evidence_block), doc_rows, failures


def _view(counts, evidence: dict) -> dict:
    tp = sum(item["tp"] for item in counts.values())
    fp = sum(item["fp"] for item in counts.values())
    fn = sum(item["fn"] for item in counts.values())
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    field_scores = []
    defined = []
    for field_id in ACTIVE_FIELD_IDS:
        item = counts[field_id]
        field_precision = _ratio(item["tp"], item["tp"] + item["fp"])
        field_recall = _ratio(item["tp"], item["tp"] + item["fn"])
        field_f1 = _f1(field_precision, field_recall)
        gold_positive = item["tp"] + item["fn"]
        if field_f1 is not None:
            defined.append(field_f1)
        field_scores.append(
            {
                "field_id": field_id,
                "tp": item["tp"],
                "fp": item["fp"],
                "fn": item["fn"],
                "tn": item["tn"],
                "gold_positive": gold_positive,
                "precision": field_precision,
                "recall": field_recall,
                "f1": field_f1,
            }
        )
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "micro_f1": _f1(precision, recall),
        "macro_f1": (sum(defined) / len(defined)) if defined else None,
        "macro_defined_fields": len(defined),
        "undefined_f1_fields": [field["field_id"] for field in field_scores if field["f1"] is None],
        "field_scores": field_scores,
        "evidence": evidence,
    }


def _comparison_markdown(payload: dict, pilot: dict, report: dict) -> str:
    lines = [
        "# 82-contract development evaluation",
        "",
        f"Evaluator version: `{payload['evaluation_version']}`. Experiment `{payload['experiment_id']}`.",
        "",
        "Luna and Terra saw the same frozen 82-contract development list, full-document context when the existing token budget allowed it, prompt v001, and schema 1.0.0. Temperature was not sent. The official test file was not opened. Value scores and evidence scores are separate. Semantic support remains `not_evaluated`.",
        "",
        f"Paired completed documents: {payload['paired_count']}.",
        "",
        "## Preflight",
        "",
    ]
    for item in report["checks"]:
        mark = "pass" if item["passed"] else "fail"
        lines.append(f"- {mark}: {item['name']}. {item['detail']}")
    lines.extend(["", "## Scores on paired completed documents", ""])
    lines.append("| Model | Version | TP | FP | FN | Precision | Recall | Micro-F1 | Macro-F1 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for name, item in payload["models"].items():
        for view in ("v1", "v2_1"):
            score = item[view]
            lines.append(
                f"| {name} | {view} | {score['tp']} | {score['fp']} | {score['fn']} | {_fmt(score['precision'])} | {_fmt(score['recall'])} | {_fmt(score['micro_f1'])} | {_fmt(score['macro_f1'])} |"
            )
    lines.extend(["", "Pilot v2.1 on the stored 10-contract run, for direction only:", ""])
    lines.append("| Model | Pilot v2.1 TP | FP | FN | Micro-F1 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for name in ("luna", "terra"):
        score = pilot["models"][name]["v2_1"]
        lines.append(f"| {name} | {score['tp']} | {score['fp']} | {score['fn']} | {_fmt(score['micro_f1'])} |")
    lines.extend(["", "## Fields", ""])
    lines.append("Gold-positive counts are the paired completed set. A field with fewer than 5 gold positives is too thin for a model ranking.")
    lines.append("")
    lines.append("| Field | Gold positive | Luna v2.1 F1 | Terra v2.1 F1 |")
    lines.append("| --- | --- | --- | --- |")
    luna_fields = {field["field_id"]: field for field in payload["models"]["luna"]["v2_1"]["field_scores"]} if "luna" in payload["models"] else {}
    terra_fields = {field["field_id"]: field for field in payload["models"]["terra"]["v2_1"]["field_scores"]} if "terra" in payload["models"] else {}
    for field_id in ACTIVE_FIELD_IDS:
        left = luna_fields.get(field_id, {})
        right = terra_fields.get(field_id, {})
        lines.append(
            f"| {field_id} | {left.get('gold_positive', '')} | {_fmt(left.get('f1'))} | {_fmt(right.get('f1'))} |"
        )
    lines.extend(["", "## Evidence, cost, and latency", ""])
    lines.append("Evidence rates use quotes. They do not change because a normalized value matched.")
    lines.append("")
    for name, item in payload["models"].items():
        evidence = item["v2_1"]["evidence"]
        lines.append(
            f"- {name}: occurrence {_fmt(evidence['occurrence_rate'])}, unique grounding {_fmt(evidence['unique_grounding_rate'])}, "
            f"ambiguous {_fmt(evidence['ambiguous_rate'])}, unsupported {_fmt(evidence['unsupported_value_rate'])} "
            f"({evidence['unsupported_fields']}/{evidence['unsupported_denominator']}). "
            f"Provider cost ${item['provider_usd']} ({item['cost_per_completed_document']} per completed document). "
            f"Mean request latency {item['mean_request_latency_ms']} ms. Actual models: {', '.join(item['actual_models']) or 'none'}."
        )
    lines.extend(["", "## Incomplete documents", ""])
    if payload["incomplete"]:
        for row in payload["incomplete"]:
            lines.append(f"- {row['model']} {row['contract_id']}: {row['status']}")
    else:
        lines.append("Every development contract was completed by both models.")
    if payload["skipped_models"]:
        lines.extend(["", "## Models not called", ""])
        for row in payload["skipped_models"]:
            lines.append(f"- {row['name']}: {row['reason']}")
    lines.extend(
        [
            "",
            "## Reading the comparison",
            "",
            "These are descriptive scores on one frozen development split. They are not a significance test, and they do not name a statistical winner.",
            "",
            "The 10-contract pilot is a subset of this list. A higher development F1 than the pilot, or a lower one, is a change of sample and of a new extraction. It is not a claim that the pilot measurement was wrong.",
            "",
            "v1 remains the strict product score: a value counts only when the evidence gate accepts it. v2.1 is the normalized value score. A v2.1 true positive does not mean the quote was uniquely grounded.",
            "",
            "## Recommendation",
            "",
            "Keep prompt v001 and the full-document strategy for any document that fits. The next experiment should be about the contracts this run could not send, or about evidence for fields whose quotes stay ambiguous. It should not retune the prompt on these scores, and it should not open the official test set.",
            "",
            f"Binding budget cap: ${report['budget_cap_usd']}. Controller spend recorded in the cost file. Historical artifact hashes unchanged: `{payload['historical_unchanged']}`.",
            "",
        ]
    )
    return "\n".join(lines)


def _prepare(entries: list[dict], settings) -> list:
    pdf_root = download_dev_pdfs.PDF_ROOT
    parser = PdfiumParser()
    repository = DocumentRepository(
        ROOT / "data" / "processed" / "dev82" / "documents.sqlite",
        ROOT / "data" / "processed" / "dev82" / "blobs",
    )
    known = {item["contract_id"] for item in entries}
    strategy = FullDocumentContext()
    catalog = load_catalog()
    by_name = {path.name: path for path in pdf_root.iterdir() if path.suffix.lower() == ".pdf"}
    prepared = []
    try:
        for entry in entries:
            path = by_name.get(entry["csv_filename"])
            if path is None:
                matches = [candidate for candidate in by_name.values() if normalize_contract_id(candidate.name) == entry["contract_id"]]
                if len(matches) != 1:
                    raise SystemExit(f"no PDF for {entry['contract_id']}")
                path = matches[0]
            contract_id = identify_contract(path.name, known)
            if contract_id != entry["contract_id"]:
                raise SystemExit(f"PDF {path.name} did not identify as {entry['contract_id']}")
            metadata = repository.add_pdf(path, cuad_contract_id=contract_id)
            parsed = parser.parse(path)
            if needs_ocr(parsed, min_alnum_chars=settings.ocr_min_alnum_chars):
                prepared.append(_prepared(contract_id, metadata.document_id, path.name, parsed, None, "needs_ocr", parser, ""))
                continue
            bundle = strategy.build(parsed, catalog.active_fields, settings.context_token_budget)
            if not bundle.fits:
                prepared.append(_prepared(contract_id, metadata.document_id, path.name, parsed, bundle, "context_exceeded", parser, ""))
                continue
            shown = "\n".join(window.shown_text for window in bundle.windows)
            prepared.append(_prepared(contract_id, metadata.document_id, path.name, parsed, bundle, None, parser, shown))
    finally:
        repository.close()
    return prepared


class _Prepared:
    def __init__(self, contract_id, document_id, filename, parsed, bundle, skip_status, parser_name, parser_version, shown_text):
        self.contract_id = contract_id
        self.document_id = document_id
        self.filename = filename
        self.parsed = parsed
        self.bundle = bundle
        self.skip_status = skip_status
        self.parser_name = parser_name
        self.parser_version = parser_version
        self.shown_text = shown_text


def _prepared(contract_id, document_id, filename, parsed, bundle, skip_status, parser, shown) -> _Prepared:
    return _Prepared(contract_id, document_id, filename, parsed, bundle, skip_status, parser.name, parser.version, shown)


def _project(prepared, model_ids, prompt, settings) -> dict:
    snapshot = Decimal("0")
    reserved = Decimal("0")
    fields = load_catalog().active_fields
    skipped = []
    fitting = 0
    for item in prepared:
        if item.skip_status is not None or item.bundle is None:
            skipped.append({"contract_id": item.contract_id, "status": item.skip_status})
            continue
        fitting += 1
        for model_id in model_ids:
            for window in item.bundle.windows:
                user = render_user(prompt, fields, window.shown_text)
                tokens = estimate_tokens(prompt.system) + estimate_tokens(user)
                estimate = estimate_cost(model_id, tokens, OUTPUT_TOKEN_RESERVE)
                if estimate.estimated_usd is None:
                    raise SystemExit(f"no snapshot price for {model_id} at {tokens} input tokens")
                snapshot += estimate.estimated_usd
                reserved += estimate.estimated_usd * settings.cost_safety_multiplier
    pilot_actual_pair = Decimal("0.221174")
    scaled = pilot_actual_pair / Decimal(10) * Decimal(fitting)
    return {
        "snapshot_usd": str(snapshot),
        "reserved_usd": str(reserved),
        "pilot_scaled_actual_usd": str(scaled),
        "fitting_documents": fitting,
        "skipped": skipped,
        "calls": "one full-document window per fitting document per model, plus a schema repair only when the first response is invalid",
    }


def _gold_answers(gold, catalog) -> list[GoldAnswer]:
    answers = []
    for spec in catalog.active_fields:
        csv_field = gold.csv_document.fields[spec.field_id]
        answers.append(
            GoldAnswer(
                field_id=spec.field_id,
                task=spec.task,
                answer=csv_field.answer,
                spans=[span.text for span in csv_field.spans],
                train_spans=gold.train_spans.get(spec.field_id, []),
            )
        )
    return answers


def _skipped(item, catalog) -> ScoreDocument:
    detail = item.skip_status or "skipped"
    return ScoreDocument(
        contract_id=item.contract_id,
        fields=[
            ExtractedField(field_id=spec.field_id, state=FieldState.EXTRACTION_FAILED, failure_detail=detail)
            for spec in catalog.active_fields
        ],
        issues=[],
        attempts=[],
        context_recall=None,
        duration_ms=0,
        status=detail,
    )


def _score_document(item, extraction, gold_by_contract) -> ScoreDocument:
    recall = None
    if item.shown_text:
        spans = [span for answer in gold_by_contract[item.contract_id] for span in answer.train_spans]
        recall = context_recall(spans, item.shown_text).recall
    return ScoreDocument(
        contract_id=item.contract_id,
        fields=extraction.fields,
        issues=extraction.issues,
        attempts=[
            ScoreAttempt(
                repair=attempt.repair,
                status=attempt.status,
                error_class=attempt.error_class,
                schema_valid=attempt.schema_valid,
                input_tokens=attempt.input_tokens,
                output_tokens=attempt.output_tokens,
                provider_usd=attempt.provider_usd,
                estimated_usd=attempt.estimated_usd,
                debited_usd=attempt.debited_usd,
                duration_ms=attempt.duration_ms,
                requested_model=attempt.requested_model,
                actual_model=attempt.actual_model,
                generation_id=attempt.generation_id,
                provider=attempt.provider,
                document_id=attempt.document_id,
                request_id=attempt.request_id,
            )
            for attempt in extraction.attempts
        ],
        context_recall=recall,
        duration_ms=extraction.duration_ms,
        status=extraction.status,
    )


def _request_rows(batch, name, contract_id, attempts, settings, prompt_version) -> list[dict]:
    rows = []
    for attempt in attempts:
        rows.append(
            {
                "evaluation_version": EVALUATION_VERSION,
                "experiment_id": batch,
                "model": name,
                "contract_id": contract_id,
                "document_id": attempt.document_id,
                "model_alias": attempt.requested_model,
                "actual_model": attempt.actual_model or "",
                "provider": attempt.provider or "",
                "prompt_version": prompt_version,
                "schema_version": settings.schema_version,
                "input_tokens": attempt.input_tokens,
                "output_tokens": attempt.output_tokens,
                "provider_cost": "" if attempt.provider_usd is None else str(attempt.provider_usd),
                "latency_ms": attempt.duration_ms,
                "status": attempt.status,
                "retry_count": attempt.transport_retries,
                "schema_repair": int(attempt.repair),
                "generation_id": attempt.generation_id or "",
                "failure_category": attempt.error_class or "",
            }
        )
    return rows


def _run_row(run_id, model_id, settings, prompt_version, parser_name, parser_version, prompt_sha1: str = "") -> dict:
    row = {
        "run_id": run_id,
        "requested_model": model_id,
        "prompt_version": prompt_version,
        "schema_version": settings.schema_version,
        "parser_name": parser_name,
        "parser_version": parser_version,
        "context_strategy": "full",
        "pilot_budget_usd": str(settings.pilot_budget_usd),
        "dev_budget_usd": str(settings.dev_eval_budget_usd),
        "status": "running",
        "spent_usd": None,
        "started_at": datetime.now(UTC).isoformat(),
        "finished_at": None,
    }
    if prompt_sha1:
        row["prompt_sha1"] = prompt_sha1
    return row


def _paired_ids(runs: list[dict]) -> list[str]:
    if len(runs) < 2:
        return []
    completed = []
    for run in runs:
        completed.append({document.contract_id for document in run["documents"] if document.status == "completed"})
    shared = set.intersection(*completed) if completed else set()
    order = [document.contract_id for document in runs[0]["documents"]]
    return [contract_id for contract_id in order if contract_id in shared]


def _incomplete(runs: list[dict]) -> list[dict]:
    rows = []
    for run in runs:
        for document in run["documents"]:
            if document.status != "completed":
                rows.append({"model": run["name"], "contract_id": document.contract_id, "status": document.status})
    return rows


def _csv_filename_ids(path: Path) -> set[str]:
    ids = set()
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or reader.fieldnames[0] != "Filename":
            raise SystemExit("master_clauses.csv is missing Filename")
        for row in reader:
            ids.add(normalize_contract_id(row["Filename"] or ""))
    return ids


def _balance(settings) -> dict:
    url = settings.openrouter_base_url.rstrip("/") + "/credits"
    request = Request(url, headers={"Authorization": f"Bearer {settings.openrouter_api_key}", "Accept": "application/json"})
    try:
        with urlopen(request, timeout=settings.request_timeout_s) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        detail = str(exc)
        detail = detail.replace(settings.openrouter_api_key, "[redacted]")
        return {"error": detail[:500]}
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or "total_credits" not in data or "total_usage" not in data:
        return {"error": "credits response did not include total_credits and total_usage"}
    total = Decimal(str(data["total_credits"]))
    usage = Decimal(str(data["total_usage"]))
    return {"total_credits": str(total), "total_usage": str(usage), "remaining": str(total - usage)}


def _other_experiment_pids() -> list[int]:
    try:
        output = subprocess.check_output(["ps", "-ax", "-o", "pid=,command="], text=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []
    found = []
    for line in output.splitlines():
        if "run_pilot.py" not in line and "run_dev_eval.py" not in line:
            continue
        pid = int(line.split(None, 1)[0])
        if pid != os.getpid():
            found.append(pid)
    return found


def _refuse_overlap() -> None:
    others = _other_experiment_pids()
    if others:
        raise SystemExit(f"another experiment process is running: {others}")
    if LOCK.is_file():
        raise SystemExit(f"lock file exists at {LOCK}")


def _write_raw(directory: Path, attempts) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for attempt in attempts:
        if not attempt.content:
            continue
        (directory / f"{attempt.request_id}.json").write_text(attempt.content, encoding="utf-8")


def _write_preflight(report: dict) -> None:
    lines = [
        "# 82-contract preflight",
        "",
        f"Evaluation version: `{report['evaluation_version']}`.",
        "",
        f"Passed: `{report['passed']}`.",
        "",
    ]
    for item in report["checks"]:
        lines.append(f"- {'pass' if item['passed'] else 'fail'}: {item['name']}. {item['detail']}")
    projection = report["projection"]
    lines.extend(
        [
            "",
            "## Cost estimate",
            "",
            f"Snapshot estimate for fitting documents and both models: ${projection['snapshot_usd']}.",
            f"The same estimate with the safety multiplier of 2: ${projection['reserved_usd']}.",
            f"Pilot provider cost scaled by fitting-document count: ${projection.get('pilot_scaled_actual_usd', '')}.",
            f"Development cap: ${report['budget_cap_usd']}.",
            f"Fitting documents: {projection['fitting_documents']}.",
            "",
        ]
    )
    if projection["skipped"]:
        lines.append("Documents that will not be sent:")
        lines.append("")
        for item in projection["skipped"]:
            lines.append(f"- {item['contract_id']}: {item['status']}")
        lines.append("")
    if report.get("balance"):
        balance = report["balance"]
        if balance.get("error"):
            lines.append(f"Balance check: {balance['error']}")
        else:
            lines.append(
                f"Account credits ${balance['total_credits']}, usage ${balance['total_usage']}, remaining ${balance['remaining']}."
            )
        lines.append("")
    if report.get("stop"):
        lines.append(report["stop"])
        lines.append("")
    (OUT / "preflight_report.md").write_text("\n".join(lines), encoding="utf-8")


def _write_manifest(report: dict, *, batch_id: str | None, status: str) -> None:
    payload = {
        "evaluation_version": EVALUATION_VERSION,
        "experiment_id": batch_id,
        "status": status,
        "contract_ids": report["contract_ids"],
        "contract_count": len(report["contract_ids"]),
        "prompt_version": report["prompt_version"],
        "schema_version": report["schema_version"],
        "parser": report["parser"],
        "parser_version": report["parser_version"],
        "evidence_steps": report["evidence_steps"],
        "context_strategy": report["context_strategy"],
        "context_token_budget": report["context_token_budget"],
        "temperature": None,
        "models": report["models"],
        "budget_cap_usd": report["budget_cap_usd"],
        "budget_note": report["budget_note"],
        "projection": report["projection"],
        "sealed_test_accessed": False,
        "preflight_passed": report["passed"],
    }
    (OUT / "experiment_manifest.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _hashes() -> dict[str, str]:
    return {path: hashlib.sha1((ROOT / path).read_bytes()).hexdigest() for path in HISTORICAL}


def _load_v2():
    path = ROOT / "scripts" / "score_evaluation_v2.py"
    spec = importlib.util.spec_from_file_location("score_evaluation_v2_for_dev", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _add(bucket: dict, label: str) -> None:
    if label == "tp":
        bucket["tp"] += 1
    elif label == "fp":
        bucket["fp"] += 1
    elif label == "fn":
        bucket["fn"] += 1
    elif label == "fp_fn":
        bucket["fp"] += 1
        bucket["fn"] += 1
    elif label == "tn":
        bucket["tn"] += 1


def _ratio(numerator: int, denominator: int):
    if denominator == 0:
        return None
    return numerator / denominator


def _f1(precision, recall):
    if precision is None or recall is None:
        return None
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def _fmt(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value)


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("evaluation_version\n", encoding="utf-8")
        return
    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
