"""Score the frozen 10-contract run with evaluation v2.

Reads the stored field rows and the development gold. It does not call
OpenRouter, does not rewrite raw responses, and does not change v1 reports.
"""

from __future__ import annotations

import csv
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contractiq.catalog.fields import ACTIVE_FIELD_IDS, load_catalog
from contractiq.evaluation.dev_gold import load_development_gold
from contractiq.evaluation.metrics import GoldAnswer, ScoreDocument, accepted, score_experiment
from contractiq.evaluation.normalization import Equivalence, calibrated_label, compare_values
from contractiq.extraction.normalize import values_match
from contractiq.schema.models import EvidenceSpan, ExtractedField, ValidationIssue
from contractiq.schema.states import FailureCategory, FieldState, quote_is_located

BATCH = ROOT / "data" / "processed" / "pilot10" / "20261212T143617Z-ef8fdf9e"
OUT = ROOT / "experiments" / "model_comparison" / "v2"
CUAD = ROOT / "data" / "raw" / "cuad"
MANIFEST = ROOT / "data" / "manifests" / "dev_split.json"
PILOT = ROOT / "data" / "manifests" / "pilot_10.json"
FROZEN = {
    "luna": {"tp": 39, "fp": 44, "fn": 49},
    "terra": {"tp": 41, "fp": 42, "fn": 47},
}


def main() -> None:
    catalog = load_catalog()
    gold_by_contract = _gold()
    connection = sqlite3.connect(f"file:{BATCH / 'experiments.sqlite'}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    models = _load_models(connection)
    connection.close()
    report = {
        "evaluation_version": "v2",
        "source_batch": BATCH.name,
        "source_note": (
            "Read from the stored field rows. Model outputs were not regenerated "
            "and the v1 comparison files were not replaced."
        ),
        "models": {},
    }
    changes: list[dict] = []
    uncertain: list[dict] = []
    for name in ("luna", "terra"):
        documents = models[name]
        original = score_experiment(
            name=name,
            requested_model=documents[0]["requested_model"],
            documents=[item["score_document"] for item in documents],
            gold_by_contract=gold_by_contract,
            field_ids=list(ACTIVE_FIELD_IDS),
        )
        if (original.micro_tp, original.micro_fp, original.micro_fn) != (
            FROZEN[name]["tp"],
            FROZEN[name]["fp"],
            FROZEN[name]["fn"],
        ):
            raise SystemExit(f"{name} v1 recount does not match the frozen comparison")
        view_original, view_v2, model_changes, model_uncertain = _score_rows(
            name, documents, gold_by_contract
        )
        view_original["micro_f1"] = original.micro_f1
        view_original["macro_f1"] = original.macro_f1
        view_original["evidence"] = _evidence_block(original)
        report["models"][name] = {
            "requested_model": documents[0]["requested_model"],
            "actual_model": documents[0]["actual_model"],
            "original": view_original,
            "normalized": view_v2,
        }
        changes.extend(model_changes)
        uncertain.extend(model_uncertain)
    report["classification_changes"] = len(changes)
    report["uncertain_equivalences"] = len(uncertain)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    _write_csv(OUT / "field_metrics.csv", _field_rows(report))
    _write_csv(OUT / "classification_changes.csv", changes)
    _write_csv(OUT / "uncertain.csv", uncertain)
    print(f"wrote {OUT}")
    print(f"classification_changes {len(changes)}")
    print(f"uncertain {len(uncertain)}")
    for name, payload in report["models"].items():
        old = payload["original"]
        new = payload["normalized"]
        print(
            f"{name} v1 micro_f1={old['micro_f1']} macro_f1={old['macro_f1']} "
            f"v2 micro_f1={new['micro_f1']} macro_f1={new['macro_f1']} "
            f"tp={new['tp']} fp={new['fp']} fn={new['fn']}"
        )


def _score_rows(name, documents, gold_by_contract):
    original_counts = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0, "tn": 0})
    v2_counts = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0, "tn": 0})
    exact = 0
    normalized = 0
    gold_positive = 0
    changes = []
    uncertain = []
    evidence_unique = evidence_ambiguous = evidence_missing = evidence_quotes = 0
    unsupported = unsupported_denominator = 0
    for document in documents:
        gold_fields = {item.field_id: item for item in gold_by_contract[document["contract_id"]]}
        issues = document["score_document"].issues
        for field in document["score_document"].fields:
            gold = gold_fields[field.field_id]
            missing = _answer_missing(gold)
            positive = False if missing else _positive(gold)
            predicted = None if field.state is FieldState.ABSENT else field.value
            comparison = None
            if predicted is not None and (gold.answer or "").strip():
                comparison = compare_values(field.field_id, predicted, gold.answer)
            old = _original_label(gold, field, issues)
            new = calibrated_label(
                task=gold.task.value,
                gold_positive=positive,
                gold_answer_missing=missing,
                predicted=predicted,
                comparison=comparison,
            )
            _add(original_counts[field.field_id], old)
            _add(v2_counts[field.field_id], new)
            if positive:
                gold_positive += 1
                if comparison is not None and comparison.equivalence is Equivalence.EXACT:
                    exact += 1
                if comparison is not None and comparison.matches:
                    normalized += 1
            if comparison is not None and comparison.equivalence is Equivalence.UNCERTAIN and positive:
                uncertain.append(
                    {
                        "model": name,
                        "contract_id": document["contract_id"],
                        "field_id": field.field_id,
                        "gold": gold.answer,
                        "prediction": _show(predicted),
                        "rule": comparison.rule,
                        "reason": comparison.reason,
                    }
                )
            if old != new:
                changes.append(
                    {
                        "model": name,
                        "contract_id": document["contract_id"],
                        "field_id": field.field_id,
                        "gold": gold.answer or "",
                        "prediction": _show(predicted),
                        "original_classification": old,
                        "new_classification": new,
                        "rule": None if comparison is None else comparison.rule,
                        "reason": _change_reason(old, new, comparison),
                    }
                )
            unique, ambiguous, missing_quotes, quotes = _buckets(field)
            evidence_unique += unique
            evidence_ambiguous += ambiguous
            evidence_missing += missing_quotes
            evidence_quotes += quotes
            unsupported, unsupported_denominator = _unsupported(
                field, issues, unsupported, unsupported_denominator
            )
    return (
        _view(original_counts, exact, normalized, gold_positive, len(uncertain)),
        {
            **_view(v2_counts, exact, normalized, gold_positive, len(uncertain)),
            "evidence": _rates(evidence_unique, evidence_ambiguous, evidence_missing, evidence_quotes),
            "unsupported_fields": unsupported,
            "unsupported_denominator": unsupported_denominator,
            "unsupported_value_rate": _ratio(unsupported, unsupported_denominator),
        },
        changes,
        uncertain,
    )


