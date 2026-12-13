"""Write a pilot report from scores that were actually computed."""

import csv
import json
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from contractiq.evaluation.metrics import ExperimentScore


FIELD_METRIC_COLUMNS = (
    "experiment",
    "requested_model",
    "field_id",
    "tp",
    "fp",
    "fn",
    "tn",
    "gold_positive",
    "gold_answer_missing",
    "precision",
    "recall",
    "f1",
    "precision_denominator",
    "recall_denominator",
)


COMPARISON_COLUMNS = (
    "experiment",
    "requested_model",
    "actual_model_ids",
    "successful_completions",
    "contracts_scored",
    "macro_f1",
    "macro_defined_fields",
    "micro_precision",
    "micro_recall",
    "micro_f1",
    "micro_tp",
    "micro_fp",
    "micro_fn",
    "evidence_occurrence_rate",
    "evidence_unique",
    "evidence_ambiguous",
    "evidence_not_found",
    "evidence_quotes",
    "unique_grounding_rate",
    "ambiguous_evidence_rate",
    "schema_valid_rate",
    "schema_valid_first",
    "schema_first_responses",
    "unsupported_value_rate",
    "unsupported_fields",
    "unsupported_denominator",
    "missing_field_rate",
    "missing_fields",
    "missing_field_slots",
    "input_tokens",
    "output_tokens",
    "provider_usd",
    "provider_cost_missing",
    "cost_per_completed_document",
    "completed_documents",
    "mean_latency_ms",
    "mean_request_latency_ms",
)


def write_model_comparison(directory: Path, payload: dict) -> None:
    """Write the Luna/Terra comparison from scores that were actually computed.

    Estimated snapshot cost is not written as expenditure. `provider_usd` is
    the sum of costs the provider returned. It stays empty when that cost
    was omitted.
    """
    directory.mkdir(parents=True, exist_ok=True)
    published = _published_payload(payload)
    (directory / "report.json").write_text(
        json.dumps(published, indent=2, default=_json_default) + "\n",
        encoding="utf-8",
    )
    comparison_rows = []
    field_rows = []
    failure_rows = []
    for experiment in published.get("experiments") or []:
        if experiment.get("name") == "always-no":
            continue
        if experiment.get("contracts_scored", 0) == 0:
            comparison_rows.append(
                {
                    "experiment": experiment.get("name"),
                    "requested_model": experiment.get("requested_model"),
                    "actual_model_ids": "",
                    "successful_completions": 0,
                    "contracts_scored": 0,
                    "note": experiment.get("metrics_note"),
                }
            )
            continue
        comparison_rows.append(_comparison_row(experiment))
        for field in experiment.get("field_scores") or []:
            field_rows.append(
                {
                    "experiment": experiment["name"],
                    "requested_model": experiment["requested_model"],
                    "field_id": field["field_id"],
                    "tp": field["tp"],
                    "fp": field["fp"],
                    "fn": field["fn"],
                    "tn": field["tn"],
                    "gold_positive": field["gold_positive"],
                    "gold_answer_missing": field["gold_answer_missing"],
                    "precision": field["precision"],
                    "recall": field["recall"],
                    "f1": field["f1"],
                    "precision_denominator": field["tp"] + field["fp"],
                    "recall_denominator": field["tp"] + field["fn"],
                }
            )
        for failure in experiment.get("field_failures") or []:
            failure_rows.append({"experiment": experiment["name"], "source": "field", **failure})
    for request in published.get("requests") or []:
        if request.get("status") == "success" and not request.get("error_class"):
            continue
        failure_rows.append(
            {
                "experiment": request.get("experiment"),
                "source": "request",
                "contract_id": "",
                "field_id": "",
                "state": request.get("status"),
                "label": "",
                "reasons": request.get("error_class") or "request_failed",
                "evidence_unique": "",
                "evidence_ambiguous": "",
                "evidence_not_found": "",
                "failure_detail": request.get("error_detail"),
                "request_id": request.get("request_id"),
                "document_id": request.get("document_id"),
                "repair": request.get("repair"),
                "generation_id": request.get("generation_id"),
                "requested_model": request.get("requested_model"),
                "actual_model": request.get("actual_model"),
                "provider": request.get("provider"),
                "input_tokens": request.get("input_tokens"),
                "output_tokens": request.get("output_tokens"),
                "provider_usd": request.get("provider_usd"),
                "debited_usd": request.get("debited_usd"),
                "duration_ms": request.get("duration_ms"),
                "reconciliation_note": request.get("reconciliation_note"),
            }
        )
    for skipped in published.get("skipped_models") or []:
        comparison_rows.append(
            {
                "experiment": skipped["name"],
                "requested_model": skipped["requested_model"],
                "actual_model_ids": "",
                "successful_completions": 0,
                "contracts_scored": 0,
                "note": skipped.get("reason"),
            }
        )
    _write_csv(directory / "model_comparison.csv", comparison_rows)
    _write_csv(directory / "field_metrics.csv", field_rows, FIELD_METRIC_COLUMNS)
    _write_csv(directory / "failures.csv", failure_rows)


