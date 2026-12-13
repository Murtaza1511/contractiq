"""Conservative text normalization with a map back to the original string.

Each step is separate so a match can name the transform that made it possible.
The map sends every kept character to an index in the original string.
Deleted characters (a soft hyphen, a line-break hyphen) simply do not appear.

These transforms are for measurement and for locating a quote. They do not
replace the text the parser returned. The production evidence profile is
`PRODUCTION_EVIDENCE_STEPS`. Case-folding, NFKC, and line-break hyphen
joining stay available for measurement and are not in that profile.
"""

import unicodedata
from dataclasses import dataclass
from enum import Enum

_CURLY_QUOTES = {
    "\u2018": "'",
    "\u2019": "'",
    "\u201a": "'",
    "\u201b": "'",
    "\u2032": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u201e": '"',
    "\u201f": '"',
}
_DASHES = {
    "\u2013": "-",
    "\u2014": "-",
    "\u2010": "-",
    "\u2011": "-",
    "\u2212": "-",
}
_GREEK_QUESTION = {"\u037e": ";"}
# Production evidence search. Order is fixed. Each name is one testable step.
# NFC maps U+037E on its own; the Greek step runs first so a semicolon-only
# difference is attributed to greek_question_mark rather than to NFC.
PRODUCTION_EVIDENCE_STEPS: tuple[str, ...] = (
    "zero_width",
    "greek_question_mark",
    "nfc",
    "curly_quotes",
    "dashes",
    "whitespace",
)
WHITESPACE_EVIDENCE_STEPS: tuple[str, ...] = ("whitespace",)
NFC_EVIDENCE_STEPS: tuple[str, ...] = ("zero_width", "nfc", "whitespace")


class MatchStrategy(str, Enum):
    """The least aggressive transform that located the span. Order is fixed."""

    EXACT = "exact"
    WHITESPACE = "whitespace"
    UNICODE_FORMAT = "unicode_format"
    UNICODE_NFC = "unicode_nfc"
    UNICODE_NFKC = "unicode_nfkc"
    PUNCTUATION = "punctuation"
    HYPHENATION = "hyphenation"
    CASE = "case"


# Cumulative ladders. A span matched by an earlier strategy counts in later metrics.
LADDER: tuple[MatchStrategy, ...] = (
    MatchStrategy.EXACT,
    MatchStrategy.WHITESPACE,
    MatchStrategy.UNICODE_FORMAT,
    MatchStrategy.UNICODE_NFC,
    MatchStrategy.UNICODE_NFKC,
    MatchStrategy.PUNCTUATION,
    MatchStrategy.HYPHENATION,
    MatchStrategy.CASE,
)


@dataclass(frozen=True)
class NormalizedText:
    """`starts[i]` and `ends[i]` are original offsets for output character i."""

    text: str
    starts: tuple[int, ...]
    ends: tuple[int, ...]


@dataclass(frozen=True)
class SpanMatch:
    strategy: MatchStrategy
    start: int
    end: int

    def source_slice(self, original: str) -> str:
        return original[self.start : self.end]


def normalize(text: str, strategy: MatchStrategy) -> NormalizedText:
    """Apply `strategy` and every weaker step it depends on."""
    if strategy is MatchStrategy.EXACT:
        return NormalizedText(text, tuple(range(len(text))), tuple(range(1, len(text) + 1)))
    current = text
    starts = list(range(len(text)))
    ends = [index + 1 for index in range(len(text))]
    for step in _steps_for(strategy):
        current, starts, ends = step(current, starts, ends)
    return NormalizedText(current, tuple(starts), tuple(ends))


def prepare_strategies(document: str) -> dict[MatchStrategy, NormalizedText]:
    """Normalize one document for every strategy. Callers reuse this across spans."""
    prepared = {MatchStrategy.EXACT: normalize(document, MatchStrategy.EXACT)}
    for strategy in LADDER:
        if strategy is MatchStrategy.EXACT:
            continue
        prepared[strategy] = normalize(document, strategy)
    return prepared


def match_span(document: str, span: str) -> SpanMatch | None:
    """Find `span` in `document`. Returns the least aggressive hit and its original offsets.

    A span shorter than 24 characters must not begin or end in the middle of a
    letter. That rejects a short span that is only a prefix of a longer word.
    The span must still contain at least one letter or digit after normalization.
    """
    if not span.strip():
        return None
    return match_prepared(document, prepare_strategies(document), span)


