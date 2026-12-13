"""Party comparison for evaluation v2.1.

Dates, durations, titles, and quoted defined terms stay on the v2 rules.
The one change is collective-label recognition. v2 deletes a parenthetical
when the text contains "together" or "collectively". v2.1 deletes a
parenthetical only when its complete normalized contents equal one form in
``COLLECTIVE_LABEL_FORMS``. Any other parenthetical stays on the span, and
the comparison does not match by deleting it.

Normalization of a candidate parenthetical:

- Curly double quotes are quote delimiters, as are straight double quotes.
- Case is folded.
- Whitespace, commas, semicolons, colons, and periods separate words. They
  are not words.
- A comma or period at the edge of a quoted role is punctuation, so
  ``"Party,"`` is the role Party.
- A parenthesis, digit, hyphen, apostrophe, or any other character rejects
  the form. The parenthetical is preserved.

The article ``a`` is not a free word. It is accepted only inside the one
documented sequence ``each a "party"``.
"""

from __future__ import annotations

from dataclasses import dataclass

from contractiq.evaluation.normalization import (
    Comparison,
    Equivalence,
    PartySpan,
    _display,
    _legal_names,
    _quoted_defined_terms,
    _trailing_groups,
    compare_values,
)
from contractiq.extraction.normalize import values_match

EVALUATION_VERSION = "v2.1"

_QUOTE_CHARS = {'"', "\u201c", "\u201d"}
_SEPARATORS = set(" \t\n\r,;:.")


@dataclass(frozen=True)
class CollectiveForm:
    """One parenthetical that v2.1 may remove, and why that removal is safe."""

    pattern_id: str
    tokens: tuple[str, ...]
    example: str
    why: str


@dataclass(frozen=True)
class GroupDecision:
    text: str
    disposition: str
    pattern_id: str = ""


COLLECTIVE_LABEL_FORMS: tuple[CollectiveForm, ...] = (
    CollectiveForm(
        pattern_id='collectively',
        tokens=("collectively",),
        example="(collectively)",
        why=(
            "The parenthetical is only the word collectively. It names no entity, "
            "jurisdiction, ownership, or other relationship."
        ),
    ),
    CollectiveForm(
        pattern_id="together",
        tokens=("together",),
        example="(together)",
        why=(
            "The parenthetical is only the word together. Extra words such as "
            '"with its subsidiaries" make a different sequence and stay attached.'
        ),
    ),
    CollectiveForm(
        pattern_id='together the "parties"',
        tokens=("together", "the", '"parties"'),
        example='(together, the "Parties")',
        why=(
            "The sequence is the marker together, the article the, and the quoted "
            "group name Parties. No relationship word remains."
        ),
    ),
    CollectiveForm(
        pattern_id='each a "party"',
        tokens=("each", "a", '"party"'),
        example='(each, a "Party")',
        why=(
            "The sequence is each, the article a, and the quoted role Party. "
            "The article is accepted only in this complete sequence."
        ),
    ),
    CollectiveForm(
        pattern_id='collectively the "parties"',
        tokens=("collectively", "the", '"parties"'),
        example='(collectively the "Parties")',
        why=(
            "The sequence is collectively, the article the, and the quoted group "
            "name Parties. This is the Aura gold label, including its curly quotes."
        ),
    ),
    CollectiveForm(
        pattern_id='together "parties"',
        tokens=("together", '"parties"'),
        example='(together "Parties")',
        why=(
            "The sequence is the marker together and the quoted group name Parties. "
            "This is the Biofrontera gold label. Adding with, its, or subsidiaries "
            "is a different sequence."
        ),
    ),
    CollectiveForm(
        pattern_id='each "party" collectively "parties"',
        tokens=("each", '"party"', "collectively", '"parties"'),
        example='(each "Party," collectively "Parties")',
        why=(
            "The sequence is each, the quoted role Party, collectively, and the "
            "quoted group name Parties. The comma in \"Party,\" is punctuation. "
            "This is the TransMontaigne gold label."
        ),
    ),
    CollectiveForm(
        pattern_id='"party" or collectively as the "parties"',
        tokens=('"party"', "or", "collectively", "as", "the", '"parties"'),
        example='("Party", or collectively as the "Parties")',
        why=(
            "The quoted roles are only Party and Parties. The connectives are "
            "or, collectively, as, and the. This is the PennTex gold label."
        ),
    ),
    CollectiveForm(
        pattern_id='"party" and collectively as the "parties"',
        tokens=('"party"', "and", "collectively", "as", "the", '"parties"'),
        example='("Party" and collectively as the "Parties")',
        why=(
            "The same Party / Parties label as the PennTex form, with and in "
            "place of or. This is the XpresSpa gold label."
        ),
    ),
)

_FORMS_BY_TOKENS = {form.tokens: form for form in COLLECTIVE_LABEL_FORMS}


