"""Date measurements for experiment 6B. No model call."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import run_experiment_6b as experiment
from contractiq.extraction.prompt import load_prompt


def test_exact_present_date_is_an_explicit_success_and_a_true_positive():
    judged = experiment.judge_date("Agreement Date", "2020-01-02", "2020-01-02", "present", "")
    assert judged["label"] == "tp"
    assert judged["exact"] is True
    assert judged["explicit_success"] is True
    assert judged["matching_inferred"] is False
    assert judged["inferred"] is False


def test_matching_inferred_date_stays_a_true_positive_and_is_not_explicit():
    judged = experiment.judge_date(
        "Effective Date",
        "2020-01-02",
        "2020-01-02",
        "extraction_failed",
        experiment.INFERRED_DETAIL,
    )
    assert judged["label"] == "tp"
    assert judged["explicit_success"] is False
    assert judged["matching_inferred"] is True
    assert judged["inferred"] is True
    assert judged["exact"] is True


def test_normalized_date_is_explicit_when_the_state_is_present():
    judged = experiment.judge_date("Agreement Date", "Jan. 2, 2020", "2020-01-02", "present", "")
    assert judged["label"] == "tp"
    assert judged["normalized"] is True
    assert judged["exact"] is False
    assert judged["explicit_success"] is True


def test_ambiguous_numeric_dates_do_not_match():
    judged = experiment.judge_date("Effective Date", "2/1/21", "1/2/21", "present", "")
    assert judged["label"] == "fp_fn"
    assert judged["explicit_success"] is False
    assert judged["exact"] is False
    assert judged["normalized"] is False
    assert judged["explicit_miss"] is False


def test_absent_prediction_on_a_resolved_gold_date_is_a_false_negative():
    judged = experiment.judge_date("Agreement Date", "2020-01-02", "2020-01-02", "absent", "")
    assert judged["label"] == "fn"
    assert judged["abstained"] is True
    assert judged["explicit_success"] is False
    assert judged["explicit_miss"] is True


def test_summarize_counts_explicit_successes_apart_from_inferred_matches():
    explicit = experiment.judge_date("Agreement Date", "2020-01-02", "2020-01-02", "present", "")
    inferred = experiment.judge_date(
        "Agreement Date",
        "2020-01-02",
        "2020-01-02",
        "extraction_failed",
        experiment.INFERRED_DETAIL,
    )
    for row in (explicit, inferred):
        row.update({"quotes": 1, "unique": 1, "ambiguous": 0, "not_found": 0})
    summary = experiment._summarize([explicit, inferred])
    assert summary["tp"] == 2
    assert summary["explicit_successes"] == 1
    assert summary["matching_inferred"] == 1
    assert summary["inferred"] == 1
    assert summary["macro_f1"] == summary["micro_f1"]


def test_collapsed_dates_are_not_counted_as_distinguished():
    result = experiment.date_distinction("2020-01-02", "2020-06-01", "2020-01-02", "2020-01-02")
    assert result["gold_dates_distinct"] is True
    assert result["collapsed"] is True
    assert result["distinguished"] is False
    swapped = experiment.date_distinction("2020-01-02", "2020-06-01", "2020-06-01", "2020-01-02")
    assert swapped["swapped"] is True
    assert swapped["distinguished"] is False


@pytest.mark.skipif(
    not experiment.DRAFT.is_file(),
    reason="Local research artefact experiments/prompt_improvement/phase_6/prompt_v003_explicit_dates_draft.md is absent. Default CI does not publish experiments/. Date measurement tests in this module still run.",
)
def test_date_draft_keeps_v001_fields_and_does_not_add_party_rules():
    draft = experiment._load_draft()
    baseline = load_prompt("v001")
    assert draft.user == baseline.user
    assert draft.field == baseline.field
    assert "Do not calculate a date from a duration" in draft.system
    assert "Do not collapse a multi-party agreement into a single party." not in draft.system
    assert "expiration = " not in draft.system.casefold()


def test_inferred_removal_and_added_abstention_are_paired_changes():
    left = experiment.judge_date(
        "Effective Date",
        "2020-01-02",
        "2020-01-02",
        "extraction_failed",
        experiment.INFERRED_DETAIL,
    )
    right = experiment.judge_date("Effective Date", "2020-01-02", None, "absent", "")
    for row in (left, right):
        row.update({"unique": 0, "ambiguous": 0, "not_found": 0})
    paired = experiment._paired([(left, right)])
    assert paired["inferred_removed"] == 1
    assert paired["abstentions_added"] == 1
    assert paired["deteriorated"] == 1
    assert experiment._value_change("fn", "tp") == "improved"
