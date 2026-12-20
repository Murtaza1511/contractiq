"""Adversarial checks for the v2.1 collective-label rule.

v2 behavior stays covered by the existing evaluation tests. These tests call
the v2.1 comparison only.
"""

import hashlib
import json
from pathlib import Path

import pytest

from contractiq.evaluation.normalization import Equivalence, compare_values
from contractiq.evaluation.normalization_v21 import (
    COLLECTIVE_LABEL_FORMS,
    EVALUATION_VERSION,
    compare_values_v21,
    match_collective_label,
)

ROOT = Path(__file__).resolve().parents[1]

HISTORICAL_SHA1 = {
    "experiments/model_comparison/model_comparison.csv": "0e7c48880920f5140bcec5c27e03b16c6f8312d7",
    "experiments/model_comparison/field_metrics.csv": "5508f34210cc6666ebcd55ca2eee2ca49ccc4d91",
    "experiments/model_comparison/failures.csv": "fff18c4dc196d1748dbc3ea8484b7e279812b268",
    "experiments/model_comparison/report.json": "18d2ce627a23a63d8d2bfec8a71dd4fed8a10eb3",
    "experiments/model_comparison/v2/report.json": "f580b4e270c02b72be1112055b6e49c8da95f995",
    "experiments/model_comparison/v2/classification_changes.csv": "d346df596cf7e14d0abe63785b17ff1dc6f8fea2",
    "experiments/model_comparison/v2/field_metrics.csv": "d2b18f1c66cd079ca54740ead7a2880ed64c5fca",
    "experiments/model_comparison/v2/uncertain.csv": "73cd6aac4e7dc02bb6e2dced2845c8969935f5bc",
    "experiments/model_comparison/prior_attempts/20261212T142236Z-ebb243fd/failures.csv": "926d73ed30dc25cb188c2cc379af75e526680fa3",
    "experiments/model_comparison/prior_attempts/20261212T142236Z-ebb243fd/field_metrics.csv": "48acf0aafef533a7c8ba1e35515e2813ae93358b",
    "experiments/model_comparison/prior_attempts/20261212T142236Z-ebb243fd/model_comparison.csv": "9a04e467c1b9a0113731af09ef2d4334d099eb67",
    "experiments/model_comparison/prior_attempts/20261212T142236Z-ebb243fd/report.json": "c4bda09e2be76100c037f8ba6f785a2263330a8f",
}


@pytest.mark.parametrize(
    "annotation",
    [
        "Acme (together with its subsidiaries)",
        "Acme (collectively owned subsidiary)",
        "Acme (Delaware)",
        "Acme (a Delaware corporation)",
        "Acme (together with the \"Parties\")",
        "Acme (collectively, the subsidiaries)",
        "Acme (each party and its subsidiaries)",
        "Acme (as a party to the agreement)",
        "Acme (or collectively owned)",
        "Acme (the parties hereto)",
    ],
)
def test_v21_substantive_parenthetical_does_not_match(annotation: str) -> None:
    compared = compare_values_v21("Parties", "Acme", annotation)
    reverse = compare_values_v21("Parties", annotation, "Acme")
    assert not compared.matches
    assert not reverse.matches
    assert compared.equivalence is Equivalence.UNCERTAIN
    assert compared.rule == "unresolved_parenthetical"


def test_v21_original_defect_stays_a_match_under_v2() -> None:
    """The published v2 rule is unchanged. v2.1 is the correction."""
    assert compare_values("Parties", "Acme", "Acme (together with its subsidiaries)").matches
    assert not compare_values_v21("Parties", "Acme", "Acme (together with its subsidiaries)").matches


@pytest.mark.parametrize(
    ("annotation", "pattern_id"),
    [
        ("Acme (collectively)", "collectively"),
        ("Acme (together)", "together"),
        ('Acme (together, the "Parties")', 'together the "parties"'),
        ('Acme (each, a "Party")', 'each a "party"'),
        ('Acme (collectively the "Parties")', 'collectively the "parties"'),
        ('Acme (together "Parties")', 'together "parties"'),
        ('Acme (each "Party," collectively "Parties")', 'each "party" collectively "parties"'),
        (
            'Acme ("Party", or collectively as the "Parties")',
            '"party" or collectively as the "parties"',
        ),
        (
            'Acme ("Party" and collectively as the "Parties")',
            '"party" and collectively as the "parties"',
        ),
    ],
)
def test_v21_documented_collective_labels_match(annotation: str, pattern_id: str) -> None:
    compared = compare_values_v21("Parties", "Acme", annotation)
    assert compared.matches
    assert compared.rule == "collective_label"
    assert pattern_id in compared.reason
    assert match_collective_label(annotation[annotation.index("(") :]) == pattern_id


def test_v21_punctuation_and_whitespace_variants_use_the_same_pattern() -> None:
    variants = [
        "(  Collectively. )",
        '( together ,  the   " Parties " )',
        "(collectively the \u201cParties\u201d)",
        '( EACH , A "party" )',
    ]
    expected = [
        "collectively",
        'together the "parties"',
        'collectively the "parties"',
        'each a "party"',
    ]
    for group, pattern_id in zip(variants, expected, strict=True):
        assert match_collective_label(group) == pattern_id
        compared = compare_values_v21("Parties", "Acme", f"Acme {group}")
        assert compared.matches
        assert pattern_id in compared.reason