def _view(counts, exact, normalized, gold_positive, uncertain_count) -> dict:
    tp = sum(item["tp"] for item in counts.values())
    fp = sum(item["fp"] for item in counts.values())
    fn = sum(item["fn"] for item in counts.values())
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    defined = []
    undefined = []
    field_scores = []
    for field_id in ACTIVE_FIELD_IDS:
        item = counts[field_id]
        field_precision = _ratio(item["tp"], item["tp"] + item["fp"])
        field_recall = _ratio(item["tp"], item["tp"] + item["fn"])
        field_f1 = _f1(field_precision, field_recall)
        if field_f1 is None:
            undefined.append(field_id)
        else:
            defined.append(field_f1)
        field_scores.append(
            {
                "field_id": field_id,
                "tp": item["tp"],
                "fp": item["fp"],
                "fn": item["fn"],
                "tn": item["tn"],
                "precision": field_precision,
                "recall": field_recall,
                "f1": field_f1,
            }
        )
    macro = sum(defined) / len(defined) if defined else None
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "micro_f1": _f1(precision, recall),
        "macro_f1": macro,
        "macro_defined_fields": len(defined),
        "undefined_f1_fields": undefined,
        "exact_matches": exact,
        "normalized_matches": normalized,
        "gold_positive": gold_positive,
        "exact_match_rate": _ratio(exact, gold_positive),
        "normalized_match_rate": _ratio(normalized, gold_positive),
        "uncertain_equivalences": uncertain_count,
        "field_scores": field_scores,
    }


def _original_label(gold: GoldAnswer, field: ExtractedField, issues: list[ValidationIssue]) -> str:
    if gold.task.value == "normalized_value" and gold.spans and not (gold.answer or "").strip():
        return "gold_answer_missing"
    gold_positive = bool(gold.spans and any(span.strip() for span in gold.spans)) if gold.task.value == "clause_presence" else bool((gold.answer or "").strip())
    is_accepted = accepted(field, issues)
    rejected = field.value is not None and not is_accepted and field.state is not FieldState.ABSENT
    if gold.task.value == "clause_presence":
        said_yes = isinstance(field.value, str) and field.value.casefold() == "yes"
        predicted_positive = (is_accepted and said_yes) or (rejected and said_yes)
        correct = is_accepted and said_yes and gold_positive
    else:
        predicted_positive = is_accepted or rejected
        correct = is_accepted and values_match(gold.field_id, field.value, gold.answer)
    if correct:
        return "tp"
    if predicted_positive and not gold_positive:
        return "fp"
    if predicted_positive and gold_positive:
        return "fp_fn"
    if gold_positive:
        return "fn"
    return "tn"


def _change_reason(old: str, new: str, comparison) -> str:
    if comparison is None:
        return f"{old} became {new} with no value on one side"
    if comparison.equivalence is Equivalence.EXACT and old != "tp" and new == "tp":
        return (
            "the values already matched under the v1 string rule; "
            "v2 gives value credit without requiring a unique evidence offset. "
            + comparison.reason
        )
    return comparison.reason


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


def _positive(gold: GoldAnswer) -> bool:
    if gold.task.value == "clause_presence":
        return any(span.strip() for span in gold.spans)
    return bool((gold.answer or "").strip())


def _answer_missing(gold: GoldAnswer) -> bool:
    return gold.task.value == "normalized_value" and bool(gold.spans) and not (gold.answer or "").strip()