def match_prepared(
    document: str,
    prepared: dict[MatchStrategy, NormalizedText],
    span: str,
) -> SpanMatch | None:
    if not span.strip():
        return None
    for strategy in LADDER:
        found = _find_prepared(document, prepared[strategy], span, strategy)
        if found is not None:
            return found
    return None


def _find_prepared(
    document: str,
    normalized_document: NormalizedText,
    span: str,
    strategy: MatchStrategy,
) -> SpanMatch | None:
    if strategy is MatchStrategy.EXACT:
        start = _locate(document, span)
        if start < 0:
            return None
        return SpanMatch(strategy, start, start + len(span))
    normalized_span = normalize(span, strategy).text
    if not any(character.isalnum() for character in normalized_span):
        return None
    start = _locate(normalized_document.text, normalized_span)
    if start < 0:
        return None
    end = start + len(normalized_span)
    if not normalized_document.starts:
        return None
    return SpanMatch(
        strategy,
        normalized_document.starts[start],
        normalized_document.ends[end - 1],
    )


# Short needles must sit on a letter boundary. A long evidence quote is already
# specific, and a boundary check would reject it when the quote is glued to a
# letter by a line-break the earlier steps did not remove.
_UNBOUNDED_MIN_CHARS = 24


def _locate(text: str, needle: str) -> int:
    if len(needle) >= _UNBOUNDED_MIN_CHARS:
        return text.find(needle)
    return _bounded_find(text, needle)


def _bounded_find(text: str, needle: str) -> int:
    start = 0
    while True:
        index = text.find(needle, start)
        if index < 0:
            return -1
        if _bounded(text, index, index + len(needle)):
            return index
        start = index + 1


def _bounded(text: str, start: int, end: int) -> bool:
    before = text[start - 1] if start > 0 else ""
    after = text[end] if end < len(text) else ""
    return not before.isalpha() and not after.isalpha()


def _steps_for(strategy: MatchStrategy):
    if strategy is MatchStrategy.WHITESPACE:
        return (_collapse,)
    if strategy is MatchStrategy.UNICODE_FORMAT:
        return (_strip_invisible, _collapse)
    if strategy is MatchStrategy.UNICODE_NFC:
        return (_strip_invisible, _nfc, _collapse)
    if strategy is MatchStrategy.UNICODE_NFKC:
        return (_strip_invisible, _nfkc, _collapse)
    if strategy is MatchStrategy.PUNCTUATION:
        return (_strip_invisible, _nfkc, _punctuation, _collapse)
    if strategy is MatchStrategy.HYPHENATION:
        return (_strip_invisible, _nfkc, _punctuation, _dehyphenate, _collapse)
    if strategy is MatchStrategy.CASE:
        return (_strip_invisible, _nfkc, _punctuation, _dehyphenate, _casefold, _collapse)
    raise ValueError(f"unknown strategy {strategy}")


def _project(local_indexes: list[int], starts: list[int], ends: list[int]) -> tuple[list[int], list[int]]:
    return [starts[index] for index in local_indexes], [ends[index] for index in local_indexes]


# Invisible format characters. Stripping them does not join unrelated words.
_INVISIBLE = frozenset("\u200b\u200c\u200d\ufeff\u2060")


def _strip_invisible(text: str, starts: list[int], ends: list[int]) -> tuple[str, list[int], list[int]]:
    characters: list[str] = []
    local: list[int] = []
    for index, character in enumerate(text):
        if character in _INVISIBLE:
            continue
        characters.append(character)
        local.append(index)
    projected_starts, projected_ends = _project(local, starts, ends)
    return "".join(characters), projected_starts, projected_ends


def _nfc(text: str, starts: list[int], ends: list[int]) -> tuple[str, list[int], list[int]]:
    return _form(text, "NFC", starts, ends)


def _nfkc(text: str, starts: list[int], ends: list[int]) -> tuple[str, list[int], list[int]]:
    return _form(text, "NFKC", starts, ends)


