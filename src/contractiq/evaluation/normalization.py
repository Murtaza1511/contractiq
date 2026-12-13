"""Value comparison for evaluation v2. Extraction and the v1 scorer do not use this module.

Original strings are never rewritten. A comparison returns the originals plus a
canonical reading when one can be established.

Date policy
-----------
Numeric dates are month/day/year, the order used by CUAD answer cells such as
``4/14/15``. A value is a calendar date only when that reading is valid and the
other order is impossible. If both month/day and day/month are valid, the
format is ambiguous and the values are not equated. A month greater than 12 is
invalid. It is not flipped into day/month/year.

Two-digit years use the POSIX window, applied to each value on its own:
00-69 become 2000-2069 and 70-99 become 1970-1999. ``15`` is 2015. The other
value is not consulted. Incomplete dates (a blank day, ``[]``, or ``_``) do
not match a guessed day.

Party policy
------------
A party span keeps three views. The full span is the annotation text. The
legal name is the text before a trailing parenthetical that is only a quoted
defined term, such as ``("Company")`` or ``(the "Company")``. A collective
tag such as ``(collectively the "Parties")`` is not an entity. Any other
parenthetical, including ``(the Company)`` and ``(Delaware)``, is uncertain.
Uncertain spans are not treated as equivalent. Defined terms are recorded and
are not the match key, so two different companies that share an alias do not match.

Duration policy
----------------
``thirty (30) days``, ``30 days``, and ``thirty days`` are the same quantity
and unit. ``calendar`` does not change the unit. ``business`` and ``working``
do, and they do not match plain days. Months are not converted to days.
A parenthetical digit that disagrees with the written number is uncertain.

Evidence is not an input to these comparisons. Unique grounding stays a
separate measurement.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import Enum

from contractiq.extraction.normalize import comparison_key, values_match

DATE_FIELDS = frozenset({"Agreement Date", "Effective Date", "Expiration Date"})
DURATION_FIELDS = frozenset({"Renewal Term", "Notice Period To Terminate Renewal"})

_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
_MONTHS.update({name[:3]: number for name, number in list(_MONTHS.items()) if name != "may"})
_MONTHS["sept"] = 9

_NUMERIC_DATE = re.compile(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{2}|\d{4})$")
_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_MONTH_NAME = (
    r"(january|february|march|april|may|june|july|august|september|october|november|december|"
    r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)"
)
_ORDINAL = r"(?:\d{1,2})(?:st|nd|rd|th)"
_WRITTEN_ORDINAL_OF = re.compile(
    rf"^(\d{{1,2}})(?:st|nd|rd|th)\s+day\s+of\s+{_MONTH_NAME}\.?,?\s+(\d{{4}})$",
    re.IGNORECASE,
)
_WRITTEN_MONTH_FIRST = re.compile(
    rf"^{_MONTH_NAME}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})$",
    re.IGNORECASE,
)
_WRITTEN_DAY_FIRST = re.compile(
    rf"^(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MONTH_NAME}\.?,?\s+(\d{{4}})$",
    re.IGNORECASE,
)


class Equivalence(str, Enum):
    EXACT = "exact"
    NORMALIZED = "normalized"
    UNCERTAIN = "uncertain"
    NOT_EQUIVALENT = "not_equivalent"


class DateStatus(str, Enum):
    RESOLVED = "resolved"
    AMBIGUOUS = "ambiguous"
    INVALID = "invalid"
    INCOMPLETE = "incomplete"
    NOT_A_DATE = "not_a_date"


@dataclass(frozen=True)
class DateReading:
    original: str
    status: DateStatus
    canonical: date | None = None
    detail: str = ""


@dataclass(frozen=True)
class PartySpan:
    """One party, with the annotation and the separated name kept apart."""

    full_span: str
    legal_name: str | None
    defined_terms: tuple[str, ...]
    kind: str


@dataclass(frozen=True)
class DurationReading:
    original: str
    status: str
    count: int | None = None
    unit: str | None = None
    detail: str = ""


@dataclass(frozen=True)
class Comparison:
    equivalence: Equivalence
    rule: str
    reason: str
    gold_original: str
    predicted_original: str

    @property
    def matches(self) -> bool:
        return self.equivalence in {Equivalence.EXACT, Equivalence.NORMALIZED}


def calibrated_label(
    *,
    task: str,
    gold_positive: bool,
    gold_answer_missing: bool,
    predicted: str | list[str] | None,
    comparison: Comparison | None,
) -> str:
    """Value label for evaluation v2. Evidence does not change this label."""
    if gold_answer_missing:
        return "gold_answer_missing"
    has_value = predicted is not None
    if task == "clause_presence":
        said_yes = isinstance(predicted, str) and predicted.strip().casefold() == "yes"
        predicted_positive = has_value and said_yes
        correct = predicted_positive and gold_positive
    else:
        predicted_positive = has_value
        correct = bool(predicted_positive and gold_positive and comparison is not None and comparison.matches)
    if correct:
        return "tp"
    if predicted_positive and not gold_positive:
        return "fp"
    if predicted_positive and gold_positive:
        return "fp_fn"
    if gold_positive:
        return "fn"
    return "tn"


def compare_values(field_id: str, predicted: str | list[str] | None, gold: str | None) -> Comparison:
    """Compare one prediction with one gold answer. Does not read evidence."""
    predicted_original = _display(predicted)
    gold_original = "" if gold is None else gold
    if predicted is None or gold is None or not str(gold).strip():
        return Comparison(
            Equivalence.NOT_EQUIVALENT,
            "empty",
            "one side has no value",
            gold_original,
            predicted_original,
        )
    if field_id == "Parties" or isinstance(predicted, list):
        return _compare_parties(predicted, gold, predicted_original, gold_original)
    if field_id in DATE_FIELDS and isinstance(predicted, str):
        return _compare_dates(predicted, gold, predicted_original, gold_original)
    if field_id in DURATION_FIELDS and isinstance(predicted, str):
        return _compare_durations(predicted, gold, predicted_original, gold_original)
    return _compare_text(predicted if isinstance(predicted, str) else predicted_original, gold, gold_original)


def read_date(value: str) -> DateReading:
    """Resolve one date string. The input is returned unchanged as ``original``."""
    original = value
    text = " ".join(value.strip().split())
    if not text:
        return DateReading(original, DateStatus.NOT_A_DATE, detail="empty")
    if "[" in text or "_" in text:
        return DateReading(original, DateStatus.INCOMPLETE, detail="a day or month is blank")
    iso = _ISO_DATE.fullmatch(text)
    if iso:
        return _calendar(original, int(iso.group(1)), int(iso.group(2)), int(iso.group(3)), "YYYY-MM-DD")
    numeric = _NUMERIC_DATE.fullmatch(text)
    if numeric:
        return _read_numeric(original, int(numeric.group(1)), int(numeric.group(2)), numeric.group(3))
    ordinal = _WRITTEN_ORDINAL_OF.fullmatch(text)
    if ordinal:
        month = _MONTHS.get(ordinal.group(2).casefold().rstrip("."))
        if month is None:
            return DateReading(original, DateStatus.NOT_A_DATE)
        return _calendar(original, int(ordinal.group(3)), month, int(ordinal.group(1)), "ordinal day of month")
    month_first = _WRITTEN_MONTH_FIRST.fullmatch(text)
    if month_first:
        month = _MONTHS.get(month_first.group(1).casefold().rstrip("."))
        if month is None:
            return DateReading(original, DateStatus.NOT_A_DATE)
        return _calendar(original, int(month_first.group(3)), month, int(month_first.group(2)), "written month-first date")
    day_first = _WRITTEN_DAY_FIRST.fullmatch(text)
    if day_first:
        month = _MONTHS.get(day_first.group(2).casefold().rstrip("."))
        if month is None:
            return DateReading(original, DateStatus.NOT_A_DATE)
        return _calendar(original, int(day_first.group(3)), month, int(day_first.group(1)), "written day-first date")
    return DateReading(original, DateStatus.NOT_A_DATE, detail="not a supported date form")


def parse_party_span(span: str) -> PartySpan:
    """Separate a legal name from a quoted defined term when the form is reliable."""
    full = " ".join(span.strip().split())
    if not full:
        return PartySpan(span, None, (), "empty")
    prefix, groups = _trailing_groups(full)
    if not groups:
        return PartySpan(full, full, (), "no_parenthetical")
    terms: list[str] = []
    for group in groups:
        quoted = _quoted_defined_terms(group)
        if quoted is not None:
            terms.extend(quoted)
            continue
        if _is_collective(group):
            continue
        return PartySpan(full, None, tuple(terms), "uncertain_parenthetical")
    if not prefix:
        return PartySpan(full, None, tuple(terms), "collective_only")
    return PartySpan(full, prefix, tuple(terms), "quoted_defined_term" if terms else "no_parenthetical")


def parse_party_list(value: str | list[str]) -> tuple[PartySpan, ...]:
    items = value if isinstance(value, list) else value.split(";")
    return tuple(parse_party_span(item) for item in items if item.strip())


def read_duration(value: str) -> DurationReading:
    """Read a quantity and a unit. Months are not turned into days."""
    original = value
    text = comparison_key(value)
    if text.startswith("successive "):
        text = text[len("successive ") :]
    for suffix in (" periods", " period", " terms", " term"):
        if text.endswith(suffix):
            text = text[: -len(suffix)]
            break
    text = re.sub(r"(\d+)\s*-\s*(day|week|month|year)", r"\1 \2", text)
    match = re.fullmatch(
        r"(?P<head>a|an|\d+|[a-z]+(?:-[a-z]+)?)"
        r"(?:\s*\(\s*(?P<paren>\d+)\s*\))?"
        r"\s+"
        r"(?:(?P<qual>business|working|calendar)\s+)?"
        r"(?P<unit>days?|weeks?|months?|years?)",
        text,
    )
    if match is None:
        return DurationReading(original, "not_a_duration", detail="not a single quantity and unit")
    count = _number(match.group("head"))
    if count is None:
        return DurationReading(original, "not_a_duration", detail="the quantity is not a number")
    if match.group("paren") is not None and int(match.group("paren")) != count:
        return DurationReading(
            original,
            "uncertain",
            detail="the written number and the parenthetical digit disagree",
        )
    unit = match.group("unit").rstrip("s")
    qualifier = match.group("qual")
    if qualifier in {"business", "working"}:
        unit = f"{qualifier}_{unit}"
    return DurationReading(original, "resolved", count, unit, "quantity and unit")


def _duration_phrase(count: int | None, unit: str | None) -> str:
    if count is None or unit is None:
        return "an unresolved duration"
    qualifier = ""
    base = unit
    if unit.startswith("business_"):
        qualifier = "business "
        base = unit.split("_", 1)[1]
    elif unit.startswith("working_"):
        qualifier = "working "
        base = unit.split("_", 1)[1]
    label = base if count == 1 else f"{base}s"
    return f"{count} {qualifier}{label}"


def expand_two_digit_year(year: int) -> int:
    """POSIX window: 00-69 → 2000-2069, 70-99 → 1970-1999."""
    if year >= 100:
        return year
    if year <= 69:
        return 2000 + year
    return 1900 + year


def _compare_dates(predicted: str, gold: str, predicted_original: str, gold_original: str) -> Comparison:
    left = read_date(predicted)
    right = read_date(gold)
    if left.status is DateStatus.NOT_A_DATE and right.status is DateStatus.NOT_A_DATE:
        return _compare_text(predicted, gold, gold_original)
    if left.status is DateStatus.AMBIGUOUS or right.status is DateStatus.AMBIGUOUS:
        return Comparison(
            Equivalence.UNCERTAIN,
            "ambiguous_date",
            "month/day order is valid both ways, so no calendar date was chosen",
            gold_original,
            predicted_original,
        )
    if (
        left.status is DateStatus.RESOLVED
        and right.status is DateStatus.RESOLVED
        and left.canonical == right.canonical
    ):
        if values_match("Agreement Date", predicted, gold):
            return Comparison(
                Equivalence.EXACT,
                "strict_value",
                f"both are {left.canonical.isoformat()}",
                gold_original,
                predicted_original,
            )
        return Comparison(
            Equivalence.NORMALIZED,
            "canonical_calendar_date",
            f"{predicted_original!r} and {gold_original!r} both resolve to {left.canonical.isoformat()}",
            gold_original,
            predicted_original,
        )
    detail = _date_mismatch_detail(left, right)
    return Comparison(
        Equivalence.NOT_EQUIVALENT,
        "canonical_calendar_date",
        detail,
        gold_original,
        predicted_original,
    )


def _compare_parties(
    predicted: str | list[str],
    gold: str,
    predicted_original: str,
    gold_original: str,
) -> Comparison:
    if values_match("Parties", predicted, gold):
        return Comparison(
            Equivalence.EXACT,
            "strict_value",
            "the full party spans match after case and whitespace normalization",
            gold_original,
            predicted_original,
        )
    predicted_spans = parse_party_list(predicted)
    gold_spans = parse_party_list(gold)
    if any(span.kind == "uncertain_parenthetical" for span in (*predicted_spans, *gold_spans)):
        return Comparison(
            Equivalence.UNCERTAIN,
            "unresolved_parenthetical",
            "a parenthetical is not a quoted defined term, so the legal name was not separated",
            gold_original,
            predicted_original,
        )
    predicted_names = _legal_names(predicted_spans)
    gold_names = _legal_names(gold_spans)
    if predicted_names and predicted_names == gold_names:
        return Comparison(
            Equivalence.NORMALIZED,
            "legal_entity_name",
            "the legal names match; quoted defined terms were not required to match",
            gold_original,
            predicted_original,
        )
    return Comparison(
        Equivalence.NOT_EQUIVALENT,
        "legal_entity_name",
        "the legal-name sets differ",
        gold_original,
        predicted_original,
    )


def _compare_durations(predicted: str, gold: str, predicted_original: str, gold_original: str) -> Comparison:
    if values_match("Renewal Term", predicted, gold):
        return Comparison(
            Equivalence.EXACT,
            "strict_value",
            "the duration strings match after case and whitespace normalization",
            gold_original,
            predicted_original,
        )
    left = read_duration(predicted)
    right = read_duration(gold)
    if left.status == "uncertain" or right.status == "uncertain":
        return Comparison(
            Equivalence.UNCERTAIN,
            "conflicting_duration",
            "a written number and its parenthetical digit disagree",
            gold_original,
            predicted_original,
        )
    if left.status == "resolved" and right.status == "resolved":
        if left.count == right.count and left.unit == right.unit:
            return Comparison(
                Equivalence.NORMALIZED,
                "canonical_duration",
                f"both are {_duration_phrase(left.count, left.unit)}",
                gold_original,
                predicted_original,
            )
        return Comparison(
            Equivalence.NOT_EQUIVALENT,
            "canonical_duration",
            f"{left.count} {left.unit} is not {right.count} {right.unit}",
            gold_original,
            predicted_original,
        )
    return _compare_text(predicted, gold, gold_original)


def _compare_text(predicted: str, gold: str, gold_original: str) -> Comparison:
    if comparison_key(predicted) and comparison_key(predicted) == comparison_key(gold):
        return Comparison(
            Equivalence.EXACT,
            "case_whitespace",
            "the strings match after case and whitespace normalization",
            gold_original,
            predicted,
        )
    return Comparison(
        Equivalence.NOT_EQUIVALENT,
        "case_whitespace",
        "the strings differ after case and whitespace normalization",
        gold_original,
        predicted,
    )


def _legal_names(spans: tuple[PartySpan, ...]) -> set[str]:
    names = set()
    for span in spans:
        if span.kind == "collective_only" or not span.legal_name:
            continue
        key = comparison_key(span.legal_name)
        if key:
            names.add(key)
    return names


def _read_numeric(original: str, first: int, second: int, year_text: str) -> DateReading:
    year = expand_two_digit_year(int(year_text))
    month_day_valid = _valid(year, first, second)
    day_month_valid = _valid(year, second, first)
    if month_day_valid and day_month_valid and first <= 12 and second <= 12:
        return DateReading(
            original,
            DateStatus.AMBIGUOUS,
            detail="both month/day and day/month are possible calendar dates",
        )
    if month_day_valid and second > 12:
        parsed = date(year, first, second)
        return DateReading(original, DateStatus.RESOLVED, parsed, "month/day/year; the day cannot be a month")
    if first > 12:
        return DateReading(
            original,
            DateStatus.INVALID,
            detail="the month is greater than 12; day/month/year was not substituted",
        )
    if month_day_valid:
        parsed = date(year, first, second)
        return DateReading(original, DateStatus.RESOLVED, parsed, "month/day/year")
    return DateReading(original, DateStatus.INVALID, detail="not a valid calendar date")


def _calendar(original: str, year: int, month: int, day: int, detail: str) -> DateReading:
    if not _valid(year, month, day):
        return DateReading(original, DateStatus.INVALID, detail="not a valid calendar date")
    return DateReading(original, DateStatus.RESOLVED, date(year, month, day), detail)


def _valid(year: int, month: int, day: int) -> bool:
    try:
        date(year, month, day)
    except ValueError:
        return False
    return True


def _date_mismatch_detail(left: DateReading, right: DateReading) -> str:
    if left.status is DateStatus.INCOMPLETE or right.status is DateStatus.INCOMPLETE:
        return "an incomplete date does not match a filled-in day"
    if left.status is DateStatus.INVALID or right.status is DateStatus.INVALID:
        return "one value is not a valid calendar date"
    if left.canonical is not None and right.canonical is not None:
        return f"{left.canonical.isoformat()} is not {right.canonical.isoformat()}"
    return "the values do not resolve to the same calendar date"


def _trailing_groups(text: str) -> tuple[str, list[str]]:
    remaining = text.rstrip()
    groups: list[str] = []
    while remaining.endswith(")"):
        start = _matching_open(remaining)
        if start is None:
            break
        groups.append(remaining[start:])
        remaining = remaining[:start].rstrip()
    groups.reverse()
    return remaining, groups


def _matching_open(text: str) -> int | None:
    depth = 0
    for index in range(len(text) - 1, -1, -1):
        if text[index] == ")":
            depth += 1
        elif text[index] == "(":
            depth -= 1
            if depth == 0:
                return index
    return None


def _quoted_defined_terms(group: str) -> list[str] | None:
    inner = group[1:-1].strip()
    if inner.casefold().startswith("the "):
        rest = inner[4:].strip()
        if len(rest) >= 2 and rest[0] == '"' and rest[-1] == '"' and rest.count('"') == 2:
            return [rest[1:-1]]
        return None
    terms = []
    for part in inner.split(","):
        token = part.strip()
        if len(token) >= 2 and token[0] == '"' and token[-1] == '"' and token.count('"') == 2:
            terms.append(token[1:-1])
        else:
            return None
    return terms or None


def _is_collective(group: str) -> bool:
    folded = group.casefold()
    return "collectively" in folded or "together" in folded


def _number(token: str) -> int | None:
    if token.isdigit():
        return int(token)
    if token in {"a", "an"}:
        return 1
    return _NUMBER_WORDS.get(token)


def _number_words() -> dict[str, int]:
    ones = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
    teens = [
        "ten",
        "eleven",
        "twelve",
        "thirteen",
        "fourteen",
        "fifteen",
        "sixteen",
        "seventeen",
        "eighteen",
        "nineteen",
    ]
    tens = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
    words = {name: index for index, name in enumerate(teens, start=10)}
    for index, name in enumerate(ones):
        if name:
            words[name] = index
    for ten_index, ten_name in enumerate(tens):
        if not ten_name:
            continue
        words[ten_name] = ten_index * 10
        for one_index, one_name in enumerate(ones):
            if one_name:
                words[f"{ten_name}-{one_name}"] = ten_index * 10 + one_index
    return words


_NUMBER_WORDS = _number_words()


def _display(value: str | list[str] | None) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return "; ".join(value)
    return value
