"""Isolated evidence-verification study for one fictional demo extraction.

This module is not imported by the API, the worker, or the evaluator.
It does not rewrite stored quotes, and it does not call a model.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium

from contractiq.catalog.fields import FieldTask, load_catalog
from contractiq.extraction.support import apply_field_support
from contractiq.parsing.pdfplumber_parser import PdfPlumberParser
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.validation.evidence import judge_field


def _historical_demo_root() -> Path:
    override = os.environ.get("CONTRACTIQ_HISTORICAL_DEMO_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return Path(__file__).resolve().parents[1] / ".historical-demo-dir-unset"


DEMO_PDF = _historical_demo_root() / "demo-agreement.pdf"
DEMO_DB = _historical_demo_root() / "serving" / "serving.sqlite"
JOB_ID = "2554a8eb8dc348b197eb6074ba329456"

# Closed duration atoms. Hyphen and space are the same separator.
# "1 year" and "one year" match. "30 days" and "thirty days" match.
# Business days are a different atom. Months are not converted to years.
_DURATION = re.compile(
    r"\b(?:(?P<num>30|thirty)\s+(?P<biz>business\s+)?days|(?P<year>1|one)(?:[\s-]+)years?)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Verdict:
    quote: str
    value: str | list[str] | None
    page_number: int | None
    match_method: str | None
    transformations: tuple[str, ...]
    match_count: int
    ambiguous: bool
    exact_value: bool
    production_lexical: str
    duration: str
    semantic: str


def exact_value_in_quote(quote: str, value: str | list[str] | None) -> bool:
    """Case-sensitive substring. No whitespace folding and no date parsing."""
    if value is None:
        return False
    items = value if isinstance(value, list) else [value]
    if isinstance(value, list):
        return any(item != "" and item in quote for item in items)
    return all(item != "" and item in quote for item in items)


def _duration_atoms(text: str) -> set[str]:
    found: set[str] = set()
    for match in _DURATION.finditer(text):
        if match.group("year"):
            found.add("year:1")
            continue
        kind = "business-day:30" if match.group("biz") else "day:30"
        found.add(kind)
    return found


def duration_equivalence(quote: str, value: str | list[str] | None) -> str:
    """Conservative duration check. Returns equivalent, not_equivalent, or not_applicable.

    A calendar day count is not a business-day count. Twelve months are not one year.
    The original quote is not rewritten.
    """
    if not isinstance(value, str) or not value.strip():
        return "not_applicable"
    value_atoms = _duration_atoms(value)
    quote_atoms = _duration_atoms(quote)
    if not value_atoms and not quote_atoms:
        return "not_applicable"
    if not value_atoms:
        return "not_equivalent"
    if "business-day:30" in value_atoms and "business-day:30" not in quote_atoms:
        return "not_equivalent"
    if "day:30" in value_atoms and "business-day:30" in quote_atoms and "day:30" not in quote_atoms:
        return "not_equivalent"
    if value_atoms <= quote_atoms:
        return "equivalent"
    return "not_equivalent"


def semantic_support(quote: str, value: str | list[str] | None) -> str:
    """Study-only meaning check. This is not quotation support and not lexical support.

    S1. Duration equivalence from the closed atom list.
    S2. Renewal word order: both sides contain successive, one, year, and term/terms
        after hyphens are split and the word "of" is ignored.
    Negation is not read. Neither rule invents words that are absent from both sides.
    """
    if duration_equivalence(quote, value) == "equivalent":
        return "equivalent"
    if not isinstance(value, str):
        return "not_evaluated"
    value_tokens = _semantic_tokens(value)
    quote_tokens = _semantic_tokens(quote)
    needed = {"successive", "one", "year"}
    if needed <= value_tokens and needed <= quote_tokens and (
        "term" in value_tokens or "terms" in value_tokens
    ) and ("term" in quote_tokens or "terms" in quote_tokens):
        return "equivalent"
    if value_tokens and quote_tokens:
        return "not_equivalent"
    return "not_evaluated"


def _semantic_tokens(text: str) -> set[str]:
    lowered = text.casefold().replace("-", " ")
    return {token for token in re.findall(r"[a-z0-9]+", lowered) if token != "of"}


def production_verdict(
    *,
    field_id: str,
    task: FieldTask,
    value: str | list[str] | None,
    quote: str,
    document,
) -> Verdict:
    field, _issues = judge_field(
        field_id=field_id,
        active=True,
        task=task,
        value=value,
        quotes=[quote],
        document=document,
    )
    field, _issues = apply_field_support(field, _issues, task=task)
    span = field.evidence[0]
    return Verdict(
        quote=span.quote,
        value=field.value,
        page_number=span.page_number,
        match_method=None if span.match_method is None else span.match_method.value,
        transformations=tuple(span.transformations),
        match_count=span.match_count,
        ambiguous=span.existence.value == "ambiguous",
        exact_value=exact_value_in_quote(quote, value),
        production_lexical=span.lexical_support.value,
        duration=duration_equivalence(quote, value) if task is FieldTask.NORMALIZED_VALUE else "not_applicable",
        semantic=semantic_support(quote, value) if task is FieldTask.NORMALIZED_VALUE else "not_evaluated",
    )


def load_stored() -> tuple[dict, list[dict]]:
    connection = sqlite3.connect(f"file:{DEMO_DB}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    row = connection.execute(
        """
        SELECT prompt_sha1, schema_version, parser_name, parser_version,
               requested_model, actual_model, input_tokens, output_tokens,
               estimated_usd, provider_usd, debited_usd, fields_json
        FROM job_results WHERE job_id = ?
        """,
        (JOB_ID,),
    ).fetchone()
    fields = json.loads(row["fields_json"])
    meta = {key: row[key] for key in row.keys() if key != "fields_json"}
    return meta, fields


def layout_report(pdf_path: Path) -> dict:
    document = pdfium.PdfDocument(pdf_path)
    page = document[0]
    width, height = page.get_size()
    textpage = page.get_textpage()
    overflow = []
    for index in range(textpage.count_chars()):
        box = textpage.get_charbox(index)
        character = textpage.get_text_range(index, 1)
        right = max(box[0], box[2])
        if right > width + 0.5:
            overflow.append({"char": character, "right": round(right, 2), "page_width": round(width, 2)})
    pdfium_text = PdfiumParser().parse(pdf_path).pages[0].text
    plumber_text = PdfPlumberParser().parse(pdf_path).pages[0].text
    return {
        "page_width": round(width, 2),
        "page_height": round(height, 2),
        "chars_past_right_edge": len(overflow),
        "overflow_tail": "".join(item["char"] for item in overflow),
        "pdfium_has_renews_for": "renews for" in pdfium_text,
        "pdfium_has_renewsfor": "renewsfor" in pdfium_text,
        "plumber_has_renews_for": "renews for" in plumber_text,
        "plumber_has_renewsfor": "renewsfor" in plumber_text,
        "pdfium_has_audit_space": "Audit Rights: Either" in pdfium_text,
        "pdfium_has_audit_nospace": "Audit Rights:Either" in pdfium_text,
        "plumber_has_audit_space": "Audit Rights: Either" in plumber_text,
        "pdfium_renewal_line": next(
            (line for line in pdfium_text.splitlines() if line.startswith("Renewal Term:")),
            "",
        ),
        "plumber_renewal_line": next(
            (line for line in plumber_text.splitlines() if "Renewal Term:" in line),
            "",
        ),
    }


def synthetic_cases() -> list[dict]:
    base = "The agreement renews for successive terms of one year unless either party gives thirty days notice."
    repeated = base + "\n" + base
    return [
        {
            "name": "exact quote and exact value",
            "document": "Party A: Northwind Lantern Cooperative, a fictional entity.",
            "quote": "Northwind Lantern Cooperative",
            "value": "Northwind Lantern Cooperative",
            "field_id": "Parties",
            "expect_exact_value": True,
            "expect_production": "supported",
            "expect_duration": "not_applicable",
            "expect_ambiguous": False,
        },
        {
            "name": "whitespace variation in the document",
            "document": "Notice period: thirty   days notice.",
            "quote": "thirty days notice",
            "value": "thirty days",
            "field_id": "Notice Period To Terminate Renewal",
            "expect_exact_value": True,
            "expect_production": "supported",
            "expect_duration": "equivalent",
            "expect_match": "whitespace_match",
        },
        {
            "name": "digits versus the word thirty",
            "document": base,
            "quote": "thirty days notice",
            "value": "30 days",
            "field_id": "Notice Period To Terminate Renewal",
            "expect_exact_value": False,
            "expect_production": "not_supported",
            "expect_duration": "equivalent",
        },
        {
            "name": "one year versus 1 year",
            "document": "The term is 1 year.",
            "quote": "1 year",
            "value": "one year",
            "field_id": "Renewal Term",
            "expect_exact_value": False,
            "expect_production": "not_supported",
            "expect_duration": "equivalent",
        },
        {
            "name": "date prose versus ISO",
            "document": "Agreement Date: January 15, 2026.",
            "quote": "January 15, 2026",
            "value": "2026-01-15",
            "field_id": "Agreement Date",
            "expect_exact_value": False,
            "expect_production": "supported",
            "expect_duration": "not_applicable",
        },
        {
            "name": "trailing punctuation only in the quote",
            "document": "thirty days notice",
            "quote": "thirty days notice.",
            "value": "thirty days",
            "field_id": "Notice Period To Terminate Renewal",
            "expect_production": "not_applicable",
            "expect_missing": True,
        },
        {
            "name": "clipped ending is not invented",
            "document": "gives thirty days notice",
            "quote": "gives thirty days notice.",
            "value": "30 days",
            "field_id": "Notice Period To Terminate Renewal",
            "expect_missing": True,
        },
        {
            "name": "repeated quotation stays ambiguous",
            "document": repeated,
            "quote": base,
            "value": "one year",
            "field_id": "Renewal Term",
            "expect_ambiguous": True,
        },
        {
            "name": "unsupported value",
            "document": base,
            "quote": base,
            "value": "99 years",
            "field_id": "Renewal Term",
            "expect_exact_value": False,
            "expect_production": "not_supported",
            "expect_duration": "not_equivalent",
            "expect_semantic": "not_equivalent",
        },
        {
            "name": "business days are not calendar days",
            "document": "Cure period: 30 days.",
            "quote": "30 days",
            "value": "30 business days",
            "field_id": "Notice Period To Terminate Renewal",
            "expect_duration": "not_equivalent",
            "expect_production": "not_supported",
        },
        {
            "name": "twelve months are not one year",
            "document": "The term is 1 year.",
            "quote": "1 year",
            "value": "12 months",
            "field_id": "Renewal Term",
            "expect_duration": "not_equivalent",
            "expect_semantic": "not_equivalent",
        },
        {
            "name": "renewal word order",
            "document": base,
            "quote": "successive terms of one year",
            "value": "Successive one-year terms",
            "field_id": "Renewal Term",
            "expect_exact_value": False,
            "expect_production": "not_supported",
            "expect_duration": "equivalent",
            "expect_semantic": "equivalent",
        },
    ]


def run_case(case: dict):
    from contractiq.parsing.document import assemble_document

    document = assemble_document("synthetic", "0", [case["document"]])
    catalog = load_catalog()
    task = catalog.by_id(case["field_id"]).task
    verdict = production_verdict(
        field_id=case["field_id"],
        task=task,
        value=case["value"],
        quote=case["quote"],
        document=document,
    )
    problems = []
    if verdict.quote != case["quote"]:
        problems.append("quote rewritten")
    if case.get("expect_missing") and verdict.match_method != "not_found":
        problems.append(f"expected missing, got {verdict.match_method}")
    if case.get("expect_ambiguous") and not verdict.ambiguous:
        problems.append("expected ambiguous")
    if "expect_exact_value" in case and verdict.exact_value != case["expect_exact_value"]:
        problems.append(f"exact value {verdict.exact_value}")
    if "expect_production" in case and verdict.production_lexical != case["expect_production"]:
        problems.append(f"production {verdict.production_lexical}")
    if "expect_duration" in case and verdict.duration != case["expect_duration"]:
        problems.append(f"duration {verdict.duration}")
    if "expect_semantic" in case and verdict.semantic != case["expect_semantic"]:
        problems.append(f"semantic {verdict.semantic}")
    if "expect_match" in case and verdict.match_method != case["expect_match"]:
        problems.append(f"match {verdict.match_method}")
    return verdict, problems


def main() -> None:
    meta, fields = load_stored()
    parsed = PdfiumParser().parse(DEMO_PDF)
    catalog = load_catalog()
    demo_rows = []
    for field in fields:
        task = catalog.by_id(field["field_id"]).task
        for span in field["evidence"]:
            verdict = production_verdict(
                field_id=field["field_id"],
                task=task,
                value=field["value"],
                quote=span["quote"],
                document=parsed,
            )
            if verdict.production_lexical != span["lexical_support"]:
                raise SystemExit(
                    f"baseline drift {field['field_id']}: study {verdict.production_lexical} stored {span['lexical_support']}"
                )
            if verdict.quote != span["quote"]:
                raise SystemExit("quote was rewritten")
            demo_rows.append(
                {
                    "field_id": field["field_id"],
                    "exact_value": verdict.exact_value,
                    "production_lexical": verdict.production_lexical,
                    "duration": verdict.duration,
                    "semantic": verdict.semantic,
                    "match_method": verdict.match_method,
                    "ambiguous": verdict.ambiguous,
                }
            )
        if not field["evidence"]:
            demo_rows.append(
                {
                    "field_id": field["field_id"],
                    "exact_value": False,
                    "production_lexical": "absent",
                    "duration": "not_applicable",
                    "semantic": "not_evaluated",
                    "match_method": None,
                    "ambiguous": False,
                }
            )
    synthetic = []
    failures = []
    for case in synthetic_cases():
        verdict, problems = run_case(case)
        synthetic.append({"name": case["name"], "problems": problems, "match_method": verdict.match_method, "duration": verdict.duration, "semantic": verdict.semantic, "production": verdict.production_lexical, "ambiguous": verdict.ambiguous})
        failures.extend(f"{case['name']}: {problem}" for problem in problems)
    if failures:
        raise SystemExit("\n".join(failures))
    quoted = [row for row in demo_rows if row["match_method"]]
    normalized_values = [
        row
        for row in demo_rows
        if row["field_id"]
        in {
            "Document Name",
            "Parties",
            "Agreement Date",
            "Effective Date",
            "Expiration Date",
            "Renewal Term",
            "Notice Period To Terminate Renewal",
            "Governing Law",
        }
    ]
    def rate(rows: list[dict], key: str, wanted: str) -> str:
        if not rows:
            return "0/0"
        hits = sum(row[key] == wanted for row in rows)
        return f"{hits}/{len(rows)}"

    summary = {
        "baseline": meta,
        "layout": layout_report(DEMO_PDF),
        "demo_quote_exact": rate(quoted, "match_method", "exact_match"),
        "demo_ambiguous": sum(row["ambiguous"] for row in demo_rows),
        "demo_exact_value_on_normalized_fields": rate(
            [row for row in normalized_values if row["production_lexical"] != "absent"],
            "exact_value",
            True,
        ),
        "demo_production_supported_on_normalized_quotes": rate(
            [row for row in normalized_values if row["match_method"]],
            "production_lexical",
            "supported",
        ),
        "demo_duration_equivalent_on_normalized_quotes": rate(
            [row for row in normalized_values if row["match_method"]],
            "duration",
            "equivalent",
        ),
        "demo_semantic_equivalent_on_normalized_quotes": rate(
            [row for row in normalized_values if row["match_method"]],
            "semantic",
            "equivalent",
        ),
        "demo_rows": demo_rows,
        "synthetic_passed": len(synthetic),
        "synthetic": synthetic,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
