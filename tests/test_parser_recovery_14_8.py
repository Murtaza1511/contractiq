"""Phase 14.8 regression gate. The production parser is not modified.

Fixtures are generated PDFs or direct calls to the Phase 14.6 study harness.
``recover_page`` is not a production function. These tests record what that
harness does and where the Phase 14.7 proposal asks for a different decision.
"""

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import study_parser_recovery_14_6 as study
from contractiq.config import Settings
from contractiq.parsing.document import assemble_document
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.validation.evidence import verify_quote

NOTICE = "This agreement renews for successive terms of one year unless either party gives thirty days notice."
CURLY = "\u2019"


def _report(tmp_path: Path, name: str, pages: list[list[dict]]) -> dict:
    path = tmp_path / f"{name}.pdf"
    study.write_fixture_pdf(path, pages)
    return study.compare_pdf(path)


def _glyphs(text: str, outside_at: set[int]) -> tuple[study.Glyph, ...]:
    glyphs = []
    for index, character in enumerate(text):
        outside = ("right",) if index in outside_at else ()
        right = 620.0 if outside else 10.0
        glyphs.append(study.Glyph(index, character, 0.0, right, 0.0, 10.0, outside))
    return tuple(glyphs)


def test_bottom_edge_drops_the_period_and_keeps_the_bounded_offsets(tmp_path: Path) -> None:
    """Helvetica 18 pt, baseline y=-2, on a 612 by 792 page whose bottom is 0.

    The content stream is ``(Bottom edge notice.) Tj``. Nineteen glyph boxes
    cross the bottom edge. Bounded extraction drops only the final period.
    """
    report = _report(
        tmp_path,
        "bottom",
        [[{"text": "Bottom edge notice.", "x": 72, "y": -2, "size": 18}]],
    )
    bounded, full, glyphs = study.pdfium_glyphs(tmp_path / "bottom.pdf", 0)
    assert any(glyph.character == "." and "bottom" in glyph.outside for glyph in glyphs)
    assert "." in full
    assert bounded == "Bottom edge notice"
    assert report["primary_document"].text == bounded
    assert PdfiumParser().parse(tmp_path / "bottom.pdf").text == bounded
    page = report["pages"][0]
    assert page["dropped_characters"] == "."
    assert page["accepted"] is True
    assert page["recovered_characters"] == "."
    assert study.alignment_count(full, bounded) == 1
    quote = "Bottom edge notice"
    primary = verify_quote(report["primary_document"], quote, lexical=False)
    hybrid = verify_quote(report["hybrid_document"], quote, lexical=False)
    assert primary.existence.value == "exact"
    assert (primary.document_char_start, primary.document_char_end) == (0, 18)
    assert (hybrid.document_char_start, hybrid.document_char_end) == (0, 18)
    assert report["hybrid_text"] == bounded + "."


def test_times_roman_clip_leaves_the_helvetica_line_in_place(tmp_path: Path) -> None:
    """Two standard fonts on one page. Times-Roman is the line that crosses x=612.

    Helvetica is drawn at x=72. Times-Roman, 12 pt, starts at x=180. A second
    Helvetica line is drawn below it so a quote after the clip has an offset
    that can move.
    """
    report = _report(
        tmp_path,
        "times",
        [[
            {"text": "Helvetica stays inside.", "x": 72, "y": 720, "size": 12, "font": "Helvetica"},
            {"text": NOTICE, "x": 180, "y": 680, "size": 12, "font": "Times-Roman"},
            {"text": "After the clip.", "x": 72, "y": 640, "size": 12, "font": "Helvetica"},
        ]],
    )
    bounded, full, glyphs = study.pdfium_glyphs(tmp_path / "times.pdf", 0)
    assert "Times-Roman" in (tmp_path / "times.pdf").read_bytes().decode("latin-1")
    assert any(glyph.outside for glyph in glyphs)
    assert "s notice." in full
    assert report["primary_document"].text == bounded
    assert PdfiumParser().parse(tmp_path / "times.pdf").text == bounded
    page = report["pages"][0]
    assert page["dropped_characters"] == "s notice."
    assert page["accepted"] is True
    assert study.alignment_count(full, bounded) == 1
    early = "Helvetica stays inside."
    later = "After the clip."
    primary_early = verify_quote(report["primary_document"], early, lexical=False)
    hybrid_early = verify_quote(report["hybrid_document"], early, lexical=False)
    primary_later = verify_quote(report["primary_document"], later, lexical=False)
    hybrid_later = verify_quote(report["hybrid_document"], later, lexical=False)
    assert primary_early.document_char_start == hybrid_early.document_char_start == 0
    assert hybrid_later.document_char_start == primary_later.document_char_start + len("s notice.")


