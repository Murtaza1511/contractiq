"""Shadow glyph recovery. Production text stays the bounded parse."""

import sqlite3
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import study_parser_recovery_14_6 as study
from contractiq.api.executor import _field_payload, _maybe_shadow, reconcile_job
from contractiq.api.store import ServingStore
from contractiq.catalog.fields import load_catalog
from contractiq.api.worker import load_settings
from contractiq.config import PRIMARY_MODEL_ID, Settings
from contractiq.extraction.assemble import assemble_output
from contractiq.extraction.context import FullDocumentContext
from contractiq.ingestion.store import DocumentRepository
from contractiq.logging import configure_logging
from contractiq.parsing.document import ParsedDocument
from contractiq.parsing.glyph_shadow import (
    _confirmation_insertions,
    classify_alignment,
    inspect_document,
    log_shadow,
    public_payload,
)
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.schema.models import EvidenceSpan, ExtractedField
from contractiq.schema.states import ExistenceStatus, FieldState, LexicalSupport

NOTICE = "This agreement renews for successive terms of one year unless either party gives thirty days notice."


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {"openrouter_api_key": "", "_env_file": None}
    values.update(overrides)
    return Settings(**values)


def _pdf(tmp_path: Path, name: str, pages: list[list[dict]]) -> tuple[Path, ParsedDocument]:
    path = tmp_path / f"{name}.pdf"
    study.write_fixture_pdf(path, pages)
    parsed = PdfiumParser().parse(path)
    return path, parsed


def test_default_and_explicit_off_leave_the_document_alone(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("CONTRACTIQ_GLYPH_RECOVERY", raising=False)
    assert _settings().glyph_recovery == "off"
    assert _settings(glyph_recovery=" off ").glyph_recovery == "off"
    path, parsed = _pdf(
        tmp_path,
        "plain",
        [[{"text": "Agreement Date: January 15, 2026.", "x": 72, "y": 720, "size": 12}]],
    )
    text = parsed.text
    returned = _maybe_shadow(
        _settings(),
        path,
        parsed,
        job_id="job",
        document_id="doc",
    )
    assert returned is parsed
    assert parsed.text == text


def test_invalid_and_on_fail_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValidationError, match="must be off or shadow"):
        _settings(glyph_recovery="yes")
    with pytest.raises(ValidationError, match="not supported"):
        _settings(glyph_recovery="on")
    monkeypatch.setenv("CONTRACTIQ_GLYPH_RECOVERY", "on")
    with pytest.raises(SystemExit, match="not supported"):
        load_settings()