def match_collective_label(group: str) -> str | None:
    """Return the pattern id when ``group`` is one documented collective label."""
    tokens = _collective_tokens(group)
    if not tokens:
        return None
    form = _FORMS_BY_TOKENS.get(tokens)
    return None if form is None else form.pattern_id


def compare_values_v21(
    field_id: str,
    predicted: str | list[str] | None,
    gold: str | None,
) -> Comparison:
    """v2 comparison, with collective labels limited to the documented forms.

    A list still uses the party path, as it does in v2. Date and duration
    rules are unchanged for string values on those fields.
    """
    if field_id != "Parties" and not isinstance(predicted, list):
        return compare_values(field_id, predicted, gold)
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
    return _compare_parties_v21(predicted, gold, predicted_original, gold_original)


def annotate_parties(
    value: str | list[str] | None,
) -> tuple[tuple[PartySpan, ...], tuple[GroupDecision, ...]]:
    """Parse party spans and record what happened to each parenthetical."""
    if value is None:
        return (), ()
    items = value if isinstance(value, list) else value.split(";")
    spans: list[PartySpan] = []
    decisions: list[GroupDecision] = []
    for item in items:
        if not item.strip():
            continue
        span, groups = _parse_span(item)
        spans.append(span)
        decisions.extend(groups)
    return tuple(spans), tuple(decisions)


def _compare_parties_v21(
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
    predicted_spans, predicted_groups = annotate_parties(predicted)
    gold_spans, gold_groups = annotate_parties(gold)
    groups = (*predicted_groups, *gold_groups)
    if any(span.kind == "uncertain_parenthetical" for span in (*predicted_spans, *gold_spans)):
        preserved = [item.text for item in groups if item.disposition == "preserved"]
        shown = " | ".join(preserved) if preserved else "a parenthetical"
        return Comparison(
            Equivalence.UNCERTAIN,
            "unresolved_parenthetical",
            f"preserved parenthetical {shown}; it is not a documented collective label",
            gold_original,
            predicted_original,
        )
    predicted_names = _legal_names(predicted_spans)
    gold_names = _legal_names(gold_spans)
    patterns = [item.pattern_id for item in groups if item.pattern_id]
    if predicted_names and predicted_names == gold_names:
        if patterns:
            listed = "; ".join(patterns)
            return Comparison(
                Equivalence.NORMALIZED,
                "collective_label",
                f"removed documented collective labels ({listed}); the legal names match",
                gold_original,
                predicted_original,
            )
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


def _parse_span(span: str) -> tuple[PartySpan, tuple[GroupDecision, ...]]:
    full = " ".join(span.strip().split())
    if not full:
        return PartySpan(span, None, (), "empty"), ()
    prefix, groups = _trailing_groups(full)
    if not groups:
        return PartySpan(full, full, (), "no_parenthetical"), ()
    terms: list[str] = []
    decisions: list[GroupDecision] = []
    for group in groups:
        quoted = _quoted_defined_terms(group)
        if quoted is not None:
            terms.extend(quoted)
            decisions.append(GroupDecision(group, "quoted_defined_term"))
            continue
        pattern = match_collective_label(group)
        if pattern is not None:
            decisions.append(GroupDecision(group, "collective_label", pattern))
            continue
        decisions.append(GroupDecision(group, "preserved"))
    if any(item.disposition == "preserved" for item in decisions):
        return PartySpan(full, None, tuple(terms), "uncertain_parenthetical"), tuple(decisions)
    if not prefix:
        return PartySpan(full, None, tuple(terms), "collective_only"), tuple(decisions)
    kind = "quoted_defined_term" if terms else "no_parenthetical"
    return PartySpan(full, prefix, tuple(terms), kind), tuple(decisions)


def _collective_tokens(group: str) -> tuple[str, ...] | None:
    """Tokenize one parenthetical. ``None`` means the form is not a candidate."""
    if len(group) < 2 or not group.startswith("(") or not group.endswith(")"):
        return None
    tokens: list[str] = []
    word: list[str] = []
    quoted: list[str] | None = None

    def flush_word() -> None:
        if word:
            tokens.append("".join(word).casefold())
            word.clear()

    for character in group[1:-1]:
        if quoted is not None:
            if character in _QUOTE_CHARS:
                text = "".join(quoted).strip().casefold().strip(" ,.;:")
                quoted = None
                if not text.isalpha():
                    return None
                tokens.append(f'"{text}"')
            else:
                quoted.append(character)
            continue
        if character in _QUOTE_CHARS:
            flush_word()
            quoted = []
            continue
        if character.isalpha():
            word.append(character)
            continue
        if character in _SEPARATORS:
            flush_word()
            continue
        return None
    if quoted is not None:
        return None
    flush_word()
    return tuple(tokens)
