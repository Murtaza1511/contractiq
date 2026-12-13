"""PDF parsers. Callers depend on ParsedDocument, not on a library."""

from contractiq.parsing.document import PAGE_SEPARATOR, PageText, ParsedDocument, assemble_document
from contractiq.parsing.errors import ParserError
from contractiq.parsing.pdfplumber_parser import PdfPlumberParser
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.parsing.quality import alphanumeric_count, needs_ocr

__all__ = [
    "PAGE_SEPARATOR",
    "PageText",
    "ParsedDocument",
    "ParserError",
    "PdfPlumberParser",
    "PdfiumParser",
    "alphanumeric_count",
    "assemble_document",
    "needs_ocr",
]
