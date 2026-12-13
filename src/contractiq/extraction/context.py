"""Three ways to choose the text a model sees. One return type.

`full` sends every page when the estimate fits the budget, and sends nothing
when it does not. It does not switch to another strategy.

`sliding` packs whole pages into overlapping windows. A page that is larger
than the budget is cut at a sentence boundary when one sits in the last part
of the window.

`lexical` keeps pages whose text contains a phrase from the versioned lexicon,
and always keeps page 1 so the title and the parties are still visible. It is
not assumed to be better than a window.

Offsets on each range index the parser's page string. Page markers in the
shown text are not part of those ranges.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from contractiq.catalog.fields import FieldSpec
from contractiq.extraction.prompt import lexicon_path
from contractiq.extraction.tokens import estimate_tokens
from contractiq.parsing.document import PageText, ParsedDocument

_STOPWORDS = frozenset(
    "that this with from into under shall such other than have been were their they them "
    "which there where when what your contract party parties agreement".split()
)


@dataclass(frozen=True)
class ContextRange:
    page_number: int
    page_char_start: int
    page_char_end: int
    document_char_start: int
    document_char_end: int


@dataclass(frozen=True)
class ContextWindow:
    shown_text: str
    ranges: tuple[ContextRange, ...]
    estimated_tokens: int


@dataclass(frozen=True)
class ContextBundle:
    strategy: str
    windows: tuple[ContextWindow, ...]
    estimated_tokens: int
    coverage: float
    fits: bool
    reason: str | None = None


def load_lexicon(version: str, root: Path | None = None) -> dict[str, list[str]]:
    path = lexicon_path(version, root)
    if not path.is_file():
        raise FileNotFoundError(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path.name} must be an object of field id to phrases")
    lexicon: dict[str, list[str]] = {}
    for field_id, phrases in payload.items():
        if not isinstance(phrases, list) or not all(isinstance(item, str) for item in phrases):
            raise ValueError(f"{field_id} phrases must be a list of strings")
        lexicon[str(field_id)] = [item for item in phrases if item.strip()]
    return lexicon


class FullDocumentContext:
    name = "full"

    def build(
        self,
        document: ParsedDocument,
        fields: list[FieldSpec],
        token_budget: int,
    ) -> ContextBundle:
        del fields
        window = _window_from_pages(document.pages)
        fits = window.estimated_tokens <= token_budget and bool(document.pages)
        if not fits:
            reason = "document is empty" if not document.pages else "full document exceeds the token budget"
            return ContextBundle("full", (), window.estimated_tokens, 0.0, False, reason)
        return ContextBundle(
            "full",
            (window,),
            window.estimated_tokens,
            _coverage(document, window.ranges),
            True,
            None,
        )


class SlidingWindowContext:
    name = "sliding"

    def __init__(self, overlap_pages: int = 1) -> None:
        if overlap_pages < 0:
            raise ValueError("overlap_pages must be non-negative")
        self.overlap_pages = overlap_pages

    def build(
        self,
        document: ParsedDocument,
        fields: list[FieldSpec],
        token_budget: int,
    ) -> ContextBundle:
        del fields
        pages = list(document.pages)
        if not pages:
            return ContextBundle("sliding", (), 0, 0.0, False, "document is empty")
        if token_budget < 1:
            return ContextBundle("sliding", (), 0, 0.0, False, "token budget is empty")
        windows: list[ContextWindow] = []
        start = 0
        while start < len(pages):
            chosen: list[PageText] = []
            index = start
            while index < len(pages):
                candidate = chosen + [pages[index]]
                if chosen and _window_from_pages(candidate).estimated_tokens > token_budget:
                    break
                if not chosen and estimate_tokens(pages[index].text) > token_budget:
                    clipped = _clip_page(pages[index], token_budget)
                    chosen = [clipped]
                    index += 1
                    break
                chosen.append(pages[index])
                index += 1
            if not chosen:
                break
            windows.append(_window_from_pages(chosen))
            if index >= len(pages):
                break
            next_start = max(start + 1, index - self.overlap_pages)
            start = next_start
        ranges = tuple(item for window in windows for item in window.ranges)
        return ContextBundle(
            "sliding",
            tuple(windows),
            sum(window.estimated_tokens for window in windows),
            _coverage(document, ranges),
            bool(windows),
            None if windows else "no window fitted the budget",
        )


class LexicalContext:
    name = "lexical"

    def __init__(self, lexicon: dict[str, list[str]]) -> None:
        self.lexicon = lexicon

    def build(
        self,
        document: ParsedDocument,
        fields: list[FieldSpec],
        token_budget: int,
    ) -> ContextBundle:
        if not document.pages:
            return ContextBundle("lexical", (), 0, 0.0, False, "document is empty")
        phrases = _phrases_for(fields, self.lexicon)
        selected: list[PageText] = []
        seen: set[int] = set()
        first = document.pages[0]
        selected.append(first)
        seen.add(first.number)
        for page in document.pages:
            folded = page.text.casefold()
            if page.number in seen:
                continue
            if any(phrase.casefold() in folded for phrase in phrases):
                selected.append(page)
                seen.add(page.number)
        fitted: list[PageText] = []
        for page in selected:
            candidate = fitted + [page]
            if fitted and _window_from_pages(candidate).estimated_tokens > token_budget:
                break
            if not fitted and estimate_tokens(page.text) > token_budget:
                fitted.append(_clip_page(page, token_budget))
                break
            fitted.append(page)
        if not fitted:
            return ContextBundle("lexical", (), 0, 0.0, False, "no lexical passage fitted the budget")
        window = _window_from_pages(fitted)
        reason = None if len(fitted) > 1 or phrases else "no lexicon phrases; included page 1"
        if not any(phrase.casefold() in document.text.casefold() for phrase in phrases):
            reason = "no lexicon phrase matched; included page 1"
        return ContextBundle(
            "lexical",
            (window,),
            window.estimated_tokens,
            _coverage(document, window.ranges),
            True,
            reason,
        )


def _phrases_for(fields: list[FieldSpec], lexicon: dict[str, list[str]]) -> list[str]:
    phrases: list[str] = []
    for spec in fields:
        listed = lexicon.get(spec.field_id)
        if listed:
            phrases.extend(listed)
            continue
        for word in spec.description.casefold().replace("/", " ").split():
            token = "".join(character for character in word if character.isalnum())
            if len(token) > 4 and token not in _STOPWORDS:
                phrases.append(token)
    return phrases


def _window_from_pages(pages: tuple[PageText, ...] | list[PageText]) -> ContextWindow:
    parts: list[str] = []
    ranges: list[ContextRange] = []
    for page in pages:
        parts.append(f"[page {page.number}]\n{page.text}")
        ranges.append(
            ContextRange(
                page_number=page.number,
                page_char_start=0,
                page_char_end=len(page.text),
                document_char_start=page.document_char_start,
                document_char_end=page.document_char_end,
            )
        )
    shown = "\n\n".join(parts)
    return ContextWindow(shown_text=shown, ranges=tuple(ranges), estimated_tokens=estimate_tokens(shown))


def _clip_page(page: PageText, token_budget: int) -> PageText:
    """Keep a prefix of the page that ends on a sentence boundary when practical."""
    character_budget = max(token_budget, 1) * 3
    clipped = _clip_to_boundary(page.text, character_budget)
    return PageText(
        number=page.number,
        text=clipped,
        document_char_start=page.document_char_start,
        document_char_end=page.document_char_start + len(clipped),
    )


def _clip_to_boundary(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    window = text[:limit]
    for separator in ("\n\n", "\n", ". ", "? ", "! "):
        index = window.rfind(separator)
        if index >= int(limit * 0.6):
            return window[: index + len(separator)].rstrip()
    return window


def _coverage(document: ParsedDocument, ranges: tuple[ContextRange, ...]) -> float:
    total = sum(len(page.text) for page in document.pages)
    if total == 0:
        return 0.0
    covered = 0
    seen: list[tuple[int, int]] = []
    for item in ranges:
        start, end = item.document_char_start, item.document_char_end
        if any(start >= left and end <= right for left, right in seen):
            continue
        seen.append((start, end))
        covered += max(0, end - start)
    return min(1.0, covered / total)
