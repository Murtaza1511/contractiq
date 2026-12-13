"""Benchmark PDF parsers on the frozen 10-contract pilot. No model calls.

Reads the same pilot manifest as the extraction pilot. Does not rewrite the
development split, the gold files, or the PDFs. Tesseract runs only for pages
the fallback rule selects, and only when the binary is installed.
"""

from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contractiq.catalog.fields import ACTIVE_FIELD_IDS, load_catalog
from contractiq.evaluation.context_recall import context_recall
from contractiq.evaluation.coverage import (
    GoldSpanRef,
    cover_spans,
    covered_by,
    explain_whitespace_miss,
    preview,
    rate,
)
from contractiq.evaluation.dev_gold import load_development_gold
from contractiq.extraction.context import FullDocumentContext
from contractiq.gold.integrity import load_checksums, sha256_file, verify_checksums
from contractiq.gold.manifest import pilot_contract_ids
from contractiq.identity import normalize_contract_id
from contractiq.parsing.errors import ParserError
from contractiq.parsing.hybrid import PAGE_FLOOR, build_hybrid, disagreeing_pages, ocr_candidate_pages
from contractiq.parsing.ocr import OcrUnavailable, ocr_page, tesseract_path
from contractiq.parsing.pdfplumber_parser import PdfPlumberParser
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.parsing.quality import alphanumeric_count
from contractiq.parsing.textnorm import LADDER, MatchStrategy, match_prepared, prepare_strategies

MANIFEST = ROOT / "data" / "manifests" / "dev_split.json"
PILOT = ROOT / "data" / "manifests" / "pilot_10.json"
PDF_CHECKSUMS = ROOT / "data" / "manifests" / "pilot_pdf_checksums.json"
CUAD = ROOT / "data" / "raw" / "cuad"
OUT = ROOT / "experiments" / "parser_benchmark"
CONTEXT_BUDGET = 180_000
OCR_PAGE_CAP = 8
SHORT_PAGE_ALNUM = 200

STRATEGIES = (
    "exact",
    "whitespace",
    "unicode_format",
    "unicode_nfc",
    "unicode_nfkc",
    "punctuation",
    "hyphenation",
    "case",
)