def _published_payload(payload: dict) -> dict:
    """Copy the run record and mark an unscored model so zeros are not read as F1."""
    published = json.loads(json.dumps(payload, default=_json_default))
    for experiment in published.get("experiments") or []:
        if experiment.get("name") == "always-no":
            continue
        if experiment.get("contracts_scored", 0) == 0:
            experiment["metrics_note"] = (
                "No completion was scored. Zero counts are an empty accumulator, not a measured score."
            )
            experiment["field_scores"] = []
            experiment["field_failures"] = []
    published["outcome"] = _outcome(published)
    return published


def _outcome(payload: dict) -> dict:
    requests = payload.get("requests") or []
    successes = [item for item in requests if item.get("status") == "success"]
    reported_costs = [item.get("provider_usd") for item in successes if item.get("provider_usd") not in (None, "")]
    payment_failures = [item for item in requests if item.get("error_class") == "payment"]
    return {
        "successful_completions": len(successes),
        "payment_failures": len(payment_failures),
        "models_not_called": [item.get("requested_model") for item in payload.get("skipped_models") or []],
        "provider_expenditure_reported": bool(reported_costs),
        "spent_usd_debited": payload.get("spent_usd"),
        "halted_before_comparison": bool(payment_failures) or bool(payload.get("skipped_models")),
    }


def _comparison_row(experiment: dict) -> dict:
    row = {column: experiment.get(column) for column in COMPARISON_COLUMNS}
    row["experiment"] = experiment.get("name")
    row["evidence_quotes"] = experiment.get("grounding_quotes")
    row["successful_completions"] = experiment.get("completed_documents")
    actual = experiment.get("actual_model_ids") or []
    row["actual_model_ids"] = "|".join(actual) if isinstance(actual, list) else actual
    return row


def write_report(directory: Path, payload: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "report.json").write_text(
        json.dumps(payload, indent=2, default=_json_default) + "\n",
        encoding="utf-8",
    )
    field_rows = []
    for experiment in payload["experiments"]:
        for field in experiment["field_scores"]:
            field_rows.append({"experiment": experiment["name"], **field})
    _write_csv(directory / "fields.csv", field_rows)
    _write_csv(directory / "requests.csv", payload.get("requests") or [])


def score_payload(score: ExperimentScore) -> dict:
    payload = asdict(score)
    payload["field_scores"] = [asdict(item) for item in score.field_scores]
    return payload


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    if not rows:
        header = ",".join(fieldnames) if fieldnames else ""
        path.write_text((header + "\n") if header else "", encoding="utf-8")
        return
    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _json_default(row.get(key)) for key in fieldnames})


def _json_default(value: object) -> object:
    if isinstance(value, Decimal):
        return str(value)
    return value
