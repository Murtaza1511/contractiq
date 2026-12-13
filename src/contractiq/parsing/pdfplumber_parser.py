"""Secondary parser, used for comparison. Not the default path."""

from importlib.metadata import version
from pathlib import Path

import pdfplumber
from pdfminer.pdfparser import PDFSyntaxError
from pdfminer.psparser import PSException

from contractiq.parsing.document import ParsedDocument, assemble_document
from contractiq.parsing.errors import ParserError


class PdfPlumberParser:
    name = "pdfplumber"

    def __init__(self) -> None:
        self.version = version("pdfplumber")

    def parse(self, path: Path) -> ParsedDocument:
        if not path.is_file():
            raise ParserError(f"PDF not found: {path}")
        texts: list[str] = []
        try:
            with pdfplumber.open(path) as document:
                for page in document.pages:
                    texts.append(page.extract_text() or "")
        except (OSError, ValueError, PDFSyntaxError, PSException) as exc:
            raise ParserError(f"pdfplumber could not read {path.name}") from exc
        return assemble_document(self.name, self.version, texts)
