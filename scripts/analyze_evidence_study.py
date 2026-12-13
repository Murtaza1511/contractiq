"""Offline evidence study of the stored 82-contract experiment.

Reads the frozen development manifest, the development gold, the stored
predictions, and a fresh parse of the same PDFs. It does not call a model,
does not write predictions, and does not change the parser, the evidence
verifier, or any scorer.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pdfplumber

from contractiq.catalog.fields import ACTIVE_FIELD_IDS, load_catalog
from contractiq.evaluation.context_recall import context_recall
from contractiq.evaluation.dev_gold import load_development_gold
from contractiq.evaluation.evidence_study import (
    contained,
    classify_missing_span,
    date_inference_reading,
    describe_party_mismatch,
    equivalent_date_surfaces,
    page_region,
    repetition_cause,
)
from contractiq.evaluation.normalization import DATE_FIELDS, calibrated_label
from contractiq.evaluation.normalization_v21 import compare_values_v21
from contractiq.extraction.context import FullDocumentContext
from contractiq.identity import normalize_contract_id
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.parsing.textnorm import prepare_strategies
from contractiq.validation.evidence import verify_quote

EXPERIMENT_ID = "20261212T153129Z-63e81c63"
BATCH = ROOT / "data" / "processed" / "dev82" / EXPERIMENT_ID / "experiments.sqlite"
MANIFEST = ROOT / "data" / "manifests" / "dev_split.json"
PDF_ROOT = ROOT / "data" / "raw" / "cuad" / "dev_pdfs"
CUAD = ROOT / "data" / "raw" / "cuad"
OUT = ROOT / "experiments" / "model_comparison" / "82_contracts" / "evidence_study"
DOC = ROOT / "docs" / "EVIDENCE_FAILURE_ANALYSIS.md"
METRICS = ROOT / "experiments" / "model_comparison" / "82_contracts" / "document_metrics.csv"
TOKEN_BUDGET = 180000
EXPECTED = {
    "luna": (446, 164, 224),
    "terra": (435, 144, 235),
}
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
)


def main() -> None:
    before = _hashes()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    contract_ids = [entry["contract_id"] for entry in manifest["dev"]]
    if len(contract_ids) != 82 or len(set(contract_ids)) != 82:
        raise SystemExit("frozen manifest is not the 82-contract development list")
    catalog = load_catalog()
    gold = _gold(contract_ids, manifest)
    predictions = _predictions()
    stored_recall = _stored_recall()
    documents = _parse(contract_ids)
    _check_recall(documents, gold, stored_recall)
    counts = _score(predictions, gold, catalog)
    for name, expected in EXPECTED.items():
        if counts[name] != expected:
            raise SystemExit(f"{name} v2.1 recount {counts[name]} != {expected}")
    coverage_rows, coverage_stage = _coverage(documents, gold, predictions)
    _second_extractor(coverage_rows, documents)
    title_rows = _titles(documents, predictions, gold)
    party_rows = _parties(documents, predictions, gold)
    date_rows = _dates(documents, predictions, gold)
    if sum(1 for row in date_rows if row["row_kind"] == "inferred") != 47:
        raise SystemExit("inferred-value count is not the stored 47")
    taxonomy = _taxonomy(coverage_rows, coverage_stage, title_rows, party_rows, date_rows)
    value_rows = _value_misses(predictions, gold, documents, catalog)
    field_rows = _field_summary(value_rows, coverage_rows, title_rows, party_rows, date_rows)
    document_rows = _document_summary(documents, gold, coverage_rows, party_rows, date_rows, value_rows)
    OUT.mkdir(parents=True, exist_ok=True)
    _write_csv(OUT / "coverage_failures.csv", coverage_rows)
    _write_csv(OUT / "document_name_ambiguities.csv", title_rows)
    _write_csv(OUT / "party_failures.csv", party_rows)
    _write_csv(OUT / "date_failures.csv", date_rows)
    _write_csv(OUT / "failure_taxonomy.csv", taxonomy)
    _write_csv(OUT / "field_failure_summary.csv", field_rows)
    _write_csv(OUT / "document_failure_summary.csv", document_rows)
    report = _report(
        manifest,
        before,
        documents,
        coverage_rows,
        title_rows,
        party_rows,
        date_rows,
        taxonomy,
        field_rows,
        document_rows,
        value_rows,
    )
    (OUT / "evidence_study_report.md").write_text(report, encoding="utf-8")
    DOC.write_text(report, encoding="utf-8")
    after = _hashes()
    if before != after:
        raise SystemExit("historical artifact hash changed during the evidence study")
    print(f"wrote {OUT}", flush=True)
    print(f"coverage rows {len(coverage_rows)} title rows {len(title_rows)} party rows {len(party_rows)} date rows {len(date_rows)}", flush=True)


def _hashes() -> dict[str, str]:
    found = {}
    for relative in HISTORICAL:
        path = ROOT / relative
        if not path.is_file():
            raise SystemExit(f"missing historical file {relative}")
        found[relative] = hashlib.sha1(path.read_bytes()).hexdigest()
    if not BATCH.is_file():
        raise SystemExit("experiment sqlite is missing")
    found[str(BATCH.relative_to(ROOT))] = hashlib.sha1(BATCH.read_bytes()).hexdigest()
    return found


def _gold(contract_ids: list[str], manifest: dict) -> dict:
    dev_ids = {entry["contract_id"] for entry in manifest["dev"]}
    loaded = load_development_gold(
        CUAD / "master_clauses.csv",
        CUAD / "train_separate_questions.json",
        contract_ids,
        dev_ids,
    )
    catalog = load_catalog()
    by_contract = {}
    for item in loaded:
        answers = {}
        for spec in catalog.active_fields:
            csv_field = item.csv_document.fields[spec.field_id]
            answers[spec.field_id] = {
                "task": spec.task.value,
                "answer": csv_field.answer,
                "spans": [span.text for span in csv_field.spans],
                "train_spans": item.train_spans.get(spec.field_id, []),
            }
        by_contract[item.contract_id] = answers
    return by_contract


def _predictions() -> dict:
    connection = sqlite3.connect(f"file:{BATCH}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    rows = connection.execute(
        """
        SELECT r.requested_model, d.contract_id, d.document_id, d.context_strategy,
               f.field_id, f.state, f.value_json, f.failure_detail, f.evidence_json
        FROM field_results f
        JOIN run_documents d ON d.run_id = f.run_id AND d.document_id = f.document_id
        JOIN runs r ON r.run_id = f.run_id
        """
    ).fetchall()
    connection.close()
    grouped: dict[tuple[str, str], dict] = {}
    for row in rows:
        name = "luna" if row["requested_model"].endswith("luna-latest") else "terra"
        key = (name, row["contract_id"])
        slot = grouped.setdefault(
            key,
            {
                "model": name,
                "contract_id": row["contract_id"],
                "document_id": row["document_id"],
                "context_strategy": row["context_strategy"],
                "fields": {},
            },
        )
        value = json.loads(row["value_json"]) if row["value_json"] is not None else None
        slot["fields"][row["field_id"]] = {
            "state": row["state"],
            "value": None if row["state"] == "absent" else value,
            "failure_detail": row["failure_detail"] or "",
            "evidence": json.loads(row["evidence_json"] or "[]"),
        }
    return grouped


def _stored_recall() -> dict[str, float]:
    found = {}
    with METRICS.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["model"] != "luna":
                continue
            found[row["contract_id"]] = float(row["context_recall"])
    return found


def _parse(contract_ids: list[str]) -> dict:
    paths = {
        normalize_contract_id(path.name): path
        for path in PDF_ROOT.iterdir()
        if path.suffix.lower() == ".pdf"
    }
    parser = PdfiumParser()
    context = FullDocumentContext()
    documents = {}
    for contract_id in contract_ids:
        path = paths.get(contract_id)
        if path is None:
            raise SystemExit(f"no development PDF for {contract_id}")
        parsed = parser.parse(path)
        bundle = context.build(parsed, [], TOKEN_BUDGET)
        if not bundle.fits or not bundle.windows:
            raise SystemExit(f"{contract_id} does not fit the stored full-document budget")
        documents[contract_id] = {
            "parsed": parsed,
            "shown": bundle.windows[0].shown_text,
            "prepared": prepare_strategies(parsed.text),
            "path": path,
        }
    return documents


def _check_recall(documents: dict, gold: dict, stored: dict[str, float]) -> None:
    for contract_id, item in documents.items():
        spans = [span for answer in gold[contract_id].values() for span in answer["train_spans"]]
        measured = context_recall(spans, item["shown"]).recall
        if measured is None or abs(measured - stored[contract_id]) > 1e-12:
            raise SystemExit(f"reparsed context recall for {contract_id} does not match the stored metric")


def _score(predictions: dict, gold: dict, catalog) -> dict[str, tuple[int, int, int]]:
    totals = {}
    for name in ("luna", "terra"):
        tp = fp = fn = 0
        for contract_id, answers in gold.items():
            fields = predictions[(name, contract_id)]["fields"]
            for spec in catalog.active_fields:
                label = _label(spec.field_id, answers[spec.field_id], fields[spec.field_id])
                if label == "tp":
                    tp += 1
                elif label == "fp":
                    fp += 1
                elif label == "fn":
                    fn += 1
                elif label == "fp_fn":
                    fp += 1
                    fn += 1
        totals[name] = (tp, fp, fn)
    return totals


def _label(field_id: str, answer: dict, field: dict) -> str:
    missing = answer["task"] == "normalized_value" and bool(answer["spans"]) and not (answer["answer"] or "").strip()
    positive = False if missing else _positive(answer)
    predicted = field["value"]
    comparison = None
    if predicted is not None and (answer["answer"] or "").strip():
        comparison = compare_values_v21(field_id, predicted, answer["answer"])
    return calibrated_label(
        task=answer["task"],
        gold_positive=positive,
        gold_answer_missing=missing,
        predicted=predicted,
        comparison=comparison,
    )


def _positive(answer: dict) -> bool:
    if answer["task"] == "clause_presence":
        return any(span.strip() for span in answer["spans"])
    return bool((answer["answer"] or "").strip())


def _coverage(documents: dict, gold: dict, predictions: dict) -> tuple[list[dict], dict]:
    rows = []
    stages = {}
    for contract_id, item in documents.items():
        document_id = predictions[("luna", contract_id)]["document_id"]
        parsed = item["parsed"]
        for field_id, answer in gold[contract_id].items():
            for span in answer["train_spans"]:
                label = classify_missing_span(span, item["shown"], parsed.text, item["prepared"])
                if label is None:
                    continue
                page = ""
                if label.page_hint_offset is not None:
                    found = parsed.page_for_document_offset(label.page_hint_offset)
                    page = "" if found is None else str(found.number)
                stage = _coverage_stage(label)
                row = {
                    "experiment_id": EXPERIMENT_ID,
                    "contract_id": contract_id,
                    "document_id": document_id,
                    "field_id": field_id,
                    "gold_span": " ".join(span.split()),
                    "category": label.category,
                    "evidence_matcher_locates": str(label.evidence_matcher_locates).lower(),
                    "recovery_strategy": label.recovery_strategy,
                    "page_number": page,
                    "parser_comparison": label.parser_comparison,
                    "token_hit_rate": "" if label.token_hit_rate is None else f"{label.token_hit_rate:.4f}",
                    "second_extractor": "not_checked",
                    "unresolved_pair": "",
                    "note": label.note,
                }
                rows.append(row)
                stages[id(row)] = stage
    return rows, stages


def _coverage_stage(label) -> str:
    if label.category == "shown_context_splits_parser_span":
        return "context_coverage"
    if label.category == "text_altered_by_encoding_or_typography":
        return "pdf_parsing"
    if label.category == "text_present_not_located_by_evidence_matcher":
        return "evidence_occurrence"
    if label.category == "gold_annotation_different_representation":
        return "evaluation_limitation"
    return "unknown"


def _second_extractor(rows: list[dict], documents: dict) -> None:
    needed = {row["contract_id"] for row in rows if row["category"] == "unclassified"}
    texts = {}
    for contract_id in sorted(needed):
        pages = []
        with pdfplumber.open(documents[contract_id]["path"]) as pdf:
            for page in pdf.pages:
                pages.append(page.extract_text() or "")
        texts[contract_id] = "\n".join(pages)
    for row in rows:
        if row["category"] != "unclassified":
            continue
        if contained(row["gold_span"], texts[row["contract_id"]]):
            row["second_extractor"] = "pdfplumber_contains_span"
            row["unresolved_pair"] = "production_parser_missed_text_other_extractor_found"
            row["note"] = (
                row["note"]
                + " pdfplumber's text contains the whitespace-collapsed span and the production parser text does not. The page image was not inspected."
            )
        else:
            row["second_extractor"] = "pdfplumber_misses_span"
            if row["token_hit_rate"] and float(row["token_hit_rate"]) < 0.2:
                row["unresolved_pair"] = "absent_from_pdf_or_visual_only"


def _titles(documents: dict, predictions: dict, gold: dict) -> list[dict]:
    rows = []
    for (name, contract_id), slot in sorted(predictions.items()):
        field = slot["fields"]["Document Name"]
        answer = gold[contract_id]["Document Name"]
        answer = {**answer, "field_id": "Document Name"}
        label = _label("Document Name", answer, field)
        for evidence in field["evidence"]:
            if evidence.get("existence") != "ambiguous":
                continue
            quote = evidence.get("quote") or ""
            hits = _ambiguous_hits(documents[contract_id]["parsed"], quote)
            regions = []
            pages = []
            for start, end in hits:
                page = documents[contract_id]["parsed"].page_for_document_offset(start)
                if page is None:
                    regions.append("undetermined")
                    continue
                pages.append(str(page.number))
                regions.append(page_region(page.text, start - page.document_char_start, end - page.document_char_start))
            gold_title = answer["answer"] or ""
            stage = "evidence_uniqueness"
            if gold_title and not contained(gold_title, documents[contract_id]["shown"]):
                stage = "pdf_parsing"
            rows.append(
                {
                    "experiment_id": EXPERIMENT_ID,
                    "contract_id": contract_id,
                    "document_id": slot["document_id"],
                    "model": name,
                    "predicted_title": _show(field["value"]),
                    "gold_title": gold_title,
                    "v21_label": label,
                    "quote": quote,
                    "match_count": evidence.get("match_count", ""),
                    "occurrence_pages": " ".join(pages),
                    "occurrence_regions": " ".join(regions),
                    "likely_cause": repetition_cause(regions),
                    "exact_matched_text": quote,
                    "earliest_stage": stage,
                    "note": "Page numbers are recomputed for description. They are not stored evidence offsets.",
                }
            )
    return rows


def _ambiguous_hits(parsed, quote: str) -> list[tuple[int, int]]:
    checked = verify_quote(parsed, quote, lexical=False)
    if checked.existence.value != "ambiguous":
        return []
    from contractiq.parsing.textnorm import PRODUCTION_EVIDENCE_STEPS, WHITESPACE_EVIDENCE_STEPS, search_occurrences

    for steps in ((), WHITESPACE_EVIDENCE_STEPS, PRODUCTION_EVIDENCE_STEPS):
        hits = search_occurrences(parsed.text, quote, steps)
        if len(hits) > 1:
            return hits
    return []


def _parties(documents: dict, predictions: dict, gold: dict) -> list[dict]:
    rows = []
    for (name, contract_id), slot in sorted(predictions.items()):
        field = slot["fields"]["Parties"]
        answer = {**gold[contract_id]["Parties"], "field_id": "Parties"}
        label = _label("Parties", answer, field)
        if label not in {"fp", "fn", "fp_fn"}:
            continue
        described = describe_party_mismatch(answer["answer"], field["value"])
        shown = documents[contract_id]["shown"].casefold()
        visible = [party for party in described["gold_legal_names"] if contained(party, shown)]
        answer_visible = bool(answer["answer"]) and contained(answer["answer"].casefold(), shown)
        names_visible = bool(visible) or answer_visible
        if described["rule"] == "unresolved_parenthetical" and not described["missing_parties"] and not described["extra_parties"]:
            kind = "normalization"
            stage = "evaluation_limitation"
        elif not names_visible:
            kind = "evidence"
            stage = "unknown"
        else:
            kind = "value_extraction"
            stage = "model_extraction"
        rows.append(
            {
                "experiment_id": EXPERIMENT_ID,
                "contract_id": contract_id,
                "document_id": slot["document_id"],
                "model": name,
                "v21_label": label,
                "comparison_rule": described["rule"],
                "comparison_equivalence": described["equivalence"],
                "gold_parties": answer["answer"] or "",
                "predicted_parties": _show(field["value"]),
                "gold_legal_names": " | ".join(described["gold_legal_names"]),
                "predicted_legal_names": " | ".join(described["predicted_legal_names"]),
                "gold_defined_terms": " | ".join(described["gold_defined_terms"]),
                "predicted_defined_terms": " | ".join(described["predicted_defined_terms"]),
                "missing_parties": " | ".join(described["missing_parties"]),
                "extra_parties": " | ".join(described["extra_parties"]),
                "parentheticals": " | ".join(described["parentheticals"]),
                "patterns": " | ".join(described["patterns"]),
                "gold_names_in_parser": " | ".join(visible),
                "failure_kind": kind,
                "earliest_stage": stage,
                "note": described["reason"],
            }
        )
    return rows


def _dates(documents: dict, predictions: dict, gold: dict) -> list[dict]:
    rows = []
    for (name, contract_id), slot in sorted(predictions.items()):
        other_dates = {}
        for field_id in DATE_FIELDS:
            answer = gold[contract_id][field_id]["answer"] or ""
            if answer.strip():
                other_dates[field_id] = answer
        for field_id, field in slot["fields"].items():
            inferred = field["failure_detail"] == "model marked the value as inferred rather than directly quoted"
            absent_date = field["state"] == "absent" and field_id in DATE_FIELDS
            if not inferred and not absent_date:
                continue
            answer = gold[contract_id][field_id]
            parser_text = documents[contract_id]["parsed"].text
            shown = documents[contract_id]["shown"]
            quotes = [item.get("quote") or "" for item in field["evidence"]]
            existences = [item.get("existence") or "" for item in field["evidence"]]
            quote_text = " \n ".join(quotes)
            predicted = "" if field["value"] is None else _show(field["value"])
            surfaces = equivalent_date_surfaces(predicted, parser_text) if predicted else []
            gold_surfaces = equivalent_date_surfaces(answer["answer"] or "", parser_text) if (answer["answer"] or "").strip() else []
            matcher_disagrees = _matcher_disagrees(documents[contract_id]["parsed"], field["evidence"])
            matches_other = _matches_other_gold(predicted, field_id, other_dates)
            reading = date_inference_reading(
                field_id=field_id,
                predicted=predicted or None,
                quote=quote_text,
                parser_text=parser_text,
            )
            gold_visible = _gold_text_visible(answer, shown)
            if gold_visible:
                stage = "model_extraction"
            elif any(item.get("existence") == "missing" for item in field["evidence"]) and matcher_disagrees == "yes":
                stage = "evidence_occurrence"
            else:
                stage = "unknown"
            rows.append(
                {
                    "experiment_id": EXPERIMENT_ID,
                    "contract_id": contract_id,
                    "document_id": slot["document_id"],
                    "model": name,
                    "field_id": field_id,
                    "row_kind": "inferred" if inferred else "absent_date",
                    "state": field["state"],
                    "predicted_value": predicted,
                    "gold_value": answer["answer"] or "",
                    "evidence_existence": " ".join(existences),
                    "evidence_quote": " ".join(quote_text.split())[:240],
                    "predicted_in_parser": str(bool(predicted) and contained(predicted, parser_text)).lower(),
                    "equivalent_surfaces": " | ".join(surfaces),
                    "gold_in_parser": str(gold_visible).lower(),
                    "gold_equivalent_surfaces": " | ".join(gold_surfaces),
                    "matches_other_gold_date": matches_other,
                    "inference_reading": reading,
                    "matcher_disagrees": matcher_disagrees,
                    "earliest_stage": stage,
                    "note": "An inferred value stays refused. Equivalent surfaces use the existing date reader and do not accept the value.",
                }
            )
    return rows


def _gold_text_visible(answer: dict, shown: str) -> bool:
    if answer["task"] == "clause_presence":
        return any(contained(span, shown) for span in answer["train_spans"] if span.strip())
    if (answer["answer"] or "").strip() and contained(answer["answer"], shown):
        return True
    return any(contained(span, shown) for span in answer["train_spans"] if span.strip())


def _matches_other_gold(predicted: str, field_id: str, other_dates: dict[str, str]) -> str:
    if field_id not in DATE_FIELDS or not predicted:
        return ""
    from contractiq.evaluation.normalization import DateStatus, read_date

    reading = read_date(predicted)
    if reading.status is not DateStatus.RESOLVED or reading.canonical is None:
        return ""
    matched = []
    for other_field, value in other_dates.items():
        if other_field == field_id:
            continue
        other = read_date(value)
        if other.status is DateStatus.RESOLVED and other.canonical == reading.canonical:
            matched.append(other_field)
    return " | ".join(matched)


def _matcher_disagrees(parsed, evidence: list[dict]) -> str:
    disagrees = False
    for item in evidence:
        quote = item.get("quote") or ""
        if not quote.strip():
            continue
        fresh = verify_quote(parsed, quote, lexical=False)
        if item.get("existence") == "missing" and fresh.existence.value != "missing":
            disagrees = True
    return "yes" if disagrees else "no"


def _taxonomy(coverage_rows, coverage_stage, title_rows, party_rows, date_rows) -> list[dict]:
    rows = []
    for row in coverage_rows:
        stage = coverage_stage[id(row)]
        if row["second_extractor"] == "pdfplumber_contains_span":
            stage = "pdf_parsing"
        rows.append(_tax_row("coverage", row["contract_id"], "", row["field_id"], stage, row["category"], row["note"]))
    for row in title_rows:
        rows.append(_tax_row("document_name", row["contract_id"], row["model"], "Document Name", row["earliest_stage"], row["likely_cause"], row["note"]))
    for row in party_rows:
        rows.append(_tax_row("parties", row["contract_id"], row["model"], "Parties", row["earliest_stage"], row["patterns"], row["note"]))
    for row in date_rows:
        rows.append(_tax_row("dates", row["contract_id"], row["model"], row["field_id"], row["earliest_stage"], row["row_kind"], row["inference_reading"]))
    return rows


def _tax_row(source: str, contract_id: str, model: str, field_id: str, stage: str, category: str, note: str) -> dict:
    return {
        "experiment_id": EXPERIMENT_ID,
        "source": source,
        "contract_id": contract_id,
        "model": model,
        "field_id": field_id,
        "earliest_stage": stage,
        "category": category,
        "note": note,
    }


def _value_misses(predictions, gold, documents, catalog) -> list[dict]:
    rows = []
    for (name, contract_id), slot in predictions.items():
        shown = documents[contract_id]["shown"]
        for spec in catalog.active_fields:
            answer = {**gold[contract_id][spec.field_id], "field_id": spec.field_id}
            field = slot["fields"][spec.field_id]
            label = _label(spec.field_id, answer, field)
            if label not in {"fn", "fp_fn"}:
                continue
            visible = _gold_text_visible(answer, shown)
            rows.append(
                {
                    "model": name,
                    "contract_id": contract_id,
                    "field_id": spec.field_id,
                    "label": label,
                    "gold_text_in_shown_context": "yes" if visible else "no",
                }
            )
    return rows


def _field_summary(value_rows, coverage_rows, title_rows, party_rows, date_rows) -> list[dict]:
    rows = []
    for model in ("luna", "terra"):
        for field_id in ACTIVE_FIELD_IDS:
            misses = [row for row in value_rows if row["model"] == model and row["field_id"] == field_id]
            rows.append(
                {
                    "experiment_id": EXPERIMENT_ID,
                    "model": model,
                    "field_id": field_id,
                    "value_misses": len(misses),
                    "misses_with_gold_text_in_shown_context": sum(row["gold_text_in_shown_context"] == "yes" for row in misses),
                    "misses_without_gold_text_in_shown_context": sum(row["gold_text_in_shown_context"] == "no" for row in misses),
                    "missing_gold_spans": sum(row["field_id"] == field_id for row in coverage_rows),
                    "ambiguous_document_name_quotes": sum(row["model"] == model for row in title_rows) if field_id == "Document Name" else 0,
                    "party_failures": sum(row["model"] == model for row in party_rows) if field_id == "Parties" else 0,
                    "inferred_rows": sum(row["model"] == model and row["field_id"] == field_id and row["row_kind"] == "inferred" for row in date_rows),
                    "absent_date_rows": sum(row["model"] == model and row["field_id"] == field_id and row["row_kind"] == "absent_date" for row in date_rows),
                }
            )
    return rows


def _document_summary(documents, gold, coverage_rows, party_rows, date_rows, value_rows) -> list[dict]:
    rows = []
    for contract_id, item in documents.items():
        spans = [row for row in coverage_rows if row["contract_id"] == contract_id]
        categories = Counter(row["category"] for row in spans)
        dominant = categories.most_common(1)[0][0] if categories else ""
        train_spans = [span for answer in gold[contract_id].values() for span in answer["train_spans"]]
        measured = context_recall(train_spans, item["shown"]).recall
        rows.append(
            {
                "experiment_id": EXPERIMENT_ID,
                "contract_id": contract_id,
                "context_recall": "" if measured is None else f"{measured:.6f}",
                "missing_spans": len(spans),
                "dominant_coverage_category": dominant,
                "party_failures": sum(row["contract_id"] == contract_id for row in party_rows),
                "date_rows": sum(row["contract_id"] == contract_id for row in date_rows),
                "luna_value_misses": sum(row["contract_id"] == contract_id and row["model"] == "luna" for row in value_rows),
                "terra_value_misses": sum(row["contract_id"] == contract_id and row["model"] == "terra" for row in value_rows),
            }
        )
    return rows


def _show(value) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return "; ".join(str(item) for item in value)
    return str(value)


def _write_csv(path: Path, rows: list[dict]) -> None:
    fields = list(rows[0]) if rows else ["experiment_id"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _report(manifest, hashes, documents, coverage_rows, title_rows, party_rows, date_rows, taxonomy, field_rows, document_rows, value_rows) -> str:
    span_total = sum(
        1
        for item in documents.values()
        for _ in []
    )
    del span_total
    categories = Counter(row["category"] for row in coverage_rows)
    by_field = Counter(row["field_id"] for row in coverage_rows)
    by_doc = Counter(row["contract_id"] for row in coverage_rows)
    stages = Counter(row["earliest_stage"] for row in taxonomy)
    value_visible = sum(row["gold_text_in_shown_context"] == "yes" for row in value_rows)
    value_hidden = sum(row["gold_text_in_shown_context"] == "no" for row in value_rows)
    party_patterns = Counter()
    for row in party_rows:
        for pattern in row["patterns"].split(" | "):
            if pattern:
                party_patterns[pattern] += 1
    title_causes = Counter(row["likely_cause"] for row in title_rows)
    inference = Counter((row["model"], row["field_id"], row["inference_reading"]) for row in date_rows if row["row_kind"] == "inferred")
    absent = Counter((row["model"], row["field_id"]) for row in date_rows if row["row_kind"] == "absent_date")
    second = Counter(row["second_extractor"] for row in coverage_rows)
    unresolved = Counter(row["unresolved_pair"] for row in coverage_rows if row["unresolved_pair"])
    examples = _examples(coverage_rows)
    field_lines = _field_lines(field_rows)
    thin_docs = sorted(by_doc.items(), key=lambda item: (-item[1], item[0]))[:8]
    full_docs = sum(1 for count in by_doc.values() if count == 0)
    # documents with zero missing spans: those not in by_doc
    full_docs = len(documents) - len(by_doc)
    lines = [
        "# Evidence failure analysis",
        "",
        f"Experiment `{EXPERIMENT_ID}`. Dataset manifest `{manifest['dataset_version']}`, algorithm `{manifest['algorithm']}`, seed `{manifest['seed']}`.",
        "",
        "This study reads stored predictions and reparses the same 82 PDFs with pypdfium2. It does not call a model and does not change prompt v001, the context strategy, the parser, the evidence verifier, or the v1, v2, or v2.1 scorers. Semantic support is not judged.",
        "",
        "## Methodology",
        "",
        "Context recall is recomputed on the full-document shown text, including the `[page N]` markers the context builder inserts. A gold span is missing when its whitespace-collapsed form is absent from that shown text. The recomputed per-document recall matches `document_metrics.csv`. The production evidence matcher is then run on the parser text, which joins pages with a form feed and does not insert page markers. A second text extractor, pdfplumber, is used only as a read-only check on spans that stay unclassified. It does not replace the production parse.",
        "",
        "v2.1 labels are recomputed from the stored values. Luna is 446/164/224 and Terra is 435/144/235, matching the published experiment. Party descriptions use `compare_values_v21` and do not add equivalences. Date surfaces use `read_date`. An ambiguous numeric date is not treated as a calendar date. Inferred values stay refused.",
        "",
        "Historical artifact SHA-1 values were recorded before the study wrote this directory and checked again after the write.",
        "",
        "## Failure categories",
        "",
        "1. `text_absent_from_pdf`. The words are not on the page. Not assigned. The page image was not inspected.",
        "2. `text_present_visually_absent_from_extract`. The words are visible and missing from the text extract. Not assigned. No page was rendered.",
        "3. `text_altered_by_encoding_or_typography`. A named transform locates the span in the parser text after whitespace collapse misses it.",
        "4. `text_present_not_located_by_evidence_matcher`. The words are in the parser text and the production evidence search does not return the span.",
        "5. `gold_annotation_different_representation`. The gold string contains `<omitted>`, or its letters and digits occur contiguously while the gold characters differ.",
        "6. `unclassified`. The checks above do not support a cause. Low token overlap stays here, including the unresolved pair between categories 1 and 2.",
        "",
        "`shown_context_splits_parser_span` is recorded when the parser text contains the span and the shown context splits it with a page marker. That cause is supported, and it is not forced into categories 1 through 6.",
        "",
        "The cross-stage taxonomy is source/document availability, PDF parsing, context coverage, model extraction, value normalization, evidence occurrence, evidence uniqueness, evidence support, evaluation limitation, and unknown. Evidence support is not assigned. The earliest stage with a positive check is the one recorded.",
        "",
        "## Counts",
        "",
        f"Documents: {len(documents)}. Documents whose shown text contains every active-field gold span: {full_docs}. Missing gold spans: {len(coverage_rows)}.",
        "",
        "Missing spans by category:",
        "",
        _count_table(categories),
        "",
        (
            f"{categories['text_altered_by_encoding_or_typography']} of the {len(coverage_rows)} missing spans "
            "are located by the production evidence matcher. Whitespace-only context recall misses them because "
            "the gold span uses a different quote, dash, or compatibility character. Those spans are in the parser text."
        ),
        "",
        "Second extractor on unclassified spans:",
        "",
        _count_table(second),
        "",
        "Unresolved pairs:",
        "",
        _count_table(unresolved),
        "",
        "Missing spans by field:",
        "",
        _count_table(by_field),
        "",
        "Documents with the most missing spans:",
        "",
        _count_table(dict(thin_docs)),
        "",
        f"Ambiguous document-name quotes: {len(title_rows)}.",
        "",
        _count_table(title_causes),
        "",
        f"Party v2.1 false positives and false negatives: {len(party_rows)}. Pattern counts overlap on the same row.",
        "",
        _count_table(party_patterns),
        "",
        (
            f"Inferred values: {sum(1 for row in date_rows if row['row_kind'] == 'inferred')}. "
            f"Absent date predictions: {sum(1 for row in date_rows if row['row_kind'] == 'absent_date')}. "
            f"Of the absent dates, {sum(1 for row in date_rows if row['row_kind'] == 'absent_date' and not row['gold_value'].strip())} "
            f"have an empty gold answer, and {sum(1 for row in date_rows if row['row_kind'] == 'absent_date' and row['gold_value'].strip())} "
            "have a gold value."
        ),
        "",
        "Inferred readings:",
        "",
        _count_table({" | ".join(key): count for key, count in sorted(inference.items())}),
        "",
        "Absent dates:",
        "",
        _count_table({" | ".join(key): count for key, count in sorted(absent.items())}),
        "",
        "Taxonomy stages across investigated rows:",
        "",
        _count_table(stages),
        "",
        f"v2.1 value misses (false negatives, counting a wrong value once): {len(value_rows)}. Gold answer or gold span present in the shown context: {value_visible}. Absent from the shown context: {value_hidden}.",
        "",
        "Every document fit the 180,000-token full-document budget on the reparse, so none of these misses is a truncated context window.",
        "",
        "## Field patterns",
        "",
        field_lines,
        "",
        "## Document patterns",
        "",
        f"{full_docs} documents have no missing active-field gold span. The remaining {len(by_doc)} documents carry {len(coverage_rows)} missing spans. The eight documents with the most missing spans are listed above. Party failures and date rows are spread across the set; the per-document counts are in `document_failure_summary.csv`.",
        "",
        "## Representative examples",
        "",
        examples,
        "",
        "## Uncertain and unclassified cases",
        "",
        "Categories 1 and 2 have no assignments because no page was rendered. This run has one unclassified span, and pdfplumber's text contains it while the production parser text does not. No span was left in the unresolved pair between a missing PDF text layer and a visual-only span. The method would have left a low token-overlap span there rather than calling it a parser failure.",
        "",
        "A parenthetical v2.1 preserves is an evaluation limitation. This study does not score it as a match. An ambiguous month/day date is not resolved. Semantic support remains `not_evaluated`.",
        "",
        "## Limitations",
        "",
        "The page image was not rendered and OCR was not run. pdfplumber is a second text extractor, not a visual reader. Token overlap can false-trigger on common legal words. The alphanumeric check requires 12 letters or digits, so short gold forms are not classified that way. Page regions for titles use a margin of the page text; a short page can put real body text in that margin. Cross-page title occurrences are described, not chosen. Historical hashes:",
        "",
        _hash_block(hashes),
        "",
        "## Recommendation",
        "",
        _recommendation(value_rows, value_visible, value_hidden, coverage_rows, party_rows, date_rows, field_rows),
        "",
    ]
    return "\n".join(lines)


def _examples(rows: list[dict]) -> str:
    chosen = []
    seen = set()
    for row in rows:
        if row["category"] in seen:
            continue
        seen.add(row["category"])
        chosen.append(row)
        if len(chosen) == 6:
            break
    if not chosen:
        return "No missing spans."
    lines = []
    for row in chosen:
        lines.append(
            f"- `{row['category']}` on `{row['contract_id']}`, field {row['field_id']}, page {row['page_number'] or 'unknown'}. "
            f"Gold: {row['gold_span'][:180]}. Parser comparison: {row['parser_comparison'][:180] or '(none)'}. {row['note'][:280]}"
        )
    return "\n".join(lines)


def _field_lines(field_rows: list[dict]) -> str:
    lines = [
        "| Field | Luna misses | Luna gold text shown | Luna gold text absent | Terra misses | Terra gold text shown | Terra gold text absent | Missing spans |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    by_field = {}
    for row in field_rows:
        by_field.setdefault(row["field_id"], {})[row["model"]] = row
    for field_id in ACTIVE_FIELD_IDS:
        luna = by_field[field_id]["luna"]
        terra = by_field[field_id]["terra"]
        lines.append(
            f"| {field_id} | {luna['value_misses']} | {luna['misses_with_gold_text_in_shown_context']} | "
            f"{luna['misses_without_gold_text_in_shown_context']} | {terra['value_misses']} | "
            f"{terra['misses_with_gold_text_in_shown_context']} | {terra['misses_without_gold_text_in_shown_context']} | "
            f"{luna['missing_gold_spans']} |"
        )
    return "\n".join(lines)


def _recommendation(value_rows, visible, hidden, coverage_rows, party_rows, date_rows, field_rows) -> str:
    ranked = []
    for field_id in ACTIVE_FIELD_IDS:
        misses = sum(row["field_id"] == field_id for row in value_rows)
        shown = sum(row["field_id"] == field_id and row["gold_text_in_shown_context"] == "yes" for row in value_rows)
        ranked.append((shown, misses, field_id))
    ranked.sort(reverse=True)
    top = ", ".join(f"{field_id} ({shown} misses with gold text in the shown context, {misses} misses total)" for shown, misses, field_id in ranked[:4])
    parser_delta = sum(row["second_extractor"] == "pdfplumber_contains_span" for row in coverage_rows)
    altered = sum(row["category"] == "text_altered_by_encoding_or_typography" for row in coverage_rows)
    split = sum(row["category"] == "shown_context_splits_parser_span" for row in coverage_rows)
    matcher = sum(row["category"] == "text_present_not_located_by_evidence_matcher" for row in coverage_rows)
    inferred = sum(row["row_kind"] == "inferred" for row in date_rows)
    return "\n".join(
        [
            f"1. The largest identifiable source of value failure is model extraction on text that was in the shown context: {visible} of {len(value_rows)} v2.1 value misses. {hidden} value misses have neither the gold answer nor a gold span in the shown context.",
            f"2. Context-window truncation accounts for 0 misses: all {82} documents fit the full-document budget. Gold text absent from the shown context accounts for {hidden} value misses. Model extraction on visible gold text accounts for {visible}.",
            f"3. The next targeted experiment should stay on stored outputs for the fields with the most visible-text misses: {top}.",
            f"4. pdfplumber contains {parser_delta} span the production parser misses. Page-marker splits: {split}. Spans the production matcher already locates despite a whitespace-only coverage miss: {altered}. Matcher misses: {matcher}.",
            "5. Deterministic work that does not need a model call is a review of the stored rows: page-marker splits, `<omitted>` joins, ambiguous title repetitions, and inferred dates whose quotes discuss a term. This phase does not implement those changes and does not accept inferred dates.",
            "6. A future model experiment is required for value misses whose gold text is already in the shown context, especially parties and dates where the model abstains or returns a different entity or calendar date.",
            "7. These counts do not justify a context-strategy change. A parser change is not justified from the pdfplumber difference alone; that difference is recorded and the production parser stays in place.",
        ]
    )


def _count_table(counter) -> str:
    if not counter:
        return "(none)"
    lines = ["| Item | Count |", "| --- | --- |"]
    items = counter.items() if hasattr(counter, "items") else []
    for key, count in sorted(items, key=lambda item: (-item[1], str(item[0]))):
        lines.append(f"| {key} | {count} |")
    return "\n".join(lines)


def _hash_block(hashes: dict[str, str]) -> str:
    lines = ["| File | SHA-1 |", "| --- | --- |"]
    for path, digest in hashes.items():
        lines.append(f"| `{path}` | `{digest}` |")
    return "\n".join(lines)


if __name__ == "__main__":
    main()
