"""Experiment 6B: explicit-date prompt v003 against the stored v001 baseline.

Variant A is the stored 82-contract run. Variant C is a new sequential
Luna-then-Terra extraction with the phase 6 date draft. The draft is not
installed. Party v002 is not included. Gold is loaded only after extraction.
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
import run_experiment_6a as exp6a
import score_evaluation_v2 as v2mod
from contractiq.catalog.fields import load_catalog
from contractiq.config import (
    COMPARISON_MODEL_ID,
    OUTPUT_TOKEN_RESERVE,
    PRIMARY_MODEL_ID,
    SCHEMA_VERSION,
    get_settings,
)
from contractiq.evaluation.dev_gold import load_development_gold
from contractiq.evaluation.metrics import GoldAnswer
from contractiq.evaluation.normalization import (
    DATE_FIELDS,
    Equivalence,
    calibrated_label,
    compare_values,
    read_date,
)
from contractiq.evaluation.normalization import DateStatus
from contractiq.evaluation.normalization_v21 import EVALUATION_VERSION, compare_values_v21
from contractiq.extraction.budget import BudgetController
from contractiq.extraction.errors import ProviderError
from contractiq.extraction.openrouter import OpenRouterModel
from contractiq.extraction.pipeline import HALT_CLASSIFICATIONS, ExtractionPipeline
from contractiq.extraction.prompt import PromptTemplate, _sections
from contractiq.extraction.store import ExperimentStore
from contractiq.parsing.textnorm import PRODUCTION_EVIDENCE_STEPS
from contractiq.schema.models import ExtractedField
from contractiq.schema.states import FieldState

PHASE = ROOT / "experiments/prompt_improvement/phase_6"
DRAFT = PHASE / "prompt_v003_explicit_dates_draft.md"
OUT = PHASE / "experiment_6b"
BASELINE_DB = ROOT / "data/processed/dev82/20261212T153129Z-63e81c63/experiments.sqlite"
BASELINE_ID = "20261212T153129Z-63e81c63"
DATA = ROOT / "data/processed/experiment_6b"
LOCK = DATA / "RUNNING"
CURRENT = DATA / "CURRENT"
V001 = ROOT / "prompts/extraction/v001.md"
V001_SHA1 = "d4383e7256986c65d8e7a6ab9e2406ee1755b113"
PRIOR_SNAPSHOT = Decimal("3.6122713")
PRIOR_ACTUAL = Decimal("2.314140475")
SCORED_FIELDS = ("Agreement Date", "Effective Date")
INFERRED_DETAIL = "model marked the value as inferred rather than directly quoted"
TREES = (
    ROOT / "experiments/prompt_improvement/phase_6/experiment_6a",
    ROOT / "data/processed/experiment_6a",
    ROOT / "data/processed/dev82/20261212T153129Z-63e81c63",
)

HISTORICAL = (
    *exp6a.HISTORICAL,
    "experiments/prompt_improvement/phase_6/prompt_v003_explicit_dates_draft.md",
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run experiment 6B, explicit dates only.")
    parser.add_argument("--run", action="store_true", help="Send variant C requests after preflight.")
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
    reserved = Decimal(report["projection"]["reserved_usd"])
    cap = Decimal(report["budget_cap_usd"])
    print(
        f"variant C snapshot ${snapshot} reserved ${reserved} cap ${cap}",
        flush=True,
    )
    if snapshot > cap or reserved > cap:
        report["stop"] = f"snapshot ${snapshot} or 2x reserve ${reserved} exceeds the development cap ${cap}"
        _write_preflight(report)
        print(report["stop"], flush=True)
        raise SystemExit(1)
    if not args.run:
        print("preflight passed. Pass --run to send variant C. Variant A is the stored baseline.", flush=True)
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
    remaining = Decimal(balance["remaining"])
    if remaining < snapshot or remaining < reserved:
        report["stop"] = (
            f"remaining credits ${remaining} are below the variant C snapshot ${snapshot} "
            f"or the 2x reserve ${reserved}"
        )
        _write_preflight(report)
        print(report["stop"], flush=True)
        raise SystemExit(1)
    _write_preflight(report)
    batch = _execute(settings, report)
    after = _hashes()
    if after != before:
        changed = [key for key in before if before.get(key) != after.get(key)]
        raise SystemExit(f"integrity failure: historical artifacts changed during the run: {changed}")
    if not _both_finished(DATA / batch / "experiments.sqlite"):
        raise SystemExit("variant C did not finish both models; no date decision was written")
    _score(batch, report, before, after)
    print(f"wrote {OUT}", flush=True)


def judge_date(
    field_id: str,
    gold: str,
    predicted: str | list[str] | None,
    state: str,
    failure_detail: str,
) -> dict:
    """Score one date. v2.1 still counts a matching inferred value as a true positive."""
    if field_id not in DATE_FIELDS:
        raise ValueError(field_id)
    answer = gold or ""
    positive = bool(answer.strip())
    value = None if state == "absent" else predicted
    comparison = compare_values_v21(field_id, value, answer) if value is not None and positive else None
    label = calibrated_label(
        task="normalized_value",
        gold_positive=positive,
        gold_answer_missing=False,
        predicted=value,
        comparison=comparison,
    )
    inferred = failure_detail == INFERRED_DETAIL
    matched = comparison is not None and comparison.matches
    equivalence = None if comparison is None else comparison.equivalence
    explicit = bool(positive and matched and state == "present" and not inferred)
    matching_inferred = bool(positive and matched and inferred)
    other_match = bool(matched and not explicit and not matching_inferred)
    reading = read_date(answer) if positive else None
    return {
        "label": label,
        "gold_positive": positive,
        "gold_resolved": reading is not None and reading.status is DateStatus.RESOLVED,
        "exact": equivalence is Equivalence.EXACT,
        "normalized": equivalence is Equivalence.NORMALIZED,
        "explicit_success": explicit,
        "matching_inferred": matching_inferred,
        "other_match": other_match,
        "inferred": inferred,
        "abstained": state == "absent",
        "unsupported": state == "evidence_unsupported",
        "state": state,
        "equivalence": "" if equivalence is None else equivalence.value,
        "rule": "" if comparison is None else comparison.rule,
        "predicted_display": _display(value),
        "gold_display": answer,
        "explicit_miss": bool(reading is not None and reading.status is DateStatus.RESOLVED and not explicit),
    }


def dates_equivalent(left: str, right: str) -> bool:
    """Whether two date strings are the same value, or the same resolved calendar date."""
    if " ".join(left.split()) == " ".join(right.split()):
        return True
    if not left.strip() or not right.strip():
        return False
    return compare_values("Agreement Date", left, right).matches


def date_distinction(gold_agreement: str, gold_effective: str, predicted_agreement: str, predicted_effective: str) -> dict:
    """Whether the two date fields stayed distinct. Does not derive an expiration date."""
    distinct = not dates_equivalent(gold_agreement, gold_effective)
    collapsed = bool(
        distinct
        and predicted_agreement.strip()
        and predicted_effective.strip()
        and dates_equivalent(predicted_agreement, predicted_effective)
    )
    swapped = bool(
        distinct
        and dates_equivalent(predicted_agreement, gold_effective)
        and dates_equivalent(predicted_effective, gold_agreement)
        and not dates_equivalent(gold_agreement, gold_effective)
    )
    return {
        "gold_dates_distinct": distinct,
        "collapsed": collapsed,
        "swapped": swapped,
        "distinguished": bool(distinct and not collapsed and not swapped),
    }


def date_counts(labels: list[str]) -> dict[str, int]:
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


def _summarize(rows: list[dict]) -> dict:
    counts = date_counts([row["label"] for row in rows])
    scores = f1_scores(counts)
    gold_positive = sum(1 for row in rows if row["gold_positive"])
    quotes = sum(row["quotes"] for row in rows)
    unique = sum(row["unique"] for row in rows)
    ambiguous = sum(row["ambiguous"] for row in rows)
    not_found = sum(row["not_found"] for row in rows)
    explicit = sum(1 for row in rows if row["explicit_success"])
    return {
        **counts,
        **scores,
        "documents": len(rows),
        "gold_positive_documents": gold_positive,
        "exact_matches": sum(1 for row in rows if row["exact"]),
        "normalized_matches": sum(1 for row in rows if row["normalized"]),
        "explicit_successes": explicit,
        "explicit_accuracy": _ratio(explicit, gold_positive),
        "matching_inferred": sum(1 for row in rows if row["matching_inferred"]),
        "other_value_matches": sum(1 for row in rows if row["other_match"]),
        "inferred": sum(1 for row in rows if row["inferred"]),
        "abstentions": sum(1 for row in rows if row["abstained"]),
        "explicit_dates_missed": sum(1 for row in rows if row["explicit_miss"]),
        "incorrect_dates": counts["fp"],
        "evidence": {
            "quotes": quotes,
            "unique": unique,
            "ambiguous": ambiguous,
            "not_found": not_found,
            "occurrence_rate": _ratio(unique + ambiguous, quotes),
            "unique_grounding_rate": _ratio(unique, quotes),
            "ambiguous_rate": _ratio(ambiguous, quotes),
            "unsupported_values": sum(1 for row in rows if row["unsupported"]),
        },
    }


def _paired(rows: list[tuple[dict, dict]]) -> dict:
    improved = deteriorated = unchanged = 0
    explicit_up = explicit_down = 0
    inferred_removed = abstentions_added = incorrect_added = 0
    grounding_up = grounding_down = grounding_same = grounding_mixed = 0
    for left, right in rows:
        change = _value_change(left["label"], right["label"])
        improved += change == "improved"
        deteriorated += change == "deteriorated"
        unchanged += change == "unchanged"
        explicit_up += right["explicit_success"] and not left["explicit_success"]
        explicit_down += left["explicit_success"] and not right["explicit_success"]
        inferred_removed += left["inferred"] and not right["inferred"]
        abstentions_added += right["abstained"] and not left["abstained"]
        incorrect_added += right["label"] in {"fp", "fp_fn"} and left["label"] not in {"fp", "fp_fn"}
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
        "explicit_improved": explicit_up,
        "explicit_deteriorated": explicit_down,
        "inferred_removed": inferred_removed,
        "abstentions_added": abstentions_added,
        "incorrect_dates_introduced": incorrect_added,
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


def _ratio(numerator: int | float, denominator: int | float) -> float:
    if not denominator:
        return 0.0
    return numerator / denominator


def _display(value: str | list[str] | None) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return "; ".join(str(item) for item in value)
    return str(value)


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
    add("prompt A bytes", v001_hash == V001_SHA1, v001_hash)
    draft = _load_draft()
    v001_prompt = dev.load_prompt("v001")
    installed = sorted(path.name for path in (ROOT / "prompts/extraction").iterdir() if path.is_file())
    add(
        "prompt C is the phase 6 date draft",
        draft.path == DRAFT
        and draft.user == v001_prompt.user
        and draft.field == v001_prompt.field
        and installed == ["v001.md", "v001_lexicon.json"],
        "user and field sections match v001; v003 is not installed",
    )
    add(
        "date rules present and party rules absent",
        "Do not calculate a date from a duration" in draft.system
        and "Do not use inferred for a date." in draft.system
        and "Do not derive an expiration date" in draft.system
        and "Do not collapse a multi-party agreement into a single party." not in draft.system
        and "expiration = " not in draft.system.casefold()
        and "add the term" not in draft.system.casefold(),
        "variant C adds explicit-date rules and does not add party v002 or an expiration formula",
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
        settings.dev_eval_budget_usd == Decimal("15")
        and settings.max_retries == 2
        and settings.cost_safety_multiplier == Decimal("2"),
        f"cap ${settings.dev_eval_budget_usd}; retries {settings.max_retries}; safety {settings.cost_safety_multiplier}",
    )
    add("temperature omitted", not exp6a._sends_temperature(), "the client body has no temperature field")
    add(
        "no overlapping process",
        _other_pids() == [] and not dev.LOCK.is_file() and not LOCK.is_file() and not exp6a.LOCK.is_file(),
        "checked process list and lock files",
    )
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
        projection["scope"] = "variant C only; variant A is not called again"
        projection["scaled_from_6a_actual_usd"] = str(PRIOR_ACTUAL * Decimal(projection["snapshot_usd"]) / PRIOR_SNAPSHOT)
    add(
        "snapshot and 2x reserve within the development cap",
        Decimal(projection["snapshot_usd"]) <= settings.dev_eval_budget_usd
        and Decimal(projection["reserved_usd"]) <= settings.dev_eval_budget_usd,
        f"snapshot ${projection['snapshot_usd']}; 2x reserve ${projection['reserved_usd']}; cap ${settings.dev_eval_budget_usd}",
    )
    leaked = exp6a._draft_leaks_examples(draft.system + "\n" + draft.user + "\n" + draft.field)
    add("draft has no failure-example labels", not leaked, leaked or "no document id or long gold string")
    return {
        "passed": all(item["passed"] for item in checks),
        "checks": checks,
        "contract_ids": dev_ids,
        "prompt_a": "v001",
        "prompt_c": "v003",
        "schema_version": settings.schema_version,
        "parser": "pypdfium2",
        "parser_version": dev.PdfiumParser().version,
        "evaluation_version": EVALUATION_VERSION,
        "projection": projection,
        "budget_cap_usd": str(settings.dev_eval_budget_usd),
        "scored_fields": list(SCORED_FIELDS),
        "party_v002_included": False,
        "expiration_derivation": False,
    }


def _baseline_compatible(dev_ids: list[str]) -> tuple[bool, dict]:
    connection = sqlite3.connect(f"file:{BASELINE_DB}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    runs = list(connection.execute("SELECT * FROM runs"))
    documents = list(connection.execute("SELECT run_id, contract_id, document_id, status FROM run_documents"))
    requests = list(connection.execute("SELECT requested_model, actual_model, provider, status, repair, schema_valid FROM requests"))
    dates = list(
        connection.execute(
            "SELECT field_id, COUNT(*) AS n FROM field_results WHERE field_id IN ('Agreement Date', 'Effective Date') GROUP BY field_id"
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
        "routed model ids",
    )
    counts = {row["field_id"]: row["n"] for row in dates}
    require(counts.get("Agreement Date") == 164 and counts.get("Effective Date") == 164, f"date rows {counts}")
    detail = (
        "stored v001 run matches this protocol; "
        "luna routed to openai/gpt-6-luna and terra routed to openai/gpt-6.1-terra, both via OpenAI; "
        "164 agreement-date rows and 164 effective-date rows are stored"
        if ok
        else "; ".join(reasons)
    )
    return ok, {"detail": detail, "document_ids": document_ids, "reasons": reasons}


def _execute(settings, report: dict) -> str:
    DATA.mkdir(parents=True, exist_ok=True)
    batch = _batch_id()
    sqlite_path = DATA / batch / "experiments.sqlite"
    if sqlite_path.is_file() and _both_finished(sqlite_path):
        print(f"variant C already finished in {batch}; scoring stored predictions", flush=True)
        return batch
    LOCK.write_text(str(os.getpid()), encoding="utf-8")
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
        store = ExperimentStore(sqlite_path)
        budget = BudgetController(
            pilot_cap_usd=settings.dev_eval_budget_usd,
            dev_cap_usd=settings.dev_eval_budget_usd,
            safety_multiplier=settings.cost_safety_multiplier,
            output_token_reserve=OUTPUT_TOKEN_RESERVE,
        )
        budget.spent_usd = _spent(store)
        for name, model_id in (("luna", settings.primary_model), ("terra", settings.comparison_model)):
            run_id = f"{batch}-{name}"
            done = _completed(store, run_id)
            if not _run_exists(store, run_id):
                store.create_run(
                    dev._run_row(
                        run_id,
                        model_id,
                        settings,
                        "v003",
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
            print(f"starting {name} variant C; {len(done)} already completed", flush=True)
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
        CURRENT.write_text(batch, encoding="utf-8")
        return batch
    finally:
        if LOCK.is_file() and LOCK.read_text(encoding="utf-8").strip() == str(os.getpid()):
            LOCK.unlink()


def _score(batch: str, report: dict, before: dict[str, str], after: dict[str, str]) -> None:
    gold = _gold(report["contract_ids"])
    baseline = _load_dates(BASELINE_DB)
    variant = _load_dates(DATA / batch / "experiments.sqlite")
    requests = _load_requests(DATA / batch / "experiments.sqlite")
    metrics: dict[str, dict] = {}
    comparisons = []
    failures = []
    field_rows = []
    for name in ("luna", "terra"):
        metrics[name] = {"fields": {}, "paired": {}, "distinction": {}}
        per_field_rows: dict[str, list[tuple[dict, dict]]] = {}
        for field_id in SCORED_FIELDS:
            pairs = []
            for contract_id in report["contract_ids"]:
                left = _judge(gold[(contract_id, field_id)], baseline[(name, contract_id, field_id)])
                right = _judge(gold[(contract_id, field_id)], variant[(name, contract_id, field_id)])
                pairs.append((left, right))
                comparisons.append(
                    _comparison_row(name, contract_id, field_id, left, right)
                    | _distinction_columns(name, contract_id, gold, baseline, variant)
                )
                if right["label"] != "tp" or right["inferred"] or not right["explicit_success"]:
                    if right["gold_positive"] or right["label"] in {"fp", "fp_fn"} or right["inferred"]:
                        failures.append(_failure_row(name, contract_id, field_id, left, right))
            per_field_rows[field_id] = pairs
            block = {"A": _summarize([item[0] for item in pairs]), "C": _summarize([item[1] for item in pairs]), "paired": _paired(pairs)}
            metrics[name]["fields"][field_id] = block
            metrics[name]["paired"][field_id] = block["paired"]
            for prompt, side in (("v001", "A"), ("v003", "C")):
                field_rows.append({"model": name, "prompt": prompt, "field": field_id, **_flat(block[side])})
        metrics[name]["distinction"] = _distinction_summary(name, report["contract_ids"], gold, baseline, variant)
        metrics[name]["combined"] = _combined(metrics[name]["fields"])
    payload = {
        "experiment_id": batch,
        "baseline_experiment_id": BASELINE_ID,
        "baseline_reused": True,
        "evaluation_version": EVALUATION_VERSION,
        "fields": list(SCORED_FIELDS),
        "other_fields_scored": False,
        "expiration_date_scored": False,
        "party_v002_included": False,
        "semantic_support": "not_evaluated",
        "v2_1_note": "A matching inferred date remains a v2.1 true positive. Explicit success requires state present and support that was not marked inferred.",
        "models": metrics,
        "schema_validity": _schema_validity(requests),
        "historical_unchanged": before == after,
    }
    (OUT / "date_metrics.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    _write_csv(OUT / "field_metrics.csv", field_rows)
    _write_csv(OUT / "document_comparison.csv", comparisons)
    _write_csv(OUT / "date_failure_analysis.csv", failures)
    cost = _cost_report(batch, requests, metrics)
    (OUT / "cost_and_latency.json").write_text(json.dumps(cost, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "experiment_id": batch,
        "baseline_experiment_id": BASELINE_ID,
        "status": "finished",
        "groups": {
            "A1": {"model": "luna", "prompt": "v001", "source": BASELINE_ID},
            "C1": {"model": "luna", "prompt": "v003", "source": batch},
            "A2": {"model": "terra", "prompt": "v001", "source": BASELINE_ID},
            "C2": {"model": "terra", "prompt": "v003", "source": batch},
        },
        "sqlite": str((DATA / batch / "experiments.sqlite").relative_to(ROOT)),
        "contract_count": 82,
        "scored_fields": list(SCORED_FIELDS),
        "temperature": None,
        "schema_version": "1.0.0",
        "evaluation_version": EVALUATION_VERSION,
        "party_v002_included": False,
        "historical_sha1_before": before,
        "historical_sha1_after": after,
        "historical_unchanged": before == after,
    }
    (OUT / "experiment_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    report_text = _comparison_markdown(payload, cost, report)
    (OUT / "comparison_report.md").write_text(report_text, encoding="utf-8")
    _append_doc(report_text)


def _combined(fields: dict) -> dict:
    combined = {}
    for side in ("A", "C"):
        blocks = [fields[field_id][side] for field_id in SCORED_FIELDS]
        counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
        for block in blocks:
            for key in counts:
                counts[key] += block[key]
        scores = f1_scores(counts)
        combined[side] = {
            **counts,
            "micro_f1": scores["micro_f1"],
            "macro_f1": _ratio(sum(block["micro_f1"] for block in blocks), len(blocks)),
            "explicit_successes": sum(block["explicit_successes"] for block in blocks),
            "inferred": sum(block["inferred"] for block in blocks),
            "abstentions": sum(block["abstentions"] for block in blocks),
            "per_field_macro_equals_micro": True,
        }
    return combined


def _distinction_columns(name, contract_id, gold, baseline, variant) -> dict:
    columns = {}
    for side, source in (("a", baseline), ("c", variant)):
        result = date_distinction(
            gold[(contract_id, "Agreement Date")].answer or "",
            gold[(contract_id, "Effective Date")].answer or "",
            _shown_prediction(source[(name, contract_id, "Agreement Date")]),
            _shown_prediction(source[(name, contract_id, "Effective Date")]),
        )
        columns[f"{side}_dates_collapsed"] = result["collapsed"]
        columns[f"{side}_dates_swapped"] = result["swapped"]
        columns[f"{side}_dates_distinguished"] = result["distinguished"]
        columns["gold_dates_distinct"] = result["gold_dates_distinct"]
    return columns


def _distinction_summary(name, contract_ids, gold, baseline, variant) -> dict:
    summary = {"A": {"distinct": 0, "distinguished": 0, "collapsed": 0, "swapped": 0}, "C": {"distinct": 0, "distinguished": 0, "collapsed": 0, "swapped": 0}}
    for contract_id in contract_ids:
        for side, source in (("A", baseline), ("C", variant)):
            agreement = source[(name, contract_id, "Agreement Date")]
            effective = source[(name, contract_id, "Effective Date")]
            result = date_distinction(
                gold[(contract_id, "Agreement Date")].answer or "",
                gold[(contract_id, "Effective Date")].answer or "",
                _shown_prediction(agreement),
                _shown_prediction(effective),
            )
            summary[side]["distinct"] += int(result["gold_dates_distinct"])
            summary[side]["distinguished"] += int(result["distinguished"])
            summary[side]["collapsed"] += int(result["collapsed"])
            summary[side]["swapped"] += int(result["swapped"])
    return summary


def _shown_prediction(stored: dict) -> str:
    field = stored["field"]
    if field.state is FieldState.ABSENT:
        return ""
    return _display(field.value)


def _judge(gold: GoldAnswer, stored: dict) -> dict:
    field = stored["field"]
    judged = judge_date(gold.field_id, gold.answer or "", field.value, field.state.value, field.failure_detail or "")
    unique, ambiguous, missing, quotes = v2mod._buckets(field)
    judged.update(
        {
            "document_id": stored["document_id"],
            "quotes": quotes,
            "unique": unique,
            "ambiguous": ambiguous,
            "not_found": missing,
        }
    )
    return judged


def _comparison_row(name: str, contract_id: str, field_id: str, left: dict, right: dict) -> dict:
    return {
        "model": name,
        "contract_id": contract_id,
        "document_id": right["document_id"],
        "field": field_id,
        "a_label": left["label"],
        "c_label": right["label"],
        "value_change": _value_change(left["label"], right["label"]),
        "a_exact": left["exact"],
        "c_exact": right["exact"],
        "a_normalized": left["normalized"],
        "c_normalized": right["normalized"],
        "a_explicit": left["explicit_success"],
        "c_explicit": right["explicit_success"],
        "explicit_change": _direction(left["explicit_success"], right["explicit_success"]),
        "a_inferred": left["inferred"],
        "c_inferred": right["inferred"],
        "inferred_removed": left["inferred"] and not right["inferred"],
        "a_abstained": left["abstained"],
        "c_abstained": right["abstained"],
        "abstention_added": right["abstained"] and not left["abstained"],
        "incorrect_date_introduced": right["label"] in {"fp", "fp_fn"} and left["label"] not in {"fp", "fp_fn"},
        "a_explicit_miss": left["explicit_miss"],
        "c_explicit_miss": right["explicit_miss"],
        "a_unique_quotes": left["unique"],
        "c_unique_quotes": right["unique"],
        "a_ambiguous_quotes": left["ambiguous"],
        "c_ambiguous_quotes": right["ambiguous"],
        "a_missing_quotes": left["not_found"],
        "c_missing_quotes": right["not_found"],
        "grounding_change": _grounding_change(left, right),
        "a_state": left["state"],
        "c_state": right["state"],
        "gold": left["gold_display"],
        "a_prediction": left["predicted_display"],
        "c_prediction": right["predicted_display"],
    }


def _failure_row(name: str, contract_id: str, field_id: str, left: dict, right: dict) -> dict:
    return {
        "model": name,
        "contract_id": contract_id,
        "document_id": right["document_id"],
        "field": field_id,
        "a_label": left["label"],
        "c_label": right["label"],
        "c_state": right["state"],
        "c_rule": right["rule"],
        "c_explicit": right["explicit_success"],
        "c_inferred": right["inferred"],
        "c_matching_inferred": right["matching_inferred"],
        "gold": left["gold_display"],
        "c_prediction": right["predicted_display"],
    }


def _direction(before: bool, after: bool) -> str:
    if after and not before:
        return "improved"
    if before and not after:
        return "deteriorated"
    return "unchanged"


def _flat(block: dict) -> dict:
    evidence = block["evidence"]
    return {
        "tp": block["tp"],
        "fp": block["fp"],
        "fn": block["fn"],
        "precision": block["precision"],
        "recall": block["recall"],
        "micro_f1": block["micro_f1"],
        "macro_f1": block["macro_f1"],
        "exact_matches": block["exact_matches"],
        "normalized_matches": block["normalized_matches"],
        "explicit_successes": block["explicit_successes"],
        "explicit_accuracy": block["explicit_accuracy"],
        "matching_inferred": block["matching_inferred"],
        "inferred": block["inferred"],
        "abstentions": block["abstentions"],
        "unsupported_values": evidence["unsupported_values"],
        "evidence_occurrence": evidence["occurrence_rate"],
        "unique_grounding": evidence["unique_grounding_rate"],
        "ambiguous_evidence": evidence["ambiguous_rate"],
        "explicit_dates_missed": block["explicit_dates_missed"],
    }


def _gold(contract_ids: list[str]) -> dict[tuple[str, str], GoldAnswer]:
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
            if answer.field_id in SCORED_FIELDS:
                found[(item.contract_id, answer.field_id)] = answer
    return found


def _load_dates(path: Path) -> dict[tuple[str, str, str], dict]:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    rows = connection.execute(
        """
        SELECT r.requested_model, d.contract_id, d.document_id, f.field_id, f.state, f.value_json,
               f.failure_detail, f.evidence_json, f.model_confidence
        FROM field_results f
        JOIN run_documents d ON d.run_id = f.run_id AND d.document_id = f.document_id
        JOIN runs r ON r.run_id = f.run_id
        WHERE f.field_id IN ('Agreement Date', 'Effective Date')
        """
    ).fetchall()
    connection.close()
    found = {}
    for row in rows:
        model = "luna" if str(row["requested_model"]).endswith("luna-latest") else "terra"
        value = json.loads(row["value_json"]) if row["value_json"] is not None else None
        field = ExtractedField.model_validate(
            {
                "field_id": row["field_id"],
                "state": row["state"],
                "value": value,
                "failure_detail": row["failure_detail"],
                "evidence": json.loads(row["evidence_json"] or "[]"),
                "model_confidence": row["model_confidence"],
            }
        )
        found[(model, row["contract_id"], row["field_id"])] = {"document_id": row["document_id"], "field": field}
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


def _schema_validity(requests: list[dict]) -> dict:
    found = {}
    for row in requests:
        name = "luna" if str(row["requested_model"]).endswith("luna-latest") else "terra"
        slot = found.setdefault(name, {"requests": 0, "schema_valid_first": 0, "schema_repairs": 0})
        slot["requests"] += 1
        if row["repair"] == 0 and row["schema_valid"] == 1:
            slot["schema_valid_first"] += 1
        if row["repair"]:
            slot["schema_repairs"] += 1
    return found


def _cost_report(batch: str, requests: list[dict], metrics: dict) -> dict:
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
        "additional_provider_usd": str(additional),
        "variant_c": models,
        "explicit_successes": {
            name: {
                field_id: {
                    "A": metrics[name]["fields"][field_id]["A"]["explicit_successes"],
                    "C": metrics[name]["fields"][field_id]["C"]["explicit_successes"],
                }
                for field_id in SCORED_FIELDS
            }
            for name in metrics
        },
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
        "# Experiment 6B: explicit date prompt comparison",
        "",
        f"Experiment `{payload['experiment_id']}`. Variant A reuses `{BASELINE_ID}`. Variant C is prompt v003 on the same 82 documents.",
        "",
        "Agreement Date and Effective Date are scored separately. Expiration Date is not scored. Party v002 is not part of this prompt. A matching inferred date remains a v2.1 true positive and is not counted as an explicit-date success.",
        "",
        "Per-field macro-F1 equals micro-F1 because each table is one field. The two-field macro-F1 is the unweighted mean of the two field scores.",
        "",
        f"Additional provider cost for variant C: ${cost['additional_provider_usd']}. The stored baseline cost was not spent again.",
        "",
        "No statistical significance is claimed.",
        "",
    ]
    for name in ("luna", "terra"):
        lines.extend([f"## {name}", ""])
        for field_id in SCORED_FIELDS:
            block = payload["models"][name]["fields"][field_id]
            paired = block["paired"]
            lines.extend(
                [
                    f"### {field_id}",
                    "",
                    _metric_table(block["A"], block["C"]),
                    "",
                    (
                        f"Documents improved {paired['improved']}, deteriorated {paired['deteriorated']}, "
                        f"unchanged {paired['unchanged']}. Explicit successes gained {paired['explicit_improved']} "
                        f"and lost {paired['explicit_deteriorated']}. Inferred values removed {paired['inferred_removed']}. "
                        f"Abstentions added {paired['abstentions_added']}. Incorrect dates introduced "
                        f"{paired['incorrect_dates_introduced']}. Grounding improved {paired['grounding_improved']}, "
                        f"deteriorated {paired['grounding_deteriorated']}, mixed {paired['grounding_mixed']}, "
                        f"unchanged {paired['grounding_unchanged']}."
                    ),
                    "",
                ]
            )
        distinction = payload["models"][name]["distinction"]
        combined = payload["models"][name]["combined"]
        lines.extend(
            [
                (
                    f"Agreement and effective dates were distinct in the gold on {distinction['A']['distinct']} documents. "
                    f"Variant A distinguished {distinction['A']['distinguished']}, collapsed {distinction['A']['collapsed']}, "
                    f"and swapped {distinction['A']['swapped']}. Variant C distinguished {distinction['C']['distinguished']}, "
                    f"collapsed {distinction['C']['collapsed']}, and swapped {distinction['C']['swapped']}."
                ),
                "",
                (
                    f"Two-field micro-F1 A {combined['A']['micro_f1']}, C {combined['C']['micro_f1']}. "
                    f"Two-field macro-F1 A {combined['A']['macro_f1']}, C {combined['C']['macro_f1']}. "
                    f"Explicit successes A {combined['A']['explicit_successes']}, C {combined['C']['explicit_successes']}. "
                    f"Inferred dates A {combined['A']['inferred']}, C {combined['C']['inferred']}. "
                    f"Abstentions A {combined['A']['abstentions']}, C {combined['C']['abstentions']}."
                ),
                "",
            ]
        )
    lines.extend(
        [
            "## Cost",
            "",
            f"Luna C: ${cost['variant_c']['luna']['provider_usd']} "
            f"({cost['variant_c']['luna']['input_tokens']} input tokens, "
            f"{cost['variant_c']['luna']['output_tokens']} output tokens, "
            f"mean latency {cost['variant_c']['luna']['mean_latency_ms']} ms).",
            "",
            f"Terra C: ${cost['variant_c']['terra']['provider_usd']} "
            f"({cost['variant_c']['terra']['input_tokens']} input tokens, "
            f"{cost['variant_c']['terra']['output_tokens']} output tokens, "
            f"mean latency {cost['variant_c']['terra']['mean_latency_ms']} ms).",
            "",
            f"Snapshot before the calls: ${report['projection']['snapshot_usd']}. "
            f"Two-times reserve: ${report['projection']['reserved_usd']}. Cap ${report['budget_cap_usd']}.",
            "",
            (
                f"Schema-valid first responses: Luna {cost['variant_c']['luna']['schema_valid_first']} of "
                f"{cost['variant_c']['luna']['requests']}, Terra {cost['variant_c']['terra']['schema_valid_first']} of "
                f"{cost['variant_c']['terra']['requests']}. Schema repairs: "
                f"Luna {cost['variant_c']['luna']['schema_repairs']}, Terra {cost['variant_c']['terra']['schema_repairs']}. "
                f"Retry counts: Luna {cost['variant_c']['luna']['retry_count']}, Terra {cost['variant_c']['terra']['retry_count']}. "
                f"Generation ids present: Luna {cost['variant_c']['luna']['generation_ids_present']}, "
                f"Terra {cost['variant_c']['terra']['generation_ids_present']}."
            ),
            "",
            _decision(payload, cost),
            "",
        ]
    )
    return "\n".join(lines)


def _decision(payload: dict, cost: dict) -> str:
    lines = ["## Decision", ""]
    retain = True
    explicit_gain = 0
    for name in ("luna", "terra"):
        for field_id in SCORED_FIELDS:
            left = payload["models"][name]["fields"][field_id]["A"]
            right = payload["models"][name]["fields"][field_id]["C"]
            explicit_gain += right["explicit_successes"] - left["explicit_successes"]
            if right["explicit_successes"] < left["explicit_successes"] or right["inferred"] > left["inferred"] or right["fp"] > left["fp"]:
                retain = False
            lines.append(
                f"{name} {field_id}: explicit successes {left['explicit_successes']} to {right['explicit_successes']}, "
                f"v2.1 micro-F1 {left['micro_f1']} to {right['micro_f1']}, "
                f"inferred {left['inferred']} to {right['inferred']}, "
                f"abstentions {left['abstentions']} to {right['abstentions']}, "
                f"unsupported values {left['evidence']['unsupported_values']} to {right['evidence']['unsupported_values']}, "
                f"unique grounding {left['evidence']['unique_grounding_rate']} to {right['evidence']['unique_grounding_rate']}."
            )
    lines.extend(
        [
            "",
            (
                "Date v003 is retained for further validation only when every model keeps or raises explicit successes "
                "on both date fields, inferred dates do not rise, and incorrect-date false positives do not rise."
            ),
            "",
            f"That retain rule is {'met' if retain else 'not met'}.",
            "",
            (
                f"The additional provider cost is ${cost['additional_provider_usd']}. "
                + (
                    "The explicit-success total rose, so the cost has a measured extraction return. It still does not authorize installation."
                    if retain and explicit_gain > 0
                    else "The cost does not justify installing the prompt or another validation round on this result."
                )
            ),
            "",
            "Date v003 stays out of `prompts/extraction/`. No combined party-and-date prompt was run. These differences are descriptive.",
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
        ("Exact matches", left["exact_matches"], right["exact_matches"]),
        ("Normalized matches", left["normalized_matches"], right["normalized_matches"]),
        ("Explicit successes", left["explicit_successes"], right["explicit_successes"]),
        ("Explicit-date accuracy", left["explicit_accuracy"], right["explicit_accuracy"]),
        ("Matching inferred dates", left["matching_inferred"], right["matching_inferred"]),
        ("Inferred dates", left["inferred"], right["inferred"]),
        ("Abstentions", left["abstentions"], right["abstentions"]),
        ("Explicit dates missed", left["explicit_dates_missed"], right["explicit_dates_missed"]),
        ("Evidence occurrence", left["evidence"]["occurrence_rate"], right["evidence"]["occurrence_rate"]),
        ("Unique grounding", left["evidence"]["unique_grounding_rate"], right["evidence"]["unique_grounding_rate"]),
        ("Ambiguous evidence rate", left["evidence"]["ambiguous_rate"], right["evidence"]["ambiguous_rate"]),
        ("Unsupported values", left["evidence"]["unsupported_values"], right["evidence"]["unsupported_values"]),
    ]
    lines = ["| Metric | A v001 | C v003 |", "| --- | --- | --- |"]
    for name, a_value, c_value in rows:
        lines.append(f"| {name} | {a_value} | {c_value} |")
    return "\n".join(lines)


def _append_doc(report_text: str) -> None:
    path = ROOT / "docs/TARGETED_EXTRACTION_EXPERIMENT.md"
    existing = path.read_text(encoding="utf-8")
    marker = "\n## Experiment 6B results\n"
    if marker in existing:
        existing = existing.split(marker, 1)[0].rstrip() + "\n"
    path.write_text(existing.rstrip() + "\n" + marker + "\n" + report_text + "\n", encoding="utf-8")


def _load_draft() -> PromptTemplate:
    sections = _sections(DRAFT.read_text(encoding="utf-8"))
    missing = [name for name in ("System", "User", "Field") if not sections.get(name, "").strip()]
    if missing:
        raise SystemExit(f"date draft is missing {missing}")
    return PromptTemplate(
        version="v003",
        system=sections["System"].strip(),
        user=sections["User"].strip(),
        field=sections["Field"].strip(),
        path=DRAFT,
        content_sha1=hashlib.sha1(DRAFT.read_bytes()).hexdigest(),
    )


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
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _batch_id() -> str:
    if CURRENT.is_file():
        batch = CURRENT.read_text(encoding="utf-8").strip()
        if batch and (DATA / batch / "experiments.sqlite").is_file():
            return batch
    batch = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    CURRENT.parent.mkdir(parents=True, exist_ok=True)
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
        if "rg " in line or "rg run_" in line:
            continue
        pid = int(line.split(None, 1)[0])
        if pid != os.getpid() and "python" in line:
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
    if exp6a.LOCK.is_file():
        raise SystemExit(f"lock file exists at {exp6a.LOCK}")


def _hashes() -> dict[str, str]:
    found = {}
    for relative in HISTORICAL:
        path = ROOT / relative
        if not path.is_file():
            raise SystemExit(f"missing historical file {relative}")
        found[relative] = hashlib.sha1(path.read_bytes()).hexdigest()
    for tree in TREES:
        if not tree.exists():
            raise SystemExit(f"missing historical tree {tree}")
        found[str(tree.relative_to(ROOT))] = _tree_digest(tree)
    return found


def _tree_digest(root: Path) -> str:
    hasher = hashlib.sha1()
    files = sorted(path for path in root.rglob("*") if path.is_file())
    if not files:
        raise SystemExit(f"historical tree is empty: {root}")
    for path in files:
        hasher.update(path.relative_to(root).as_posix().encode())
        hasher.update(hashlib.sha1(path.read_bytes()).digest())
    return hasher.hexdigest()


def _write_preflight(report: dict) -> None:
    lines = [
        "# Experiment 6B preflight",
        "",
        f"Passed: `{report['passed']}`.",
        "",
        "Variant A is the stored 82-contract run. Variant C is the only new model call. Party v002 is not included.",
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
            f"Variant C snapshot: ${projection['snapshot_usd']}.",
            "",
            f"Two-times reserve: ${projection['reserved_usd']}.",
            "",
            f"Development cap: ${report['budget_cap_usd']}.",
            "",
            f"Scaled from the Experiment 6A actual spend of ${PRIOR_ACTUAL} and snapshot ${PRIOR_SNAPSHOT}: "
            f"${projection.get('scaled_from_6a_actual_usd', 'not computed')}.",
            "",
            "The execution gate is the fresh snapshot and the two-times reserve, both under the $15 cap, "
            "and a live remaining balance that covers both figures. The scaled figure is an expectation, not the gate.",
            "",
            "Temperature is not sent. The production prompt version remains v001.",
            "",
        ]
    )
    balance = report.get("balance") or {}
    if balance.get("remaining"):
        lines.extend(
            [
                f"Remaining credits at the gate: ${balance['remaining']}.",
                "",
            ]
        )
    if report.get("stop"):
        lines.extend(["## Stop", "", report["stop"], ""])
    (OUT / "preflight_report.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
