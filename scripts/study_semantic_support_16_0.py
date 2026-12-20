"""Offline semantic-support study for the frozen 82-contract predictions.

Reads one sqlite database and classifies present fields. It does not write
that database, does not call a model, and does not load gold labels.
Production evidence code is imported and not modified.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contractiq.catalog.fields import ACTIVE_FIELD_IDS, FieldTask, load_catalog
from contractiq.extraction.normalize import parse_complete_date, quote_supports_date
from contractiq.extraction.normalize import _dates_in_text
from contractiq.extraction.support import _item_in_quote, _normalized_contains

RULE_VERSION = "16.0"
BATCH_ID = "20261212T153129Z-63e81c63"
BASELINE_DB = ROOT / "data" / "processed" / "dev82" / BATCH_ID / "experiments.sqlite"
MANIFEST = ROOT / "experiments" / "model_comparison" / "82_contracts" / "experiment_manifest.json"
PROMPT_PATH = ROOT / "prompts" / "extraction" / "v001.md"
EXPECTED_PROMPT_SHA1 = "d4383e7256986c65d8e7a6ab9e2406ee1755b113"
EXPECTED_RUNS = {
    "20261212T153129Z-63e81c63-luna": "~openai/gpt-luna-latest",
    "20261212T153129Z-63e81c63-terra": "~openai/gpt-terra-latest",
}
DATE_FIELDS = frozenset({"Agreement Date", "Effective Date", "Expiration Date"})
DURATION_FIELDS = frozenset({"Renewal Term", "Notice Period To Terminate Renewal"})
OUTCOMES = ("exact", "normalized", "semantic", "unsupported", "indeterminate")

_ATOM = re.compile(
    r"\b(?:(business|calendar|banking)\s+)?"
    r"(?:(\d{1,3})|(one|thirty))\s+"
    r"(?:(business|calendar|banking)\s+)?"
    r"(day|days|month|months|year|years)\b",
    re.IGNORECASE,
)
_HEDGE = re.compile(
    r"(up to|not to exceed|no more than|not more than|less than|at most|maximum of|not exceeding|not less than)\s*$",
    re.IGNORECASE,
)
_NEGATION = re.compile(r"\b(not|no)\b", re.IGNORECASE)
_MONEY = re.compile(r"\$|\bmillion\b|\bbillion\b", re.IGNORECASE)
_RENEWAL_FOLDED = (
    "successive one year terms",
    "successive terms of one year",
)
_SIGNATURE = re.compile(
    r"in witness whereof|in witness\b|\[signature\]|/s/|authorized representative|\bby:\s",
    re.IGNORECASE,
)
_DATE_ROLE = {
    "Agreement Date": re.compile(
        r"agreement date|dated as of|dated this|date of this agreement|made as of|entered into as of|as of the date",
        re.IGNORECASE,
    ),
    "Effective Date": re.compile(
        r"effective date|effective as of|becomes effective|become effective|shall be effective",
        re.IGNORECASE,
    ),
    "Expiration Date": re.compile(
        r"expir|end of the term|term shall end|terminate on|termination date",
        re.IGNORECASE,
    ),
}


@dataclass(frozen=True)
class Classification:
    outcome: str
    rule_id: str


@dataclass(frozen=True)
class Atom:
    modifier: str | None
    number: int
    unit: str


def classify_field(field_id: str, value: str | list[str], quotes: list[str], *, task: str) -> Classification:
    """Classify one present value against its cited quotes. Quotes are not rewritten."""
    texts = [quote for quote in quotes if quote.strip()]
    if not texts:
        return Classification("indeterminate", "no_quote")
    items = _items(value)
    if not items:
        return Classification("indeterminate", "empty_value")
    if task == FieldTask.CLAUSE_PRESENCE.value:
        return _clause(items, texts)
    if field_id in DATE_FIELDS and len(items) == 1 and parse_complete_date(items[0]) is not None:
        return _date_field(field_id, items[0], texts)
    parts = [_one_item(field_id, item, texts) for item in items]
    return _combine(parts)


def _items(value: str | list[str]) -> list[str]:
    raw = value if isinstance(value, list) else [value]
    return [item.strip() for item in raw if item.strip()]


def _combine(parts: list[Classification]) -> Classification:
    if any(part.outcome == "unsupported" for part in parts):
        failed = next(part for part in parts if part.outcome == "unsupported")
        return failed
    if any(part.outcome == "indeterminate" for part in parts):
        pending = next(part for part in parts if part.outcome == "indeterminate")
        return pending
    if any(part.outcome == "semantic" for part in parts):
        matched = next(part for part in parts if part.outcome == "semantic")
        return matched
    if any(part.outcome == "normalized" for part in parts):
        matched = next(part for part in parts if part.outcome == "normalized")
        return matched
    return parts[0]


def _clause(items: list[str], quotes: list[str]) -> Classification:
    if len(items) != 1:
        return Classification("indeterminate", "clause_presence_no_entailment")
    token = items[0]
    if token not in {"yes", "no", "Yes", "No"}:
        return Classification("indeterminate", "clause_presence_no_entailment")
    if any(re.search(rf"\b{re.escape(token)}\b", quote) for quote in quotes):
        return Classification("exact", "literal_token")
    if any(re.search(rf"\b{re.escape(token)}\b", quote, re.IGNORECASE) for quote in quotes):
        return Classification("normalized", "token_casefold")
    return Classification("indeterminate", "clause_presence_no_entailment")


def _date_field(field_id: str, value: str, quotes: list[str]) -> Classification:
    target = parse_complete_date(value)
    if target is None:
        return Classification("indeterminate", "no_date_rule")
    hits = [quote for quote in quotes if target in _dates_in_text(quote)]
    if not hits:
        return Classification("unsupported", "calendar_day_absent")
    usable = [quote for quote in hits if _date_quote_is_scoped(field_id, quote)]
    if not usable:
        if any(_signature(quote) for quote in hits):
            return Classification("indeterminate", "signature_date_unscoped")
        return Classification("indeterminate", "multiple_dates")
    if any(value in quote for quote in usable):
        return Classification("exact", "literal_value")
    return Classification("normalized", "calendar_day")


def _date_quote_is_scoped(field_id: str, quote: str) -> bool:
    found = _dates_in_text(quote)
    if len(found) != 1:
        return False
    if _signature(quote) and not _DATE_ROLE[field_id].search(quote):
        return False
    return True


def _signature(quote: str) -> bool:
    return _SIGNATURE.search(quote) is not None


def _one_item(field_id: str, item: str, quotes: list[str]) -> Classification:
    if _money(item) and all(_hedged_amount(quote, item) for quote in quotes if _contains_literal(quote, item) or _normalized_hit(quote, item)):
        if any(_contains_literal(quote, item) or _normalized_hit(quote, item) for quote in quotes):
            return Classification("indeterminate", "hedged_amount")
    if any(_contains_literal(quote, item) for quote in quotes):
        return Classification("exact", "literal_value")
    if any(_item_in_quote(quote, item) for quote in quotes):
        return Classification("normalized", "whitespace_casefold")
    if any(_normalized_contains(quote, item) for quote in quotes):
        return Classification("normalized", "production_transforms")
    if field_id == "Renewal Term":
        renewal = _renewal(item, quotes)
        if renewal is not None:
            return renewal
    if field_id in DURATION_FIELDS:
        duration = _duration(item, quotes)
        if duration is not None:
            return duration
    if field_id in {"Document Name", "Parties", "Governing Law"} or field_id in DATE_FIELDS:
        return Classification("unsupported", "value_not_in_quote")
    return Classification("indeterminate", "no_applicable_rule")


def _contains_literal(quote: str, item: str) -> bool:
    return item in quote


def _normalized_hit(quote: str, item: str) -> bool:
    return _item_in_quote(quote, item) or _normalized_contains(quote, item)


def _money(item: str) -> bool:
    return _MONEY.search(item) is not None


def _hedged_amount(quote: str, item: str) -> bool:
    found = False
    for match in re.finditer(re.escape(item), quote, re.IGNORECASE):
        found = True
        prefix = quote[max(0, match.start() - 40) : match.start()]
        if _HEDGE.search(prefix) is None:
            return False
    return found


def _renewal(item: str, quotes: list[str]) -> Classification | None:
    if _phrase_key(item) is None:
        return None
    if any(_negated_before(quote, "successive") for quote in quotes if _phrase_key(quote)):
        return Classification("indeterminate", "negated_phrase")
    if any(_phrase_key(quote) for quote in quotes):
        return Classification("semantic", "successive_one_year")
    return Classification("unsupported", "renewal_phrase_absent")


def _phrase_key(text: str) -> str | None:
    folded = text.casefold().replace("-", " ")
    folded = " ".join(folded.split())
    if any(phrase in folded for phrase in _RENEWAL_FOLDED):
        return "successive_one_year"
    return None


def _duration(item: str, quotes: list[str]) -> Classification | None:
    value_atoms = _atoms(item)
    if len(value_atoms) != 1:
        return None
    value_atom = value_atoms[0]
    quote_atoms = [atom for quote in quotes for atom in _atoms(quote)]
    if quote_atoms and any(atom != value_atom for atom in quote_atoms):
        return Classification("unsupported", "duration_conflict")
    if not _authorized(value_atom):
        return None
    if not quote_atoms:
        return Classification("unsupported", "duration_absent")
    if any(_hedged_duration(quote) for quote in quotes if _atoms(quote)):
        return Classification("indeterminate", "hedged_duration")
    word = "thirty" if value_atom.number == 30 else "one"
    if any(_negated_before(quote, str(value_atom.number)) or _negated_before(quote, word) for quote in quotes):
        return Classification("indeterminate", "negated_duration")
    if _digit_and_word(item, quotes, value_atom):
        return Classification("semantic", "duration_word_digit")
    return None


def _authorized(atom: Atom) -> bool:
    return atom.modifier is None and ((atom.unit == "day" and atom.number == 30) or (atom.unit == "year" and atom.number == 1))


def _digit_and_word(item: str, quotes: list[str], atom: Atom) -> bool:
    word = "thirty" if atom.number == 30 else "one"
    digit = str(atom.number)
    value_has_word = re.search(rf"\b{word}\b", item, re.IGNORECASE) is not None
    value_has_digit = re.search(rf"\b{digit}\b", item) is not None
    quote_text = "\n".join(quotes)
    quote_has_word = re.search(rf"\b{word}\b", quote_text, re.IGNORECASE) is not None
    quote_has_digit = re.search(rf"\b{digit}\b", quote_text) is not None
    return value_has_word != quote_has_word and value_has_digit != quote_has_digit and (value_has_word or value_has_digit)


def _atoms(text: str) -> list[Atom]:
    found: list[Atom] = []
    for match in _ATOM.finditer(text):
        leading = match.group(1).casefold() if match.group(1) else None
        trailing = match.group(4).casefold() if match.group(4) else None
        if leading and trailing and leading != trailing:
            modifier = f"{leading}/{trailing}"
        else:
            modifier = leading or trailing
        if match.group(2):
            number = int(match.group(2))
        else:
            number = {"one": 1, "thirty": 30}[match.group(3).casefold()]
        unit = match.group(5).casefold().rstrip("s")
        found.append(Atom(modifier, number, unit))
    return found


def _hedged_duration(quote: str) -> bool:
    for match in _ATOM.finditer(quote):
        prefix = quote[max(0, match.start() - 40) : match.start()]
        if _HEDGE.search(prefix):
            return True
    return False


def _negated_before(quote: str, token: str) -> bool:
    for match in re.finditer(rf"\b{re.escape(token)}\b", quote, re.IGNORECASE):
        prefix = quote[max(0, match.start() - 24) : match.start()]
        if _NEGATION.search(prefix):
            return True
    return False


def _sha1(path: Path) -> str:
    digest = hashlib.sha1()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def _connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def load_population(path: Path = BASELINE_DB) -> dict[str, object]:
    """Read the frozen batch. Raises if the file is not that batch."""
    if not path.is_file():
        raise FileNotFoundError(path)
    prompt_sha1 = _sha1(PROMPT_PATH)
    if prompt_sha1 != EXPECTED_PROMPT_SHA1:
        raise RuntimeError("prompt hash mismatch")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("experiment_id") != BATCH_ID or manifest.get("evaluation_version") != "v2.1":
        raise RuntimeError("manifest is not the frozen v2.1 batch")
    catalog = load_catalog()
    tasks = {spec.field_id: spec.task.value for spec in catalog.active_fields}
    if tuple(tasks) != ACTIVE_FIELD_IDS:
        raise RuntimeError("active field set changed")
    connection = _connect(path)
    try:
        run_rows = [dict(row) for row in connection.execute("SELECT * FROM runs ORDER BY run_id")]
        if [row["run_id"] for row in run_rows] != sorted(EXPECTED_RUNS):
            raise RuntimeError("unexpected run ids")
        for row in run_rows:
            if row["requested_model"] != EXPECTED_RUNS[row["run_id"]]:
                raise RuntimeError("requested model does not match the frozen run")
            if row["prompt_version"] != "v001" or row["schema_version"] != "1.0.0":
                raise RuntimeError("prompt or schema version mismatch")
            if row["parser_name"] != "pypdfium2" or row["parser_version"] != "5.15.2":
                raise RuntimeError("parser version mismatch")
            if row["status"] != "finished":
                raise RuntimeError("run is not finished")
            if "prompt_sha1" in row and row["prompt_sha1"] not in {"", None, prompt_sha1}:
                raise RuntimeError("stored prompt hash mismatch")
        documents: dict[str, set[tuple[str, str]]] = {}
        for row in connection.execute("SELECT run_id, document_id, contract_id, status FROM run_documents"):
            documents.setdefault(row["run_id"], set()).add((row["contract_id"], row["document_id"]))
            if row["status"] != "completed" or not row["contract_id"]:
                raise RuntimeError("document row is incomplete")
        if len(documents) != 2 or documents[run_rows[0]["run_id"]] != documents[run_rows[1]["run_id"]]:
            raise RuntimeError("Luna and Terra document identities differ")
        if len(documents[run_rows[0]["run_id"]]) != 82:
            raise RuntimeError("document count is not 82")
        requests = list(
            connection.execute(
                "SELECT run_id, requested_model, actual_model, schema_valid, document_id FROM requests"
            )
        )
        actual = {}
        for row in requests:
            actual.setdefault(row["run_id"], set()).add(row["actual_model"])
            if row["schema_valid"] != 1:
                raise RuntimeError("a request was not schema-valid")
        if any(len(models) != 1 for models in actual.values()):
            raise RuntimeError("a run has more than one actual model")
        present_rows = []
        excluded = Counter()
        stored_existence = Counter()
        stored_lexical = Counter()
        stored_semantic = Counter()
        unique_spans = 0
        span_count = 0
        missing_page = 0
        for row in connection.execute(
            "SELECT run_id, document_id, field_id, state, value_json, evidence_json FROM field_results"
        ):
            if row["state"] != "present":
                excluded[row["state"]] += 1
                continue
            if row["field_id"] not in tasks:
                raise RuntimeError("present field is outside the active set")
            value = json.loads(row["value_json"])
            evidence = json.loads(row["evidence_json"])
            quotes = []
            for span in evidence:
                stored_existence[span.get("existence")] += 1
                stored_lexical[span.get("lexical_support")] += 1
                stored_semantic[span.get("semantic_support")] += 1
                span_count += 1
                if span.get("match_count") == 1 and span.get("existence") in {"exact", "whitespace_normalized", "normalized"}:
                    unique_spans += 1
                if span.get("page_number") is None:
                    missing_page += 1
                quotes.append(span.get("quote") or "")
            label = "luna" if row["run_id"].endswith("-luna") else "terra"
            decision = classify_field(row["field_id"], value, quotes, task=tasks[row["field_id"]])
            present_rows.append(
                {
                    "model": label,
                    "field_id": row["field_id"],
                    "outcome": decision.outcome,
                    "rule_id": decision.rule_id,
                }
            )
    finally:
        connection.close()
    return {
        "present": present_rows,
        "excluded_states": dict(excluded),
        "stored_existence": dict(stored_existence),
        "stored_lexical": dict(stored_lexical),
        "stored_semantic": dict(stored_semantic),
        "unique_spans": unique_spans,
        "span_count": span_count,
        "missing_page": missing_page,
        "prompt_sha1": prompt_sha1,
        "prompt_sha1_column": "prompt_sha1" in run_rows[0],
        "evaluation_version": manifest["evaluation_version"],
        "runs": [
            {
                "run_id": row["run_id"],
                "requested_model": row["requested_model"],
                "actual_model": next(iter(actual[row["run_id"]])),
                "prompt_version": row["prompt_version"],
                "schema_version": row["schema_version"],
                "parser_name": row["parser_name"],
                "parser_version": row["parser_version"],
                "status": row["status"],
                "spent_usd": row["spent_usd"],
                "documents": 82,
            }
            for row in run_rows
        ],
    }


def summarize(population: dict[str, object]) -> dict[str, object]:
    rows = population["present"]
    total = len(rows)
    by_outcome = Counter(row["outcome"] for row in rows)
    by_model: dict[str, Counter] = {}
    by_field: dict[str, dict[str, Counter]] = {}
    by_rule = Counter()
    for row in rows:
        by_model.setdefault(row["model"], Counter())[row["outcome"]] += 1
        by_field.setdefault(row["field_id"], {}).setdefault(row["model"], Counter())[row["outcome"]] += 1
        by_rule[f"{row['outcome']}:{row['rule_id']}"] += 1

    def rates(counter: Counter, denominator: int) -> dict[str, dict[str, int]]:
        return {name: {"count": counter[name], "denominator": denominator} for name in OUTCOMES}

    field_rows = []
    for field_id in ACTIVE_FIELD_IDS:
        models = by_field.get(field_id, {})
        field_rows.append(
            {
                "field_id": field_id,
                "luna": rates(models.get("luna", Counter()), sum(models.get("luna", Counter()).values())),
                "terra": rates(models.get("terra", Counter()), sum(models.get("terra", Counter()).values())),
            }
        )
    return {
        "rule_version": RULE_VERSION,
        "batch_id": BATCH_ID,
        "present_fields": total,
        "outcomes": rates(by_outcome, total),
        "by_model": {model: rates(counter, sum(counter.values())) for model, counter in sorted(by_model.items())},
        "by_field": field_rows,
        "by_rule": dict(sorted(by_rule.items())),
        "stored_existence": population["stored_existence"],
        "stored_lexical": population["stored_lexical"],
        "stored_semantic": population["stored_semantic"],
        "unique_located_spans": {"count": population["unique_spans"], "denominator": population["span_count"]},
        "missing_page_numbers": population["missing_page"],
        "excluded_states": population["excluded_states"],
        "runs": population["runs"],
        "prompt_sha1": population["prompt_sha1"],
        "prompt_sha1_stored_on_run": population["prompt_sha1_column"],
        "evaluation_version": population["evaluation_version"],
        "schema_version": "1.0.0",
        "parser": "pypdfium2 5.15.2",
    }


def main() -> None:
    population = load_population()
    print(json.dumps(summarize(population), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
