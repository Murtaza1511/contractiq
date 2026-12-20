"""Measure glyph-recovery shadow mode on the frozen 82-contract development split.

This script parses with PdfiumParser and calls the production shadow helper.
It does not call a model, does not open the sealed test set, and does not
write job_results or recovered text.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import random
import sqlite3
import statistics
import sys
import time
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

os.environ["CONTRACTIQ_GLYPH_RECOVERY"] = "shadow"

import structlog

LOG_BUFFER = io.StringIO()
structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(20),
    logger_factory=structlog.PrintLoggerFactory(file=LOG_BUFFER),
    cache_logger_on_first_use=False,
)

import pdfplumber
from pydantic import ValidationError

from contractiq.api.executor import _maybe_shadow
from contractiq.api.worker import load_settings
from contractiq.config import Settings
from contractiq.extraction.context import FullDocumentContext
from contractiq.gold.integrity import load_checksums, sha256_file, verify_checksums
from contractiq.identity import normalize_contract_id
from contractiq.ingestion.store import identify_contract
from contractiq.parsing.glyph_shadow import classify_alignment
from contractiq.parsing.pypdfium_parser import PdfiumParser
import contractiq.parsing.glyph_shadow as glyph_shadow

MANIFEST = ROOT / "data" / "manifests" / "dev_split.json"
CHECKSUMS = ROOT / "data" / "manifests" / "dev82_pdf_checksums.json"
PDF_ROOT = ROOT / "data" / "raw" / "cuad" / "dev_pdfs"
EXPECTED_PDFIUM = "5.15.2"
EXPECTED_PLUMBER = "0.11.11"
STATUSES = (
    "not_needed",
    "index_unsafe",
    "alignment_failed",
    "ambiguous_position",
    "interior_drop",
    "isolated_off_page",
    "confirmation_unavailable",
    "confirmation_mismatch",
    "recovered",
)
VOCABULARY = set(STATUSES) | {
    "pending",
    "shadow",
    "off",
    "pypdfium2",
    "pdfplumber",
    "glyph_shadow",
    "glyph_shadow_failed",
    "info",
    "phase151",
    EXPECTED_PDFIUM,
    EXPECTED_PLUMBER,
}


def _stop(reason: str, **fields: object) -> None:
    payload = {"stopped": True, "reason": reason, **fields}
    print(json.dumps(payload, sort_keys=True))
    raise SystemExit(2)


def _embedding_ways(full: str, bounded: str) -> int:
    """Count subsequence embeddings, capped at 3."""
    ways = [0] * (len(bounded) + 1)
    ways[0] = 1
    for character in full:
        for index in range(len(bounded), 0, -1):
            if bounded[index - 1] == character:
                ways[index] += ways[index - 1]
                if ways[index] > 2:
                    ways[index] = 3
    return ways[len(bounded)]


def _audit_alignment() -> int:
    samples = [
        ("", ""),
        ("a", ""),
        ("", "a"),
        ("abc", "abc"),
        ("abc", "abx"),
        ("aaaa", "aa"),
        ("aaa", "aa"),
        ("ababa", "aba"),
        ("notice.", "notice"),
    ]
    rng = random.Random(20261211)
    alphabet = "abc."
    for _ in range(500):
        full = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 8)))
        bounded = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 6)))
        samples.append((full, bounded))
    for full, bounded in samples:
        status, _dropped = classify_alignment(full, bounded)
        count = _embedding_ways(full, bounded)
        if count == 0 and status != "alignment_failed":
            _stop("alignment_audit_failed")
        if count == 1 and status not in {"unique", "not_needed"}:
            _stop("alignment_audit_failed")
        if count > 1 and status != "ambiguous_position":
            _stop("alignment_audit_failed")
        if status == "unique" and count != 1:
            _stop("alignment_audit_failed")
    return len(samples)


def _reject_on_mode() -> None:
    try:
        Settings(_env_file=None, glyph_recovery="on")
    except ValidationError as exc:
        text = str(exc)
        if "not supported" not in text or "sk-" in text or len(text) > 500:
            _stop("on_check_failed")
    else:
        _stop("on_check_failed")
    previous = os.environ.get("CONTRACTIQ_GLYPH_RECOVERY")
    os.environ["CONTRACTIQ_GLYPH_RECOVERY"] = "on"
    try:
        load_settings()
    except SystemExit as exc:
        text = str(exc)
        if "not supported" not in text or "sk-" in text or len(text) > 500:
            _stop("on_check_failed")
    else:
        _stop("on_check_failed")
    finally:
        if previous is None:
            os.environ.pop("CONTRACTIQ_GLYPH_RECOVERY", None)
        else:
            os.environ["CONTRACTIQ_GLYPH_RECOVERY"] = previous
    os.environ["CONTRACTIQ_GLYPH_RECOVERY"] = "shadow"


def _shown_hash(document) -> str:
    bundle = FullDocumentContext().build(document, [], 180_000)
    parts = [str(bundle.fits), bundle.reason or ""]
    parts.extend(window.shown_text for window in bundle.windows)
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def _job_result_digest(path: Path) -> dict[str, object]:
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        connection.execute("PRAGMA query_only = ON")
        names = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "job_results" not in names:
            return {"present": False, "rows": 0, "sha256": ""}
        rows = connection.execute("SELECT job_id, fields_json FROM job_results ORDER BY job_id").fetchall()
        digest = hashlib.sha256()
        for job_id, fields_json in rows:
            digest.update(str(job_id).encode())
            digest.update(b"\0")
            digest.update((fields_json or "").encode())
            digest.update(b"\0")
        return {"present": True, "rows": len(rows), "sha256": digest.hexdigest()}
    finally:
        connection.close()


def _serving_databases() -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    for path in sorted((ROOT / "data").rglob("serving.sqlite")):
        found.append((str(path.relative_to(ROOT)), path))
    override = os.environ.get("CONTRACTIQ_HISTORICAL_DEMO_DIR", "").strip()
    if override:
        demo = Path(override).expanduser() / "serving" / "serving.sqlite"
        if demo.is_file():
            found.append(("external-demo-serving", demo))
    return found


def _install_counters() -> tuple[list[int], list[int]]:
    opens = [0]
    extracts = [0]
    real_open = pdfplumber.open
    real_extract = pdfplumber.page.Page.extract_text

    def counting_open(*args, **kwargs):
        opens[0] += 1
        return real_open(*args, **kwargs)

    def counting_extract(self, *args, **kwargs):
        extracts[0] += 1
        return real_extract(self, *args, **kwargs)

    pdfplumber.open = counting_open
    pdfplumber.page.Page.extract_text = counting_extract
    return opens, extracts


def _context_strings(pages: list[str]) -> None:
    """Keep page text only for the privacy scan. Callers must not print it."""
    del pages


def main() -> None:
    parser_source = (ROOT / "src" / "contractiq" / "parsing" / "pypdfium_parser.py").read_text(encoding="utf-8")
    if "get_text_bounded" not in parser_source or "get_text_range" in parser_source:
        _stop("parser_source_rejected")
    if "contractiq.extraction.openrouter" in sys.modules:
        _stop("provider_imported")
    alignment_trials = _audit_alignment()
    _reject_on_mode()
    pdfium_version = version("pypdfium2")
    plumber_version = version("pdfplumber")
    if pdfium_version != EXPECTED_PDFIUM or plumber_version != EXPECTED_PLUMBER:
        _stop("version_mismatch")
    settings = Settings(_env_file=None)
    if settings.glyph_recovery != "shadow":
        _stop("shadow_not_configured")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    entries = manifest["dev"]
    contract_ids = [entry["contract_id"] for entry in entries]
    if manifest.get("seed") != 20261211 or manifest.get("dev_size") != 82:
        _stop("split_rejected")
    if len(entries) != 82 or len(set(contract_ids)) != 82:
        _stop("split_rejected")
    checksums = load_checksums(CHECKSUMS)
    if len(checksums.files) != 82:
        _stop("checksum_manifest_rejected", checksum_files=len(checksums.files))
    filenames = [entry["csv_filename"] for entry in entries]
    if len(set(filenames)) != 82 or set(filenames) != set(checksums.files):
        _stop("checksum_manifest_rejected")
    problems = verify_checksums(PDF_ROOT, checksums)
    if problems:
        _stop("checksum_mismatch", checksum_mismatches=len(problems))
    by_name = {path.name: path for path in PDF_ROOT.iterdir() if path.suffix.lower() == ".pdf"}
    if any(entry["csv_filename"] not in by_name for entry in entries):
        _stop("pdf_missing")
    known = set(contract_ids)
    for entry in entries:
        path = by_name[entry["csv_filename"]]
        if identify_contract(path.name, known) != entry["contract_id"]:
            _stop("pdf_identity_rejected")
        if normalize_contract_id(path.name) != entry["contract_id"]:
            _stop("pdf_identity_rejected")
    databases = _serving_databases()
    before = {label: _job_result_digest(path) for label, path in databases}
    opens, extracts = _install_counters()
    captured: list = []
    original_log = glyph_shadow.log_shadow

    def capture(report, *, job_id: str, document_id: str) -> None:
        captured.append(report)
        original_log(report, job_id=job_id, document_id=document_id)

    glyph_shadow.log_shadow = capture
    parser = PdfiumParser()
    context = FullDocumentContext()
    del context
    parse_ms: list[float] = []
    shadow_ms: list[float] = []
    page_texts: list[str] = []
    status_pages = {status: 0 for status in STATUSES}
    status_documents = {status: 0 for status in STATUSES}
    candidate_glyphs = 0
    accepted_glyphs = 0
    rejected_glyphs_known = 0
    documents_with_eligible = 0
    documents_with_any_drop_status = 0
    eligible_pages = 0
    production_duration = 0
    production_pdfium = 0
    production_plumber = 0
    zero_production_duration = 0
    failed_logs = 0
    error_types: list[str] = []
    payload_mismatches = 0

    for index, entry in enumerate(entries):
        path = by_name[entry["csv_filename"]]
        file_hash = sha256_file(path)
        started = time.perf_counter()
        try:
            parsed = parser.parse(path)
        except Exception as exc:
            name = type(exc).__name__
            if name.isidentifier() and len(name) <= 32:
                error_types.append(name)
            _stop("parse_failed", processed_documents=index, error_type=error_types[-1] if error_types else "hidden")
        parse_ms.append((time.perf_counter() - started) * 1000)
        before_text = parsed.text
        before_hash = hashlib.sha256(before_text.encode()).hexdigest()
        before_pages = tuple(page.text for page in parsed.pages)
        shown_before = _shown_hash(parsed)
        shadow_started = time.perf_counter()
        log_mark = LOG_BUFFER.tell()
        returned = _maybe_shadow(
            settings,
            path,
            parsed,
            job_id="phase151",
            document_id=file_hash[:32],
        )
        shadow_ms.append((time.perf_counter() - shadow_started) * 1000)
        if returned is not parsed:
            _stop("identity_changed", processed_documents=index + 1)
        if parsed.text != before_text or hashlib.sha256(parsed.text.encode()).hexdigest() != before_hash:
            _stop("text_hash_changed", processed_documents=index + 1)
        if tuple(page.text for page in parsed.pages) != before_pages:
            _stop("text_hash_changed", processed_documents=index + 1)
        if _shown_hash(parsed) != shown_before:
            _stop("shown_text_changed", processed_documents=index + 1)
        fresh = LOG_BUFFER.getvalue()[log_mark:]
        if "glyph_shadow_failed" in fresh:
            failed_logs += 1
            _stop("shadow_exception", processed_documents=index + 1, shadow_exceptions=failed_logs)
        if len(captured) != index + 1:
            _stop("shadow_report_missing", processed_documents=index + 1)
        report = captured[-1]
        if len(report.pages) != len(parsed.pages):
            _stop("page_count_changed", processed_documents=index + 1)
        page_texts.append(before_text)
        production_duration += report.duration_ms
        production_pdfium += report.pdfium_ms
        production_plumber += report.pdfplumber_ms
        if report.duration_ms == 0:
            zero_production_duration += 1
        seen_status: set[str] = set()
        eligible_here = 0
        for page in report.pages:
            if page.status not in status_pages:
                _stop("unexpected_status")
            status_pages[page.status] += 1
            seen_status.add(page.status)
            candidate_glyphs += page.candidate_glyphs
            accepted_glyphs += page.accepted_glyphs
            if page.opened_pdfplumber:
                eligible_here += 1
                if page.status != "recovered":
                    rejected_glyphs_known += page.candidate_glyphs
        for status in seen_status:
            status_documents[status] += 1
        eligible_pages += eligible_here
        if eligible_here:
            documents_with_eligible += 1
        if any(status != "not_needed" for status in seen_status):
            documents_with_any_drop_status += 1
        from contractiq.parsing.glyph_shadow import public_payload

        payload = public_payload(report)
        expected_rejected = {
            status: sum(1 for page in report.pages if page.status == status)
            for status in STATUSES
            if status not in {"not_needed", "recovered"} and any(page.status == status for page in report.pages)
        }
        if payload["pages_inspected"] != len(report.pages):
            payload_mismatches += 1
        if payload["candidate_glyphs"] != sum(page.candidate_glyphs for page in report.pages):
            payload_mismatches += 1
        if payload["accepted_glyphs"] != sum(page.accepted_glyphs for page in report.pages):
            payload_mismatches += 1
        if payload["pages_with_candidates"] != eligible_here:
            payload_mismatches += 1
        if payload["rejected_pages"] != expected_rejected:
            payload_mismatches += 1
        if index % 10 == 9:
            print(f"processed {index + 1}", file=sys.stderr)

    after = {label: _job_result_digest(path) for label, path in databases}
    database_report = []
    job_results_changed = False
    for label, _path in databases:
        same = before[label] == after[label]
        database_report.append(
            {
                "label": label,
                "rows": before[label]["rows"],
                "unchanged": same,
            }
        )
        if not same:
            job_results_changed = True

    if opens[0] != eligible_pages or extracts[0] != eligible_pages:
        plumber_limited = False
    else:
        plumber_limited = True

    log_text = LOG_BUFFER.getvalue()
    privacy_unexpected: list[str] = []
    vocabulary_collisions: list[str] = []
    hex_collisions = 0
    if ".pdf" in log_text.lower() or "dev_pdfs" in log_text or "sk-" in log_text:
        privacy_unexpected.append("log_marker")
    for line in log_text.splitlines():
        if len(line) > 2000:
            privacy_unexpected.append("long_log_line")
            break
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            privacy_unexpected.append("non_json_log")
            continue
        for key, value in record.items():
            if key == "timestamp":
                continue
            if isinstance(value, dict):
                items = list(value.keys())
            elif isinstance(value, str):
                items = [value]
            else:
                continue
            for item in items:
                if not isinstance(item, str):
                    continue
                if any(character.isspace() for character in item) or len(item) > 32:
                    privacy_unexpected.append("log_string_shape")
                allowed = item in VOCABULARY or (len(item) == 32 and all(character in "0123456789abcdef" for character in item))
                if not allowed and item not in {"event"}:
                    if key not in {"event", "level"}:
                        privacy_unexpected.append("unexpected_log_field")
                if len(item) > 1 and any(item in page for page in page_texts):
                    if item in VOCABULARY:
                        vocabulary_collisions.append(item)
                    elif len(item) == 32 and all(character in "0123456789abcdef" for character in item):
                        hex_collisions += 1
                    else:
                        privacy_unexpected.append("page_substring")
    if "contractiq.extraction.openrouter" in sys.modules:
        privacy_unexpected.append("provider_imported")
    _context_strings(page_texts)

    result = {
        "stopped": False,
        "expected_documents": 82,
        "processed_documents": len(entries),
        "failed_documents": 0,
        "checksum_mismatches": 0,
        "checksum_files": 82,
        "pdfs_in_directory": len(by_name),
        "pages_inspected": sum(status_pages.values()),
        "documents_with_eligible_candidates": documents_with_eligible,
        "documents_with_non_not_needed_page": documents_with_any_drop_status,
        "pages_by_status": status_pages,
        "documents_by_status": status_documents,
        "eligible_pages": eligible_pages,
        "candidate_glyphs": candidate_glyphs,
        "accepted_glyphs": accepted_glyphs,
        "rejected_glyphs_on_eligible_pages": rejected_glyphs_known,
        "candidate_runs": None,
        "pdfplumber_opens": opens[0],
        "pdfplumber_extracts": extracts[0],
        "pdfplumber_limited_to_eligible_pages": plumber_limited,
        "ambiguous_pages": status_pages["ambiguous_position"],
        "disagreement_pages": status_pages["confirmation_mismatch"],
        "reversed_reading_order_pages": 0 if status_pages["confirmation_mismatch"] == 0 else None,
        "interior_drop_pages": status_pages["interior_drop"],
        "isolated_off_page_pages": status_pages["isolated_off_page"],
        "shadow_document_exceptions": failed_logs,
        "confirmation_unavailable_pages": status_pages["confirmation_unavailable"],
        "parse_ms_total": round(sum(parse_ms), 3),
        "parse_ms_mean": round(statistics.fmean(parse_ms), 3),
        "parse_ms_median": round(statistics.median(parse_ms), 3),
        "shadow_ms_total": round(sum(shadow_ms), 3),
        "shadow_ms_mean": round(statistics.fmean(shadow_ms), 3),
        "shadow_ms_median": round(statistics.median(shadow_ms), 3),
        "shadow_ms_per_page_mean": round(sum(shadow_ms) / sum(status_pages.values()), 3) if status_pages else None,
        "shadow_ms_per_page_median": None,
        "production_duration_ms": production_duration,
        "production_pdfium_ms": production_pdfium,
        "production_pdfplumber_ms": production_plumber,
        "documents_with_production_duration_ms_zero": zero_production_duration,
        "documents_without_pdfplumber": len(entries) - documents_with_eligible,
        "documents_shadow_not_invoked": 0,
        "alignment_trials": alignment_trials,
        "payload_mismatches": payload_mismatches,
        "error_types": sorted(set(error_types)),
        "pypdfium2_version": pdfium_version,
        "pdfplumber_version": plumber_version,
        "glyph_recovery": "shadow",
        "on_rejected": True,
        "provider_module_loaded": "contractiq.extraction.openrouter" in sys.modules,
        "databases": database_report,
        "privacy_unexpected": sorted(set(privacy_unexpected)),
        "vocabulary_collisions": sorted(set(vocabulary_collisions)),
        "document_id_page_collisions": hex_collisions,
        "job_results_changed": job_results_changed,
        "log_lines": len([line for line in log_text.splitlines() if line.strip()]),
    }
    if job_results_changed or privacy_unexpected or not plumber_limited:
        result["stopped"] = True
        if job_results_changed:
            result["reason"] = "job_results_changed"
        elif privacy_unexpected:
            result["reason"] = "log_scan_failed"
        else:
            result["reason"] = "pdfplumber_scope"
        print(json.dumps(result, sort_keys=True))
        raise SystemExit(2)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
