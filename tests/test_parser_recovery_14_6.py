"""Parser recovery measurements. Production parsers are not modified."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import study_parser_recovery_14_6 as study
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.validation.evidence import verify_quote

NOTICE = "This agreement renews for successive terms of one year unless either party gives thirty days notice."


def _report(tmp_path: Path, name: str, pages: list[list[dict]]) -> dict:
    path = tmp_path / f"{name}.pdf"
    study.write_fixture_pdf(path, pages)
    return study.compare_pdf(path)


def test_normal_margins_stay_on_pypdfium2(tmp_path: Path) -> None:
    report = _report(
        tmp_path,
        "normal",
        [[{"text": "Agreement Date: January 15, 2026.", "x": 72, "y": 720, "size": 12}]],
    )
    page = report["pages"][0]
    assert page["outside_glyph_count"] == 0
    assert page["recovered_characters"] == ""
    assert page["sources"] == ["pypdfium2"]
    assert report["hybrid_text"] == report["primary_document"].text
    assert report["hybrid_characters"] == report["primary_characters"]


def test_text_near_either_edge_is_not_rewritten(tmp_path: Path) -> None:
    right = _report(tmp_path, "near-right", [[{"text": "Inside.", "x": 540, "y": 720, "size": 12}]])
    left = _report(tmp_path, "near-left", [[{"text": "Left margin.", "x": 4, "y": 720, "size": 12}]])
    for report in (right, left):
        assert report["pages"][0]["dropped_characters"] == ""
        assert report["hybrid_text"] == report["primary_document"].text


def test_right_edge_clip_recovers_only_glyphs_both_layers_contain(tmp_path: Path) -> None:
    report = _report(tmp_path, "past-right", [[{"text": NOTICE, "x": 200, "y": 700, "size": 12}]])
    page = report["pages"][0]
    assert page["accepted"] is True
    assert page["dropped_characters"]
    assert page["recovered_characters"] == page["dropped_characters"]
    assert report["hybrid_text"].endswith("notice.")
    assert report["primary_document"].text != report["hybrid_text"]
    assert report["hybrid_text"] != report["primary_document"].text + report["recoveries"][0].secondary_text
    assert set(page["recovered_characters"]) <= set(page["dropped_characters"])
    bounded, full, _glyphs = study.pdfium_glyphs(tmp_path / "past-right.pdf", 0)
    assert full.endswith("notice.")
    assert report["hybrid_text"] == full
    assert bounded in full


def test_left_edge_clip_inserts_the_hidden_prefix(tmp_path: Path) -> None:
    report = _report(
        tmp_path,
        "past-left",
        [[{"text": "LEFT-EDGE-WORD", "x": -30, "y": 720, "size": 12}]],
    )
    page = report["pages"][0]
    assert page["recovered_characters"] == "LEFT"
    assert report["hybrid_text"] == "LEFT-EDGE-WORD"
    assert report["primary_document"].text == "-EDGE-WORD"
    assert "pdfplumber" in page["sources"]
    assert page["sources"][-1] == "pypdfium2"


def test_larger_type_can_lose_a_line_ending_without_touching_other_lines(tmp_path: Path) -> None:
    report = _report(
        tmp_path,
        "sizes",
        [[
            {"text": "Small line stays inside the page.", "x": 72, "y": 740, "size": 8},
            {"text": NOTICE, "x": 36, "y": 700, "size": 14},
            {"text": "A twelve point line in the margin.", "x": 72, "y": 640, "size": 12},
        ]],
    )
    page = report["pages"][0]
    assert page["recovered_characters"] == "notice."
    assert report["hybrid_text"].count("Small line stays inside the page.") == 1
    assert report["hybrid_text"].count("A twelve point line in the margin.") == 1
    primary = report["primary_document"]
    hybrid = report["hybrid_document"]
    early = verify_quote(primary, "Small line stays inside the page.", lexical=False)
    early_hybrid = verify_quote(hybrid, "Small line stays inside the page.", lexical=False)
    later = verify_quote(primary, "A twelve point line in the margin.", lexical=False)
    later_hybrid = verify_quote(hybrid, "A twelve point line in the margin.", lexical=False)
    assert early_hybrid.document_char_start == early.document_char_start
    assert later_hybrid.document_char_start == later.document_char_start + len("notice.")


def test_only_the_clipped_page_uses_the_fallback(tmp_path: Path) -> None:
    report = _report(
        tmp_path,
        "two-page",
        [
            [{"text": "Page one stays inside the margins.", "x": 72, "y": 720, "size": 12}],
            [{"text": NOTICE, "x": 36, "y": 700, "size": 14}],
        ],
    )
    assert report["pages"][0]["sources"] == ["pypdfium2"]
    assert report["pages"][0]["recovered_characters"] == ""
    assert report["pages"][1]["accepted"] is True
    assert report["pages"][1]["recovered_characters"]
    assert report["hybrid_document"].pages[0].number == 1
    assert report["hybrid_document"].pages[1].number == 2


def test_rotated_text_is_not_taken_from_pdfplumber(tmp_path: Path) -> None:
    inside = _report(
        tmp_path,
        "rotated-inside",
        [[{"text": "Rotated notice.", "x": 120, "y": 400, "size": 12, "rotate": 90}]],
    )
    clipped = _report(
        tmp_path,
        "rotated-top",
        [[{"text": "Rotated past the top edge of the page.", "x": 80, "y": 760, "size": 18, "rotate": 90}]],
    )
    assert inside["hybrid_text"] == "Rotated notice."
    assert inside["pages"][0]["order_matches_ignoring_carriage_return"] is False
    assert "detatoR" in inside["recoveries"][0].secondary_text
    assert clipped["hybrid_text"] == clipped["primary_document"].text
    assert clipped["pages"][0]["accepted"] is False
    assert clipped["hybrid_text"] != clipped["recoveries"][0].secondary_text
    assert "detatoR" in clipped["recoveries"][0].secondary_text
    assert clipped["pages"][0]["dropped_characters"]
    assert clipped["pages"][0]["recovered_characters"] == ""


def test_a_repeated_sentence_stays_ambiguous(tmp_path: Path) -> None:
    report = _report(
        tmp_path,
        "repeat",
        [[
            {"text": "Either party gives thirty days notice.", "x": 72, "y": 720, "size": 12},
            {"text": "Either party gives thirty days notice.", "x": 72, "y": 680, "size": 12},
        ]],
    )
    quote = "Either party gives thirty days notice."
    primary = verify_quote(report["primary_document"], quote, lexical=False)
    hybrid = verify_quote(report["hybrid_document"], quote, lexical=False)
    assert primary.existence.value == "ambiguous"
    assert hybrid.existence.value == "ambiguous"
    assert primary.document_char_start is None
    assert hybrid.document_char_start is None
    assert report["hybrid_text"].count(quote) == 2


def test_an_extra_period_is_not_invented() -> None:
    glyphs = (
        study.Glyph(0, "n", 0, 8, 0, 10, ()),
        study.Glyph(1, "o", 8, 16, 0, 10, ()),
    )
    recovery = study.recover_page(
        number=1,
        bounded="no",
        full="no",
        plumber="no.",
        glyphs=glyphs,
    )
    assert recovery.accepted is False
    assert recovery.text == "no"
    assert "." not in recovery.text


def test_production_parser_still_uses_the_page_box() -> None:
    source = (ROOT / "src" / "contractiq" / "parsing" / "pypdfium_parser.py").read_text(encoding="utf-8")
    assert "get_text_bounded" in source
    assert "get_text_range" not in source


@pytest.mark.skipif(not study.DEMO_PDF.is_file(), reason="fictional demo PDF is outside this checkout")
def test_fictional_demo_periods_map_without_rewriting_quotes() -> None:
    report = study.compare_pdf(study.DEMO_PDF)
    page = report["pages"][0]
    assert page["recovered_characters"] == ".."
    assert page["outside_glyph_count"] == 8
    rows = study.evidence_rows(report, study.load_demo_quotes())
    assert rows
    assert all(row["stored_page"] == 1 for row in rows)
    assert all(row["primary_existence"] == "exact" for row in rows)
    assert all(row["hybrid_existence"] == "exact" for row in rows)
    assert all(row["offset_map_matches"] is True for row in rows)
    assert all(row["ambiguous"] is False for row in rows)
    renewal = next(row for row in rows if row["field_id"] == "Renewal Term")
    assert not renewal["quote"].endswith(".")
    assert renewal["hybrid_offset"] == renewal["primary_offset"]
    produced = PdfiumParser().parse(study.DEMO_PDF)
    assert produced.text == report["primary_document"].text
