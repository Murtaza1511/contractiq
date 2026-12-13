"""Optional Tesseract fallback. This module does not run OCR unless asked.

The benchmark calls `ocr_page` only for pages `ocr_candidate_pages` selected.
A missing `tesseract` binary is reported. It is not treated as an empty page.
"""

import shutil
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path

import pypdfium2 as pdfium


class OcrUnavailable(RuntimeError):
    """Tesseract is not installed or could not read the rendered page."""


def tesseract_path() -> str | None:
    return shutil.which("tesseract")


def ocr_page(pdf_path: Path, page_number: int, *, timeout_s: float = 60) -> str:
    """OCR one 1-based page. Raises OcrUnavailable when Tesseract is missing."""
    binary = tesseract_path()
    if binary is None:
        raise OcrUnavailable("tesseract is not on PATH")
    if page_number < 1:
        raise ValueError("page numbers start at 1")
    png = _render_png(pdf_path, page_number)
    with tempfile.TemporaryDirectory() as directory:
        image = Path(directory) / "page.png"
        image.write_bytes(png)
        try:
            completed = subprocess.run(
                [binary, str(image), "stdout", "--psm", "6"],
                check=False,
                capture_output=True,
                timeout=timeout_s,
            )
        except subprocess.TimeoutExpired as exc:
            raise OcrUnavailable(f"tesseract timed out on page {page_number}") from exc
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace")[:300]
        raise OcrUnavailable(f"tesseract failed on page {page_number}: {detail}")
    return completed.stdout.decode("utf-8", errors="replace")


def _render_png(pdf_path: Path, page_number: int) -> bytes:
    document = pdfium.PdfDocument(str(pdf_path))
    try:
        if page_number > len(document):
            raise ValueError(f"{pdf_path.name} has no page {page_number}")
        page = document[page_number - 1]
        bitmap = page.render(scale=2)
        try:
            pil_image = bitmap.to_pil()
            buffer = BytesIO()
            pil_image.save(buffer, format="PNG")
            return buffer.getvalue()
        finally:
            bitmap.close()
            page.close()
    finally:
        document.close()
