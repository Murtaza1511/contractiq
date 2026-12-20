"""Isolated parser-recovery study. Production parsing is not changed.

pypdfium2 stays the primary text. pdfplumber is consulted only for a page
whose bounded extraction dropped a glyph. A glyph is spliced back only when
the pdfium text page already contains it, its box is outside the page, and
pdfplumber has the same insertion. The original bounded string is kept when
that alignment is not exact. Nothing is invented.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from collections import Counter
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import pypdfium2 as pdfium

from contractiq.parsing.document import assemble_document
from contractiq.parsing.pdfplumber_parser import PdfPlumberParser
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.validation.evidence import verify_quote


def _historical_demo_root() -> Path:
    override = os.environ.get("CONTRACTIQ_HISTORICAL_DEMO_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return Path(__file__).resolve().parents[1] / ".historical-demo-dir-unset"


DEMO_PDF = _historical_demo_root() / "demo-agreement.pdf"
DEMO_DB = _historical_demo_root() / "serving" / "serving.sqlite"
JOB_ID = "2554a8eb8dc348b197eb6074ba329456"
EDGE_TOLERANCE = 0.5


@dataclass(frozen=True)
class Glyph:
    index: int
    character: str
    left: float
    right: float
    bottom: float
    top: float
    outside: tuple[str, ...]


@dataclass(frozen=True)
class Segment:
    text: str
    source: str
    reason: str


@dataclass(frozen=True)
class PageRecovery:
    number: int
    primary_text: str
    secondary_text: str
    text: str
    segments: tuple[Segment, ...]
    dropped: tuple[Glyph, ...]
    outside_glyphs: tuple[Glyph, ...]
    accepted: bool
    reason: str
    order_matches: bool
    duplicate_lines: tuple[str, ...]


def write_fixture_pdf(path: Path, pages: list[list[dict]]) -> None:
    """Write a standard-font PDF. Each operation is text, x, y, size, and rotate 0 or 90.

    The default font is Helvetica. An operation may set ``font`` to ``Times-Roman``.
    A file that uses only Helvetica keeps the original single-font object layout.
    """
    fonts = []
    for page in pages:
        for operation in page:
            name = operation.get("font", "Helvetica")
            if name not in {"Helvetica", "Times-Roman"}:
                raise ValueError(f"unsupported fixture font: {name}")
            if name not in fonts:
                fonts.append(name)
    if not fonts or fonts == ["Helvetica"]:
        _write_helvetica_pdf(path, pages)
        return
    _write_multi_font_pdf(path, pages, fonts)


def _write_helvetica_pdf(path: Path, pages: list[list[dict]]) -> None:
    font_id = 3 + 2 * len(pages)
    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        font_id: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    kids: list[int] = []
    next_id = 3
    for operations in pages:
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        kids.append(page_id)
        stream = _content_stream(operations)
        objects[content_id] = (
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
        )
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R /Resources << /Font << /F1 {font_id} 0 R >> >> >>"
        ).encode()
    objects[2] = (
        f"<< /Type /Pages /Kids [{' '.join(f'{kid} 0 R' for kid in kids)}] /Count {len(kids)} >>"
    ).encode()
    payload = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number in range(1, font_id + 1):
        offsets.append(len(payload))
        payload.extend(f"{number} 0 obj\n".encode())
        payload.extend(objects[number])
        payload.extend(b"\nendobj\n")
    xref = len(payload)
    payload.extend(f"xref\n0 {font_id + 1}\n".encode())
    payload.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        payload.extend(f"{offset:010d} 00000 n \n".encode())
    payload.extend(
        f"trailer << /Size {font_id + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    path.write_bytes(payload)


def _write_multi_font_pdf(path: Path, pages: list[list[dict]], fonts: list[str]) -> None:
    first_font_id = 3 + 2 * len(pages)
    font_ids = {name: first_font_id + index for index, name in enumerate(fonts)}
    objects: dict[int, bytes] = {1: b"<< /Type /Catalog /Pages 2 0 R >>"}
    for name, font_id in font_ids.items():
        objects[font_id] = f"<< /Type /Font /Subtype /Type1 /BaseFont /{name} >>".encode()
    kids: list[int] = []
    next_id = 3
    font_resources = " ".join(f"/F{index + 1} {font_id} 0 R" for index, font_id in enumerate(font_ids.values()))
    for operations in pages:
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        kids.append(page_id)
        stream = _content_stream(operations, font_ids)
        objects[content_id] = (
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
        )
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R /Resources << /Font << {font_resources} >> >> >>"
        ).encode()
    last_id = first_font_id + len(fonts) - 1
    objects[2] = (
        f"<< /Type /Pages /Kids [{' '.join(f'{kid} 0 R' for kid in kids)}] /Count {len(kids)} >>"
    ).encode()
    payload = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number in range(1, last_id + 1):
        offsets.append(len(payload))
        payload.extend(f"{number} 0 obj\n".encode())
        payload.extend(objects[number])
        payload.extend(b"\nendobj\n")
    xref = len(payload)
    payload.extend(f"xref\n0 {last_id + 1}\n".encode())
    payload.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        payload.extend(f"{offset:010d} 00000 n \n".encode())
    payload.extend(
        f"trailer << /Size {last_id + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    path.write_bytes(payload)


def _content_stream(operations: list[dict], font_ids: dict[str, int] | None = None) -> bytes:
    lines = ["BT"]
    for operation in operations:
        text = (
            operation["text"]
            .replace("\\", "\\\\")
            .replace("(", "\\(")
            .replace(")", "\\)")
        )
        font_name = operation.get("font", "Helvetica")
        if font_ids is None:
            resource = "/F1"
        else:
            resource = f"/F{list(font_ids).index(font_name) + 1}"
        lines.append(f"{resource} {operation['size']} Tf")
        if operation.get("rotate") == 90:
            lines.append(f"0 1 -1 0 {operation['x']} {operation['y']} Tm")
        else:
            lines.append(f"1 0 0 1 {operation['x']} {operation['y']} Tm")
        lines.append(f"({text}) Tj")
    lines.append("ET")
    return "\n".join(lines).encode("ascii")


def _outside(box: tuple[float, float, float, float], bbox: tuple[float, float, float, float]) -> tuple[str, ...]:
    left, bottom, right, top = box
    flags: list[str] = []
    if right > bbox[2] + EDGE_TOLERANCE:
        flags.append("right")
    if left < bbox[0] - EDGE_TOLERANCE:
        flags.append("left")
    if top > bbox[3] + EDGE_TOLERANCE:
        flags.append("top")
    if bottom < bbox[1] - EDGE_TOLERANCE:
        flags.append("bottom")
    return tuple(flags)


def pdfium_glyphs(path: Path, page_index: int) -> tuple[str, str, tuple[Glyph, ...]]:
    """Return bounded text, the text-page string, and one glyph per text-page index."""
    document = pdfium.PdfDocument(str(path))
    page = document[page_index]
    text_page = page.get_textpage()
    try:
        bounded = text_page.get_text_bounded() or ""
        full = text_page.get_text_range() or ""
        bbox = page.get_bbox()
        glyphs: list[Glyph] = []
        pieces: list[str] = []
        for index in range(text_page.count_chars()):
            character = text_page.get_text_range(index, 1)
            pieces.append(character)
            left, bottom, right, top = text_page.get_charbox(index)
            glyphs.append(
                Glyph(
                    index=index,
                    character=character,
                    left=left,
                    right=right,
                    bottom=bottom,
                    top=top,
                    outside=_outside((left, bottom, right, top), bbox),
                )
            )
        if "".join(pieces) != full:
            raise RuntimeError("pdfium character index does not rebuild the text page")
        return bounded, full, tuple(glyphs)
    finally:
        text_page.close()
        page.close()
        document.close()


def alignment_count(full: str, bounded: str) -> int | None:
    """Ways to drop characters from ``full`` and obtain ``bounded``.

    Phase 14.6 ``dropped_indices`` returns one left-to-right choice. This count
    is the proposal's uniqueness check. ``recover_page`` does not call it.
    """
    if len(full) > 500 or len(bounded) > 500:
        raise ValueError("alignment_count is for fixture strings, not a contract corpus")
    ways = [[0] * (len(bounded) + 1) for _ in range(len(full) + 1)]
    ways[0][0] = 1
    for full_index in range(1, len(full) + 1):
        character = full[full_index - 1]
        for bounded_index in range(len(bounded) + 1):
            total = ways[full_index - 1][bounded_index]
            if bounded_index > 0 and character == bounded[bounded_index - 1]:
                total += ways[full_index - 1][bounded_index - 1]
            ways[full_index][bounded_index] = total
    if ways[-1][-1] == 0:
        return None
    return ways[-1][-1]


def recovery_flag_value(raw: str | None) -> str:
    """Phase 14.7 flag rule. Settings does not read this."""
    if raw is None or not raw.strip():
        return "off"
    lowered = raw.strip().lower()
    if lowered in {"off", "shadow", "on"}:
        return lowered
    return "off"


SHADOW_LOG_FIELDS = frozenset(
    {
        "pages_parsed",
        "pages_with_outside_box",
        "pages_with_candidate",
        "glyphs_dropped",
        "glyphs_inserted",
        "pages_refused",
        "pdfium_ms",
        "pdfplumber_ms",
        "splice_ms",
        "pdfplumber_pages_opened",
        "page_number",
        "status",
        "pypdfium2_version",
        "pdfplumber_version",
    }
)


def shadow_log_leaks_document(record: dict) -> bool:
    """True when a shadow record carries document text or a field outside the metric set.

    String values are allowed only for the status code and the two library versions.
    """
    if not set(record).issubset(SHADOW_LOG_FIELDS):
        return True
    string_fields = {"status", "pypdfium2_version", "pdfplumber_version"}
    for key, value in record.items():
        if isinstance(value, str):
            if key not in string_fields or any(character.isspace() for character in value) or len(value) > 32:
                return True
        elif isinstance(value, bool) or not isinstance(value, int | float):
            return True
    return False


def dropped_indices(full: str, bounded: str) -> list[int] | None:
    """Indices in `full` that bounded extraction skipped. None when bounded is not a subsequence."""
    dropped: list[int] = []
    cursor = 0
    for index, character in enumerate(full):
        if cursor < len(bounded) and bounded[cursor] == character:
            cursor += 1
        else:
            dropped.append(index)
    if cursor != len(bounded):
        return None
    return dropped


def _without_carriage_return(text: str) -> str:
    return text.replace("\r", "")


def plumber_insertions(bounded: str, plumber: str) -> list[str] | None:
    """Characters pdfplumber adds after carriage returns are ignored. None if the rest differs."""
    return _insertion_characters(_without_carriage_return(bounded), _without_carriage_return(plumber))


def _insertion_characters(base: str, longer: str) -> list[str] | None:
    inserted: list[str] = []
    cursor = 0
    for character in longer:
        if cursor < len(base) and base[cursor] == character:
            cursor += 1
        else:
            inserted.append(character)
    if cursor != len(base):
        return None
    return inserted


def recover_page(
    *,
    number: int,
    bounded: str,
    full: str,
    plumber: str,
    glyphs: tuple[Glyph, ...],
) -> PageRecovery:
    """Splice edge glyphs only when pdfium and pdfplumber agree on the insertion."""
    outside = tuple(glyph for glyph in glyphs if glyph.outside)
    dropped_at = dropped_indices(full, bounded)
    duplicates = tuple(sorted(line for line, count in Counter(bounded.splitlines()).items() if line and count > 1))
    order_matches = _without_carriage_return(full) == _without_carriage_return(plumber)
    if dropped_at is None:
        return _kept(number, bounded, plumber, outside, duplicates, False, "bounded text is not a subsequence of the text page")
    dropped = tuple(glyphs[index] for index in dropped_at)
    if not dropped:
        return _kept(number, bounded, plumber, outside, duplicates, order_matches, "bounded text already contains the text page")
    if any(not glyph.outside for glyph in dropped):
        return _kept(
            number,
            bounded,
            plumber,
            outside,
            duplicates,
            order_matches,
            "a dropped glyph is inside the page; the page is left unchanged",
            dropped=dropped,
        )
    inserted = plumber_insertions(bounded, plumber)
    dropped_characters = [glyph.character for glyph in dropped]
    if inserted is None or inserted != dropped_characters:
        return _kept(
            number,
            bounded,
            plumber,
            outside,
            duplicates,
            False,
            "pdfplumber does not add exactly the glyphs pypdfium2 dropped",
            dropped=dropped,
        )
    text, segments = _splice(bounded, dropped)
    return PageRecovery(
        number=number,
        primary_text=bounded,
        secondary_text=plumber,
        text=text,
        segments=segments,
        dropped=dropped,
        outside_glyphs=outside,
        accepted=True,
        reason="inserted the edge glyphs both parsers already contained",
        order_matches=order_matches,
        duplicate_lines=duplicates,
    )


def _kept(
    number: int,
    bounded: str,
    plumber: str,
    outside: tuple[Glyph, ...],
    duplicates: tuple[str, ...],
    order_matches: bool,
    reason: str,
    dropped: tuple[Glyph, ...] = (),
) -> PageRecovery:
    return PageRecovery(
        number=number,
        primary_text=bounded,
        secondary_text=plumber,
        text=bounded,
        segments=(Segment(bounded, "pypdfium2", reason),),
        dropped=dropped,
        outside_glyphs=outside,
        accepted=False,
        reason=reason,
        order_matches=order_matches,
        duplicate_lines=duplicates,
    )


def _splice(bounded: str, dropped: tuple[Glyph, ...]) -> tuple[str, tuple[Segment, ...]]:
    """Insert dropped glyphs into the bounded string. Positions come from the text-page index."""
    pieces: list[str] = []
    segments: list[Segment] = []
    cursor = 0
    for glyph in dropped:
        bounded_index = glyph.index - sum(1 for earlier in dropped if earlier.index < glyph.index)
        if bounded_index < cursor or bounded_index > len(bounded):
            raise RuntimeError("dropped glyph does not land inside the bounded string")
        if bounded_index > cursor:
            chunk = bounded[cursor:bounded_index]
            pieces.append(chunk)
            segments.append(Segment(chunk, "pypdfium2", "primary text"))
        pieces.append(glyph.character)
        segments.append(Segment(glyph.character, "pdfplumber", "edge glyph already present in both text layers"))
        cursor = bounded_index
    if cursor < len(bounded):
        chunk = bounded[cursor:]
        pieces.append(chunk)
        segments.append(Segment(chunk, "pypdfium2", "primary text"))
    text = "".join(pieces)
    if any(segment.source == "pdfplumber" for segment in segments):
        return text, tuple(segments)
    return text, (Segment(text, "pypdfium2", "primary text"),)


def map_offset(offset: int, insert_before: tuple[int, ...], *, exclusive_end: bool) -> int:
    """Map a bounded-text offset through insertions that happened before an old index.

    `insert_before` holds indexes in the original bounded string. A start offset
    moves when an insertion is at or before it. An exclusive end moves only for
    insertions strictly inside the span.
    """
    if exclusive_end:
        return offset + sum(1 for index in insert_before if index < offset)
    return offset + sum(1 for index in insert_before if index <= offset)


def compare_pdf(path: Path) -> dict:
    started = time.perf_counter()
    primary = PdfiumParser().parse(path)
    primary_seconds = time.perf_counter() - started
    started = time.perf_counter()
    secondary = PdfPlumberParser().parse(path)
    secondary_seconds = time.perf_counter() - started
    if len(primary.pages) != len(secondary.pages):
        raise RuntimeError("parsers returned different page counts")
    started = time.perf_counter()
    recoveries: list[PageRecovery] = []
    for index, secondary_page in enumerate(secondary.pages):
        bounded, full, glyphs = pdfium_glyphs(path, index)
        if bounded != primary.pages[index].text:
            raise RuntimeError("study bounded text disagrees with PdfiumParser")
        recoveries.append(
            recover_page(
                number=secondary_page.number,
                bounded=bounded,
                full=full,
                plumber=secondary_page.text,
                glyphs=glyphs,
            )
        )
    hybrid = assemble_document("study-hybrid", version("pypdfium2"), [page.text for page in recoveries])
    hybrid_seconds = time.perf_counter() - started
    return {
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "pypdfium2": version("pypdfium2"),
        "pdfplumber": version("pdfplumber"),
        "primary_seconds": round(primary_seconds, 6),
        "secondary_seconds": round(secondary_seconds, 6),
        "hybrid_seconds": round(hybrid_seconds, 6),
        "primary_characters": len(primary.text),
        "secondary_characters": len(secondary.text),
        "hybrid_characters": len(hybrid.text),
        "pages": [_page_summary(page) for page in recoveries],
        "hybrid_text": hybrid.text,
        "primary_document": primary,
        "hybrid_document": hybrid,
        "recoveries": recoveries,
    }


def _page_summary(page: PageRecovery) -> dict:
    recovered = "".join(segment.text for segment in page.segments if segment.source == "pdfplumber")
    return {
        "number": page.number,
        "primary_characters": len(page.primary_text),
        "secondary_characters": len(page.secondary_text),
        "hybrid_characters": len(page.text),
        "outside_glyph_count": len(page.outside_glyphs),
        "dropped_characters": "".join(glyph.character for glyph in page.dropped),
        "recovered_characters": recovered,
        "accepted": page.accepted,
        "reason": page.reason,
        "order_matches_ignoring_carriage_return": page.order_matches,
        "duplicate_line_count": len(page.duplicate_lines),
        "sources": [segment.source for segment in page.segments if segment.text],
        "secondary_preview": None if page.order_matches else page.secondary_text[:80],
    }


def evidence_rows(report: dict, quotes: list[dict]) -> list[dict]:
    """Recompute quote locations. Stored rows in this demo have no character offsets."""
    rows = []
    for item in quotes:
        primary = verify_quote(report["primary_document"], item["quote"], lexical=False)
        hybrid = verify_quote(report["hybrid_document"], item["quote"], lexical=False)
        insert_before = _insert_positions(report["recoveries"])
        mapped = None
        if primary.document_char_start is not None and primary.document_char_end is not None:
            mapped = (
                map_offset(primary.document_char_start, insert_before, exclusive_end=False),
                map_offset(primary.document_char_end, insert_before, exclusive_end=True),
            )
        mapped_matches = (
            mapped is not None
            and hybrid.document_char_start == mapped[0]
            and hybrid.document_char_end == mapped[1]
        )
        rows.append(
            {
                "field_id": item.get("field_id"),
                "quote": item["quote"],
                "stored_page": item.get("page_number"),
                "primary_existence": primary.existence.value,
                "primary_page": primary.page_number,
                "primary_offset": [primary.document_char_start, primary.document_char_end],
                "hybrid_existence": hybrid.existence.value,
                "hybrid_page": hybrid.page_number,
                "hybrid_offset": [hybrid.document_char_start, hybrid.document_char_end],
                "hybrid_method": None if hybrid.match_method is None else hybrid.match_method.value,
                "offset_map_matches": mapped_matches if primary.match_method is not None and primary.match_method.value != "ambiguous_match" else None,
                "ambiguous": primary.existence.value == "ambiguous",
            }
        )
    return rows


def _insert_positions(recoveries: list[PageRecovery]) -> tuple[int, ...]:
    """Bounded-string indexes where a recovered glyph was inserted, in document order.

    Pages are joined with the same separator `assemble_document` uses. Insertions
    on a later page are shifted by the earlier page texts and separators of the
    primary document, because the map starts from primary offsets.
    """
    from contractiq.parsing.document import PAGE_SEPARATOR

    positions: list[int] = []
    cursor = 0
    for index, page in enumerate(recoveries):
        for glyph in page.dropped if page.accepted else ():
            bounded_index = glyph.index - sum(1 for earlier in page.dropped if earlier.index < glyph.index)
            positions.append(cursor + bounded_index)
        cursor += len(page.primary_text)
        if index < len(recoveries) - 1:
            cursor += len(PAGE_SEPARATOR)
    return tuple(positions)


def load_demo_quotes() -> list[dict]:
    connection = sqlite3.connect(f"file:{DEMO_DB}?mode=ro", uri=True)
    row = connection.execute(
        "SELECT fields_json FROM job_results WHERE job_id = ?",
        (JOB_ID,),
    ).fetchone()
    fields = json.loads(row[0])
    quotes = []
    for field in fields:
        for span in field["evidence"]:
            quotes.append(
                {
                    "field_id": field["field_id"],
                    "quote": span["quote"],
                    "page_number": span["page_number"],
                    "existence": span["existence"],
                    "stored_offset_keys": [
                        key
                        for key in ("document_char_start", "document_char_end", "page_char_start")
                        if key in span
                    ],
                }
            )
    return quotes


def synthetic_fixtures(directory: Path) -> list[dict]:
    notice = "This agreement renews for successive terms of one year unless either party gives thirty days notice."
    specs = [
        (
            "normal_margins",
            [[{"text": "Agreement Date: January 15, 2026.", "x": 72, "y": 720, "size": 12}]],
        ),
        (
            "near_right_edge",
            [[{"text": "Inside.", "x": 540, "y": 720, "size": 12}]],
        ),
        (
            "past_right_edge",
            [[{"text": notice, "x": 200, "y": 700, "size": 12}]],
        ),
        (
            "near_left_edge",
            [[{"text": "Left margin.", "x": 4, "y": 720, "size": 12}]],
        ),
        (
            "past_left_edge",
            [[{"text": "LEFT-EDGE-WORD", "x": -30, "y": 720, "size": 12}]],
        ),
        (
            "several_lines_and_sizes",
            [[
                {"text": "Small line stays inside the page.", "x": 72, "y": 740, "size": 8},
                {"text": notice, "x": 36, "y": 700, "size": 14},
                {"text": "A twelve point line in the margin.", "x": 72, "y": 640, "size": 12},
            ]],
        ),
        (
            "rotated_inside",
            [[{"text": "Rotated notice.", "x": 120, "y": 400, "size": 12, "rotate": 90}]],
        ),
        (
            "rotated_past_top",
            [[{"text": "Rotated past the top edge of the page.", "x": 80, "y": 760, "size": 18, "rotate": 90}]],
        ),
        (
            "only_the_clipped_page",
            [
                [{"text": "Page one stays inside the margins.", "x": 72, "y": 720, "size": 12}],
                [{"text": notice, "x": 36, "y": 700, "size": 14}],
            ],
        ),
        (
            "repeated_sentence",
            [[
                {"text": "Either party gives thirty days notice.", "x": 72, "y": 720, "size": 12},
                {"text": "Either party gives thirty days notice.", "x": 72, "y": 680, "size": 12},
            ]],
        ),
    ]
    reports = []
    for name, pages in specs:
        path = directory / f"{name}.pdf"
        write_fixture_pdf(path, pages)
        report = compare_pdf(path)
        placed = " ".join(operation["text"] for page in pages for operation in page)
        reports.append(
            {
                "name": name,
                "placed_text": placed,
                "summary": _public_report(report),
            }
        )
    return reports


def _public_report(report: dict) -> dict:
    return {key: value for key, value in report.items() if key not in {"primary_document", "hybrid_document", "recoveries", "hybrid_text"}}


def main() -> None:
    demo = compare_pdf(DEMO_PDF)
    quotes = load_demo_quotes()
    rows = evidence_rows(demo, quotes)
    synthetic_dir = Path("/tmp/ciq-parser-14-6")
    synthetic_dir.mkdir(mode=0o700, exist_ok=True)
    synthetic = synthetic_fixtures(synthetic_dir)
    payload = {
        "demo": {
            **_public_report(demo),
            "primary_text_sha256": hashlib.sha256(demo["primary_document"].text.encode()).hexdigest(),
            "secondary_text_sha256": hashlib.sha256(
                PdfPlumberParser().parse(DEMO_PDF).text.encode()
            ).hexdigest(),
            "hybrid_text_sha256": hashlib.sha256(demo["hybrid_text"].encode()).hexdigest(),
            "evidence": rows,
            "stored_quotes_with_offsets": sum(1 for quote in quotes if quote["stored_offset_keys"]),
        },
        "synthetic": synthetic,
    }
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
