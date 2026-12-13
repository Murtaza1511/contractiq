"""Parser protocol. Adapters live in their own modules."""

from pathlib import Path
from typing import Protocol

from contractiq.parsing.document import ParsedDocument


class PageParser(Protocol):
    name: str
    version: str

    def parse(self, path: Path) -> ParsedDocument:
        """Return page text or raise ParserError. Do not return gold labels."""
