"""Shadow measurement of edge-glyph recovery. It does not change parser text.

The rules are the Phase 14.9 decisions. A page is recovered in memory only
when one index set explains the bounded string, every dropped glyph is
outside the page and touches a kept character, and pdfplumber inserts exactly
those characters. The result is logged as counts and then discarded.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import pypdfium2 as pdfium

from contractiq.logging import get_logger
from contractiq.parsing.document import ParsedDocument

_log = get_logger(component="glyph_shadow")

EDGE_TOLERANCE = 0.5


@dataclass(frozen=True)
class PageShadow:
    status: str
    candidate_glyphs: int = 0
    accepted_glyphs: int = 0
    opened_pdfplumber: bool = False


@dataclass(frozen=True)
class ShadowReport:
    pages: tuple[PageShadow, ...]
    duration_ms: int
    pdfium_ms: int
    pdfplumber_ms: int
    pypdfium2_version: str
    pdfplumber_version: str


def inspect_document(path: Path, document: ParsedDocument) -> ShadowReport:
    """Measure one parsed document. The document object is not modified."""
    started = time.perf_counter()
    pdfium_ms = 0
    plumber_ms = 0
    pages: list[PageShadow] = []
    snapshot = document.text
    reader = pdfium.PdfDocument(str(path))
    try:
        if len(reader) != len(document.pages):
            pages = [PageShadow(status="confirmation_unavailable") for _ in document.pages]
        else:
            for index, page_text in enumerate(document.pages):
                page_started = time.perf_counter()
                try:
                    decision, plumber_needed = _inspect_pdfium_page(reader, index, page_text.text)
                except Exception:
                    decision = PageShadow(status="confirmation_unavailable")
                    plumber_needed = False
                pdfium_ms += int((time.perf_counter() - page_started) * 1000)
                if plumber_needed:
                    plumber_started = time.perf_counter()
                    try:
                        confirmed = _confirm_page(path, index, decision, len(document.pages))
                    except Exception:
                        confirmed = PageShadow(
                            status="confirmation_unavailable",
                            candidate_glyphs=decision.candidate_glyphs,
                            opened_pdfplumber=True,
                        )
                    plumber_ms += int((time.perf_counter() - plumber_started) * 1000)
                    pages.append(confirmed)
                else:
                    pages.append(decision)
    finally:
        reader.close()
    if document.text != snapshot:
        raise RuntimeError("glyph shadow changed the parsed document")
    elapsed = int((time.perf_counter() - started) * 1000)
    return ShadowReport(
        pages=tuple(pages),
        duration_ms=elapsed,
        pdfium_ms=pdfium_ms,
        pdfplumber_ms=plumber_ms,
        pypdfium2_version=version("pypdfium2"),
        pdfplumber_version=version("pdfplumber"),
    )


def log_shadow(report: ShadowReport, *, job_id: str, document_id: str) -> None:
    """Log counts only. The report is not retained by the caller."""
    _log.info("glyph_shadow", job_id=job_id, document_id=document_id, **public_payload(report))


def public_payload(report: ShadowReport) -> dict[str, object]:
    rejected: dict[str, int] = {}
    ambiguous = 0
    disagreement = 0
    candidates = 0
    accepted = 0
    with_candidates = 0
    for page in report.pages:
        candidates += page.candidate_glyphs
        accepted += page.accepted_glyphs
        if page.opened_pdfplumber:
            with_candidates += 1
        if page.status == "ambiguous_position":
            ambiguous += 1
        if page.status == "confirmation_mismatch":
            disagreement += 1
        if page.status not in {"not_needed", "recovered"}:
            rejected[page.status] = rejected.get(page.status, 0) + 1
    return {
        "pages_inspected": len(report.pages),
        "pages_with_candidates": with_candidates,
        "candidate_glyphs": candidates,
        "accepted_glyphs": accepted,
        "rejected_pages": rejected,
        "ambiguous_pages": ambiguous,
        "disagreement_pages": disagreement,
        "duration_ms": report.duration_ms,
        "pdfium_ms": report.pdfium_ms,
        "pdfplumber_ms": report.pdfplumber_ms,
        "pypdfium2_version": report.pypdfium2_version,
        "pdfplumber_version": report.pdfplumber_version,
    }


def classify_alignment(full: str, bounded: str) -> tuple[str, tuple[int, ...]]:
    """Return a status and the dropped indexes when the alignment is unique.

    The leftmost and rightmost ways to embed ``bounded`` in ``full`` must be
    the same index set. Two embeddings are a refusal even when both would
    rebuild the same characters.
    """
    if not bounded and not full:
        return "not_needed", ()
    if not bounded:
        return "unique", tuple(range(len(full)))
    left: list[int] = []
    cursor = 0
    for character in bounded:
        while cursor < len(full) and full[cursor] != character:
            cursor += 1
        if cursor == len(full):
            return "alignment_failed", ()
        left.append(cursor)
        cursor += 1
    right = [0] * len(bounded)
    cursor = len(full) - 1
    for index in range(len(bounded) - 1, -1, -1):
        character = bounded[index]
        while cursor >= 0 and full[cursor] != character:
            cursor -= 1
        if cursor < 0:
            return "alignment_failed", ()
        right[index] = cursor
        cursor -= 1
    if left != right:
        return "ambiguous_position", ()
    kept = set(left)
    return "unique", tuple(index for index in range(len(full)) if index not in kept)


def _inspect_pdfium_page(reader: pdfium.PdfDocument, index: int, bounded_text: str) -> tuple[PageShadow, bool]:
    page = reader[index]
    text_page = page.get_textpage()
    try:
        bounded = text_page.get_text_bounded() or ""
        if bounded != bounded_text:
            return PageShadow(status="alignment_failed"), False
        full = text_page.get_text_range() or ""
        pieces: list[str] = []
        outside: list[bool] = []
        bbox = page.get_bbox()
        for char_index in range(text_page.count_chars()):
            character = text_page.get_text_range(char_index, 1)
            pieces.append(character)
            outside.append(_box_is_outside(text_page.get_charbox(char_index), bbox))
        if "".join(pieces) != full or len(pieces) != len(full):
            return PageShadow(status="index_unsafe"), False
    finally:
        text_page.close()
        page.close()
    status, dropped = classify_alignment(full, bounded_text)
    if status == "not_needed":
        return PageShadow(status="not_needed"), False
    if status != "unique":
        return PageShadow(status=status), False
    if not dropped:
        return PageShadow(status="not_needed"), False
    if any(not outside[index] for index in dropped):
        return PageShadow(status="interior_drop"), False
    if not _runs_touch_kept(dropped, len(full)):
        return PageShadow(status="isolated_off_page"), False
    return PageShadow(status="pending", candidate_glyphs=len(dropped)), True


def _confirm_page(path: Path, index: int, pending: PageShadow, page_count: int) -> PageShadow:
    import pdfplumber

    with pdfplumber.open(path) as document:
        if len(document.pages) != page_count:
            return PageShadow(
                status="confirmation_unavailable",
                candidate_glyphs=pending.candidate_glyphs,
                opened_pdfplumber=True,
            )
        plumber_text = document.pages[index].extract_text() or ""
    # Re-read the pdfium strings for the confirmation. The pending object does
    # not carry page text, so the comparison is done from the file again.
    bounded, full, dropped = _reload_dropped(path, index)
    if dropped is None:
        return PageShadow(
            status="confirmation_unavailable",
            candidate_glyphs=pending.candidate_glyphs,
            opened_pdfplumber=True,
        )
    inserted = _confirmation_insertions(bounded, plumber_text)
    dropped_characters = tuple(full[item] for item in dropped)
    if inserted != dropped_characters or _splice(bounded, full, dropped) != full:
        return PageShadow(
            status="confirmation_mismatch",
            candidate_glyphs=len(dropped),
            opened_pdfplumber=True,
        )
    return PageShadow(
        status="recovered",
        candidate_glyphs=len(dropped),
        accepted_glyphs=len(dropped),
        opened_pdfplumber=True,
    )


def _reload_dropped(path: Path, index: int) -> tuple[str, str, tuple[int, ...] | None]:
    reader = pdfium.PdfDocument(str(path))
    try:
        page = reader[index]
        text_page = page.get_textpage()
        try:
            bounded = text_page.get_text_bounded() or ""
            full = text_page.get_text_range() or ""
        finally:
            text_page.close()
            page.close()
    finally:
        reader.close()
    status, dropped = classify_alignment(full, bounded)
    if status != "unique" or not dropped:
        return bounded, full, None
    return bounded, full, dropped


def _confirmation_insertions(bounded: str, plumber: str) -> tuple[str, ...] | None:
    base = bounded.replace("\r", "")
    longer = plumber.replace("\r", "")
    inserted: list[str] = []
    cursor = 0
    for character in longer:
        if cursor < len(base) and base[cursor] == character:
            cursor += 1
        else:
            inserted.append(character)
    if cursor != len(base):
        return None
    return tuple(inserted)


def _splice(bounded: str, full: str, dropped: tuple[int, ...]) -> str:
    dropped_set = set(dropped)
    characters: list[str] = []
    cursor = 0
    for index, character in enumerate(full):
        if index in dropped_set:
            characters.append(character)
            continue
        if cursor >= len(bounded) or bounded[cursor] != character:
            return ""
        characters.append(bounded[cursor])
        cursor += 1
    if cursor != len(bounded):
        return ""
    return "".join(characters)


def _runs_touch_kept(dropped: tuple[int, ...], length: int) -> bool:
    dropped_set = set(dropped)
    start = dropped[0]
    previous = dropped[0]
    runs: list[tuple[int, int]] = []
    for index in dropped[1:]:
        if index == previous + 1:
            previous = index
            continue
        runs.append((start, previous))
        start = previous = index
    runs.append((start, previous))
    for run_start, run_end in runs:
        left = run_start - 1
        right = run_end + 1
        if (left >= 0 and left not in dropped_set) or (right < length and right not in dropped_set):
            continue
        return False
    return True


def _box_is_outside(box: tuple[float, float, float, float], bbox: tuple[float, float, float, float]) -> bool:
    left, bottom, right, top = box
    return (
        right > bbox[2] + EDGE_TOLERANCE
        or left < bbox[0] - EDGE_TOLERANCE
        or top > bbox[3] + EDGE_TOLERANCE
        or bottom < bbox[1] - EDGE_TOLERANCE
    )
