"""Page text and the document-level offset coordinate system.

Each page keeps the characters the parser returned, including its own
newlines. Pages are joined with PAGE_SEPARATOR, which is not part of any
page. Evidence offsets index these Python strings. They are stable for a
given parser version and are not PDF content-stream coordinates.
"""

from dataclasses import dataclass

PAGE_SEPARATOR = "\n\f\n"


@dataclass(frozen=True)
class PageText:
    number: int
    text: str
    document_char_start: int
    document_char_end: int

    def __post_init__(self) -> None:
        if self.number < 1:
            raise ValueError("page numbers start at 1")
        if self.document_char_end - self.document_char_start != len(self.text):
            raise ValueError("page offset span does not match the page text")


@dataclass(frozen=True)
class ParsedDocument:
    parser_name: str
    parser_version: str
    pages: tuple[PageText, ...]
    text: str

    def page_for_document_offset(self, offset: int) -> PageText | None:
        for page in self.pages:
            if page.document_char_start <= offset < page.document_char_end:
                return page
        return None


def assemble_document(
    parser_name: str,
    parser_version: str,
    page_texts: list[str],
) -> ParsedDocument:
    """Build a document whose offsets reconstruct `text` by slicing."""
    pages: list[PageText] = []
    parts: list[str] = []
    offset = 0
    for index, text in enumerate(page_texts):
        start = offset
        end = start + len(text)
        pages.append(PageText(number=index + 1, text=text, document_char_start=start, document_char_end=end))
        parts.append(text)
        offset = end
        if index < len(page_texts) - 1:
            parts.append(PAGE_SEPARATOR)
            offset += len(PAGE_SEPARATOR)
    document = "".join(parts)
    parsed = ParsedDocument(
        parser_name=parser_name,
        parser_version=parser_version,
        pages=tuple(pages),
        text=document,
    )
    for page in parsed.pages:
        if parsed.text[page.document_char_start : page.document_char_end] != page.text:
            raise ValueError("assembled document does not round-trip to page text")
    return parsed
