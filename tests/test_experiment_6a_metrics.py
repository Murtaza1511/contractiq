"""Party-set measurements for experiment 6A. No model call."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import run_experiment_6a as experiment
from contractiq.extraction.prompt import load_prompt


def test_v2_1_true_positive_is_an_exact_party_set():
    judged = experiment.judge_parties("Acme, Inc.", "Acme, Inc.", "present")
    assert judged["label"] == "tp"
    assert judged["exact_set"] is True
    assert judged["missing_entities"] == []


def test_unresolved_parenthetical_is_not_a_true_positive():
    judged = experiment.judge_parties('Acme (together with its subsidiaries)', "Acme", "present")
    assert judged["label"] == "fp_fn"
    assert judged["exact_set"] is False


def test_false_positive_and_false_negative_both_count_on_a_wrong_value():
    assert experiment.party_counts(["tp", "fp_fn", "fn"]) == {"tp": 1, "fp": 1, "fn": 2, "tn": 0}
    scores = experiment.f1_scores({"tp": 1, "fp": 1, "fn": 2, "tn": 0})
    assert scores["micro_f1"] == scores["macro_f1"]
    assert scores["precision"] == 0.5


@pytest.mark.skipif(
    not experiment.DRAFT.is_file(),
    reason="Local research artefact experiments/prompt_improvement/phase_6/prompt_v002_parties_draft.md is absent. Default CI does not publish experiments/. Party-set measurement tests in this module still run.",
)
def test_party_draft_keeps_the_v001_field_template():
    draft = experiment._load_draft()
    baseline = load_prompt("v001")
    assert draft.user == baseline.user
    assert draft.field == baseline.field
    assert "Do not collapse a multi-party agreement into a single party." in draft.system
    assert "Do not collapse a multi-party agreement into a single party." not in baseline.system


def test_summarize_counts_a_gold_string_as_a_positive_document():
    row = {
        "label": "fn",
        "gold_entity_count": 0,
        "gold_display": "Acme",
        "exact_set": False,
        "partial_set": False,
        "complete_set": False,
        "predicted_party_count": 0,
        "missing_entities": [],
        "extra_entities": [],
        "alias_confusion": False,
        "substantive_parentheticals": 0,
        "abstained": True,
        "quotes": 0,
        "unique": 0,
        "ambiguous": 0,
        "not_found": 0,
        "unsupported": False,
    }
    summary = experiment._summarize([row])
    assert summary["gold_positive_documents"] == 1
    assert summary["documents"] == 1


def test_value_change_treats_a_new_true_positive_as_an_improvement():
    assert experiment._value_change("fn", "tp") == "improved"
    assert experiment._value_change("tp", "fp_fn") == "deteriorated"
    assert experiment._value_change("fp_fn", "fp_fn") == "unchanged"
