"""Experiment 6A: party prompt v002 against the stored v001 baseline.

Variant A is the stored 82-contract run when that run matches this protocol.
Variant B is a new sequential Luna-then-Terra extraction with the phase 6
party draft. The draft is not installed as the production prompt. Gold is
loaded only after extraction, for scoring.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import run_dev_eval as dev
from contractiq.catalog.fields import load_catalog
from contractiq.config import (
    COMPARISON_MODEL_ID,
    OUTPUT_TOKEN_RESERVE,
    PRIMARY_MODEL_ID,
    SCHEMA_VERSION,
    get_settings,
)
from contractiq.evaluation.dev_gold import load_development_gold
from contractiq.evaluation.evidence_diagnostics import parenthetical_classes
from contractiq.evaluation.evidence_study import describe_party_mismatch
from contractiq.evaluation.metrics import GoldAnswer
from contractiq.evaluation.normalization import calibrated_label
from contractiq.evaluation.normalization_v21 import EVALUATION_VERSION, annotate_parties, compare_values_v21
from contractiq.extraction.budget import BudgetController
from contractiq.extraction.errors import ProviderError
from contractiq.extraction.normalize import comparison_key
from contractiq.extraction.openrouter import OpenRouterModel
from contractiq.extraction.pipeline import HALT_CLASSIFICATIONS, ExtractionPipeline
from contractiq.extraction.prompt import PromptTemplate, _sections
from contractiq.extraction.store import ExperimentStore
from contractiq.parsing.textnorm import PRODUCTION_EVIDENCE_STEPS
from contractiq.schema.models import ExtractedField
from contractiq.schema.states import FieldState, quote_is_located
import score_evaluation_v2 as v2mod

PHASE = ROOT / "experiments/prompt_improvement/phase_6"
DRAFT = PHASE / "prompt_v002_parties_draft.md"
OUT = PHASE / "experiment_6a"
BASELINE_DB = ROOT / "data/processed/dev82/20261212T153129Z-63e81c63/experiments.sqlite"
BASELINE_ID = "20261212T153129Z-63e81c63"
DATA = ROOT / "data/processed/experiment_6a"
LOCK = DATA / "RUNNING"
CURRENT = DATA / "CURRENT"
V001 = ROOT / "prompts/extraction/v001.md"
V001_SHA1 = "d4383e7256986c65d8e7a6ab9e2406ee1755b113"

HISTORICAL = (
    *dev.HISTORICAL,
    "experiments/model_comparison/82_contracts/comparison_report.md",
    "experiments/model_comparison/82_contracts/cost_and_latency.json",
    "experiments/model_comparison/82_contracts/document_metrics.csv",
    "experiments/model_comparison/82_contracts/evidence_metrics.json",
    "experiments/model_comparison/82_contracts/experiment_manifest.json",
    "experiments/model_comparison/82_contracts/failure_analysis.csv",
    "experiments/model_comparison/82_contracts/field_metrics.csv",
    "experiments/model_comparison/82_contracts/model_metrics.json",
    "experiments/model_comparison/82_contracts/preflight_report.md",
    "experiments/model_comparison/82_contracts/requests.csv",
    "data/processed/dev82/20261212T153129Z-63e81c63/experiments.sqlite",
    "experiments/model_comparison/82_contracts/evidence_study/coverage_failures.csv",
    "experiments/model_comparison/82_contracts/evidence_study/document_name_ambiguities.csv",
    "experiments/model_comparison/82_contracts/evidence_study/party_failures.csv",
    "experiments/model_comparison/82_contracts/evidence_study/date_failures.csv",
    "experiments/model_comparison/82_contracts/evidence_study/failure_taxonomy.csv",
    "experiments/model_comparison/82_contracts/evidence_study/field_failure_summary.csv",
    "experiments/model_comparison/82_contracts/evidence_study/document_failure_summary.csv",
    "experiments/model_comparison/82_contracts/evidence_study/evidence_study_report.md",
    "docs/EVIDENCE_FAILURE_ANALYSIS.md",
    "experiments/prompt_improvement/phase_6/prompt_v001_baseline.md",
    "experiments/prompt_improvement/phase_6/prompt_v002_parties_draft.md",
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run experiment 6A, party prompt only.")
    parser.add_argument("--run", action="store_true", help="Send variant B requests after preflight.")
    args = parser.parse_args()
    before = _hashes()
    settings = get_settings()
    report = _preflight(settings)
    report["historical_sha1_before"] = before
    OUT.mkdir(parents=True, exist_ok=True)
    _write_preflight(report)
    if not report["passed"]:
        print("preflight failed; no model was called", flush=True)
        for item in report["checks"]:
            if not item["passed"]:
                print(f"  FAIL {item['name']}: {item['detail']}", flush=True)
        raise SystemExit(1)
    snapshot = Decimal(report["projection"]["snapshot_usd"])
    cap = Decimal(report["budget_cap_usd"])
    print(
        f"variant B snapshot ${report['projection']['snapshot_usd']} "
        f"reserved ${report['projection']['reserved_usd']} cap ${report['budget_cap_usd']}",
        flush=True,
    )
    if snapshot > cap:
        print("snapshot estimate exceeds the development cap; no model was called", flush=True)
        raise SystemExit(1)
    if not args.run:
        print("preflight passed. Pass --run to send variant B. Variant A is the stored baseline.", flush=True)
        return
    _refuse_overlap()
    if not settings.openrouter_api_key:
        raise SystemExit("OPENROUTER_API_KEY is empty")
    balance = dev._balance(settings)
    report["balance"] = {key: value for key, value in balance.items() if key != "error"}
    if balance.get("error"):
        report["balance_error"] = balance["error"]
        _write_preflight(report)
        print("balance check failed; no model was called", flush=True)
        raise SystemExit(1)
    reserved = Decimal(report["projection"]["reserved_usd"])
    remaining = Decimal(balance["remaining"])
    if reserved > cap:
        report["stop"] = f"2x reserve ${reserved} exceeds the development cap ${cap}"
        _write_preflight(report)
        print(report["stop"], flush=True)
        raise SystemExit(1)
    if remaining < snapshot or remaining < reserved:
        report["stop"] = (
            f"remaining credits ${remaining} are below the variant B snapshot ${snapshot} "
            f"or the 2x reserve ${reserved}"
        )
        _write_preflight(report)
        print(report["stop"], flush=True)
        raise SystemExit(1)
    _write_preflight(report)
    batch = _execute(settings, report, before)
    after = _hashes()
    if after != before:
        raise SystemExit("integrity failure: a historical artifact changed during the run")
    _score(batch, report, before, after)
    print(f"wrote {OUT}", flush=True)


def _preflight(settings) -> dict:
    checks = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"name": name, "passed": passed, "detail": detail})

    manifest = json.loads(dev.MANIFEST.read_text(encoding="utf-8"))
    dev_ids = [item["contract_id"] for item in manifest["dev"]]
    train_ids = set(dev_ids) | {item["contract_id"] for item in manifest["dev_train"]}
    add("dev count", len(dev_ids) == 82 and len(set(dev_ids)) == 82, f"{len(dev_ids)} development contracts")
    add("dev_train count", len(manifest["dev_train"]) == 326, f"{len(manifest['dev_train'])} dev_train contracts")
    overlap = set(dev_ids) & {item["contract_id"] for item in manifest["dev_train"]}
    add("no dev_train overlap", not overlap, f"{len(overlap)} shared ids")
    csv_ids = dev._csv_filename_ids(dev.CUAD / "master_clauses.csv")
    test_ids = csv_ids - train_ids
    add(
        "no official test overlap",
        len(csv_ids) == 510 and len(train_ids) == 408 and len(test_ids) == 102 and not (set(dev_ids) & test_ids),
        f"csv {len(csv_ids)}; train pool {len(train_ids)}; remainder {len(test_ids)}; "
        f"dev overlap {len(set(dev_ids) & test_ids)}. test.json was not opened",
    )
    v001_hash = hashlib.sha1(V001.read_bytes()).hexdigest()
    baseline_copy = (PHASE / "prompt_v001_baseline.md").read_bytes()
    add("prompt A bytes", v001_hash == V001_SHA1 and baseline_copy == V001.read_bytes(), v001_hash)
    draft = _load_draft()
    v001_prompt = dev.load_prompt("v001")
    add(
        "prompt B is the phase 6 draft",
        draft.path == DRAFT and draft.user == v001_prompt.user and draft.field == v001_prompt.field,
        "user and field sections match v001; party rules are only in the system section",
    )
    add(
        "party rules present",
        "Do not collapse a multi-party agreement into a single party." in draft.system
        and "Do not collapse a multi-party agreement into a single party." not in v001_prompt.system,
        "variant B adds the multi-entity party rules",
    )
    add("schema 1.0.0", settings.schema_version == SCHEMA_VERSION == "1.0.0", settings.schema_version)
    add("parser pypdfium2", dev.PdfiumParser().name == "pypdfium2", dev.PdfiumParser().version)
    add(
        "evidence profile",
        PRODUCTION_EVIDENCE_STEPS == ("zero_width", "greek_question_mark", "nfc", "curly_quotes", "dashes", "whitespace"),
        ", ".join(PRODUCTION_EVIDENCE_STEPS),
    )
    add("evaluation v2.1", EVALUATION_VERSION == "v2.1", EVALUATION_VERSION)
    add("context full", settings.context_strategy == "full" and settings.context_token_budget == 180000, settings.context_strategy)
    add(
        "model aliases",
        settings.primary_model == PRIMARY_MODEL_ID and settings.comparison_model == COMPARISON_MODEL_ID,
        f"{settings.primary_model} | {settings.comparison_model}",
    )
    add(
        "budget and retries",
        settings.dev_eval_budget_usd == Decimal("15") and settings.max_retries == 2 and settings.cost_safety_multiplier == Decimal("2"),
        f"cap ${settings.dev_eval_budget_usd}; retries {settings.max_retries}; safety {settings.cost_safety_multiplier}",
    )
    add("temperature omitted", not _sends_temperature(), "the client body has no temperature field")
    add("no overlapping process", _other_pids() == [] and not dev.LOCK.is_file() and not LOCK.is_file(), "checked process list and lock files")
    digests: dict[str, str] = {}
    pdf_error = ""
    try:
        digests = dev.download_dev_pdfs.ensure_dev_pdfs()
    except SystemExit as exc:
        pdf_error = str(exc)
    add("pdf sha256", len(digests) == 82 and not pdf_error, pdf_error or f"{len(digests)} digests verified")
    compatible, compatibility = _baseline_compatible(dev_ids)
    add("variant A reusable", compatible, compatibility["detail"])
    prepared = dev._prepare(manifest["dev"], settings) if len(digests) == 82 else []
    if prepared and compatible:
        fresh_ids = {item.contract_id: item.document_id for item in prepared}
        stored_ids = compatibility["document_ids"]
        mismatch = [contract_id for contract_id, document_id in fresh_ids.items() if stored_ids.get(contract_id) != document_id]
        add("same document ids", not mismatch, f"{len(mismatch)} document ids differ from the stored run")
    else:
        add("same document ids", False, "preparation or baseline compatibility did not complete")
    projection = {"snapshot_usd": "0", "reserved_usd": "0", "fitting_documents": 0, "skipped": []}
    if prepared:
        projection = dev._project(prepared, [settings.primary_model, settings.comparison_model], draft, settings)
        projection["scope"] = "variant B only; variant A is not called again"
    add(
        "snapshot within development cap",
        Decimal(projection["snapshot_usd"]) <= settings.dev_eval_budget_usd,
        f"snapshot ${projection['snapshot_usd']}; 2x reserve ${projection['reserved_usd']}; cap ${settings.dev_eval_budget_usd}",
    )
    leaked = _draft_leaks_examples(draft.system + "\n" + draft.user + "\n" + draft.field)
    add("draft has no failure-example labels", not leaked, leaked or "no document id or long gold string")
    return {
        "passed": all(item["passed"] for item in checks),
        "checks": checks,
        "contract_ids": dev_ids,
        "prompt_a": "v001",
        "prompt_b": "v002",
        "schema_version": settings.schema_version,
        "parser": "pypdfium2",
        "parser_version": dev.PdfiumParser().version,
        "evaluation_version": EVALUATION_VERSION,
        "context_strategy": "full",
        "context_token_budget": settings.context_token_budget,
        "temperature": None,
        "seed": 20261211,
        "models": [settings.primary_model, settings.comparison_model],
        "budget_cap_usd": str(settings.dev_eval_budget_usd),
        "max_retries": settings.max_retries,
        "baseline_experiment_id": BASELINE_ID,
        "baseline_reused": compatible,
        "compatibility": compatibility,
        "projection": projection,
        "sealed_test_accessed": False,
        "groups": ["A1 luna v001 reused", "B1 luna v002", "A2 terra v001 reused", "B2 terra v002"],
    }


def _baseline_compatible(dev_ids: list[str]) -> tuple[bool, dict]:
    connection = sqlite3.connect(f"file:{BASELINE_DB}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    runs = list(connection.execute("SELECT * FROM runs"))
    documents = list(connection.execute("SELECT run_id, contract_id, document_id, status FROM run_documents"))
    requests = list(connection.execute("SELECT requested_model, actual_model, provider, status, repair, schema_valid FROM requests"))
    parties = list(
        connection.execute(
            "SELECT run_id, document_id FROM field_results WHERE field_id = 'Parties'"
        )
    )
    connection.close()
    published = json.loads((ROOT / "experiments/model_comparison/82_contracts/experiment_manifest.json").read_text(encoding="utf-8"))
    reasons = []
    ok = True

    def require(condition: bool, detail: str) -> None:
        nonlocal ok
        if not condition:
            ok = False
            reasons.append(detail)

    require(len(runs) == 2, f"{len(runs)} runs")
    require(all(row["prompt_version"] == "v001" for row in runs), "prompt version")
    require(all(row["schema_version"] == "1.0.0" for row in runs), "schema")
    require(all(row["parser_name"] == "pypdfium2" and row["parser_version"] == "5.15.2" for row in runs), "parser")
    require(all(row["context_strategy"] == "full" for row in runs), "context")
    require(all(row["status"] == "finished" for row in runs), "run status")
    models = {row["requested_model"] for row in runs}
    require(models == {PRIMARY_MODEL_ID, COMPARISON_MODEL_ID}, str(sorted(models)))
    require(published.get("temperature") is None, "published temperature")
    require(published.get("context_token_budget") == 180000, "token budget")
    require(published.get("contract_ids") == dev_ids, "contract id order")
    completed = [row for row in documents if row["status"] == "completed"]
    require(len(completed) == 164, f"{len(completed)} completed documents")
    by_run: dict[str, set[str]] = {}
    document_ids: dict[str, str] = {}
    for row in completed:
        by_run.setdefault(row["run_id"], set()).add(row["contract_id"])
        previous = document_ids.get(row["contract_id"])
        if previous is not None and previous != row["document_id"]:
            require(False, f"document id mismatch for {row['contract_id']}")
        document_ids[row["contract_id"]] = row["document_id"]
    require(all(len(ids) == 82 and ids == set(dev_ids) for ids in by_run.values()), "both models completed the same 82 contracts")
    require(all(row["status"] == "success" and row["repair"] == 0 and row["schema_valid"] == 1 for row in requests), "request success")
    require(len(requests) == 164, f"{len(requests)} requests")
    actual = {}
    for row in requests:
        actual.setdefault(row["requested_model"], set()).add((row["actual_model"], row["provider"]))
    require(
        actual.get(PRIMARY_MODEL_ID) == {("openai/gpt-6-luna", "OpenAI")}
        and actual.get(COMPARISON_MODEL_ID) == {("openai/gpt-6.1-terra", "OpenAI")},
        f"routed models { {key: sorted(value) for key, value in actual.items()} }",
    )
    require(len(parties) == 164, f"{len(parties)} party rows")
    detail = (
        "stored v001 run matches this protocol; "
        "luna routed to openai/gpt-6-luna and terra routed to openai/gpt-6.1-terra, both via OpenAI"
        if ok
        else "; ".join(reasons)
    )
    return ok, {"detail": detail, "document_ids": document_ids, "reasons": reasons}


def _execute(settings, report: dict, before: dict[str, str]) -> str:
    DATA.mkdir(parents=True, exist_ok=True)
    LOCK.write_text(str(os.getpid()), encoding="utf-8")
    batch = _batch_id()
    try:
        manifest = json.loads(dev.MANIFEST.read_text(encoding="utf-8"))
        prepared = dev._prepare(manifest["dev"], settings)
        catalog = load_catalog()
        prompt = _load_draft()
        client = OpenRouterModel(
            api_key=settings.openrouter_api_key,
            base_url=settings.openrouter_base_url,
            max_retries=settings.max_retries,
            max_completion_tokens=OUTPUT_TOKEN_RESERVE,
        )
        try:
            client.verify_structured_output(
                [settings.primary_model, settings.comparison_model],
                timeout_s=settings.request_timeout_s,
            )
        except ProviderError as exc:
            raise SystemExit(f"structured output check failed: {exc.classification}") from exc
        work = DATA / batch
        store = ExperimentStore(work / "experiments.sqlite")
        already = _spent(store)
        budget = BudgetController(
            pilot_cap_usd=settings.dev_eval_budget_usd,
            dev_cap_usd=settings.dev_eval_budget_usd,
            safety_multiplier=settings.cost_safety_multiplier,
            output_token_reserve=OUTPUT_TOKEN_RESERVE,
        )
        budget.spent_usd = already
        for name, model_id in (("luna", settings.primary_model), ("terra", settings.comparison_model)):
            run_id = f"{batch}-{name}"
            done = _completed(store, run_id)
            if not _run_exists(store, run_id):
                store.create_run(
                    dev._run_row(
                        run_id,
                        model_id,
                        settings,
                        "v002",
                        prepared[0].parser_name,
                        prepared[0].parser_version,
                        prompt.content_sha1,
                    )
                )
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
            print(f"starting {name} variant B; {len(done)} already completed", flush=True)
            halted = False
            for index, item in enumerate(prepared, start=1):
                if item.contract_id in done:
                    continue
                print(f"  {name} {index}/{len(prepared)} {item.contract_id}", flush=True)
                extraction = pipeline.extract_document(
                    document_id=item.document_id,
                    contract_id=item.contract_id,
                    parsed=item.parsed,
                    context=item.bundle,
                )
                dev._write_raw(OUT / "predictions" / name, extraction.attempts)
                _append_attempts(OUT / "predictions" / "requests.jsonl", name, item.contract_id, extraction.attempts)
                if extraction.halt and any(attempt.error_class in HALT_CLASSIFICATIONS for attempt in extraction.attempts):
                    halted = True
                    print(f"  halted on {extraction.attempts[-1].error_class}", flush=True)
                    break
                if extraction.status == "budget_exhausted":
                    halted = True
                    print("  budget exhausted", flush=True)
                    break
            store.finish_run(
                run_id,
                status="halted" if halted else "finished",
                spent_usd=str(budget.spent_usd),
                finished_at=datetime.now(UTC).isoformat(),
            )
            if halted:
                break
        store.close()
        (CURRENT).write_text(batch, encoding="utf-8")
        return batch
    finally:
        if LOCK.is_file() and LOCK.read_text(encoding="utf-8").strip() == str(os.getpid()):
            LOCK.unlink()


def _score(batch: str, report: dict, before: dict[str, str], after: dict[str, str]) -> None:
    gold = _gold(report["contract_ids"])
    baseline = _load_parties(BASELINE_DB)
    variant = _load_parties(DATA / batch / "experiments.sqlite")
    requests = _load_requests(DATA / batch / "experiments.sqlite")
    metrics = {}
    comparisons = []
    failures = []
    for name in ("luna", "terra"):
        rows = []
        for contract_id in report["contract_ids"]:
            left = _judge(gold[contract_id], baseline[(name, contract_id)])
            right = _judge(gold[contract_id], variant[(name, contract_id)])
            rows.append((contract_id, left, right))
            comparisons.append(_comparison_row(name, contract_id, left, right))
            if right["label"] != "tp":
                failures.append(_failure_row(name, contract_id, left, right))
        metrics[name] = {
            "A": _summarize([item[1] for item in rows]),
            "B": _summarize([item[2] for item in rows]),
            "paired": _paired_summary(rows),
        }
    payload = {
        "experiment_id": batch,
        "baseline_experiment_id": BASELINE_ID,
        "baseline_reused": True,
        "evaluation_version": EVALUATION_VERSION,
        "field": "Parties",
        "other_fields_scored": False,
        "semantic_support": "not_evaluated",
        "models": metrics,
        "historical_unchanged": before == after,
    }
    (OUT / "party_metrics.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    _write_csv(OUT / "document_comparison.csv", comparisons)
    _write_csv(OUT / "party_failure_analysis.csv", failures)
    cost = _cost_report(batch, requests, metrics)
    (OUT / "cost_and_latency.json").write_text(json.dumps(cost, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "experiment_id": batch,
        "baseline_experiment_id": BASELINE_ID,
        "status": "finished",
        "groups": {
            "A1": {"model": "luna", "prompt": "v001", "source": BASELINE_ID},
            "B1": {"model": "luna", "prompt": "v002", "source": batch},
            "A2": {"model": "terra", "prompt": "v001", "source": BASELINE_ID},
            "B2": {"model": "terra", "prompt": "v002", "source": batch},
        },
        "sqlite": str((DATA / batch / "experiments.sqlite").relative_to(ROOT)),
        "contract_count": 82,
        "temperature": None,
        "schema_version": "1.0.0",
        "evaluation_version": EVALUATION_VERSION,
        "historical_sha1_before": before,
        "historical_sha1_after": after,
        "historical_unchanged": before == after,
    }
    (OUT / "experiment_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    report_text = _comparison_markdown(payload, cost, report)
    (OUT / "comparison_report.md").write_text(report_text, encoding="utf-8")
    _append_doc(report_text)


def judge_parties(gold: str, predicted: str | list[str] | None, state: str) -> dict:
    """Score one party field. v2.1 is unchanged. Set metrics are descriptive."""
    value = None if state == "absent" else predicted
    answer = gold or ""
    positive = bool(answer.strip())
    comparison = compare_values_v21("Parties", value, answer) if value is not None and positive else None
    label = calibrated_label(
        task="normalized_value",
        gold_positive=positive,
        gold_answer_missing=False,
        predicted=value,
        comparison=comparison,
    )
    gold_names = legal_name_set(answer)
    pred_names = legal_name_set(value)
    described = describe_party_mismatch(answer, value)
    return {
        "label": label,
        "gold_names": gold_names,
        "predicted_names": pred_names,
        "exact_set": bool(positive and gold_names == pred_names and gold_names),
        "partial_set": bool(positive and gold_names & pred_names and gold_names != pred_names),
        "complete_set": bool(positive and gold_names and gold_names <= pred_names),
        "missing_entities": sorted(gold_names - pred_names),
        "extra_entities": sorted(pred_names - gold_names),
        "alias_confusion": "alias_instead_of_legal_name" in described["patterns"],
        "substantive_parentheticals": parenthetical_classes(shown_value(value)).count("substantive_or_unrecognized"),
        "patterns": described["patterns"],
        "rule": described["rule"],
    }


def legal_name_set(value: str | list[str] | None) -> set[str]:
    spans, _groups = annotate_parties(value)
    names = set()
    for span in spans:
        if span.kind == "collective_only" or not span.legal_name:
            continue
        key = comparison_key(span.legal_name)
        if key:
            names.add(key)
    return names


def shown_value(value: str | list[str] | None) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return "; ".join(value)
    return value


def party_counts(labels: list[str]) -> dict[str, int]:
    counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    for label in labels:
        if label == "tp":
            counts["tp"] += 1
        elif label == "fp":
            counts["fp"] += 1
        elif label == "fn":
            counts["fn"] += 1
        elif label == "fp_fn":
            counts["fp"] += 1
            counts["fn"] += 1
        elif label == "tn":
            counts["tn"] += 1
    return counts


def f1_scores(counts: dict[str, int]) -> dict[str, float]:
    precision = _ratio(counts["tp"], counts["tp"] + counts["fp"])
    recall = _ratio(counts["tp"], counts["tp"] + counts["fn"])
    micro = 0.0 if precision + recall == 0 else (2 * precision * recall) / (precision + recall)
    return {"precision": precision, "recall": recall, "micro_f1": micro, "macro_f1": micro}


def _judge(gold: GoldAnswer, stored: dict) -> dict:
    field = stored["field"]
    judged = judge_parties(gold.answer or "", field.value, field.state.value)
    unique, ambiguous, missing, quotes = v2mod._buckets(field)
    judged.update(
        {
            "state": field.state.value,
            "document_id": stored["document_id"],
            "predicted_display": shown_value(field.value),
            "gold_display": gold.answer or "",
            "predicted_party_count": _party_count(field.value),
            "gold_entity_count": len(judged["gold_names"]),
            "quotes": quotes,
            "unique": unique,
            "ambiguous": ambiguous,
            "not_found": missing,
            "unsupported": field.state is FieldState.EVIDENCE_UNSUPPORTED,
            "abstained": field.state is FieldState.ABSENT,
        }
    )
    return judged


def _summarize(rows: list[dict]) -> dict:
    counts = party_counts([row["label"] for row in rows])
    scores = f1_scores(counts)
    gold_positive = sum(1 for row in rows if row["gold_entity_count"] > 0 or row["gold_display"].strip())
    exact = sum(row["exact_set"] for row in rows)
    partial = sum(row["partial_set"] for row in rows)
    complete = sum(row["complete_set"] for row in rows)
    quotes = sum(row["quotes"] for row in rows)
    unique = sum(row["unique"] for row in rows)
    ambiguous = sum(row["ambiguous"] for row in rows)
    not_found = sum(row["not_found"] for row in rows)
    return {
        **counts,
        **scores,
        "documents": len(rows),
        "gold_positive_documents": gold_positive,
        "exact_party_set_matches": exact,
        "partial_party_set_matches": partial,
        "complete_party_set_recall": _ratio(complete, gold_positive),
        "complete_party_set_documents": complete,
        "mean_predicted_parties": _ratio(sum(row["predicted_party_count"] for row in rows), len(rows)),
        "mean_gold_legal_entities": _ratio(sum(row["gold_entity_count"] for row in rows), len(rows)),
        "missing_legal_entities": sum(len(row["missing_entities"]) for row in rows),
        "extra_legal_entities": sum(len(row["extra_entities"]) for row in rows),
        "alias_confusions": sum(row["alias_confusion"] for row in rows),
        "substantive_parentheticals": sum(row["substantive_parentheticals"] for row in rows),
        "abstentions": sum(row["abstained"] for row in rows),
        "evidence": {
            "quotes": quotes,
            "unique": unique,
            "ambiguous": ambiguous,
            "not_found": not_found,
            "occurrence_rate": _ratio(unique + ambiguous, quotes),
            "unique_grounding_rate": _ratio(unique, quotes),
            "ambiguous_rate": _ratio(ambiguous, quotes),
            "unsupported_values": sum(row["unsupported"] for row in rows),
            "missing_evidence_quotes": not_found,
        },
    }


def _paired_summary(rows: list[tuple[str, dict, dict]]) -> dict:
    improved = deteriorated = unchanged = 0
    completeness_up = completeness_down = 0
    fp_up = fp_down = 0
    missing_down = missing_up = extra_down = extra_up = 0
    grounding_up = grounding_down = grounding_same = grounding_mixed = 0
    for _contract, left, right in rows:
        change = _value_change(left["label"], right["label"])
        improved += change == "improved"
        deteriorated += change == "deteriorated"
        unchanged += change == "unchanged"
        if right["complete_set"] and not left["complete_set"]:
            completeness_up += 1
        elif left["complete_set"] and not right["complete_set"]:
            completeness_down += 1
        left_fp = left["label"] in {"fp", "fp_fn"}
        right_fp = right["label"] in {"fp", "fp_fn"}
        fp_up += right_fp and not left_fp
        fp_down += left_fp and not right_fp
        missing_down += len(right["missing_entities"]) < len(left["missing_entities"])
        missing_up += len(right["missing_entities"]) > len(left["missing_entities"])
        extra_down += len(right["extra_entities"]) < len(left["extra_entities"])
        extra_up += len(right["extra_entities"]) > len(left["extra_entities"])
        ground = _grounding_change(left, right)
        grounding_up += ground == "improved"
        grounding_down += ground == "deteriorated"
        grounding_same += ground == "unchanged"
        grounding_mixed += ground == "mixed"
    return {
        "documents": len(rows),
        "improved": improved,
        "deteriorated": deteriorated,
        "unchanged": unchanged,
        "completeness_improved": completeness_up,
        "completeness_deteriorated": completeness_down,
        "false_positives_increased": fp_up,
        "false_positives_decreased": fp_down,
        "missing_entities_decreased": missing_down,
        "missing_entities_increased": missing_up,
        "extra_entities_decreased": extra_down,
        "extra_entities_increased": extra_up,
        "grounding_improved": grounding_up,
        "grounding_deteriorated": grounding_down,
        "grounding_unchanged": grounding_same,
        "grounding_mixed": grounding_mixed,
    }


def _value_change(left: str, right: str) -> str:
    if _rank(right) > _rank(left):
        return "improved"
    if _rank(right) < _rank(left):
        return "deteriorated"
    return "unchanged"


def _rank(label: str) -> int:
    return {"tp": 3, "tn": 2, "fn": 1, "fp": 1, "fp_fn": 0}.get(label, 0)


def _grounding_change(left: dict, right: dict) -> str:
    if (right["unique"], right["ambiguous"], right["not_found"]) == (left["unique"], left["ambiguous"], left["not_found"]):
        return "unchanged"
    better_unique = right["unique"] > left["unique"] and right["not_found"] <= left["not_found"]
    worse = right["unique"] < left["unique"] or right["not_found"] > left["not_found"]
    if better_unique and not worse:
        return "improved"
    if worse and not better_unique:
        return "deteriorated"
    return "mixed"


def _comparison_row(name: str, contract_id: str, left: dict, right: dict) -> dict:
    return {
        "model": name,
        "contract_id": contract_id,
        "document_id": right["document_id"],
        "a_label": left["label"],
        "b_label": right["label"],
        "value_change": _value_change(left["label"], right["label"]),
        "a_exact_set": left["exact_set"],
        "b_exact_set": right["exact_set"],
        "a_complete_set": left["complete_set"],
        "b_complete_set": right["complete_set"],
        "completeness_change": _direction(left["complete_set"], right["complete_set"]),
        "a_missing_entities": len(left["missing_entities"]),
        "b_missing_entities": len(right["missing_entities"]),
        "a_extra_entities": len(left["extra_entities"]),
        "b_extra_entities": len(right["extra_entities"]),
        "false_positive_change": _fp_direction(left["label"], right["label"]),
        "a_unique_quotes": left["unique"],
        "b_unique_quotes": right["unique"],
        "a_ambiguous_quotes": left["ambiguous"],
        "b_ambiguous_quotes": right["ambiguous"],
        "a_missing_quotes": left["not_found"],
        "b_missing_quotes": right["not_found"],
        "grounding_change": _grounding_change(left, right),
        "a_state": left["state"],
        "b_state": right["state"],
    }


def _failure_row(name: str, contract_id: str, left: dict, right: dict) -> dict:
    return {
        "model": name,
        "contract_id": contract_id,
        "document_id": right["document_id"],
        "a_label": left["label"],
        "b_label": right["label"],
        "b_state": right["state"],
        "b_rule": right["rule"],
        "b_patterns": " | ".join(right["patterns"]),
        "missing_entities": " | ".join(right["missing_entities"]),
        "extra_entities": " | ".join(right["extra_entities"]),
        "alias_confusion": right["alias_confusion"],
        "gold_parties": _line(right["gold_display"], 300),
        "b_prediction": _line(right["predicted_display"], 300),
    }


def _direction(before: bool, after: bool) -> str:
    if after and not before:
        return "improved"
    if before and not after:
        return "deteriorated"
    return "unchanged"


def _fp_direction(left: str, right: str) -> str:
    before = left in {"fp", "fp_fn"}
    after = right in {"fp", "fp_fn"}
    if after and not before:
        return "increased"
    if before and not after:
        return "decreased"
    return "unchanged"


def _party_count(value: str | list[str] | None) -> int:
    if value is None:
        return 0
    if isinstance(value, list):
        return sum(1 for item in value if str(item).strip())
    return sum(1 for item in value.split(";") if item.strip())


def _ratio(numerator: int | float, denominator: int | float) -> float:
    if not denominator:
        return 0.0
    return numerator / denominator


def _load_draft() -> PromptTemplate:
    sections = _sections(DRAFT.read_text(encoding="utf-8"))
    missing = [name for name in ("System", "User", "Field") if not sections.get(name, "").strip()]
    if missing:
        raise SystemExit(f"party draft is missing {missing}")
    return PromptTemplate(
        version="v002",
        system=sections["System"].strip(),
        user=sections["User"].strip(),
        field=sections["Field"].strip(),
        path=DRAFT,
        content_sha1=hashlib.sha1(DRAFT.read_bytes()).hexdigest(),
    )


def _draft_leaks_examples(text: str) -> str:
    path = PHASE / "failure_examples.csv"
    if not path.is_file():
        return ""
    for row in csv.DictReader(path.open(encoding="utf-8")):
        if row["document_id"] and row["document_id"] in text:
            return row["document_id"]
        if row["contract_id"] and row["contract_id"] in text:
            return row["contract_id"]
        for column in ("gold_value", "stored_prediction"):
            value = " ".join(row[column].split())
            if len(value) >= 12 and value in text:
                return value[:80]
    return ""


def _sends_temperature() -> bool:
    source = (ROOT / "src/contractiq/extraction/openrouter.py").read_text(encoding="utf-8")
    start = source.index("body = {")
    end = source.index("payload = json.dumps(body)", start)
    return '"temperature"' in source[start:end]


def _gold(contract_ids: list[str]) -> dict[str, GoldAnswer]:
    catalog = load_catalog()
    loaded = load_development_gold(
        dev.CUAD / "master_clauses.csv",
        dev.CUAD / "train_separate_questions.json",
        contract_ids,
        set(contract_ids),
    )
    found = {}
    for item in loaded:
        for answer in dev._gold_answers(item, catalog):
            if answer.field_id == "Parties":
                found[item.contract_id] = answer
    return found


def _load_parties(path: Path) -> dict[tuple[str, str], dict]:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    rows = connection.execute(
        """
        SELECT r.requested_model, d.contract_id, d.document_id, f.state, f.value_json,
               f.failure_detail, f.evidence_json, f.model_confidence
        FROM field_results f
        JOIN run_documents d ON d.run_id = f.run_id AND d.document_id = f.document_id
        JOIN runs r ON r.run_id = f.run_id
        WHERE f.field_id = 'Parties'
        """
    ).fetchall()
    connection.close()
    found = {}
    for row in rows:
        model = "luna" if str(row["requested_model"]).endswith("luna-latest") else "terra"
        value = json.loads(row["value_json"]) if row["value_json"] is not None else None
        if row["state"] == "absent":
            value = None
        field = ExtractedField.model_validate(
            {
                "field_id": "Parties",
                "state": row["state"],
                "value": value,
                "failure_detail": row["failure_detail"],
                "evidence": json.loads(row["evidence_json"] or "[]"),
                "model_confidence": row["model_confidence"],
            }
        )
        found[(model, row["contract_id"])] = {"document_id": row["document_id"], "field": field}
    return found


def _load_requests(path: Path) -> list[dict]:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    rows = connection.execute(
        """
        SELECT r.requested_model, q.document_id, d.contract_id, q.status, q.repair, q.schema_valid,
               q.actual_model, q.provider, q.input_tokens, q.output_tokens, q.provider_usd,
               q.duration_ms, q.generation_id, q.error_class
        FROM requests q
        JOIN runs r ON r.run_id = q.run_id
        JOIN run_documents d ON d.run_id = q.run_id AND d.document_id = q.document_id
        """
    ).fetchall()
    connection.close()
    return [dict(row) for row in rows]


def _cost_report(batch: str, requests: list[dict], metrics: dict) -> dict:
    historical = json.loads((ROOT / "experiments/model_comparison/82_contracts/cost_and_latency.json").read_text(encoding="utf-8"))
    by_model: dict[str, dict] = {}
    for row in requests:
        name = "luna" if str(row["requested_model"]).endswith("luna-latest") else "terra"
        slot = by_model.setdefault(
            name,
            {
                "requests": 0,
                "schema_valid_first": 0,
                "schema_repairs": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "provider_usd": Decimal("0"),
                "latency_ms": [],
                "actual_models": set(),
                "providers": set(),
                "generation_ids_present": 0,
                "failure_categories": {},
            },
        )
        slot["requests"] += 1
        if row["repair"] == 0 and row["schema_valid"] == 1:
            slot["schema_valid_first"] += 1
        if row["repair"]:
            slot["schema_repairs"] += 1
        slot["input_tokens"] += row["input_tokens"] or 0
        slot["output_tokens"] += row["output_tokens"] or 0
        if row["provider_usd"] is not None:
            slot["provider_usd"] += Decimal(str(row["provider_usd"]))
        if row["duration_ms"] is not None:
            slot["latency_ms"].append(row["duration_ms"])
        if row["actual_model"]:
            slot["actual_models"].add(row["actual_model"])
        if row["provider"]:
            slot["providers"].add(row["provider"])
        if row["generation_id"]:
            slot["generation_ids_present"] += 1
        if row["error_class"]:
            slot["failure_categories"][row["error_class"]] = slot["failure_categories"].get(row["error_class"], 0) + 1
    models = {}
    for name, slot in by_model.items():
        latencies = sorted(slot["latency_ms"])
        models[name] = {
            "actual_models": sorted(slot["actual_models"]),
            "providers": sorted(slot["providers"]),
            "requests": slot["requests"],
            "schema_valid_first": slot["schema_valid_first"],
            "schema_repairs": slot["schema_repairs"],
            "input_tokens": slot["input_tokens"],
            "output_tokens": slot["output_tokens"],
            "provider_usd": str(slot["provider_usd"]),
            "mean_latency_ms": _ratio(sum(latencies), len(latencies)) if latencies else 0,
            "generation_ids_present": slot["generation_ids_present"],
            "failure_categories": slot["failure_categories"],
            "retry_count": _retry_total(name),
            "retry_policy": "max_retries 2 for retryable transport errors; payment, auth, and bad requests are not retried",
        }
    additional = sum((Decimal(item["provider_usd"]) for item in models.values()), Decimal("0"))
    return {
        "experiment_id": batch,
        "baseline_experiment_id": BASELINE_ID,
        "baseline_reused": True,
        "baseline_provider_usd": {
            "luna": historical["models"]["luna"]["provider_usd"],
            "terra": historical["models"]["terra"]["provider_usd"],
        },
        "additional_provider_usd": str(additional),
        "variant_b": models,
        "party_micro_f1": {name: {"A": metrics[name]["A"]["micro_f1"], "B": metrics[name]["B"]["micro_f1"]} for name in metrics},
    }


def _retry_total(name: str) -> int:
    path = OUT / "predictions" / "requests.jsonl"
    if not path.is_file():
        return 0
    total = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("model") == name:
            total += int(row.get("retry_count") or 0)
    return total


def _comparison_markdown(payload: dict, cost: dict, report: dict) -> str:
    lines = [
        "# Experiment 6A: party prompt comparison",
        "",
        f"Experiment `{payload['experiment_id']}`. Variant A reuses `{BASELINE_ID}`. Variant B is prompt v002 on the same 82 documents.",
        "",
        "Only Parties is scored. The schema still asks for every active field, and the non-party instructions are the v001 instructions. This result is not an overall prompt improvement.",
        "",
        "Variant A was reused because the stored run used prompt v001, schema 1.0.0, pypdfium2 5.15.2, full-document context, the same aliases, no temperature, and completed all 82 documents for both models. The document ids match a fresh parse.",
        "",
        f"Additional provider cost for variant B: ${cost['additional_provider_usd']}. The stored baseline cost was not spent again.",
        "",
        "No statistical significance is claimed.",
        "",
    ]
    for name in ("luna", "terra"):
        block = payload["models"][name]
        paired = block["paired"]
        lines.extend(
            [
                f"## {name}",
                "",
                _metric_table(block["A"], block["B"]),
                "",
                (
                    f"Documents improved {paired['improved']}, deteriorated {paired['deteriorated']}, "
                    f"unchanged {paired['unchanged']}. Complete party sets gained {paired['completeness_improved']} "
                    f"and lost {paired['completeness_deteriorated']}. Documents with fewer missing entities: "
                    f"{paired['missing_entities_decreased']}; more missing entities: {paired['missing_entities_increased']}. "
                    f"Documents with fewer extra entities: {paired['extra_entities_decreased']}; "
                    f"more extra entities: {paired['extra_entities_increased']}. "
                    f"False-positive labels increased {paired['false_positives_increased']} and decreased "
                    f"{paired['false_positives_decreased']}. Grounding improved {paired['grounding_improved']}, "
                    f"deteriorated {paired['grounding_deteriorated']}, mixed {paired['grounding_mixed']}, "
                    f"unchanged {paired['grounding_unchanged']}."
                ),
                "",
            ]
        )
    lines.extend(
        [
            "## Cost",
            "",
            f"Luna B: ${cost['variant_b']['luna']['provider_usd']} "
            f"({cost['variant_b']['luna']['input_tokens']} input tokens, "
            f"{cost['variant_b']['luna']['output_tokens']} output tokens, "
            f"mean latency {cost['variant_b']['luna']['mean_latency_ms']} ms).",
            "",
            f"Terra B: ${cost['variant_b']['terra']['provider_usd']} "
            f"({cost['variant_b']['terra']['input_tokens']} input tokens, "
            f"{cost['variant_b']['terra']['output_tokens']} output tokens, "
            f"mean latency {cost['variant_b']['terra']['mean_latency_ms']} ms).",
            "",
            f"Snapshot before the calls: ${report['projection']['snapshot_usd']}. "
            f"Two-times reserve: ${report['projection']['reserved_usd']}. Cap ${report['budget_cap_usd']}.",
            "",
            (
                f"Schema-valid first responses: Luna {cost['variant_b']['luna']['schema_valid_first']} of "
                f"{cost['variant_b']['luna']['requests']}, Terra {cost['variant_b']['terra']['schema_valid_first']} of "
                f"{cost['variant_b']['terra']['requests']}. Schema repairs: "
                f"Luna {cost['variant_b']['luna']['schema_repairs']}, Terra {cost['variant_b']['terra']['schema_repairs']}. "
                f"Retry counts: Luna {cost['variant_b']['luna']['retry_count']}, Terra {cost['variant_b']['terra']['retry_count']}. "
                f"Generation ids present: Luna {cost['variant_b']['luna']['generation_ids_present']}, "
                f"Terra {cost['variant_b']['terra']['generation_ids_present']}."
            ),
            "",
        ]
    )
    return "\n".join(lines)


def _metric_table(left: dict, right: dict) -> str:
    rows = [
        ("TP / FP / FN", f"{left['tp']} / {left['fp']} / {left['fn']}", f"{right['tp']} / {right['fp']} / {right['fn']}"),
        ("Precision", left["precision"], right["precision"]),
        ("Recall", left["recall"], right["recall"]),
        ("Micro-F1", left["micro_f1"], right["micro_f1"]),
        ("Macro-F1", left["macro_f1"], right["macro_f1"]),
        ("Exact party-set matches", left["exact_party_set_matches"], right["exact_party_set_matches"]),
        ("Partial party-set matches", left["partial_party_set_matches"], right["partial_party_set_matches"]),
        ("Complete party-set recall", left["complete_party_set_recall"], right["complete_party_set_recall"]),
        ("Missing legal entities", left["missing_legal_entities"], right["missing_legal_entities"]),
        ("Extra legal entities", left["extra_legal_entities"], right["extra_legal_entities"]),
        ("Alias confusions", left["alias_confusions"], right["alias_confusions"]),
        ("Substantive parentheticals", left["substantive_parentheticals"], right["substantive_parentheticals"]),
        ("Abstentions", left["abstentions"], right["abstentions"]),
        ("Evidence occurrence", left["evidence"]["occurrence_rate"], right["evidence"]["occurrence_rate"]),
        ("Unique grounding", left["evidence"]["unique_grounding_rate"], right["evidence"]["unique_grounding_rate"]),
        ("Ambiguous evidence rate", left["evidence"]["ambiguous_rate"], right["evidence"]["ambiguous_rate"]),
        ("Unsupported values", left["evidence"]["unsupported_values"], right["evidence"]["unsupported_values"]),
        ("Missing evidence quotes", left["evidence"]["missing_evidence_quotes"], right["evidence"]["missing_evidence_quotes"]),
    ]
    lines = ["| Metric | A v001 | B v002 |", "| --- | --- | --- |"]
    for name, a_value, b_value in rows:
        lines.append(f"| {name} | {a_value} | {b_value} |")
    return "\n".join(lines)


def _append_doc(report_text: str) -> None:
    path = ROOT / "docs/TARGETED_EXTRACTION_EXPERIMENT.md"
    existing = path.read_text(encoding="utf-8")
    marker = "\n## Experiment 6A results\n"
    if marker in existing:
        existing = existing.split(marker, 1)[0].rstrip() + "\n"
    path.write_text(existing.rstrip() + "\n" + marker + "\n" + report_text + "\n", encoding="utf-8")


def _batch_id() -> str:
    if CURRENT.is_file():
        batch = CURRENT.read_text(encoding="utf-8").strip()
        sqlite_path = DATA / batch / "experiments.sqlite"
        if sqlite_path.is_file() and not _both_finished(sqlite_path):
            return batch
    batch = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    CURRENT.write_text(batch, encoding="utf-8")
    return batch


def _both_finished(path: Path) -> bool:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    rows = list(connection.execute("SELECT status FROM runs"))
    connection.close()
    return len(rows) == 2 and all(row[0] == "finished" for row in rows)


def _run_exists(store: ExperimentStore, run_id: str) -> bool:
    row = store._conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    return row is not None


def _completed(store: ExperimentStore, run_id: str) -> set[str]:
    rows = store._conn.execute(
        "SELECT contract_id FROM run_documents WHERE run_id = ? AND status = 'completed'",
        (run_id,),
    ).fetchall()
    return {row["contract_id"] for row in rows}


def _spent(store: ExperimentStore) -> Decimal:
    row = store._conn.execute("SELECT COALESCE(SUM(CAST(provider_usd AS REAL)), 0) FROM requests").fetchone()
    return Decimal(str(row[0] or 0))


def _other_pids() -> list[int]:
    try:
        output = subprocess.check_output(["ps", "-ax", "-o", "pid=,command="], text=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []
    found = []
    for line in output.splitlines():
        if not any(name in line for name in ("run_pilot.py", "run_dev_eval.py", "run_experiment_6a.py", "run_experiment_6b.py")):
            continue
        pid = int(line.split(None, 1)[0])
        if pid != os.getpid():
            found.append(pid)
    return found


def _refuse_overlap() -> None:
    others = _other_pids()
    if others:
        raise SystemExit(f"another experiment process is running: {others}")
    if dev.LOCK.is_file():
        raise SystemExit(f"lock file exists at {dev.LOCK}")
    if LOCK.is_file():
        raise SystemExit(f"lock file exists at {LOCK}")


def _hashes() -> dict[str, str]:
    found = {}
    for relative in HISTORICAL:
        path = ROOT / relative
        if not path.is_file():
            raise SystemExit(f"missing historical file {relative}")
        found[relative] = hashlib.sha1(path.read_bytes()).hexdigest()
    return found


def _write_preflight(report: dict) -> None:
    lines = [
        "# Experiment 6A preflight",
        "",
        f"Passed: `{report['passed']}`.",
        "",
        "Variant A is the stored 82-contract run when the compatibility check passes. Variant B is the only new model call.",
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
            f"Variant B snapshot: ${projection['snapshot_usd']}.",
            "",
            f"Two-times reserve: ${projection['reserved_usd']}.",
            "",
            f"Development cap: ${report['budget_cap_usd']}.",
            "",
            "Temperature is not sent. The production prompt version remains v001.",
            "",
        ]
    )
    if report.get("stop"):
        lines.extend(["## Stop", "", report["stop"], ""])
    (OUT / "preflight_report.md").write_text("\n".join(lines), encoding="utf-8")


def _append_attempts(path: Path, name: str, contract_id: str, attempts) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for attempt in attempts:
            handle.write(
                json.dumps(
                    {
                        "model": name,
                        "contract_id": contract_id,
                        "document_id": attempt.document_id,
                        "request_id": attempt.request_id,
                        "repair": attempt.repair,
                        "status": attempt.status,
                        "error_class": attempt.error_class,
                        "requested_model": attempt.requested_model,
                        "actual_model": attempt.actual_model,
                        "provider": attempt.provider,
                        "generation_id": attempt.generation_id,
                        "input_tokens": attempt.input_tokens,
                        "output_tokens": attempt.output_tokens,
                        "provider_usd": None if attempt.provider_usd is None else str(attempt.provider_usd),
                        "latency_ms": attempt.duration_ms,
                        "retry_count": attempt.transport_retries,
                        "schema_valid": attempt.schema_valid,
                    }
                )
                + "\n"
            )


def _write_csv(path: Path, rows: list[dict]) -> None:
    fields = list(rows[0]) if rows else ["experiment_id"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _line(text: str, limit: int) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1] + "…"


if __name__ == "__main__":
    main()