def test_ambiguous_alignment_is_guessed_by_the_harness() -> None:
    """``aaaa`` against ``aa`` has more than one subsequence alignment.

    Phase 14.7 says an ambiguous alignment is not recovered. ``dropped_indices``
    keeps one left-to-right choice, and ``recover_page`` follows it. The
    production quote search is non-overlapping, so the guessed extra copies
    make ``aa`` ambiguous. A reversed confirmation string is refused.
    """
    assert study.alignment_count("aaaa", "aa") > 1
    assert study.dropped_indices("aaaa", "aa") == [2, 3]
    recovery = study.recover_page(
        number=1,
        bounded="aa",
        full="aaaa",
        plumber="aaaa",
        glyphs=_glyphs("aaaa", {2, 3}),
    )
    assert recovery.accepted is True
    assert recovery.primary_text == "aa"
    assert recovery.text == "aaaa"
    primary = assemble_document("pypdfium2", "5.15.2", ["aa"])
    recovered = assemble_document("study-hybrid", "5.15.2", [recovery.text])
    original = verify_quote(primary, "aa", lexical=False)
    moved = verify_quote(recovered, "aa", lexical=False)
    assert (original.document_char_start, original.document_char_end) == (0, 2)
    assert original.existence.value == "exact"
    assert moved.existence.value == "ambiguous"
    assert moved.document_char_start is None
    reversed_page = study.recover_page(
        number=1,
        bounded="notice",
        full="notice.",
        plumber=".eciton",
        glyphs=_glyphs("notice.", {len("notice.") - 1}),
    )
    assert reversed_page.accepted is False
    assert reversed_page.primary_text == reversed_page.text == "notice"


def test_generated_apostrophe_agrees_and_a_disagreement_is_refused(tmp_path: Path) -> None:
    """The content stream contains an ASCII apostrophe, not U+2019.

    Helvetica 14 pt at x=500, y=700. Both readers emit U+2019 and the same
    clipped period, so this file does not create an apostrophe disagreement.
    The disagreement is a harness input: the text page keeps U+2019 and the
    confirmation string uses U+0027.
    """
    text = "Each party's notice."
    report = _report(tmp_path, "apostrophe", [[{"text": text, "x": 500, "y": 700, "size": 14}]])
    bounded, full, _glyphs_on_page = study.pdfium_glyphs(tmp_path / "apostrophe.pdf", 0)
    plumber = report["recoveries"][0].secondary_text
    assert CURLY in bounded and CURLY in full and CURLY in plumber
    assert "'" not in bounded and "'" not in plumber
    assert report["pages"][0]["dropped_characters"] == "."
    assert report["pages"][0]["accepted"] is True
    assert report["primary_document"].text == bounded
    assert CURLY in report["hybrid_text"]
    assert PdfiumParser().parse(tmp_path / "apostrophe.pdf").text == bounded
    quote = f"Each party{CURLY}s notice"
    primary = verify_quote(report["primary_document"], quote, lexical=False)
    hybrid = verify_quote(report["hybrid_document"], quote, lexical=False)
    assert primary.existence.value == "exact"
    assert (hybrid.document_char_start, hybrid.document_char_end) == (
        primary.document_char_start,
        primary.document_char_end,
    )
    disagreed = f"Each party{CURLY}s notice"
    refused = study.recover_page(
        number=1,
        bounded=disagreed,
        full=disagreed + ".",
        plumber="Each party's notice.",
        glyphs=_glyphs(disagreed + ".", {len(disagreed)}),
    )
    assert refused.accepted is False
    assert refused.text == disagreed
    assert refused.text == refused.primary_text


def test_recovery_flag_is_not_wired_and_shadow_logs_have_no_document_text(monkeypatch: pytest.MonkeyPatch) -> None:
    parser_source = (ROOT / "src" / "contractiq" / "parsing" / "pypdfium_parser.py").read_text(encoding="utf-8")
    assert "get_text_bounded" in parser_source
    assert "get_text_range" not in parser_source
    monkeypatch.setenv("CONTRACTIQ_GLYPH_RECOVERY", "shadow")
    loaded = Settings(_env_file=None)
    assert loaded.glyph_recovery == "shadow"
    monkeypatch.setenv("CONTRACTIQ_GLYPH_RECOVERY", "on")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
    assert study.recovery_flag_value("off") == "off"
    assert study.recovery_flag_value("shadow") == "shadow"
    assert study.recovery_flag_value("on") == "on"
    assert study.recovery_flag_value(None) == "off"
    assert study.recovery_flag_value("yes") == "off"
    safe = {
        "pages_parsed": 1,
        "pages_with_outside_box": 1,
        "pages_with_candidate": 1,
        "glyphs_dropped": 1,
        "glyphs_inserted": 0,
        "pages_refused": 1,
        "pdfium_ms": 1,
        "pdfplumber_ms": 0,
        "splice_ms": 0,
        "pdfplumber_pages_opened": 0,
        "page_number": 1,
        "status": "confirmation_mismatch",
        "pypdfium2_version": "5.15.2",
        "pdfplumber_version": "0.11.11",
    }
    assert study.shadow_log_leaks_document(safe) is False
    assert study.shadow_log_leaks_document({**safe, "quote": "notice"}) is True
    assert study.shadow_log_leaks_document({**safe, "status": "thirty days notice"}) is True
    assert study.shadow_log_leaks_document({**safe, "glyphs_dropped": "notice."}) is True