def _form(
    text: str,
    form: str,
    starts: list[int],
    ends: list[int],
) -> tuple[str, list[int], list[int]]:
    """Normalize by grapheme, then check the result against a full-string normalize.

    A compatibility character such as U+FB01 is one code point and expands in
    place. A base character plus its combining marks collapses to one code
    point, and the output span covers every source code point in that cluster.
    """
    characters: list[str] = []
    local_starts: list[int] = []
    local_ends: list[int] = []
    index = 0
    length = len(text)
    while index < length:
        nxt = index + 1
        while nxt < length and unicodedata.combining(text[nxt]):
            nxt += 1
        converted = unicodedata.normalize(form, text[index:nxt])
        for output in converted:
            characters.append(output)
            local_starts.append(index)
            local_ends.append(nxt - 1)
        index = nxt
    rendered = "".join(characters)
    if rendered != unicodedata.normalize(form, text):
        return _align_form(text, form, starts, ends)
    return rendered, [starts[item] for item in local_starts], [ends[item] for item in local_ends]


def _align_form(
    text: str,
    form: str,
    starts: list[int],
    ends: list[int],
) -> tuple[str, list[int], list[int]]:
    """Fallback when grapheme chunks do not reproduce a full normalization.

    The window stays short on purpose. Unicode composition is local. A long
    scan would be the wrong tool for a contract-sized string.
    """
    target = unicodedata.normalize(form, text)
    characters: list[str] = []
    out_starts: list[int] = []
    out_ends: list[int] = []
    position = 0
    consumed = 0
    while position < len(text):
        window = min(len(text), position + 8)
        found: tuple[int, str] | None = None
        for end in range(position + 1, window + 1):
            piece = unicodedata.normalize(form, text[position:end])
            if piece and target.startswith(piece, consumed):
                found = (end, piece)
                break
        if found is None:
            raise ValueError("unicode normalization could not be aligned to the original string")
        end, piece = found
        for output in piece:
            characters.append(output)
            out_starts.append(starts[position])
            out_ends.append(ends[end - 1])
        consumed += len(piece)
        position = end
    if "".join(characters) != target:
        raise ValueError("unicode normalization could not be aligned to the original string")
    return "".join(characters), out_starts, out_ends


def _map_chars(
    text: str,
    starts: list[int],
    ends: list[int],
    table: dict[str, str],
) -> tuple[str, list[int], list[int]]:
    characters: list[str] = []
    local: list[int] = []
    for index, character in enumerate(text):
        for output in table.get(character, character):
            characters.append(output)
            local.append(index)
    projected_starts, projected_ends = _project(local, starts, ends)
    return "".join(characters), projected_starts, projected_ends


def _curly_quotes(text: str, starts: list[int], ends: list[int]) -> tuple[str, list[int], list[int]]:
    return _map_chars(text, starts, ends, _CURLY_QUOTES)


def _dashes(text: str, starts: list[int], ends: list[int]) -> tuple[str, list[int], list[int]]:
    return _map_chars(text, starts, ends, _DASHES)


def _greek_question(text: str, starts: list[int], ends: list[int]) -> tuple[str, list[int], list[int]]:
    return _map_chars(text, starts, ends, _GREEK_QUESTION)


def _punctuation(text: str, starts: list[int], ends: list[int]) -> tuple[str, list[int], list[int]]:
    quoted, quote_starts, quote_ends = _curly_quotes(text, starts, ends)
    return _dashes(quoted, quote_starts, quote_ends)


def apply_transforms(text: str, steps: tuple[str, ...]) -> NormalizedText:
    """Apply named steps in order and keep a map back to `text`.

    An unknown step name is a caller error. The function does not drop
    punctuation outside the named maps, and it does not case-fold unless
    `casefold` is one of the steps.
    """
    current = text
    starts = list(range(len(text)))
    ends = [index + 1 for index in range(len(text))]
    for name in steps:
        try:
            step = _STEP_FUNCTIONS[name]
        except KeyError as exc:
            raise ValueError(f"unknown normalization step {name}") from exc
        current, starts, ends = step(current, starts, ends)
    return NormalizedText(current, tuple(starts), tuple(ends))


