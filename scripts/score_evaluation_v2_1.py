"""Score the stored 10-contract pilot with evaluation v2.1.

Reads the stored field rows and the development gold. It does not call a
model, does not rewrite predictions, and writes only under
experiments/model_comparison/v2_1/.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contractiq.catalog.fields import ACTIVE_FIELD_IDS
from contractiq.evaluation.normalization import Equivalence, calibrated_label, compare_values
from contractiq.evaluation.normalization_v21 import (
    COLLECTIVE_LABEL_FORMS,
    EVALUATION_VERSION,
    annotate_parties,
    compare_values_v21,
)

OUT = ROOT / "experiments" / "model_comparison" / "v2_1"
V2_REPORT = ROOT / "experiments" / "model_comparison" / "v2" / "report.json"
HISTORICAL = (
    "experiments/model_comparison/model_comparison.csv",
    "experiments/model_comparison/field_metrics.csv",
    "experiments/model_comparison/failures.csv",
    "experiments/model_comparison/report.json",
    "experiments/model_comparison/v2/report.json",
    "experiments/model_comparison/v2/classification_changes.csv",
    "experiments/model_comparison/v2/field_metrics.csv",
    "experiments/model_comparison/v2/uncertain.csv",
    "experiments/model_comparison/prior_attempts/20261212T142236Z-ebb243fd/failures.csv",
    "experiments/model_comparison/prior_attempts/20261212T142236Z-ebb243fd/field_metrics.csv",
    "experiments/model_comparison/prior_attempts/20261212T142236Z-ebb243fd/model_comparison.csv",
    "experiments/model_comparison/prior_attempts/20261212T142236Z-ebb243fd/report.json",
)


def main() -> None:
    before = _hashes()
    v2mod = _load_v2_script()
    published = json.loads(V2_REPORT.read_text(encoding="utf-8"))
    gold_by_contract = v2mod._gold()
    connection = v2mod.sqlite3.connect(f"file:{v2mod.BATCH / 'experiments.sqlite'}?mode=ro", uri=True)
    connection.row_factory = v2mod.sqlite3.Row
    models = v2mod._load_models(connection)
    connection.close()
    if _hashes() != before:
        raise SystemExit("historical v1 or v2 files changed while the stored rows were read")

    report_models = {}
    changes: list[dict] = []
    party_rows: list[dict] = []
    for name in ("luna", "terra"):
        documents = models[name]
        original = v2mod.score_experiment(
            name=name,
            requested_model=documents[0]["requested_model"],
            documents=[item["score_document"] for item in documents],
            gold_by_contract=gold_by_contract,
            field_ids=list(ACTIVE_FIELD_IDS),
        )
        frozen = v2mod.FROZEN[name]
        if (original.micro_tp, original.micro_fp, original.micro_fn) != (
            frozen["tp"],
            frozen["fp"],
            frozen["fn"],
        ):
            raise SystemExit(f"{name} v1 recount does not match the frozen comparison")
        rows = _field_rows(v2mod, name, documents, gold_by_contract)
        v1_counts = _counts(rows, "v1")
        v2_counts = _counts(rows, "v2")
        v21_counts = _counts(rows, "v2_1")
        _require_published_v2(name, published, v2_counts)
        evidence = v2mod._evidence_block(original)
        report_models[name] = {
            "requested_model": documents[0]["requested_model"],
            "actual_model": documents[0]["actual_model"],
            "v1": _view(v1_counts, evidence),
            "v2": _view(v2_counts, evidence),
            "v2_1": _view(v21_counts, evidence),
        }
        changes.extend(_change_rows(rows))
        party_rows.extend(_party_rows(rows))

    if _hashes() != before:
        raise SystemExit("historical v1 or v2 files changed during scoring")

    party = {
        name: _party_summary(name, report_models[name], party_rows) for name in ("luna", "terra")
    }
    payload = {
        "evaluation_version": EVALUATION_VERSION,
        "source_batch": v2mod.BATCH.name,
        "source_note": (
            "Read from the stored field rows for batch 20261212T143617Z-ef8fdf9e. "
            "Predictions were not regenerated. v1 and v2 artifact files were not written."
        ),
        "historical_artifacts": {
            "algorithm": "sha1",
            "before": before,
            "after": before,
            "unchanged": True,
        },
        "models": report_models,
        "party_matching": party,
        "classification_change_rows": len(changes),
        "collective_label_forms": [
            {
                "pattern_id": form.pattern_id,
                "example": form.example,
                "why": form.why,
            }
            for form in COLLECTIVE_LABEL_FORMS
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    _write_outputs(payload, changes, party_rows, report_models)
    after = _hashes()
    if after != before:
        payload["historical_artifacts"]["after"] = after
        payload["historical_artifacts"]["unchanged"] = False
        _write_outputs(payload, changes, party_rows, report_models)
        raise SystemExit("integrity failure: a historical v1 or v2 file changed")
    print(f"wrote {OUT}")
    for name in ("luna", "terra"):
        item = party[name]
        print(
            f"{name} parties v2 {item['v2']['tp']}/{item['v2']['fp']}/{item['v2']['fn']} "
            f"v2.1 {item['v2_1']['tp']}/{item['v2_1']['fp']}/{item['v2_1']['fn']} "
            f"changed {item['classifications_changed']}"
        )


def _field_rows(v2mod, name: str, documents: list[dict], gold_by_contract: dict) -> list[dict]:
    rows = []
    for document in documents:
        gold_fields = {item.field_id: item for item in gold_by_contract[document["contract_id"]]}
        issues = document["score_document"].issues
        for field in document["score_document"].fields:
            gold = gold_fields[field.field_id]
            missing = v2mod._answer_missing(gold)
            positive = False if missing else v2mod._positive(gold)
            predicted = None if field.state is v2mod.FieldState.ABSENT else field.value
            v2_comparison = None
            v21_comparison = None
            if predicted is not None and (gold.answer or "").strip():
                v2_comparison = compare_values(field.field_id, predicted, gold.answer)
                v21_comparison = compare_values_v21(field.field_id, predicted, gold.answer)
            label_kwargs = {
                "task": gold.task.value,
                "gold_positive": positive,
                "gold_answer_missing": missing,
                "predicted": predicted,
            }
            _, decisions = annotate_parties(predicted if field.field_id == "Parties" else None)
            _, gold_decisions = annotate_parties(gold.answer if field.field_id == "Parties" else None)
            groups = (*decisions, *gold_decisions)
            rows.append(
                {
                    "model": name,
                    "contract_id": document["contract_id"],
                    "field_id": field.field_id,
                    "gold": gold.answer or "",
                    "prediction": v2mod._show(predicted),
                    "v1": v2mod._original_label(gold, field, issues),
                    "v2": calibrated_label(comparison=v2_comparison, **label_kwargs),
                    "v2_1": calibrated_label(comparison=v21_comparison, **label_kwargs),
                    "v2_rule": "" if v2_comparison is None else v2_comparison.rule,
                    "v2_1_rule": "" if v21_comparison is None else v21_comparison.rule,
                    "v2_1_reason": "" if v21_comparison is None else v21_comparison.reason,
                    "v2_equivalence": "" if v2_comparison is None else v2_comparison.equivalence.value,
                    "v2_1_equivalence": ""
                    if v21_comparison is None
                    else v21_comparison.equivalence.value,
                    "collective_patterns": "; ".join(
                        item.pattern_id for item in groups if item.pattern_id
                    ),
                    "preserved_parentheticals": " | ".join(
                        item.text for item in groups if item.disposition == "preserved"
                    ),
                }
            )
    return rows


def _counts(rows: list[dict], key: str) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0, "tn": 0})
    for row in rows:
        _add(counts[row["field_id"]], row[key])
    return counts


def _add(bucket: dict[str, int], label: str) -> None:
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


def _view(counts: dict[str, dict[str, int]], evidence: dict) -> dict:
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
        if field_f1 is not None:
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
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "micro_f1": _f1(precision, recall),
        "macro_f1": sum(defined) / len(defined) if defined else None,
        "macro_defined_fields": len(defined),
        "field_scores": field_scores,
        "evidence": evidence,
    }


def _require_published_v2(name: str, published: dict, counts: dict[str, dict[str, int]]) -> None:
    stored = published["models"][name]["normalized"]
    view = _view(counts, stored["evidence"])
    if (view["tp"], view["fp"], view["fn"]) != (stored["tp"], stored["fp"], stored["fn"]):
        raise SystemExit(f"{name} recomputed v2 totals do not match the published v2 report")
    for fresh, old in zip(view["field_scores"], stored["field_scores"], strict=True):
        if (fresh["field_id"], fresh["tp"], fresh["fp"], fresh["fn"]) != (
            old["field_id"],
            old["tp"],
            old["fp"],
            old["fn"],
        ):
            raise SystemExit(f"{name} recomputed v2 {fresh['field_id']} does not match the published report")


def _change_rows(rows: list[dict]) -> list[dict]:
    changed = []
    for row in rows:
        if row["v1"] == row["v2"] == row["v2_1"]:
            continue
        changed.append(
            {
                "evaluation_version": EVALUATION_VERSION,
                "model": row["model"],
                "contract_id": row["contract_id"],
                "field_id": row["field_id"],
                "gold": row["gold"],
                "prediction": row["prediction"],
                "v1_classification": row["v1"],
                "v2_classification": row["v2"],
                "v2_1_classification": row["v2_1"],
                "changed_from_v2": row["v2"] != row["v2_1"],
                "rule": row["v2_1_rule"],
                "reason": row["v2_1_reason"],
            }
        )
    return changed


def _party_rows(rows: list[dict]) -> list[dict]:
    selected = []
    for row in rows:
        if row["field_id"] != "Parties":
            continue
        selected.append(
            {
                "evaluation_version": EVALUATION_VERSION,
                "model": row["model"],
                "contract_id": row["contract_id"],
                "gold": row["gold"],
                "prediction": row["prediction"],
                "v1_classification": row["v1"],
                "v2_classification": row["v2"],
                "v2_1_classification": row["v2_1"],
                "v2_rule": row["v2_rule"],
                "v2_1_rule": row["v2_1_rule"],
                "v2_1_reason": row["v2_1_reason"],
                "changed_from_v2": row["v2"] != row["v2_1"],
                "collective_patterns": row["collective_patterns"],
                "preserved_parentheticals": row["preserved_parentheticals"],
            }
        )
    return selected


def _party_summary(name: str, model_payload: dict, party_rows: list[dict]) -> dict:
    def party_score(view: str) -> dict:
        for field in model_payload[view]["field_scores"]:
            if field["field_id"] == "Parties":
                return {"tp": field["tp"], "fp": field["fp"], "fn": field["fn"]}
        raise KeyError(name)

    affected = [
        {
            "contract_id": row["contract_id"],
            "gold": row["gold"],
            "prediction": row["prediction"],
            "v2_classification": row["v2_classification"],
            "v2_1_classification": row["v2_1_classification"],
            "rule": row["v2_1_rule"],
            "reason": row["v2_1_reason"],
        }
        for row in party_rows
        if row["model"] == name and row["changed_from_v2"]
    ]
    return {
        "v2": party_score("v2"),
        "v2_1": party_score("v2_1"),
        "classifications_changed": len(affected),
        "affected": affected,
    }


def _write_outputs(payload: dict, changes: list[dict], party_rows: list[dict], report_models: dict) -> None:
    (OUT / "model_metrics.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    _write_csv(OUT / "classification_changes.csv", changes)
    _write_csv(OUT / "party_matching_audit.csv", party_rows)
    _write_csv(OUT / "field_metrics.csv", _metric_rows(report_models))
    (OUT / "comparison_report.md").write_text(_markdown(payload), encoding="utf-8")


def _metric_rows(report_models: dict) -> list[dict]:
    rows = []
    for name, payload in report_models.items():
        for view in ("v1", "v2", "v2_1"):
            for field in payload[view]["field_scores"]:
                rows.append(
                    {
                        "evaluation_version": EVALUATION_VERSION,
                        "model": name,
                        "view": view,
                        **field,
                    }
                )
    return rows


def _markdown(payload: dict) -> str:
    lines = [
        "# Evaluation v2.1 comparison",
        "",
        f"Evaluator version: `{payload['evaluation_version']}`.",
        "",
        payload["source_note"],
        "",
        "The party rule removes a parenthetical only when its complete normalized contents equal one form below. v1 and v2 scorers were not modified.",
        "",
        "## Historical artifact hashes",
        "",
        f"Algorithm: {payload['historical_artifacts']['algorithm']}. Unchanged after the v2.1 write: `{payload['historical_artifacts']['unchanged']}`.",
        "",
        "| Artifact | SHA-1 before | SHA-1 after |",
        "| --- | --- | --- |",
    ]
    before = payload["historical_artifacts"]["before"]
    after = payload["historical_artifacts"]["after"]
    for path in HISTORICAL:
        lines.append(f"| `{path}` | `{before[path]}` | `{after[path]}` |")
    lines.extend(["", "## Overall scores", "", "| Model | Version | TP | FP | FN | Precision | Recall | Micro-F1 | Macro-F1 |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"])
    for name, payload_model in payload["models"].items():
        for view in ("v1", "v2", "v2_1"):
            item = payload_model[view]
            lines.append(
                "| {model} | {view} | {tp} | {fp} | {fn} | {precision} | {recall} | {micro} | {macro} |".format(
                    model=name,
                    view=view,
                    tp=item["tp"],
                    fp=item["fp"],
                    fn=item["fn"],
                    precision=_fmt(item["precision"]),
                    recall=_fmt(item["recall"]),
                    micro=_fmt(item["micro_f1"]),
                    macro=_fmt(item["macro_f1"]),
                )
            )
    lines.extend(
        [
            "",
            "Evidence rates are the v1 evidence block on every version. Occurrence, unique grounding, ambiguous evidence, and the unsupported-value rate do not read the party rule.",
            "",
            "## Party matching",
            "",
            "| Model | v2 TP | v2 FP | v2 FN | v2.1 TP | v2.1 FP | v2.1 FN | Classifications changed from v2 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for name, item in payload["party_matching"].items():
        lines.append(
            f"| {name} | {item['v2']['tp']} | {item['v2']['fp']} | {item['v2']['fn']} | "
            f"{item['v2_1']['tp']} | {item['v2_1']['fp']} | {item['v2_1']['fn']} | "
            f"{item['classifications_changed']} |"
        )
    lines.extend(["", "### Affected party rows", ""])
    affected = [
        (name, row)
        for name, item in payload["party_matching"].items()
        for row in item["affected"]
    ]
    if not affected:
        lines.append(
            "No stored party classification changed from v2 to v2.1. "
            "Every collective parenthetical in this pilot is one of the documented forms, "
            "and the one unquoted parenthetical, `(Distributor)`, stays unresolved. "
            "Where a documented form was removed, the recorded rule is `collective_label`. "
            "The label stays the v2 label. Those rows are in `party_matching_audit.csv`."
        )
    else:
        for name, row in affected:
            lines.extend(
                [
                    f"### {name} — {row['contract_id']}",
                    "",
                    f"- v2 classification: `{row['v2_classification']}`",
                    f"- v2.1 classification: `{row['v2_1_classification']}`",
                    f"- rule: `{row['rule']}`",
                    f"- reason: {row['reason']}",
                    f"- gold: {row['gold']}",
                    f"- prediction: {row['prediction']}",
                    "",
                ]
            )
    lines.extend(["", "## Documented collective-label forms", ""])
    for form in payload["collective_label_forms"]:
        lines.extend(
            [
                f"### `{form['pattern_id']}`",
                "",
                f"Example: `{form['example']}`",
                "",
                form["why"],
                "",
            ]
        )
    lines.extend(
        [
            "A parenthetical that does not equal one of these sequences is preserved. "
            "Containing an allowed word is not enough. `(together with its subsidiaries)`, "
            "`(collectively owned subsidiary)`, `(Delaware)`, and `(a Delaware corporation)` stay attached.",
            "",
        ]
    )
    return "\n".join(lines)


def _hashes() -> dict[str, str]:
    return {path: hashlib.sha1((ROOT / path).read_bytes()).hexdigest() for path in HISTORICAL}


def _load_v2_script():
    path = ROOT / "scripts" / "score_evaluation_v2.py"
    spec = importlib.util.spec_from_file_location("score_evaluation_v2_historical", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_csv(path: Path, rows: list[dict]) -> None:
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
    return json.dumps(value)


if __name__ == "__main__":
    main()
