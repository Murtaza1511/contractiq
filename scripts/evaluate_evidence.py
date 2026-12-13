"""Regression for production evidence matching on the 10-contract pilot.

Uses pypdfium2 only. Does not call a model, does not edit gold, and does not
fuzzy-match. A span with two or more hits is ambiguous and is not counted
as covered.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contractiq.catalog.fields import ACTIVE_FIELD_IDS
from contractiq.evaluation.dev_gold import load_development_gold
from contractiq.gold.integrity import load_checksums, sha256_file, verify_checksums
from contractiq.gold.manifest import pilot_contract_ids
from contractiq.identity import normalize_contract_id
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.parsing.textnorm import (
    NFC_EVIDENCE_STEPS,
    PRODUCTION_EVIDENCE_STEPS,
    WHITESPACE_EVIDENCE_STEPS,
    NormalizedText,
    apply_transforms,
)

MANIFEST = ROOT / "data" / "manifests" / "dev_split.json"
PILOT = ROOT / "data" / "manifests" / "pilot_10.json"
PDF_CHECKSUMS = ROOT / "data" / "manifests" / "pilot_pdf_checksums.json"
CUAD = ROOT / "data" / "raw" / "cuad"
OUT = ROOT / "experiments" / "evidence_verification"

LEVELS = (
    ("exact", ()),
    ("whitespace", WHITESPACE_EVIDENCE_STEPS),
    ("nfc", NFC_EVIDENCE_STEPS),
    ("punctuation", PRODUCTION_EVIDENCE_STEPS),
)


def main() -> None:
    contracts = _pilot_contracts()
    problems = verify_checksums(CUAD, load_checksums(PDF_CHECKSUMS))
    if problems:
        raise SystemExit("pilot PDF checksums failed:\n" + "\n".join(problems))
    dev_ids = {item["contract_id"] for item in json.loads(MANIFEST.read_text(encoding="utf-8"))["dev"]}
    gold = load_development_gold(
        CUAD / "master_clauses.csv",
        CUAD / "train_separate_questions.json",
        [item["contract_id"] for item in contracts],
        dev_ids,
    )
    parser = PdfiumParser()
    documents = []
    unresolved = []
    for entry, item in zip(contracts, gold, strict=True):
        path = _pdf_path(entry)
        parsed = parser.parse(path)
        prepared = {
            "exact": None,
            "whitespace": apply_transforms(parsed.text, WHITESPACE_EVIDENCE_STEPS),
            "nfc": apply_transforms(parsed.text, NFC_EVIDENCE_STEPS),
            "punctuation": apply_transforms(parsed.text, PRODUCTION_EVIDENCE_STEPS),
        }
        spans = []
        for field_id in ACTIVE_FIELD_IDS:
            for text in item.train_spans.get(field_id, []):
                if text.strip():
                    spans.append((field_id, text))
        rows = []
        for field_id, text in spans:
            outcome = _cumulative(
                {
                    level: _classify(parsed.text, prepared[level], text, steps)
                    for level, steps in LEVELS
                }
            )
            rows.append({"field_id": field_id, "text": text, "outcome": outcome})
            if outcome["punctuation"] == "unresolved":
                unresolved.append(_unresolved(entry["contract_id"], field_id, text, parsed.text))
        documents.append({"contract_id": entry["contract_id"], "rows": rows})

    OUT.mkdir(parents=True, exist_ok=True)
    report = _report(documents, unresolved)
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (OUT / "unresolved_spans.json").write_text(
        json.dumps(
            {
                "rule": (
                    "Unresolved means the production punctuation profile found no occurrence. "
                    "Gold annotations are not edited. Fuzzy matching is not applied."
                ),
                "spans": unresolved,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _write_field_csv(documents)
    _write_document_csv(documents)
    print(f"wrote {OUT}")
    for level, summary in report["levels"].items():
        print(
            f"{level}: matched={summary['matched']} ambiguous={summary['ambiguous']} "
            f"unresolved={summary['unresolved']} coverage={summary['coverage']}"
        )


def _cumulative(independent: dict[str, str]) -> dict[str, str]:
    """A unique or ambiguous result at an earlier level stands at later levels.

    Punctuation matching includes exact, whitespace, and NFC hits. An ambiguous
    quote is not turned into a unique hit by a stronger transform.
    """
    carried = "unresolved"
    outcome = {}
    for level, _steps in LEVELS:
        if carried == "unresolved":
            carried = independent[level]
        outcome[level] = carried
    return outcome


def _classify(document: str, prepared: NormalizedText | None, quote: str, steps: tuple[str, ...]) -> str:
    found = _occurrences(document, prepared, quote, steps)
    if len(found) == 1:
        return "matched"
    if len(found) > 1:
        return "ambiguous"
    return "unresolved"


def _occurrences(
    document: str,
    prepared: NormalizedText | None,
    quote: str,
    steps: tuple[str, ...],
) -> list[tuple[int, int]]:
    if not quote.strip():
        return []
    if prepared is None:
        found = []
        cursor = 0
        while True:
            index = document.find(quote, cursor)
            if index < 0:
                break
            found.append((index, index + len(quote)))
            cursor = index + max(len(quote), 1)
        return found
    needle = apply_transforms(quote, steps).text
    if not needle.strip():
        return []
    found = []
    cursor = 0
    while True:
        index = prepared.text.find(needle, cursor)
        if index < 0:
            break
        end = index + len(needle)
        found.append((prepared.starts[index], prepared.ends[end - 1]))
        cursor = index + max(len(needle), 1)
    return found


def _unresolved(contract_id: str, field_id: str, gold_span: str, document: str) -> dict:
    excerpt = None
    note = "The production profile did not find this gold span. No fuzzy repair was applied."
    if "14t h" in gold_span:
        marker = "14th day of April, 2015"
        index = document.find(marker)
        if index < 0:
            index = document.find("14th")
        if index >= 0:
            excerpt = " ".join(document[max(0, index - 40) : index + len(marker) + 20].split())
            note = (
                "The gold span is '14t h day of April, 2015'. "
                "The PDF text layer contains '14th'. The gold annotation was not changed."
            )
    return {
        "contract_id": contract_id,
        "field_id": field_id,
        "gold_span": gold_span,
        "source_excerpt": excerpt,
        "note": note,
    }


def _report(documents: list[dict], unresolved: list[dict]) -> dict:
    levels = {}
    for level, _steps in LEVELS:
        matched = ambiguous = missing = 0
        for document in documents:
            for row in document["rows"]:
                label = row["outcome"][level]
                if label == "matched":
                    matched += 1
                elif label == "ambiguous":
                    ambiguous += 1
                else:
                    missing += 1
        total = matched + ambiguous + missing
        levels[level] = {
            "matched": matched,
            "ambiguous": ambiguous,
            "unresolved": missing,
            "gold_spans": total,
            "coverage": None if total == 0 else matched / total,
        }
    return {
        "parser": "pypdfium2",
        "contracts": 10,
        "production_steps": list(PRODUCTION_EVIDENCE_STEPS),
        "disabled_for_production": ["nfkc", "hyphenation", "casefold"],
        "coverage_definition": "unique matches divided by gold spans. Ambiguous matches are not covered.",
        "levels": levels,
        "unresolved_count": len(unresolved),
        "openrouter": "not called",
        "sealed_test_accessed": False,
    }


def _write_field_csv(documents: list[dict]) -> None:
    grouped: dict[str, list[dict]] = {field_id: [] for field_id in ACTIVE_FIELD_IDS}
    for document in documents:
        for row in document["rows"]:
            grouped[row["field_id"]].append(row)
    rows = []
    for field_id, items in grouped.items():
        row = {"field_id": field_id, "gold_spans": len(items)}
        for level, _steps in LEVELS:
            row[f"{level}_matched"] = sum(1 for item in items if item["outcome"][level] == "matched")
            row[f"{level}_ambiguous"] = sum(1 for item in items if item["outcome"][level] == "ambiguous")
            row[f"{level}_unresolved"] = sum(1 for item in items if item["outcome"][level] == "unresolved")
        rows.append(row)
    _write(OUT / "field_coverage.csv", list(rows[0].keys()) if rows else ["field_id"], rows)


def _write_document_csv(documents: list[dict]) -> None:
    rows = []
    for document in documents:
        row = {"contract_id": document["contract_id"], "gold_spans": len(document["rows"])}
        for level, _steps in LEVELS:
            row[f"{level}_matched"] = sum(1 for item in document["rows"] if item["outcome"][level] == "matched")
            row[f"{level}_ambiguous"] = sum(1 for item in document["rows"] if item["outcome"][level] == "ambiguous")
            row[f"{level}_unresolved"] = sum(1 for item in document["rows"] if item["outcome"][level] == "unresolved")
        rows.append(row)
    _write(OUT / "document_coverage.csv", list(rows[0].keys()) if rows else ["contract_id"], rows)


def _write(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _pilot_contracts() -> list[dict]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    pilot = json.loads(PILOT.read_text(encoding="utf-8"))
    if pilot.get("source_manifest_sha256") != sha256_file(MANIFEST):
        raise SystemExit("dev_split.json hash does not match pilot_10.json")
    expected = pilot_contract_ids([item["contract_id"] for item in manifest["dev"]])
    found = [item["contract_id"] for item in pilot["contracts"]]
    if found != expected:
        raise SystemExit("pilot_10.json is not the first 10 frozen development contracts")
    return pilot["contracts"]


def _pdf_path(entry: dict) -> Path:
    checksums = load_checksums(PDF_CHECKSUMS)
    for relative in checksums.files:
        if normalize_contract_id(Path(relative).name) == entry["contract_id"]:
            return CUAD / relative
        if Path(relative).name == Path(entry["csv_filename"]).name:
            return CUAD / relative
    raise SystemExit(f"no downloaded PDF for {entry['csv_filename']}")


if __name__ == "__main__":
    main()