def search_occurrences(document: str, needle: str, steps: tuple[str, ...]) -> list[tuple[int, int]]:
    """Every non-overlapping hit, as original `[start, end)` offsets.

    An empty needle matches nothing. The returned offsets index `document`,
    not the normalized copy.
    """
    if not needle.strip():
        return []
    if not steps:
        return _raw_occurrences(document, needle)
    normalized_document = apply_transforms(document, steps)
    normalized_needle = apply_transforms(needle, steps).text
    if not normalized_needle.strip():
        return []
    found: list[tuple[int, int]] = []
    cursor = 0
    while True:
        index = normalized_document.text.find(normalized_needle, cursor)
        if index < 0 or not normalized_document.starts:
            break
        end = index + len(normalized_needle)
        found.append((normalized_document.starts[index], normalized_document.ends[end - 1]))
        cursor = index + max(len(normalized_needle), 1)
    return found


def closing_transforms(quote: str, source: str, steps: tuple[str, ...]) -> tuple[str, ...]:
    """Steps that changed a character while the quote and the source still differed.

    The list is the transforms that were required to make this pair match.
    A step that changes both sides the same way, after they already agree,
    is not included.
    """
    quote_text = quote
    source_text = source
    required: list[str] = []
    for name in steps:
        next_quote = apply_transforms(quote_text, (name,)).text
        next_source = apply_transforms(source_text, (name,)).text
        if quote_text != source_text and (next_quote != quote_text or next_source != source_text):
            required.append(name)
        quote_text = next_quote
        source_text = next_source
        if quote_text == source_text:
            break
    return tuple(required)


def _raw_occurrences(document: str, needle: str) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    cursor = 0
    while True:
        index = document.find(needle, cursor)
        if index < 0:
            break
        found.append((index, index + len(needle)))
        cursor = index + max(len(needle), 1)
    return found


def _dehyphenate(text: str, starts: list[int], ends: list[int]) -> tuple[str, list[int], list[int]]:
    """Drop a soft hyphen, or a hyphen that sits immediately before a line break.

    A hyphen inside a line, as in ``non-renewal``, stays. Joining that hyphen
    would make unrelated compounds look like one word.
    """
    characters: list[str] = []
    index_map: list[int] = []
    index = 0
    length = len(text)
    while index < length:
        character = text[index]
        if character == "\u00ad":
            index += 1
            continue
        if character == "-" and _hyphen_breaks_a_word(text, index, characters):
            index = _skip_line_break(text, index + 1)
            continue
        characters.append(character)
        index_map.append(index)
        index += 1
    projected_starts, projected_ends = _project(index_map, starts, ends)
    return "".join(characters), projected_starts, projected_ends


def _hyphen_breaks_a_word(text: str, hyphen_index: int, kept: list[str]) -> bool:
    if not kept or not kept[-1].isalpha():
        return False
    after_break = _skip_line_break(text, hyphen_index + 1)
    if after_break == hyphen_index + 1:
        return False
    return after_break < len(text) and text[after_break].isalpha()


def _skip_line_break(text: str, index: int) -> int:
    if index < len(text) and text[index] == "\r":
        index += 1
    if index < len(text) and text[index] == "\n":
        index += 1
    return index


def _casefold(text: str, starts: list[int], ends: list[int]) -> tuple[str, list[int], list[int]]:
    characters: list[str] = []
    local: list[int] = []
    for index, character in enumerate(text):
        for output in character.casefold():
            characters.append(output)
            local.append(index)
    projected_starts, projected_ends = _project(local, starts, ends)
    return "".join(characters), projected_starts, projected_ends


def _collapse(text: str, starts: list[int], ends: list[int]) -> tuple[str, list[int], list[int]]:
    """Same whitespace rule as evidence verification, with an index map."""
    characters: list[str] = []
    index_map: list[int] = []
    index = 0
    length = len(text)
    while index < length and text[index].isspace():
        index += 1
    pending: int | None = None
    while index < length:
        if text[index].isspace():
            if pending is None and characters:
                pending = index
            index += 1
            continue
        if pending is not None:
            characters.append(" ")
            index_map.append(pending)
            pending = None
        characters.append(text[index])
        index_map.append(index)
        index += 1
    projected_starts, projected_ends = _project(index_map, starts, ends)
    return "".join(characters), projected_starts, projected_ends


_STEP_FUNCTIONS = {
    "zero_width": _strip_invisible,
    "greek_question_mark": _greek_question,
    "nfc": _nfc,
    "nfkc": _nfkc,
    "curly_quotes": _curly_quotes,
    "dashes": _dashes,
    "whitespace": _collapse,
    "hyphenation": _dehyphenate,
    "casefold": _casefold,
}
