"""Default parser. pypdfium2 is the approved primary backend."""

from importlib.metadata import version
from pathlib import Path

import pypdfium2 as pdfium

from contractiq.parsing.document import ParsedDocument, assemble_document
from contractiq.parsing.errors import ParserError


class PdfiumParser:
    name = "pypdfium2"

    def __init__(self) -> None:
        self.version = version("pypdfium2")

    def parse(self, path: Path) -> ParsedDocument:
        if not path.is_file():
            raise ParserError(f"PDF not found: {path}")
        try:
            document = pdfium.PdfDocument(str(path))
        except (pdfium.PdfiumError, OSError) as exc:
            raise ParserError(f"pypdfium2 could not open {path.name}") from exc
        texts: list[str] = []
        try:
            for index in range(len(document)):
                page = document[index]
                text_page = page.get_textpage()
                try:
                    texts.append(text_page.get_text_bounded() or "")
                finally:
                    text_page.close()
                    page.close()
        except pdfium.PdfiumError as exc:
            raise ParserError(f"pypdfium2 failed while reading {path.name}") from exc
        finally:
            document.close()
        return assemble_document(self.name, self.version, texts)