def test_v21_empty_nested_and_malformed_parentheses_stay_attached() -> None:
    assert not compare_values_v21("Parties", "Acme", "Acme ()").matches
    assert not compare_values_v21("Parties", "Acme", "Acme (   )").matches
    nested = compare_values_v21("Parties", "Acme", "Acme (together (with its subsidiaries))")
    assert not nested.matches
    assert nested.equivalence is Equivalence.UNCERTAIN
    malformed = compare_values_v21("Parties", "Acme", "Acme (collectively")
    assert not malformed.matches
    extra = compare_values_v21("Parties", "Acme", "Acme (collectively))")
    assert not extra.matches


def test_v21_defined_terms_and_party_sets() -> None:
    alias = compare_values_v21("Parties", "Company", 'ABC Corporation ("Company")')
    assert not alias.matches
    legal = compare_values_v21("Parties", "ABC Corporation", 'ABC Corporation ("Company")')
    assert legal.matches
    assert legal.rule == "legal_entity_name"
    both = compare_values_v21(
        "Parties",
        ["XYZ Inc", "ABC Corporation"],
        'ABC Corporation ("Company"); XYZ Inc ("Issuer"); (collectively the "Parties")',
    )
    assert both.matches
    assert both.rule == "collective_label"
    partial = compare_values_v21(
        "Parties",
        ["ABC Corporation"],
        'ABC Corporation ("Company"); XYZ Inc ("Issuer"); (collectively the "Parties")',
    )
    assert not partial.matches
    fragment = compare_values_v21("Parties", "ABC", 'ABC Corporation ("ABC")')
    assert not fragment.matches
    shared = compare_values_v21(
        "Parties",
        'XYZ Inc ("Company")',
        'ABC Corporation ("Company")',
    )
    assert not shared.matches


def test_v21_reuses_v2_outside_party_parentheticals() -> None:
    assert EVALUATION_VERSION == "v2.1"
    date = compare_values_v21("Agreement Date", "2015-04-14", "4/14/15")
    assert date == compare_values("Agreement Date", "2015-04-14", "4/14/15")
    assert date.matches
    leaked = compare_values_v21("Document Name", "2015-04-14", "4/14/15")
    assert leaked == compare_values("Document Name", "2015-04-14", "4/14/15")
    assert not leaked.matches
    months = compare_values_v21("Renewal Term", "12 months", "1 year")
    assert months == compare_values("Renewal Term", "12 months", "1 year")
    assert not months.matches
    business = compare_values_v21("Notice Period To Terminate Renewal", "30 business days", "30 days")
    assert not business.matches
    governing = compare_values_v21("Governing Law", "30 days", "thirty (30) days")
    assert not governing.matches
    assert {form.pattern_id for form in COLLECTIVE_LABEL_FORMS} == {
        "collectively",
        "together",
        'together the "parties"',
        'each a "party"',
        'collectively the "parties"',
        'together "parties"',
        'each "party" collectively "parties"',
        '"party" or collectively as the "parties"',
        '"party" and collectively as the "parties"',
    }


@pytest.mark.skipif(
    not (ROOT / "experiments" / "model_comparison" / "v2_1" / "model_metrics.json").is_file(),
    reason="Local research artefact experiments/model_comparison/v2_1/model_metrics.json is absent. Default CI does not publish experiments/. v2.1 comparison logic tests in this module still run.",
)
def test_v21_stored_pilot_keeps_v2_party_counts() -> None:
    payload = json.loads((ROOT / "experiments" / "model_comparison" / "v2_1" / "model_metrics.json").read_text())
    assert payload["evaluation_version"] == "v2.1"
    assert payload["historical_artifacts"]["unchanged"] is True
    assert payload["historical_artifacts"]["before"] == payload["historical_artifacts"]["after"]
    assert payload["party_matching"]["luna"]["classifications_changed"] == 0
    assert payload["party_matching"]["terra"]["classifications_changed"] == 0
    assert payload["party_matching"]["luna"]["v2"] == {"tp": 8, "fp": 2, "fn": 2}
    assert payload["party_matching"]["luna"]["v2_1"] == {"tp": 8, "fp": 2, "fn": 2}
    assert payload["party_matching"]["terra"]["v2"] == {"tp": 9, "fp": 1, "fn": 1}
    assert payload["party_matching"]["terra"]["v2_1"] == {"tp": 9, "fp": 1, "fn": 1}
    assert payload["models"]["luna"]["v1"]["tp"] == 39
    assert payload["models"]["luna"]["v2_1"]["tp"] == 74
    assert payload["models"]["terra"]["v1"]["tp"] == 41
    assert payload["models"]["terra"]["v2_1"]["tp"] == 75
    for name in ("comparison_report.md", "model_metrics.json", "field_metrics.csv", "classification_changes.csv", "party_matching_audit.csv"):
        text = (ROOT / "experiments" / "model_comparison" / "v2_1" / name).read_text(encoding="utf-8")
        assert "v2.1" in text


@pytest.mark.skipif(
    not all((ROOT / relative).is_file() for relative in HISTORICAL_SHA1),
    reason="Local historical evaluation artefacts under experiments/model_comparison/ are absent. Default CI does not publish experiments/. Frozen hashes are checked only when those files are present.",
)
def test_v1_and_v2_artifact_hashes_are_unchanged() -> None:
    for relative, digest in HISTORICAL_SHA1.items():
        payload = (ROOT / relative).read_bytes()
        assert hashlib.sha1(payload).hexdigest() == digest
