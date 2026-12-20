"""Deterministic semantic-support rules. Production verification is not modified."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import study_semantic_support_16_0 as study
from contractiq.catalog.fields import FieldTask


def _outcome(field_id: str, value: str | list[str], quote: str, task: str = FieldTask.NORMALIZED_VALUE.value) -> str:
    return study.classify_field(field_id, value, [quote], task=task).outcome


def test_exact_support_is_literal() -> None:
    decision = study.classify_field(
        "Governing Law",
        "Delaware",
        ["governed by the laws of Delaware."],
        task=FieldTask.NORMALIZED_VALUE.value,
    )
    assert decision.outcome == "exact"
    assert decision.rule_id == "literal_value"


def test_whitespace_and_case_are_normalized_not_semantic() -> None:
    decision = study.classify_field(
        "Governing Law",
        "New York",
        ["governed by the laws of new  york."],
        task=FieldTask.NORMALIZED_VALUE.value,
    )
    assert decision.outcome == "normalized"
    assert decision.rule_id == "whitespace_casefold"


def test_calendar_day_uses_the_production_date_parse() -> None:
    decision = study.classify_field(
        "Effective Date",
        "2020-01-15",
        ["effective as of January 15, 2020."],
        task=FieldTask.NORMALIZED_VALUE.value,
    )
    assert decision.outcome == "normalized"
    assert decision.rule_id == "calendar_day"


def test_thirty_days_is_semantic_and_business_days_conflict() -> None:
    notice = "Notice Period To Terminate Renewal"
    assert _outcome(notice, "30 days", "unless a party gives thirty days notice") == "semantic"
    assert _outcome(notice, "30 calendar days", "thirty business days notice") == "unsupported"
    assert _outcome(notice, "30 days", "thirty business days notice") == "unsupported"
    assert _outcome(notice, "one year", "a term of one month") == "unsupported"
    assert _outcome(notice, "12 months", "one year") == "unsupported"


def test_successive_one_year_phrases_match_and_modals_do_not() -> None:
    renewal = "Renewal Term"
    assert _outcome(renewal, "successive one-year terms", "renews for successive terms of one year") == "semantic"
    assert _outcome(renewal, "shall renew", "may renew for an extra period") == "indeterminate"
    negated = "does not renew for successive terms of one year"
    assert _outcome(renewal, "successive one-year terms", negated) == "indeterminate"


def test_party_quantifiers_are_not_equated() -> None:
    decision = study.classify_field(
        "Parties",
        "either party",
        ["one party may assign this agreement"],
        task=FieldTask.NORMALIZED_VALUE.value,
    )
    assert decision.outcome == "unsupported"
    assert decision.rule_id == "value_not_in_quote"


def test_hedged_money_is_not_exact_support() -> None:
    decision = study.classify_field(
        "Document Name",
        "$1 million",
        ["liability is up to $1 million"],
        task=FieldTask.NORMALIZED_VALUE.value,
    )
    assert decision.outcome == "indeterminate"
    assert decision.rule_id == "hedged_amount"


def test_a_discussed_right_is_not_clause_support() -> None:
    decision = study.classify_field(
        "License Grant",
        "yes",
        ["The parties may discuss whether to grant a license in the future."],
        task=FieldTask.CLAUSE_PRESENCE.value,
    )
    assert decision.outcome == "indeterminate"
    assert decision.rule_id == "clause_presence_no_entailment"


def test_signature_block_date_is_indeterminate() -> None:
    quote = "IN WITNESS WHEREOF, the parties have executed this agreement.\nBy: Jane Doe\nDate: January 15, 2020"
    decision = study.classify_field(
        "Effective Date",
        "2020-01-15",
        [quote],
        task=FieldTask.NORMALIZED_VALUE.value,
    )
    assert decision.outcome == "indeterminate"
    assert decision.rule_id == "signature_date_unscoped"


def test_dated_as_of_is_normalized_support() -> None:
    decision = study.classify_field(
        "Agreement Date",
        "2020-01-15",
        ["This agreement is dated as of January 15, 2020."],
        task=FieldTask.NORMALIZED_VALUE.value,
    )
    assert decision.outcome == "normalized"
    assert decision.rule_id == "calendar_day"


def test_missing_party_is_unsupported() -> None:
    decision = study.classify_field(
        "Parties",
        ["Acme LLC", "Beta Inc."],
        ["between Acme LLC and Gamma Inc."],
        task=FieldTask.NORMALIZED_VALUE.value,
    )
    assert decision.outcome == "unsupported"


def test_classifier_does_not_load_gold_or_a_provider() -> None:
    source = Path(study.__file__).read_text(encoding="utf-8")
    assert "contractiq.gold" not in source
    assert "contractiq.evaluation" not in source
    assert "openrouter" not in source
    modules = {getattr(value, "__module__", "") for value in vars(study).values()}
    assert not any(name.startswith("contractiq.gold") or name.startswith("contractiq.evaluation") for name in modules)
    assert not any("openrouter" in name for name in modules)
