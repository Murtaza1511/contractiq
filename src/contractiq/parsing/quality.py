"""Decide whether a parse has too little text to trust. OCR is not run here."""

from contractiq.parsing.document import ParsedDocument


def alphanumeric_count(text: str) -> int:
    return sum(character.isalnum() for character in text)


def needs_ocr(document: ParsedDocument, *, min_alnum_chars: int) -> bool:
    """True when the whole document is below the alphanumeric floor.

    A single sparse cover page does not trip this. The floor is a document
    total so a real contract stays on the text path. The threshold is
    configuration, recorded by the caller on the run.
    """
    if min_alnum_chars < 0:
        raise ValueError("min_alnum_chars must be non-negative")
    if not document.pages:
        return True
    total = sum(alphanumeric_count(page.text) for page in document.pages)
    return total < min_alnum_chars
