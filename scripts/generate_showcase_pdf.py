"""Generate the fictional showcase PDF from the checked-in source text.

The PDF uses a built-in Helvetica text layer so pypdfium2 can read it.
This script does not call a model.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "demo" / "fixtures" / "lumen_harbor_services_agreement.txt"
OUTPUT = ROOT / "demo" / "fixtures" / "lumen_harbor_services_agreement.pdf"

PAGE_WIDTH = 612
PAGE_HEIGHT = 792
LEFT = 54
TOP = 738
FONT_SIZE = 11
LEADING = 14
MAX_CHARS = 88
LINES_PER_PAGE = 46


def wrap_line(text: str) -> list[str]:
    if not text:
        return [""]
    words = text.split()
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if len(candidate) <= MAX_CHARS:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def page_content(lines: list[str]) -> bytes:
    commands = ["BT", f"/F1 {FONT_SIZE} Tf", f"{LEFT} {TOP} Td", f"{LEADING} TL"]
    first = True
    for line in lines:
        escaped = pdf_escape(line)
        if first:
            commands.append(f"({escaped}) Tj")
            first = False
        else:
            commands.append("T*")
            commands.append(f"({escaped}) Tj")
    commands.append("ET")
    return ("\n".join(commands) + "\n").encode("latin-1")


def build_pdf(pages: list[list[str]]) -> bytes:
    objects: list[bytes] = []

    def add(payload: bytes) -> int:
        objects.append(payload)
        return len(objects)

    font_id = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids: list[int] = []
    content_ids: list[int] = []
    for lines in pages:
        stream = page_content(lines)
        content_ids.append(add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream"))
        page_ids.append(0)
    pages_id = len(objects) + len(pages) + 1
    for index, content_id in enumerate(content_ids):
        page_ids[index] = add(
            (
                f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
                f"/Contents {content_id} 0 R /Resources << /Font << /F1 {font_id} 0 R >> >> >>"
            ).encode("ascii")
        )
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    actual_pages_id = add(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii"))
    if actual_pages_id != pages_id:
        raise RuntimeError("PDF page tree id mismatch")
    catalog_id = add(f"<< /Type /Catalog /Pages {actual_pages_id} 0 R >>".encode("ascii"))

    chunks = [b"%PDF-1.4\n"]
    offsets = [0]
    position = len(chunks[0])
    for index, payload in enumerate(objects, start=1):
        offsets.append(position)
        entry = f"{index} 0 obj\n".encode("ascii") + payload + b"\nendobj\n"
        chunks.append(entry)
        position += len(entry)
    xref_start = position
    xref = [f"xref\n0 {len(objects) + 1}\n", "0000000000 65535 f \n"]
    for offset in offsets[1:]:
        xref.append(f"{offset:010d} 00000 n \n")
    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_start}\n%%EOF\n"
    )
    return b"".join(chunks) + "".join(xref).encode("ascii") + trailer.encode("ascii")


def paginate(source: str) -> list[list[str]]:
    lines: list[str] = []
    for raw in source.splitlines():
        lines.extend(wrap_line(raw.rstrip()))
    pages: list[list[str]] = []
    for index in range(0, len(lines), LINES_PER_PAGE):
        pages.append(lines[index : index + LINES_PER_PAGE])
    return pages or [[""]]


def main() -> None:
    source = SOURCE.read_text(encoding="utf-8")
    OUTPUT.write_bytes(build_pdf(paginate(source)))
    print(f"wrote {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
