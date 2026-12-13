"""Deterministic value cleanup shared by extraction and evaluation.

Dates become `YYYY-MM-DD` only when the whole string is one complete date.
A redacted CUAD date such as `[]/[]/2020` is left redacted. Nothing here
infers a day that the contract did not state. Comparison folds case and
whitespace so `New York` and `new york` match. Abbreviations are not expanded:
that map stays empty until a development error shows a systematic miss.
"""

import re
from datetime import date, datetime

from contractiq.validation.evidence import collapse_whitespace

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
_MONTHS.update({name[:3]: number for name, number in list(_MONTHS.items())})

_REDACTED_DATE = re.compile(r"^\[\]\s*/\s*\[\]\s*/\s*(\d{4})$")
_NUMERIC_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_MONTH_NAME = (
    r"(january|february|march|april|may|june|july|august|september|october|november|december|"
    r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)"
)
_LONG_DATE = re.compile(rf"\b{_MONTH_NAME}\.?\s+(\d{{1,2}}),?\s+(\d{{4}})\b", re.IGNORECASE)
_DAY_MONTH = re.compile(rf"\b(\d{{1,2}})\s+{_MONTH_NAME}\.?\s+(\d{{4}})\b", re.IGNORECASE)
_ORDINAL_DAY = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)\s+day\s+of\s+{_MONTH_NAME}\.?,?\s+(\d{{4}})\b",
    re.IGNORECASE,
)


def comparison_key(value: str) -> str:
    collapsed, _ = collapse_whitespace(value.casefold())
    return collapsed.strip(".,;")


def parse_complete_date(value: str) -> date | None:
    """Parse a whole-string date. Returns None when any component is missing."""
    text = value.strip()
    if not text or "[" in text:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def canonical_date_string(value: str) -> str | None:
    parsed = parse_complete_date(value)
    if parsed is None:
        return None
    return parsed.isoformat()


def redacted_year(value: str) -> str | None:
    match = _REDACTED_DATE.fullmatch(value.strip())
    if match is None:
        return None
    return match.group(1)


def party_set(value: str | list[str]) -> set[str]:
    """Parties compared as a set. A string is split on semicolons, which is how the CSV stores them."""
    items = value if isinstance(value, list) else value.split(";")
    return {comparison_key(item) for item in items if comparison_key(item)}


def values_match(field_id: str, predicted: str | list[str] | None, gold: str | None) -> bool:
    """Field-value equality after the shared normalizer. Empty gold is not a match."""
    if predicted is None or gold is None or not str(gold).strip():
        return False
    if field_id == "Parties" or isinstance(predicted, list):
        predicted_parties = party_set(predicted)
        gold_parties = party_set(gold)
        return bool(predicted_parties) and predicted_parties == gold_parties
    predicted_text = predicted if isinstance(predicted, str) else " ".join(predicted)
    predicted_date = parse_complete_date(predicted_text)
    gold_date = parse_complete_date(gold)
    if predicted_date is not None and gold_date is not None:
        return predicted_date == gold_date
    predicted_year = redacted_year(predicted_text)
    gold_year = redacted_year(gold)
    if predicted_year is not None or gold_year is not None:
        return predicted_year is not None and predicted_year == gold_year
    return comparison_key(predicted_text) == comparison_key(gold)


def normalize_model_value(value: str, *, task: str) -> str:
    """Stage C for one model string. Does not look at gold."""
    stripped = value.strip()
    if task == "clause_presence":
        folded = stripped.casefold()
        if folded in {"yes", "no"}:
            return folded
        return stripped
    canonical = canonical_date_string(stripped)
    if canonical is not None:
        return canonical
    redacted = redacted_year(stripped)
    if redacted is not None:
        return f"[]/[]/{redacted}"
    return stripped


def quote_supports_date(quote: str, value: str) -> bool:
    """True when the quote contains the same calendar day as `value`."""
    target = parse_complete_date(value)
    if target is None:
        return False
    return target in _dates_in_text(quote)


def _dates_in_text(text: str) -> set[date]:
    found: set[date] = set()
    for match in _NUMERIC_DATE.finditer(text):
        parsed = _safe_date(int(match.group(3)), int(match.group(1)), int(match.group(2)))
        if parsed is not None:
            found.add(parsed)
    for match in _ISO_DATE.finditer(text):
        parsed = _safe_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        if parsed is not None:
            found.add(parsed)
    for match in _LONG_DATE.finditer(text):
        month = _MONTHS.get(match.group(1).casefold().rstrip("."))
        if month is None:
            continue
        parsed = _safe_date(int(match.group(3)), month, int(match.group(2)))
        if parsed is not None:
            found.add(parsed)
    for match in _DAY_MONTH.finditer(text):
        month = _MONTHS.get(match.group(2).casefold().rstrip("."))
        if month is None:
            continue
        parsed = _safe_date(int(match.group(3)), month, int(match.group(1)))
        if parsed is not None:
            found.add(parsed)
    for match in _ORDINAL_DAY.finditer(text):
        month = _MONTHS.get(match.group(2).casefold().rstrip("."))
        if month is None:
            continue
        parsed = _safe_date(int(match.group(3)), month, int(match.group(1)))
        if parsed is not None:
            found.add(parsed)
    return found


def _safe_date(year: int, month: int, day: int) -> date | None:
    if month > 12 or day > 31:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None
