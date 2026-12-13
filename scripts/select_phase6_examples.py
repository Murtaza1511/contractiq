"""Curate offline failure examples for the phase 6 prompt drafts.

Reads stored predictions and the phase 5.6 diagnostic tables. It does not
call a model, does not write prompts into the production prompt directory,
and does not change historical predictions or scores.
"""

from __future__ import annotations

import csv
import json
import shutil
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIAG = ROOT / "experiments/model_comparison/82_contracts/evidence_study/deterministic_diagnostics"
OUT = ROOT / "experiments/prompt_improvement/phase_6"
SQLITE = ROOT / "data/processed/dev82/20261212T153129Z-63e81c63/experiments.sqlite"
EXPERIMENT_ID = "20261212T153129Z-63e81c63"
MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)

FIELDS = [
    "experiment_id",
    "document_id",
    "contract_id",
    "field",
    "model",
    "gold_value",
    "stored_prediction",
    "source_text",
    "evidence_state",
    "failure_category",
    "gold_explicitly_in_context",
    "suitable_for_prompt_experiment",
    "other_model_same_failure",
    "selection_note",
]


def main() -> None:
    parties = list(csv.DictReader((DIAG / "party_diagnostics.csv").open(encoding="utf-8")))
    dates = list(csv.DictReader((DIAG / "date_diagnostics.csv").open(encoding="utf-8")))
    evidence = _evidence()
    other = _paired_failures(parties, dates)
    rows: list[dict] = []
    used: set[tuple[str, str, str]] = set()
    rows.extend(_party_examples(parties, evidence, other, used))
    rows.extend(_date_examples(dates, evidence, other, used))
    _require(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    _copy_baseline()
    with (OUT / "failure_examples.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "rows": len(rows),
        "by_category": _counts(rows, "failure_category"),
        "by_suitability": _counts(rows, "suitable_for_prompt_experiment"),
        "by_field": _counts(rows, "field"),
    }
    print(json.dumps(summary, indent=2), flush=True)


def _party_examples(parties, evidence, other, used) -> list[dict]:
    selected = []
    selected += _take(
        parties,
        used,
        lambda row: "aurasystems" in row["contract_id"],
        5,
        "Parties",
        "aura_systems_zanotti_east",
        lambda row: "yes" if row["source_location"] in {"unique", "partial"} else "no",
        "Aura Systems and Zanotti East are on one page in one clause. The stored miss drops entities the parser text locates.",
        evidence,
        other,
    )
    selected += _take(
        parties,
        used,
        lambda row: row["gold_parties"].count(";") >= 1 and "single_party_from_multi" in row["patterns"],
        3,
        "Parties",
        "multi_party_agreement",
        _party_suitable,
        "The prediction keeps one party from a multi-party gold list.",
        evidence,
        other,
    )
    selected += _take(
        parties,
        used,
        lambda row: row["missing_entity"] == "yes" and row["gold_parties"].count(";") >= 1 and row["source_location"] != "ambiguous",
        4,
        "Parties",
        "missing_additional_entity",
        _party_suitable,
        "At least one gold legal name is absent from the prediction, and the name search is not multi-hit.",
        evidence,
        other,
    )
    selected += _take(
        parties,
        used,
        lambda row: row["incorrect_name_boundary"] == "yes" and row["source_location"] != "ambiguous",
        4,
        "Parties",
        "incorrect_name_boundary",
        _party_suitable,
        "The legal-name boundary differs by descriptive text or punctuation.",
        evidence,
        other,
    )
    selected += _take(
        parties,
        used,
        lambda row: "alias_instead_of_legal_name" in row["patterns"] or (
            "quoted_defined_term" in row["parenthetical_class"]
            and "substantive_or_unrecognized" not in row["parenthetical_class"]
            and row["missing_entity"] == "yes"
            and row["source_location"] != "ambiguous"
        ),
        4,
        "Parties",
        "defined_contractual_alias",
        _party_suitable,
        "The gold party string carries a quoted defined alias beside the legal name.",
        evidence,
        other,
    )
    selected += _take(
        parties,
        used,
        lambda row: "substantive_or_unrecognized" in row["parenthetical_class"]
        and row["missing_entity"] == "no"
        and row["incorrect_name_boundary"] == "no"
        and row["alias_confusion"] == "no",
        3,
        "Parties",
        "substantive_parenthetical",
        lambda row: "no",
        "The v2.1 rule stopped on an unrecognized parenthetical. A prompt cannot make that parenthetical match under v2.1.",
        evidence,
        other,
    )
    selected += _take(
        parties,
        used,
        lambda row: "documented_collective_label" in row["parenthetical_class"],
        3,
        "Parties",
        "genuine_collective_label",
        _party_suitable,
        "The parenthetical includes a documented collective label. Extra entities, when present, are a separate extraction miss.",
        evidence,
        other,
    )
    selected += _take(
        parties,
        used,
        lambda row: row["source_location"] == "ambiguous",
        4,
        "Parties",
        "multiple_document_occurrences",
        lambda row: "no",
        "A gold legal name has more than one production-matcher hit. No occurrence is selected, and a prompt must not choose one.",
        evidence,
        other,
    )
    return selected


def _date_examples(dates, evidence, other, used) -> list[dict]:
    selected = []
    agreement = [row for row in dates if row["field_id"] == "Agreement Date"]
    effective = [row for row in dates if row["field_id"] == "Effective Date"]
    selected += _take(
        agreement,
        used,
        lambda row: "signature" in _blob(row),
        2,
        "Agreement Date",
        "signature_related_date",
        _date_suitable,
        "A recorded mention or quote sits near signature wording. The date is not treated as an effective date.",
        evidence,
        other,
    )
    selected += _take(
        agreement,
        used,
        lambda row: "introductory" in row["mention_sections"],
        3,
        "Agreement Date",
        "introductory_agreement_date",
        _date_suitable,
        "The recorded mention is in an introductory paragraph.",
        evidence,
        other,
    )
    selected += _take(
        agreement,
        used,
        lambda row: _written(row) and row["diagnosis"] in {"missed_by_extraction", "explicit_date_marked_inferred"},
        3,
        "Agreement Date",
        "written_month_date",
        lambda row: "yes",
        "The gold date or its equivalent surface uses a written month and is in the parser text.",
        evidence,
        other,
    )
    selected += _take(
        agreement,
        used,
        lambda row: row["diagnosis"] == "missed_by_extraction",
        3,
        "Agreement Date",
        "explicit_date_missed",
        lambda row: "yes",
        "The gold date or an equivalent resolved surface is in the parser text, and the stored prediction is absent.",
        evidence,
        other,
    )
    selected += _take(
        agreement,
        used,
        lambda row: row["diagnosis"] == "ambiguous_gold_date",
        3,
        "Agreement Date",
        "ambiguous_numeric_date",
        lambda row: "no",
        "Both month/day orders are possible. The date reader does not resolve the gold value, and a prompt must not guess an order.",
        evidence,
        other,
    )
    selected += _take(
        agreement,
        used,
        lambda row: row["diagnosis"] in {"incomplete_gold_date", "gold_is_not_a_calendar_date"},
        2,
        "Agreement Date",
        "incomplete_or_uncertain_gold",
        lambda row: "no",
        "The gold annotation is incomplete or not a calendar date. It is not a prompt target.",
        evidence,
        other,
    )
    selected += _take(
        effective,
        used,
        lambda row: ("effective date" in _blob(row) or "effective_date_clause" in row["mention_sections"])
        and row["diagnosis"] in {"missed_by_extraction", "explicit_date_marked_inferred"}
        and row["gold_value"].strip(),
        3,
        "Effective Date",
        "explicit_effective_date_clause",
        lambda row: "yes",
        "Nearby text uses effective-date wording, and the gold date or an equivalent surface is explicit.",
        evidence,
        other,
    )
    selected += _take(
        effective,
        used,
        lambda row: "introductory" in row["mention_sections"],
        3,
        "Effective Date",
        "introductory_paragraph_date",
        _date_suitable,
        "The recorded mention is in an introductory paragraph.",
        evidence,
        other,
    )
    selected += _take(
        effective,
        used,
        lambda row: row["diagnosis"] == "explicit_date_marked_inferred",
        3,
        "Effective Date",
        "inferred_explicit_date",
        lambda row: "yes",
        "The quote contains an explicit date and the model marked the value inferred. The inferred value stays refused as a quotation.",
        evidence,
        other,
    )
    selected += _take(
        effective,
        used,
        lambda row: row["diagnosis"] == "inferred_from_provision",
        2,
        "Effective Date",
        "inferred_from_term",
        lambda row: "yes",
        "The quote states a term and does not contain the date. Abstain. When the gold answer is empty, success is that abstention. Do not derive a date from the term.",
        evidence,
        other,
    )
    selected += _take(
        effective,
        used,
        lambda row: row["diagnosis"] == "missed_by_extraction",
        3,
        "Effective Date",
        "date_present_not_extracted",
        lambda row: "yes",
        "The gold date or an equivalent resolved surface is in the parser text, and the stored prediction is absent.",
        evidence,
        other,
    )
    selected += _take(
        effective,
        used,
        lambda row: row["diagnosis"] == "no_gold_answer",
        2,
        "Effective Date",
        "no_explicit_date",
        lambda row: "control",
        "There is no gold date and the model abstained. A later prompt must keep this abstention.",
        evidence,
        other,
    )
    selected += _take(
        effective,
        used,
        lambda row: row["diagnosis"] in {"truly_absent_from_parser_text", "gold_clause_present_date_surface_absent", "ambiguous_gold_date"},
        3,
        "Effective Date",
        "date_absent_or_uncertain",
        lambda row: "no",
        "The gold value is not an explicit resolved surface in the parser text. Do not derive it.",
        evidence,
        other,
    )
    return selected


def _take(pool, used, predicate, limit, field, category, suitable, note, evidence, other) -> list[dict]:
    chosen = []
    for row in sorted(pool, key=_example_order):
        key = (row["model"], row["contract_id"], field)
        if key in used or not predicate(row):
            continue
        used.add(key)
        chosen.append(_record(row, field, category, suitable(row), note, evidence, other))
        if len(chosen) >= limit:
            break
    if not chosen:
        raise SystemExit(f"no example for {field} / {category}")
    return chosen


def _record(row, field, category, suitable, note, evidence, other) -> dict:
    model = row["model"]
    contract_id = row["contract_id"]
    stored = evidence[(model, contract_id, field)]
    if field == "Parties":
        gold = row["gold_parties"]
        predicted = row["predicted_parties"]
        source = _party_source(row)
        present = "yes" if row["source_location"] in {"unique", "partial", "ambiguous"} else "no"
    else:
        gold = row["gold_value"]
        predicted = row["predicted_value"]
        source = _date_source(row)
        present = _date_present(row["diagnosis"])
    return {
        "experiment_id": EXPERIMENT_ID,
        "document_id": row["document_id"],
        "contract_id": contract_id,
        "field": field,
        "model": model,
        "gold_value": _line(gold, 300),
        "stored_prediction": _line(predicted, 300),
        "source_text": _line(source, 300),
        "evidence_state": stored["evidence_state"],
        "failure_category": category,
        "gold_explicitly_in_context": present,
        "suitable_for_prompt_experiment": suitable,
        "other_model_same_failure": _paired(other, model, contract_id, field, row),
        "selection_note": note,
    }


def _date_source(row) -> str:
    quote = row["evidence_quote"].strip()
    surround = row["surrounding_text"].strip()
    if quote and surround and quote not in surround:
        return f"{quote} || {surround}"
    return quote or surround or "No stored quote or date mention."


def _example_order(row: dict) -> tuple:
    """Prefer explicit, located misses, then a stable document order."""
    preferred = 0
    if "diagnosis" in row and row["diagnosis"] not in {"missed_by_extraction", "explicit_date_marked_inferred"}:
        preferred = 1
    if "source_location" in row and row["source_location"] not in {"unique", "partial"}:
        preferred = 1
    return (preferred, row["contract_id"], row["model"])


def _party_source(row) -> str:
    quotation = row["source_quotation"].strip()
    if quotation:
        return quotation
    if row["source_location"] == "ambiguous":
        return "Multiple matcher hits. No occurrence was selected."
    if row["source_location"] == "not_found":
        return "The production matcher did not locate the gold legal name."
    return "A unique quotation was not stored for every legal name."


def _party_suitable(row) -> str:
    if row["source_location"] in {"unique", "partial"}:
        return "yes"
    return "no"


def _date_suitable(row) -> str:
    if row["diagnosis"] in {"missed_by_extraction", "explicit_date_marked_inferred"}:
        return "yes"
    if row["diagnosis"] == "no_gold_answer":
        return "control"
    return "no"


def _date_present(diagnosis: str) -> str:
    if diagnosis in {"missed_by_extraction", "explicit_date_marked_inferred"}:
        return "yes"
    return "no"


def _written(row) -> bool:
    blob = f"{row['gold_value']} {row['mention_surfaces']}".casefold()
    return any(month in blob for month in MONTHS)


def _blob(row) -> str:
    return f"{row['mention_sections']} {row['surrounding_text']} {row['evidence_quote']}".casefold()


def _evidence() -> dict[tuple[str, str, str], dict]:
    connection = sqlite3.connect(f"file:{SQLITE}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    rows = connection.execute(
        """
        SELECT r.requested_model, d.contract_id, f.field_id, f.state, f.failure_detail, f.evidence_json
        FROM field_results f
        JOIN run_documents d ON d.run_id = f.run_id AND d.document_id = f.document_id
        JOIN runs r ON r.run_id = f.run_id
        WHERE f.field_id IN ('Parties', 'Agreement Date', 'Effective Date')
        """
    ).fetchall()
    connection.close()
    found = {}
    for row in rows:
        model = "luna" if str(row["requested_model"]).endswith("luna-latest") else "terra"
        evidence = json.loads(row["evidence_json"] or "[]")
        existences = " ".join(item.get("existence") or "none" for item in evidence) or "none"
        detail = row["failure_detail"] or ""
        state = row["state"]
        label = f"{state}; evidence {existences}"
        if detail:
            label = f"{label}; {detail}"
        found[(model, row["contract_id"], row["field_id"])] = {"evidence_state": label}
    return found


def _paired_failures(parties, dates) -> dict[tuple[str, str], set[str]]:
    """Models that share a contract-level party miss, or the same date diagnosis."""
    found: dict[tuple[str, str], set[str]] = {}
    for row in parties:
        found.setdefault((row["contract_id"], "Parties"), set()).add(row["model"])
    for row in dates:
        if row["field_id"] not in {"Agreement Date", "Effective Date"}:
            continue
        found.setdefault((row["contract_id"], f"{row['field_id']}|{row['diagnosis']}"), set()).add(row["model"])
    return found


def _paired(index: dict[tuple[str, str], set[str]], model: str, contract_id: str, field: str, row: dict) -> str:
    if field == "Parties":
        models = index.get((contract_id, "Parties"), set())
    else:
        models = index.get((contract_id, f"{field}|{row['diagnosis']}"), set())
    return "yes" if models - {model} else "no"


def _copy_baseline() -> None:
    source = ROOT / "prompts/extraction/v001.md"
    target = OUT / "prompt_v001_baseline.md"
    shutil.copyfile(source, target)


def _require(rows: list[dict]) -> None:
    categories = {row["failure_category"] for row in rows}
    required = {
        "aura_systems_zanotti_east",
        "multi_party_agreement",
        "missing_additional_entity",
        "incorrect_name_boundary",
        "defined_contractual_alias",
        "substantive_parenthetical",
        "genuine_collective_label",
        "multiple_document_occurrences",
        "signature_related_date",
        "introductory_agreement_date",
        "written_month_date",
        "explicit_date_missed",
        "ambiguous_numeric_date",
        "incomplete_or_uncertain_gold",
        "explicit_effective_date_clause",
        "introductory_paragraph_date",
        "inferred_explicit_date",
        "inferred_from_term",
        "date_present_not_extracted",
        "no_explicit_date",
        "date_absent_or_uncertain",
    }
    missing = required - categories
    if missing:
        raise SystemExit(f"missing categories: {sorted(missing)}")


def _counts(rows: list[dict], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row[key]] = counts.get(row[key], 0) + 1
    return dict(sorted(counts.items()))


def _line(text: str, limit: int) -> str:
    collapsed = " ".join((text or "").split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1] + "…"


if __name__ == "__main__":
    main()