def _buckets(field: ExtractedField) -> tuple[int, int, int, int]:
    unique = ambiguous = missing = total = 0
    for span in field.evidence:
        if not span.quote.strip():
            continue
        total += 1
        if quote_is_located(span.existence):
            unique += 1
        elif span.existence.value == "ambiguous":
            ambiguous += 1
        else:
            missing += 1
    return unique, ambiguous, missing, total


def _unsupported(field, issues, count, denominator):
    located = any(quote_is_located(span.existence) and span.quote.strip() for span in field.evidence)
    if field.value is None or not located:
        return count, denominator
    denominator += 1
    if any(
        issue.field_id == field.field_id and issue.category is FailureCategory.VALUE_NOT_IN_EVIDENCE
        for issue in issues
    ):
        count += 1
    return count, denominator


def _evidence_block(score) -> dict:
    return _rates(
        score.evidence_unique,
        score.evidence_ambiguous,
        score.evidence_not_found,
        score.grounding_quotes,
    ) | {
        "unsupported_fields": score.unsupported_fields,
        "unsupported_denominator": score.unsupported_denominator,
        "unsupported_value_rate": score.unsupported_value_rate,
    }


def _rates(unique, ambiguous, missing, quotes) -> dict:
    return {
        "quotes": quotes,
        "unique": unique,
        "ambiguous": ambiguous,
        "not_found": missing,
        "occurrence_rate": _ratio(unique + ambiguous, quotes),
        "unique_grounding_rate": _ratio(unique, quotes),
        "ambiguous_rate": _ratio(ambiguous, quotes),
    }


def _field_rows(report: dict) -> list[dict]:
    rows = []
    for name, payload in report["models"].items():
        for view_name in ("original", "normalized"):
            for field in payload[view_name]["field_scores"]:
                rows.append({"model": name, "view": view_name, **field})
    return rows


def _load_models(connection: sqlite3.Connection) -> dict:
    rows = connection.execute(
        """
        SELECT r.requested_model, r.run_id, d.contract_id, d.document_id, d.validation_json,
               f.field_id, f.state, f.value_json, f.evidence_json
        FROM field_results f
        JOIN run_documents d ON d.run_id = f.run_id AND d.document_id = f.document_id
        JOIN runs r ON r.run_id = f.run_id
        WHERE r.requested_model != 'baseline:always-no'
        ORDER BY r.requested_model, d.contract_id, f.field_id
        """
    ).fetchall()
    actual = {
        row["run_id"]: row["actual_model"]
        for row in connection.execute(
            "SELECT run_id, actual_model FROM requests WHERE actual_model IS NOT NULL"
        )
    }
    grouped: dict[tuple, dict] = {}
    order: dict[str, list] = {"luna": [], "terra": []}
    for row in rows:
        name = "luna" if row["requested_model"].endswith("luna-latest") else "terra"
        key = (name, row["contract_id"])
        if key not in grouped:
            issues = [ValidationIssue.model_validate(item) for item in json.loads(row["validation_json"])]
            grouped[key] = {
                "contract_id": row["contract_id"],
                "requested_model": row["requested_model"],
                "actual_model": actual.get(row["run_id"]),
                "issues": issues,
                "fields": [],
            }
            order[name].append(grouped[key])
        value = json.loads(row["value_json"]) if row["value_json"] is not None else None
        evidence = [EvidenceSpan.model_validate(item) for item in json.loads(row["evidence_json"] or "[]")]
        grouped[key]["fields"].append(
            ExtractedField(
                field_id=row["field_id"],
                state=FieldState(row["state"]),
                value=value,
                evidence=evidence,
                failure_detail="stored extraction failure" if row["state"] == "extraction_failed" else None,
            )
        )
    models = {}
    for name, documents in order.items():
        built = []
        for document in documents:
            by_id = {field.field_id: field for field in document["fields"]}
            built.append(
                {
                    **document,
                    "score_document": ScoreDocument(
                        contract_id=document["contract_id"],
                        fields=[by_id[field_id] for field_id in ACTIVE_FIELD_IDS],
                        issues=document["issues"],
                        attempts=[],
                        context_recall=None,
                        duration_ms=0,
                        status="completed",
                    ),
                }
            )
        models[name] = built
    return models


def _gold() -> dict[str, list[GoldAnswer]]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    pilot = json.loads(PILOT.read_text(encoding="utf-8"))
    catalog = load_catalog()
    loaded = load_development_gold(
        CUAD / "master_clauses.csv",
        CUAD / "train_separate_questions.json",
        [item["contract_id"] for item in pilot["contracts"]],
        {item["contract_id"] for item in manifest["dev"]},
    )
    answers = {}
    for item in loaded:
        answers[item.contract_id] = [
            GoldAnswer(
                field_id=spec.field_id,
                task=spec.task,
                answer=item.csv_document.fields[spec.field_id].answer,
                spans=[span.text for span in item.csv_document.fields[spec.field_id].spans],
                train_spans=item.train_spans.get(spec.field_id, []),
            )
            for spec in catalog.active_fields
        ]
    return answers


def _show(value) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return "; ".join(value)
    return value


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


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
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
