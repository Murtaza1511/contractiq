"""Choose one text source per page. Never concatenate two parsers.

The production default stays pypdfium2. This selector is a measured
alternative. Gold labels are not an input. A page with a usable pypdfium2
text layer keeps that layer, even when pdfplumber disagrees, because mixing
the two strings would double the text and break character offsets.

pdfplumber replaces a page only when pypdfium2 is below the alphanumeric
floor and pdfplumber is not. OCR text is accepted only for a page that was
already selected as an OCR candidate. It replaces that page. It is not
appended.
"""

from dataclasses import dataclass

from contractiq.parsing.document import PageText, ParsedDocument, assemble_document
from contractiq.parsing.quality import alphanumeric_count
from contractiq.parsing.textnorm import MatchStrategy, normalize

PAGE_FLOOR = 40


@dataclass(frozen=True)
class PageDecision:
    number: int
    source: str
    reason: str


@dataclass(frozen=True)
class HybridParse:
    document: ParsedDocument
    decisions: tuple[PageDecision, ...]
    disagreements: tuple[int, ...]


def page_is_thin(text: str, *, floor: int = PAGE_FLOOR) -> bool:
    return alphanumeric_count(text) < floor


def disagreeing_pages(left: ParsedDocument, right: ParsedDocument) -> tuple[int, ...]:
    """Page numbers whose whitespace-normalized text differs. Unequal page counts disagree on every shared number and report a zero for the mismatch itself."""
    if len(left.pages) != len(right.pages):
        return tuple(page.number for page in left.pages)
    found: list[int] = []
    for left_page, right_page in zip(left.pages, right.pages, strict=True):
        if normalize(left_page.text, MatchStrategy.WHITESPACE).text != normalize(
            right_page.text, MatchStrategy.WHITESPACE
        ).text:
            found.append(left_page.number)
    return tuple(found)


def ocr_candidate_pages(
    primary: ParsedDocument,
    secondary: ParsedDocument | None = None,
    *,
    floor: int = PAGE_FLOOR,
) -> tuple[int, ...]:
    """Pages whose primary text is below the floor.

    When a secondary parse is supplied and has the same page count, a page
    is a candidate only if that parser is also below the floor. A page that
    one parser can already read does not need OCR.
    """
    secondary_by_number = {}
    if secondary is not None and len(secondary.pages) == len(primary.pages):
        secondary_by_number = {page.number: page.text for page in secondary.pages}
    chosen: list[int] = []
    for page in primary.pages:
        if not page_is_thin(page.text, floor=floor):
            continue
        other = secondary_by_number.get(page.number)
        if other is not None and not page_is_thin(other, floor=floor):
            continue
        chosen.append(page.number)
    return tuple(chosen)


def build_hybrid(
    primary: ParsedDocument,
    secondary: ParsedDocument | None,
    *,
    ocr_text_by_page: dict[int, str] | None = None,
    floor: int = PAGE_FLOOR,
) -> HybridParse:
    """Return one document. Each page has exactly one source."""
    if secondary is None or len(secondary.pages) != len(primary.pages):
        decisions = tuple(
            PageDecision(page.number, primary.parser_name, "secondary parse unavailable")
            for page in primary.pages
        )
        return HybridParse(
            document=primary,
            decisions=decisions,
            disagreements=() if secondary is None else disagreeing_pages(primary, secondary),
        )
    texts: list[str] = []
    decisions: list[PageDecision] = []
    ocr_text_by_page = ocr_text_by_page or {}
    candidates = set(ocr_candidate_pages(primary, secondary, floor=floor))
    for primary_page, secondary_page in zip(primary.pages, secondary.pages, strict=True):
        number = primary_page.number
        ocr_text = ocr_text_by_page.get(number)
        if number in candidates and ocr_text and not page_is_thin(ocr_text, floor=floor):
            texts.append(ocr_text)
            decisions.append(PageDecision(number, "tesseract", "both text layers are below the floor"))
            continue
        primary_thin = page_is_thin(primary_page.text, floor=floor)
        secondary_thin = page_is_thin(secondary_page.text, floor=floor)
        if primary_thin and not secondary_thin:
            texts.append(secondary_page.text)
            decisions.append(
                PageDecision(number, secondary.parser_name, "primary page is below the floor")
            )
            continue
        texts.append(primary_page.text)
        reason = "primary text layer"
        if secondary_thin and not primary_thin:
            reason = "secondary page is below the floor"
        decisions.append(PageDecision(number, primary.parser_name, reason))
    document = assemble_document("hybrid", primary.parser_version, texts)
    return HybridParse(
        document=document,
        decisions=tuple(decisions),
        disagreements=disagreeing_pages(primary, secondary),
    )


def empty_pages(document: ParsedDocument) -> tuple[PageText, ...]:
    return tuple(page for page in document.pages if alphanumeric_count(page.text) == 0)