def test_plain_page_does_not_open_pdfplumber(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path, parsed = _pdf(
        tmp_path,
        "plain",
        [[{"text": "Agreement Date: January 15, 2026.", "x": 72, "y": 720, "size": 12}]],
    )

    def opened(*_args, **_kwargs):
        raise AssertionError("pdfplumber was opened")

    monkeypatch.setattr("pdfplumber.open", opened)
    report = inspect_document(path, parsed)
    assert report.pages[0].status == "not_needed"
    assert report.pages[0].opened_pdfplumber is False
    assert parsed.text == "Agreement Date: January 15, 2026."


def test_unique_bottom_edge_is_accepted_without_changing_text(tmp_path: Path) -> None:
    path, parsed = _pdf(
        tmp_path,
        "bottom",
        [[{"text": "Bottom edge notice.", "x": 72, "y": -2, "size": 18}]],
    )
    original = parsed.text
    report = inspect_document(path, parsed)
    assert report.pages[0].status == "recovered"
    assert report.pages[0].accepted_glyphs == 1
    assert parsed.text == original
    assert not original.endswith(".")
    context = FullDocumentContext().build(parsed, [], 100_000)
    assert context.windows[0].shown_text == f"[page 1]\n{original}"


def test_ambiguous_alignment_and_reversed_confirmation_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert classify_alignment("aaaa", "aa")[0] == "ambiguous_position"
    status, dropped = classify_alignment("notice.", "notice")
    assert status == "unique"
    assert _confirmation_insertions("notice", ".eciton") != tuple("notice."[index] for index in dropped)
    path, parsed = _pdf(
        tmp_path,
        "rotated",
        [[{"text": "Rotated past the top edge of the page.", "x": 80, "y": 760, "size": 18, "rotate": 90}]],
    )
    original = parsed.text
    report = inspect_document(path, parsed)
    assert report.pages[0].status == "ambiguous_position"
    assert report.pages[0].accepted_glyphs == 0
    assert parsed.text == original

    bottom, bottom_parsed = _pdf(
        tmp_path,
        "bottom",
        [[{"text": "Bottom edge notice.", "x": 72, "y": -2, "size": 18}]],
    )

    class _Page:
        def extract_text(self) -> str:
            return ".eciton"

    class _Document:
        pages = [_Page()]

        def __enter__(self) -> "_Document":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    monkeypatch.setattr("pdfplumber.open", lambda *_args, **_kwargs: _Document())
    reversed_report = inspect_document(bottom, bottom_parsed)
    assert reversed_report.pages[0].status == "confirmation_mismatch"
    assert bottom_parsed.text == "Bottom edge notice"


def test_fully_off_page_line_is_not_a_candidate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path, parsed = _pdf(
        tmp_path,
        "below",
        [[{"text": "Bottom edge notice.", "x": 72, "y": -20, "size": 18}]],
    )

    def opened(*_args, **_kwargs):
        raise AssertionError("pdfplumber was opened")

    monkeypatch.setattr("pdfplumber.open", opened)
    report = inspect_document(path, parsed)
    assert report.pages[0].status == "isolated_off_page"
    assert report.pages[0].opened_pdfplumber is False
    assert parsed.text == ""


def test_times_roman_clip_keeps_the_helvetica_line(tmp_path: Path) -> None:
    path, parsed = _pdf(
        tmp_path,
        "times",
        [[
            {"text": "Helvetica stays inside.", "x": 72, "y": 720, "size": 12, "font": "Helvetica"},
            {"text": NOTICE, "x": 180, "y": 680, "size": 12, "font": "Times-Roman"},
            {"text": "After the clip.", "x": 72, "y": 640, "size": 12, "font": "Helvetica"},
        ]],
    )
    original = parsed.text
    report = inspect_document(path, parsed)
    assert report.pages[0].status == "recovered"
    assert "Helvetica stays inside." in parsed.text
    assert parsed.text == original
    assert "s notice." not in original


def test_apostrophe_disagreement_is_not_an_insertion() -> None:
    bounded = "Each party\u2019s notice"
    assert _confirmation_insertions(bounded, "Each party's notice.") is None
    assert _confirmation_insertions(bounded, bounded + ".") == (".",)


def test_shadow_exception_keeps_bounded_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    path, parsed = _pdf(
        tmp_path,
        "bottom",
        [[{"text": "Bottom edge notice.", "x": 72, "y": -2, "size": 18}]],
    )
    original = parsed.text

    def opened(*_args, **_kwargs):
        raise RuntimeError("Bottom edge notice LEAK")

    monkeypatch.setattr("pdfplumber.open", opened)
    configure_logging("INFO")
    report = inspect_document(path, parsed)
    log_shadow(report, job_id="job-1", document_id="doc-1")
    captured = capsys.readouterr().out
    assert report.pages[0].status == "confirmation_unavailable"
    assert parsed.text == original
    assert "LEAK" not in captured
    assert "Bottom edge notice" not in captured
    assert "confirmation_unavailable" in captured


def test_payload_and_field_record_have_no_page_text(tmp_path: Path) -> None:
    path, parsed = _pdf(
        tmp_path,
        "bottom",
        [[{"text": "Bottom edge notice.", "x": 72, "y": -2, "size": 18}]],
    )
    payload = public_payload(inspect_document(path, parsed))
    rendered = repr(payload)
    assert "Bottom" not in rendered
    assert "notice" not in rendered
    field = ExtractedField(
        field_id="Document Name",
        state=FieldState.PRESENT,
        value="Bottom edge notice",
        evidence=[
            EvidenceSpan(
                quote="Bottom edge notice",
                page_number=1,
                page_char_start=0,
                page_char_end=18,
                document_char_start=0,
                document_char_end=18,
                existence=ExistenceStatus.EXACT,
                lexical_support=LexicalSupport.SUPPORTED,
            )
        ],
    )
    stored = _field_payload(field)
    assert set(stored) == {"field_id", "state", "value", "failure_detail", "evidence"}
    assert set(stored["evidence"][0]) == {
        "quote",
        "page_number",
        "existence",
        "lexical_support",
        "semantic_support",
    }
    assert "document_char_start" not in stored["evidence"][0]


def test_reconciliation_with_shadow_matches_off_and_does_not_rewrite(tmp_path: Path) -> None:
    source = tmp_path / "demo.pdf"
    study.write_fixture_pdf(
        source,
        [[{"text": "Bottom edge notice.", "x": 72, "y": -2, "size": 18}]],
    )
    off_json = _reconcile(tmp_path / "off", source, "off")
    shadow_json = _reconcile(tmp_path / "shadow", source, "shadow")
    assert shadow_json == off_json
    assert "glyph" not in shadow_json
    connection = sqlite3.connect(tmp_path / "shadow" / "serving" / "serving.sqlite")
    before = connection.execute("SELECT fields_json FROM job_results").fetchone()[0]
    connection.close()
    with pytest.raises(Exception):
        _reconcile_again(tmp_path / "shadow")
    connection = sqlite3.connect(tmp_path / "shadow" / "serving" / "serving.sqlite")
    after = connection.execute("SELECT fields_json FROM job_results").fetchone()[0]
    connection.close()
    assert after == before


def _reconcile(root: Path, source: Path, mode: str) -> str:
    serving = root / "serving"
    serving.mkdir(parents=True)
    store = ServingStore(serving / "serving.sqlite")
    documents = DocumentRepository(serving / "documents.sqlite", serving / "blobs")
    stored = documents.add_pdf(source)
    store.record_document(
        tenant_id="tenant-a",
        document_id=stored.document_id,
        filename=stored.filename,
        sha256=stored.sha256,
        byte_size=stored.byte_size,
    )
    start = datetime(2026, 12, 13, tzinfo=UTC)
    job = store.create_job(tenant_id="tenant-a", document_id=stored.document_id, requested_model=PRIMARY_MODEL_ID)
    store.claim_next("worker", now=start, lease_seconds=5)
    store.try_reserve(
        job_id=job.job_id,
        estimated_usd=Decimal("0.01"),
        reserved_usd=Decimal("0.02"),
        cap_usd=Decimal("2"),
        now=start,
        lease_owner="worker",
    )
    store.mark_dispatched(job.job_id, now=start, lease_seconds=5, lease_owner="worker")
    store.save_provider_response(
        request_id="req-1",
        job_id=job.job_id,
        reservation_id=store.open_reservation_id(job.job_id),
        generation_id="gen-stored",
        actual_model="openai/gpt-test-snapshot",
        provider="TestProvider",
        input_tokens=4,
        output_tokens=2,
        provider_usd=Decimal("0.01"),
        content=_absent(),
        document_sha256=stored.document_id,
        now=start,
        lease_owner="worker",
    )
    store.mark_outcome_unknown(job.job_id, "response_not_finalized", now=start, lease_owner="worker")
    reconcile_job(
        job.job_id,
        store=store,
        documents=documents,
        settings=_settings(glyph_recovery=mode, serving_budget_usd=Decimal("2"), data_dir=root),
        parser=PdfiumParser(),
        expected_generation_id="gen-stored",
    )
    connection = sqlite3.connect(store.path)
    payload = connection.execute("SELECT fields_json FROM job_results").fetchone()[0]
    connection.close()
    return payload


def _reconcile_again(root: Path) -> None:
    serving = root / "serving"
    store = ServingStore(serving / "serving.sqlite")
    documents = DocumentRepository(serving / "documents.sqlite", serving / "blobs")
    connection = sqlite3.connect(store.path)
    job_id = connection.execute("SELECT job_id FROM job_results").fetchone()[0]
    connection.close()
    reconcile_job(
        job_id,
        store=store,
        documents=documents,
        settings=_settings(glyph_recovery="shadow", serving_budget_usd=Decimal("2"), data_dir=root),
        parser=PdfiumParser(),
        expected_generation_id="gen-stored",
    )


def _absent() -> str:
    import json

    fields = [
        {
            "field_id": spec.field_id,
            "status": "absent",
            "values": [],
            "evidence": [],
            "confidence": None,
            "support": "direct",
        }
        for spec in load_catalog().active_fields
    ]
    return json.dumps({"fields": fields})


def test_assemble_output_uses_the_bounded_document(tmp_path: Path) -> None:
    path, parsed = _pdf(
        tmp_path,
        "bottom",
        [[{"text": "Bottom edge notice.", "x": 72, "y": -2, "size": 18}]],
    )
    original = parsed.text
    inspect_document(path, parsed)
    fields, _issues, schema_ok = assemble_output(
        _absent(),
        document=parsed,
        active_fields=load_catalog().active_fields,
    )
    assert schema_ok
    assert parsed.text == original
    assert all(not field.evidence for field in fields)