def main() -> None:
    contracts = _pilot_contracts()
    _verify_pdfs()
    dev_ids = {item["contract_id"] for item in json.loads(MANIFEST.read_text(encoding="utf-8"))["dev"]}
    gold = load_development_gold(
        CUAD / "master_clauses.csv",
        CUAD / "train_separate_questions.json",
        [item["contract_id"] for item in contracts],
        dev_ids,
    )
    spans = {
        item.contract_id: _span_refs(item.contract_id, item.train_spans)
        for item in gold
    }
    pdfium_parser = PdfiumParser()
    plumber_parser = PdfPlumberParser()
    parsed: dict[str, dict] = {}
    for entry in contracts:
        path = _pdf_path(entry)
        contract_id = entry["contract_id"]
        pdfium, pdfium_seconds, pdfium_error = _timed_parse(pdfium_parser, path)
        plumber, plumber_seconds, plumber_error = _timed_parse(plumber_parser, path)
        parsed[contract_id] = {
            "path": path,
            "filename": path.name,
            "pypdfium2": pdfium,
            "pypdfium2_seconds": pdfium_seconds,
            "pypdfium2_error": pdfium_error,
            "pdfplumber": plumber,
            "pdfplumber_seconds": plumber_seconds,
            "pdfplumber_error": plumber_error,
        }

    documents = _parser_documents(parsed, spans)
    failures = _failure_rows(parsed, spans)
    ocr = _run_ocr(parsed, failures)
    if ocr["replaced"]:
        replacement_pages = [page for page in ocr["page_text"] if page["replace"]]
        documents["tesseract_fallback"] = _ocr_documents(parsed, spans, replacement_pages)

    field_rows = []
    document_rows = []
    for parser_name, payload in documents.items():
        field_rows.extend(_field_rows(parser_name, payload))
        document_rows.extend(_document_rows(parser_name, payload))

    OUT.mkdir(parents=True, exist_ok=True)
    _write_csv(
        OUT / "field_coverage.csv",
        ["parser", "field_id", "gold_spans", *STRATEGIES],
        field_rows,
    )
    _write_csv(
        OUT / "document_coverage.csv",
        [
            "parser",
            "contract_id",
            "pages",
            "empty_pages",
            "empty_page_rate",
            "characters",
            "seconds",
            "failed",
            "gold_spans",
            *STRATEGIES,
        ],
        document_rows,
    )
    _write_csv(
        OUT / "failure_analysis.csv",
        ["contract_id", "field_id", "category", "strategy", "span_preview", "note", "pdfplumber_hit"],
        failures,
    )
    results = _results(parsed, spans, documents, ocr, failures, pdfium_parser.version, plumber_parser.version)
    (OUT / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")
    for name, summary in results["parsers"].items():
        whitespace = summary["coverage"]["whitespace"]
        case = summary["coverage"]["case"]
        print(f"{name}: whitespace={whitespace} case={case} seconds={summary['seconds']}")
    print(f"pilot-comparable pypdfium2 whitespace recall={results['pilot_comparable_whitespace_recall']}")
    print(f"ocr pages={len(ocr['pages'])} tesseract={ocr['tesseract']}")


def _pilot_contracts() -> list[dict]:
    if not PILOT.is_file():
        raise SystemExit("pilot_10.json is missing. Run python scripts/download_pilot_pdfs.py")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    pilot = json.loads(PILOT.read_text(encoding="utf-8"))
    if pilot.get("source_manifest_sha256") != sha256_file(MANIFEST):
        raise SystemExit("dev_split.json hash does not match pilot_10.json")
    expected = pilot_contract_ids([item["contract_id"] for item in manifest["dev"]])
    found = [item["contract_id"] for item in pilot["contracts"]]
    if found != expected:
        raise SystemExit("pilot_10.json is not the first 10 frozen development contracts")
    return pilot["contracts"]


def _verify_pdfs() -> None:
    problems = verify_checksums(CUAD, load_checksums(PDF_CHECKSUMS))
    if problems:
        raise SystemExit("pilot PDF checksums failed:\n" + "\n".join(problems))


def _pdf_path(entry: dict) -> Path:
    checksums = load_checksums(PDF_CHECKSUMS)
    for relative in checksums.files:
        if normalize_contract_id(Path(relative).name) == entry["contract_id"]:
            return CUAD / relative
        if Path(relative).name == Path(entry["csv_filename"]).name:
            return CUAD / relative
    raise SystemExit(f"no downloaded PDF for {entry['csv_filename']}")


def _span_refs(contract_id: str, train_spans: dict[str, list[str]]) -> list[GoldSpanRef]:
    refs: list[GoldSpanRef] = []
    for field_id in ACTIVE_FIELD_IDS:
        for text in train_spans.get(field_id, []):
            if text.strip():
                refs.append(GoldSpanRef(contract_id, field_id, text))
    return refs


def _timed_parse(parser, path: Path):
    started = time.perf_counter()
    try:
        document = parser.parse(path)
    except ParserError as exc:
        return None, round(time.perf_counter() - started, 4), str(exc)
    return document, round(time.perf_counter() - started, 4), None


def _parser_documents(parsed: dict, spans: dict[str, list[GoldSpanRef]]) -> dict:
    names = ("pypdfium2", "pdfplumber", "hybrid")
    payloads = {name: {"contracts": []} for name in names}
    for contract_id, item in parsed.items():
        pdfium = item["pypdfium2"]
        plumber = item["pdfplumber"]
        started = time.perf_counter()
        hybrid = None
        hybrid_error = None
        if pdfium is None:
            hybrid_error = item["pypdfium2_error"]
        else:
            hybrid = build_hybrid(pdfium, plumber).document
        hybrid_seconds = round(time.perf_counter() - started, 4)
        sources = {
            "pypdfium2": (pdfium, item["pypdfium2_seconds"], item["pypdfium2_error"]),
            "pdfplumber": (plumber, item["pdfplumber_seconds"], item["pdfplumber_error"]),
            "hybrid": (
                hybrid,
                round(item["pypdfium2_seconds"] + item["pdfplumber_seconds"] + hybrid_seconds, 4),
                hybrid_error,
            ),
        }
        for name, (document, seconds, error) in sources.items():
            payloads[name]["contracts"].append(
                _contract_coverage(contract_id, spans[contract_id], document, seconds, error)
            )
    return payloads


def _contract_coverage(contract_id, refs, document, seconds, error) -> dict:
    row = {
        "contract_id": contract_id,
        "seconds": seconds,
        "failed": error is not None,
        "error": error,
        "pages": 0,
        "empty_pages": 0,
        "characters": 0,
        "gold_spans": len(refs),
        "rows": [],
        "matched": {strategy: 0 for strategy in STRATEGIES},
    }
    if document is None:
        return row
    covered = cover_spans(document.text, refs)
    row["pages"] = len(document.pages)
    row["empty_pages"] = sum(1 for page in document.pages if alphanumeric_count(page.text) == 0)
    row["characters"] = len(document.text)
    row["rows"] = covered
    for strategy in LADDER:
        row["matched"][strategy.value] = covered_by(covered, strategy)
    return row


def _run_ocr(parsed: dict, failures: list[dict]) -> dict:
    binary = tesseract_path()
    fallback = []
    for contract_id, item in parsed.items():
        primary = item["pypdfium2"]
        if primary is None:
            continue
        numbers = ocr_candidate_pages(primary, item["pdfplumber"], floor=PAGE_FLOOR)
        for number in numbers:
            page = primary.pages[number - 1]
            fallback.append(
                {
                    "contract_id": contract_id,
                    "page_number": number,
                    "primary_alnum": alphanumeric_count(page.text),
                    "reason": "both text layers are below the floor",
                    "replace": True,
                }
            )
    selected = fallback[:OCR_PAGE_CAP]
    sample = _representative_pages(parsed, failures, already=selected)[:1]
    selected = (selected + sample)[:OCR_PAGE_CAP]
    pages = []
    errors = []
    started = time.perf_counter()
    if binary and selected:
        for candidate in selected:
            path = parsed[candidate["contract_id"]]["path"]
            try:
                text = ocr_page(path, candidate["page_number"])
            except (OcrUnavailable, ValueError, OSError) as exc:
                errors.append({"page": {key: value for key, value in candidate.items() if key != "text"}, "error": str(exc)})
                continue
            alnum = alphanumeric_count(text)
            pages.append(
                {
                    **candidate,
                    "characters": len(text),
                    "alnum": alnum,
                    "inserted": bool(candidate["replace"] and alnum >= PAGE_FLOOR),
                    "preview": " ".join(text.split())[:80],
                    "text": text,
                }
            )
    elapsed = round(time.perf_counter() - started, 4)
    recovered = _ocr_span_recoveries(parsed, failures, pages)
    return {
        "tesseract": binary,
        "install": "brew install tesseract",
        "fallback_candidates": fallback,
        "sample_pages": sample,
        "short_pages": _short_pages(parsed),
        "pages": [
            {
                "contract_id": page["contract_id"],
                "page_number": page["page_number"],
                "characters": page["characters"],
                "alnum": page["alnum"],
                "inserted": page["inserted"],
                "preview": page["preview"],
                "reason": page["reason"],
                "primary_alnum": page["primary_alnum"],
            }
            for page in pages
        ],
        "page_text": pages,
        "replaced": any(page["inserted"] for page in pages),
        "errors": errors,
        "ran": bool(pages),
        "seconds": elapsed if pages else 0,
        "span_recoveries": recovered,
    }


def _short_pages(parsed: dict) -> list[dict]:
    found = []
    for contract_id, item in parsed.items():
        document = item["pypdfium2"]
        if document is None:
            continue
        for page in document.pages:
            count = alphanumeric_count(page.text)
            if 0 < count < SHORT_PAGE_ALNUM:
                found.append({"contract_id": contract_id, "page_number": page.number, "alnum": count})
    return found


def _ocr_documents(parsed, spans, page_records) -> dict:
    by_contract: dict[str, dict[int, str]] = {}
    for page in page_records:
        by_contract.setdefault(page["contract_id"], {})[page["page_number"]] = page["text"]
    contracts = []
    for contract_id, item in parsed.items():
        pdfium = item["pypdfium2"]
        if pdfium is None or contract_id not in by_contract:
            contracts.append(
                _contract_coverage(contract_id, spans[contract_id], pdfium, 0, item["pypdfium2_error"])
            )
            continue
        hybrid = build_hybrid(pdfium, item["pdfplumber"], ocr_text_by_page=by_contract[contract_id])
        contracts.append(_contract_coverage(contract_id, spans[contract_id], hybrid.document, 0, None))
    return {"contracts": contracts}


def _field_rows(parser_name: str, payload: dict) -> list[dict]:
    grouped: dict[str, list] = {field_id: [] for field_id in ACTIVE_FIELD_IDS}
    for contract in payload["contracts"]:
        for covered in contract["rows"]:
            grouped[covered.ref.field_id].append(covered)
    rows = []
    for field_id, covered in grouped.items():
        row = {"parser": parser_name, "field_id": field_id, "gold_spans": len(covered)}
        for strategy in LADDER:
            row[strategy.value] = covered_by(covered, strategy)
        rows.append(row)
    return rows


def _document_rows(parser_name: str, payload: dict) -> list[dict]:
    rows = []
    for contract in payload["contracts"]:
        pages = contract["pages"]
        row = {
            "parser": parser_name,
            "contract_id": contract["contract_id"],
            "pages": pages,
            "empty_pages": contract["empty_pages"],
            "empty_page_rate": "" if pages == 0 else f"{contract['empty_pages'] / pages:.6f}",
            "characters": contract["characters"],
            "seconds": contract["seconds"],
            "failed": int(contract["failed"]),
            "gold_spans": contract["gold_spans"],
        }
        for strategy in STRATEGIES:
            row[strategy] = contract["matched"][strategy]
        rows.append(row)
    return rows


def _failure_rows(parsed: dict, spans: dict[str, list[GoldSpanRef]]) -> list[dict]:
    rows = []
    for contract_id, item in parsed.items():
        primary = item["pypdfium2"]
        if primary is None:
            continue
        primary_prepared = prepare_strategies(primary.text)
        secondary = item["pdfplumber"]
        secondary_prepared = prepare_strategies(secondary.text) if secondary is not None else None
        for ref in spans[contract_id]:
            explained = explain_whitespace_miss(
                ref.text,
                primary,
                secondary,
                primary_prepared=primary_prepared,
                secondary_prepared=secondary_prepared,
            )
            if explained is None:
                continue
            category, note = explained
            plumber_hit = False
            if secondary is not None and secondary_prepared is not None:
                plumber_hit = match_prepared(secondary.text, secondary_prepared, ref.text) is not None
            strategy = "none"
            if note.startswith("recovered by "):
                strategy = note.split()[2]
            rows.append(
                {
                    "contract_id": contract_id,
                    "field_id": ref.field_id,
                    "category": category,
                    "strategy": strategy,
                    "span_preview": preview(ref.text),
                    "span_text": ref.text,
                    "note": note,
                    "pdfplumber_hit": str(plumber_hit).lower(),
                }
            )
    return rows


def _results(parsed, spans, documents, ocr, failures, pdfium_version, plumber_version) -> dict:
    catalog = load_catalog()
    comparable = []
    for contract_id, item in parsed.items():
        document = item["pypdfium2"]
        if document is None or not document.pages:
            continue
        bundle = FullDocumentContext().build(document, catalog.active_fields, CONTEXT_BUDGET)
        shown = "\n".join(window.shown_text for window in bundle.windows)
        comparable.append(context_recall([ref.text for ref in spans[contract_id]], shown))
    gold_total = sum(item.gold_span_count for item in comparable)
    recalled = sum(item.recalled_count for item in comparable)
    categories: dict[str, int] = {}
    examples: dict[str, list] = {}
    for row in failures:
        categories[row["category"]] = categories.get(row["category"], 0) + 1
        bucket = examples.setdefault(row["category"], [])
        if len(bucket) < 3:
            bucket.append(
                {
                    "contract_id": row["contract_id"],
                    "field_id": row["field_id"],
                    "span_preview": row["span_preview"],
                    "note": row["note"],
                }
            )
    parsers = {}
    versions = {
        "pypdfium2": pdfium_version,
        "pdfplumber": plumber_version,
        "hybrid": pdfium_version,
        "tesseract_fallback": ocr["tesseract"] or "unavailable",
    }
    for name, payload in documents.items():
        parsers[name] = _summarize(payload, versions.get(name, ""))
    return {
        "methodology": {
            "contracts": "first 10 ids of data/manifests/dev_split.json, via data/manifests/pilot_10.json",
            "spans": "non-empty train_separate_questions.json answer texts for the 13 active fields",
            "exact": "case-sensitive substring, letter-bounded when the span is shorter than 24 characters",
            "whitespace": "exact, or the same whitespace collapse used by evidence verification. NBSP is whitespace.",
            "unicode_format": "whitespace steps, then drop U+200B, U+200C, U+200D, U+FEFF, and U+2060",
            "unicode_nfc": "invisible-character removal, then NFC, then whitespace. In this Unicode data, NFC maps U+037E GREEK QUESTION MARK to an ASCII semicolon.",
            "unicode_nfkc": "invisible-character removal, then NFKC, then whitespace. NFKC expands ligatures such as U+FB01. It added no spans beyond NFC on this run.",
            "punctuation": "the NFKC steps, then curly quotes and dashes mapped to ASCII, then whitespace",
            "hyphenation": "punctuation steps, then a hyphen that is immediately followed by a line break, plus U+00AD",
            "case": "hyphenation steps, then casefold",
            "cumulative": "each coverage count includes every weaker strategy",
            "hybrid": "one source per page. pdfplumber replaces a page only when pypdfium2 is under 40 alphanumeric characters and pdfplumber is not. OCR replaces a page only when both text layers are under that floor. Texts are never concatenated.",
            "offsets": "match offsets index the original parser string",
            "openrouter": "not called",
            "sealed_test_accessed": False,
        },
        "pilot_comparable_whitespace_recall": _mean_document_recall(documents["pypdfium2"]),
        "pilot_comparable_definition": "unweighted mean of per-document whitespace recall, matching phase 3 context_recall",
        "pooled_whitespace_recall": rate(recalled, gold_total),
        "pilot_comparable_counts": {"gold_spans": gold_total, "recalled": recalled},
        "parser_disagreement": _disagreement(parsed),
        "parsers": parsers,
        "ocr": {
            "tesseract": ocr["tesseract"],
            "version_command": "tesseract --version",
            "install": ocr["install"],
            "fallback_candidates": ocr["fallback_candidates"],
            "sample_pages": ocr["sample_pages"],
            "short_pages": ocr["short_pages"],
            "pages_ocrd": ocr["pages"],
            "seconds": ocr["seconds"],
            "span_recoveries": ocr["span_recoveries"],
            "errors": ocr["errors"],
            "ran": ocr["ran"],
            "replaced_text_layer": ocr["replaced"],
        },
        "failure_category_counts": categories,
        "failure_examples": examples,
        "failure_rows": len(failures),
    }


def _mean_document_recall(payload: dict) -> float | None:
    rates = [
        contract["matched"]["whitespace"] / contract["gold_spans"]
        for contract in payload["contracts"]
        if contract["gold_spans"]
    ]
    if not rates:
        return None
    return sum(rates) / len(rates)


def _disagreement(parsed: dict) -> dict:
    compared = 0
    mismatched = 0
    unequal = 0
    for item in parsed.values():
        primary = item["pypdfium2"]
        secondary = item["pdfplumber"]
        if primary is None or secondary is None:
            continue
        compared += 1
        if len(primary.pages) != len(secondary.pages):
            unequal += 1
            continue
        mismatched += len(disagreeing_pages(primary, secondary))
    return {
        "documents_compared": compared,
        "documents_with_unequal_page_counts": unequal,
        "pages_whose_whitespace_differs": mismatched,
    }


def _summarize(payload: dict, version: str) -> dict:
    contracts = payload["contracts"]
    gold_spans = sum(contract["gold_spans"] for contract in contracts)
    matched = {strategy: sum(contract["matched"][strategy] for contract in contracts) for strategy in STRATEGIES}
    pages = sum(contract["pages"] for contract in contracts)
    empty = sum(contract["empty_pages"] for contract in contracts)
    failures = sum(1 for contract in contracts if contract["failed"])
    return {
        "version": version,
        "documents": len(contracts),
        "failures": failures,
        "failure_rate": rate(failures, len(contracts)),
        "seconds": round(sum(contract["seconds"] for contract in contracts), 4),
        "characters": sum(contract["characters"] for contract in contracts),
        "pages": pages,
        "empty_pages": empty,
        "empty_page_rate": rate(empty, pages),
        "gold_spans": gold_spans,
        "matched": matched,
        "coverage": {strategy: rate(matched[strategy], gold_spans) for strategy in STRATEGIES},
    }


def _representative_pages(parsed: dict, failures: list[dict], already: list[dict]) -> list[dict]:
    """Up to two pages that are the best place to test OCR, without OCRing the corpus.

    Fallback pages are handled separately. These samples are not written back
    over a usable text layer.
    """
    seen = {(item["contract_id"], item["page_number"]) for item in already}
    misses = [row for row in failures if row["category"] not in _RECOVERED]
    ranked: list[tuple[int, int, str, int, int]] = []
    for contract_id, item in parsed.items():
        document = item["pypdfium2"]
        if document is None:
            continue
        texts = [row["span_text"] for row in misses if row["contract_id"] == contract_id]
        if not texts:
            continue
        for page in document.pages:
            if (contract_id, page.number) in seen:
                continue
            score = _token_overlap(page.text, texts)
            alnum = alphanumeric_count(page.text)
            ranked.append((score, -alnum, contract_id, page.number, alnum))
    ranked.sort(reverse=True)
    chosen = []
    for score, _unused, contract_id, number, alnum in ranked:
        if score <= 0:
            break
        if alnum > 1500 and chosen:
            break
        chosen.append(
            {
                "contract_id": contract_id,
                "page_number": number,
                "primary_alnum": alnum,
                "reason": "page shares tokens with a span the text layer missed",
                "replace": False,
            }
        )
        if len(chosen) == 2:
            return chosen
    if chosen:
        return chosen
    shortest: tuple[int, str, int] | None = None
    for contract_id, item in parsed.items():
        document = item["pypdfium2"]
        if document is None:
            continue
        for page in document.pages:
            alnum = alphanumeric_count(page.text)
            if shortest is None or alnum < shortest[0]:
                shortest = (alnum, contract_id, page.number)
    if shortest is None:
        return []
    return [
        {
            "contract_id": shortest[1],
            "page_number": shortest[2],
            "primary_alnum": shortest[0],
            "reason": "shortest page, measured as a negative control",
            "replace": False,
        }
    ]


def _token_overlap(page_text: str, spans: list[str]) -> int:
    page_tokens = _token_set(page_text)
    score = 0
    for span in spans:
        score += sum(1 for token in _token_set(span) if token in page_tokens)
    return score


def _token_set(text: str) -> set[str]:
    folded = "".join(character.casefold() if character.isalnum() else " " for character in text)
    return {token for token in folded.split() if len(token) >= 5}


def _ocr_span_recoveries(parsed: dict, failures: list[dict], pages: list[dict]) -> dict:
    """Count still-missing spans whose text shows up in an OCR sample.

    A hit means the span string occurs in that page's OCR text and does not
    occur in that page's pypdfium2 text. It does not prove the gold annotator
    meant that page.
    """
    checked = 0
    recovered = 0
    examples = []
    for page in pages:
        document = parsed[page["contract_id"]]["pypdfium2"]
        parser_text = document.pages[page["page_number"] - 1].text
        ocr_text = page["text"]
        for row in failures:
            if row["contract_id"] != page["contract_id"] or row["category"] in _RECOVERED:
                continue
            span = " ".join(row["span_text"].split())
            if len(span) < 24:
                continue
            checked += 1
            in_ocr = span.casefold() in " ".join(ocr_text.split()).casefold()
            in_parser = span.casefold() in " ".join(parser_text.split()).casefold()
            if in_ocr and not in_parser:
                recovered += 1
                if len(examples) < 3:
                    examples.append(
                        {
                            "contract_id": row["contract_id"],
                            "field_id": row["field_id"],
                            "page_number": page["page_number"],
                            "span_preview": row["span_preview"],
                        }
                    )
    return {"checked": checked, "recovered": recovered, "examples": examples}


_RECOVERED = {"unicode_mismatch", "punctuation", "hyphenation", "case"}


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
