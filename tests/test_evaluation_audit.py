"""Independent checks for evaluation v2. These tests do not call a model.

The collective-parenthetical case documents a defect. It is not a rule to copy.
"""

import csv
import inspect
import json
import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from contractiq.evaluation.normalization import (
    Comparison,
    DateStatus,
    Equivalence,
    calibrated_label,
    compare_values,
    expand_two_digit_year,
    parse_party_span,
    read_date,
    read_duration,
)
from contractiq.schema.models import EvidenceSpan
from contractiq.schema.states import ExistenceStatus, LexicalSupport, SemanticSupport, quote_is_located

ROOT = Path(__file__).resolve().parents[1]
V1_CSV = ROOT / "experiments" / "model_comparison" / "model_comparison.csv"
V2_REPORT = ROOT / "experiments" / "model_comparison" / "v2" / "report.json"
V2_CHANGES = ROOT / "experiments" / "model_comparison" / "v2" / "classification_changes.csv"


def test_audit_date_forms_and_the_documented_year_window() -> None:
    assert read_date("2015-04-14").canonical.isoformat() == "2015-04-14"
    assert read_date("04/14/2015").canonical.isoformat() == "2015-04-14"
    assert read_date("April 14, 2015").canonical == read_date("14th day of April, 2015").canonical
    assert expand_two_digit_year(0) == 2000
    assert expand_two_digit_year(69) == 2069
    assert expand_two_digit_year(70) == 1970
    assert expand_two_digit_year(99) == 1999
    assert read_date("4/14/00").canonical.isoformat() == "2000-04-14"
    assert read_date("4/14/99").canonical.isoformat() == "1999-04-14"
    assert compare_values("Agreement Date", "2015-04-14", "4/14/15").equivalence is Equivalence.NORMALIZED


def test_audit_ambiguous_and_invalid_dates_stay_unresolved() -> None:
    assert read_date("01/02/15").status is DateStatus.AMBIGUOUS
    assert read_date("11/12/18").status is DateStatus.AMBIGUOUS
    assert read_date("11/12/18").canonical is None
    ambiguous = compare_values("Effective Date", "2018-11-12", "11/12/18")
    assert ambiguous.equivalence is Equivalence.UNCERTAIN
    assert not ambiguous.matches
    for text in ("14/04/2015", "02/31/2015", "2015-02-31", "February 29, 2015", "08/[]/2019", "August __, 2019"):
        reading = read_date(text)
        assert reading.status in {DateStatus.INVALID, DateStatus.INCOMPLETE}
        assert reading.canonical is None
    assert not compare_values("Expiration Date", "2015-04-14", "2015-04-15").matches
    assert not compare_values("Agreement Date", "2019-08-01", "08/[]/2019").matches


def test_audit_date_rules_do_not_apply_to_other_fields() -> None:
    leaked = compare_values("Document Name", "2015-04-14", "4/14/15")
    assert leaked.rule == "case_whitespace"
    assert not leaked.matches
    governing = compare_values("Governing Law", "April 14, 2015", "2015-04-14")
    assert not governing.matches
    renewal = compare_values("Renewal Term", "2015-04-14", "4/14/15")
    assert renewal.rule != "canonical_calendar_date"
    assert not renewal.matches


def test_audit_defined_term_is_not_the_legal_name_and_partial_sets_fail() -> None:
    span = parse_party_span('ABC Corporation ("Company")')
    assert span.legal_name == "ABC Corporation"
    assert span.defined_terms == ("Company",)
    assert "Company" != span.legal_name
    alias_only = compare_values("Parties", "Company", 'ABC Corporation ("Company")')
    assert not alias_only.matches
    quoted_alias = compare_values("Parties", '("Company")', 'ABC Corporation ("Company")')
    assert not quoted_alias.matches
    subset = compare_values(
        "Parties",
        ["ABC Corporation"],
        'ABC Corporation ("Company"); XYZ Inc ("Company")',
    )
    assert not subset.matches
    extra = compare_values(
        "Parties",
        ["ABC Corporation", "Company"],
        'ABC Corporation ("Company")',
    )
    assert not extra.matches
    fragment = compare_values("Parties", "ABC", 'ABC Corporation ("ABC")')
    assert not fragment.matches
    both = compare_values(
        "Parties",
        ["XYZ Inc", "ABC Corporation"],
        'ABC Corporation ("Company"); XYZ Inc ("Issuer")',
    )
    assert both.matches
    assert both.rule == "legal_entity_name"


def test_audit_unquoted_parenthetical_stays_attached() -> None:
    assert parse_party_span("ABC Corporation (Delaware)").kind == "uncertain_parenthetical"
    assert parse_party_span("ABC Corporation (the Company)").legal_name is None
    assert not compare_values("Parties", "ABC Corporation", "ABC Corporation (Delaware)").matches


def test_audit_collective_word_currently_drops_a_non_alias_parenthetical() -> None:
    """Defect B1. v2 treats any parenthetical containing "together" as a collective tag.

    `Acme (together with its subsidiaries)` currently matches `Acme`. A later
    version has to reject or mark this uncertain. This test locks the published
    behavior so that change cannot land without a new evaluation version.
    """
    compared = compare_values("Parties", "Acme", "Acme (together with its subsidiaries)")
    assert compared.matches
    assert compared.rule == "legal_entity_name"


def test_audit_duration_equivalence_is_narrow_and_field_scoped() -> None:
    same = compare_values("Renewal Term", "1 year", "one (1) calendar year")
    assert same.matches
    assert same.rule == "canonical_duration"
    assert read_duration("one (1) calendar year").unit == "year"
    assert read_duration("30 business days").unit == "business_day"
    assert read_duration("30 working days").unit == "working_day"
    assert not compare_values("Renewal Term", "12 months", "1 year").matches
    assert not compare_values("Notice Period To Terminate Renewal", "180 days", "6 months").matches
    assert not compare_values("Notice Period To Terminate Renewal", "30 business days", "30 days").matches
    assert not compare_values("Notice Period To Terminate Renewal", "30 business days", "30 working days").matches
    assert not compare_values("Governing Law", "30 days", "thirty (30) days").matches
    assert not compare_values("Document Name", "1 year", "one (1) calendar year").matches
    assert not compare_values("Expiration Date", "1 year", "one year").matches
    conflict = compare_values("Renewal Term", "thirty (31) days", "30 days")
    assert conflict.equivalence is Equivalence.UNCERTAIN


def test_audit_a_year_matches_one_year_and_a_date_list_skips_date_rules() -> None:
    """`a` and `an` count as 1. A list on a date field is compared as parties."""
    counted = compare_values("Renewal Term", "a year", "1 year")
    assert counted.matches
    assert counted.rule == "canonical_duration"
    routed = compare_values("Agreement Date", ["2015-04-14"], "4/14/15")
    assert routed.rule == "legal_entity_name"
    assert not routed.matches
    assert "evidence" not in inspect.signature(compare_values).parameters


def test_audit_one_field_gets_one_label_and_uncertain_is_not_a_true_positive() -> None:
    match = compare_values("Document Name", "Services Agreement", "SERVICES AGREEMENT")
    assert calibrated_label(
        task="normalized_value",
        gold_positive=True,
        gold_answer_missing=False,
        predicted="Services Agreement",
        comparison=match,
    ) == "tp"
    uncertain = compare_values("Agreement Date", "2018-11-12", "11/12/18")
    assert calibrated_label(
        task="normalized_value",
        gold_positive=True,
        gold_answer_missing=False,
        predicted="2018-11-12",
        comparison=uncertain,
    ) == "fp_fn"
    assert calibrated_label(
        task="normalized_value",
        gold_positive=True,
        gold_answer_missing=False,
        predicted=None,
        comparison=None,
    ) == "fn"
    assert calibrated_label(
        task="normalized_value",
        gold_positive=False,
        gold_answer_missing=False,
        predicted=None,
        comparison=None,
    ) == "tn"
    assert calibrated_label(
        task="normalized_value",
        gold_positive=False,
        gold_answer_missing=False,
        predicted="invented",
        comparison=compare_values("Governing Law", "invented", "Delaware"),
    ) == "fp"
    several = compare_values(
        "Parties",
        ["XYZ Inc", "ABC Corporation"],
        'ABC Corporation ("Company"); XYZ Inc ("Issuer")',
    )
    assert calibrated_label(
        task="normalized_value",
        gold_positive=True,
        gold_answer_missing=False,
        predicted=["XYZ Inc", "ABC Corporation"],
        comparison=several,
    ) == "tp"
    assert calibrated_label(
        task="normalized_value",
        gold_positive=True,
        gold_answer_missing=True,
        predicted="anything",
        comparison=several,
    ) == "gold_answer_missing"
    assert "offset" not in Comparison.__dataclass_fields__


def test_audit_ambiguous_evidence_cannot_carry_a_unique_offset() -> None:
    assert quote_is_located(ExistenceStatus.AMBIGUOUS) is False
    assert quote_is_located(ExistenceStatus.EXACT) is True
    with pytest.raises(ValidationError, match="ambiguous match does not select an offset"):
        EvidenceSpan(
            quote="Services Agreement",
            existence=ExistenceStatus.AMBIGUOUS,
            page_number=1,
            page_char_start=0,
            page_char_end=8,
            document_char_start=0,
            document_char_end=8,
            lexical_support=LexicalSupport.NOT_APPLICABLE,
            semantic_support=SemanticSupport.NOT_EVALUATED,
            match_count=2,
        )


@pytest.mark.skipif(
    not V2_REPORT.is_file() or not V1_CSV.is_file() or not V2_CHANGES.is_file(),
    reason="Local research artefacts under experiments/model_comparison/ are absent. Default CI does not publish experiments/. Evaluation logic tests in this module still run.",
)
def test_audit_published_scores_still_reconcile() -> None:
    report = json.loads(V2_REPORT.read_text(encoding="utf-8"))
    assert report["evaluation_version"] == "v2"
    assert report["source_batch"] == "20261212T143617Z-ef8fdf9e"
    v1_rows = {row["experiment"]: row for row in csv.DictReader(V1_CSV.open(encoding="utf-8"))}
    changes = list(csv.DictReader(V2_CHANGES.open(encoding="utf-8")))
    assert len(changes) == report["classification_changes"] == 69
    assert all(row["original_classification"] != row["new_classification"] for row in changes)
    for name, frozen_tp, frozen_fp, frozen_fn in (
        ("luna", 39, 44, 49),
        ("terra", 41, 42, 47),
    ):
        original = report["models"][name]["original"]
        normalized = report["models"][name]["normalized"]
        assert (original["tp"], original["fp"], original["fn"]) == (frozen_tp, frozen_fp, frozen_fn)
        assert int(v1_rows[name]["micro_tp"]) == frozen_tp
        assert original["micro_f1"] == float(v1_rows[name]["micro_f1"])
        assert original["macro_f1"] == float(v1_rows[name]["macro_f1"])
        for key in (
            "quotes",
            "unique",
            "ambiguous",
            "not_found",
            "occurrence_rate",
            "unique_grounding_rate",
            "ambiguous_rate",
        ):
            assert original["evidence"][key] == normalized["evidence"][key]
        assert original["evidence"]["unique_grounding_rate"] == float(v1_rows[name]["unique_grounding_rate"])
        assert original["evidence"]["occurrence_rate"] == float(v1_rows[name]["evidence_occurrence_rate"])
        assert original["evidence"]["unsupported_value_rate"] == normalized["unsupported_value_rate"]
        assert original["evidence"]["unsupported_value_rate"] == float(v1_rows[name]["unsupported_value_rate"])
        precision = normalized["tp"] / (normalized["tp"] + normalized["fp"])
        recall = normalized["tp"] / (normalized["tp"] + normalized["fn"])
        assert math.isclose(normalized["precision"], precision)
        assert math.isclose(normalized["recall"], recall)
        assert math.isclose(normalized["micro_f1"], 2 * precision * recall / (precision + recall))
        field_f1 = [field["f1"] for field in normalized["field_scores"]]
        assert math.isclose(normalized["macro_f1"], sum(field_f1) / len(field_f1))
        assert len(field_f1) == 13
        labels = {(row["original_classification"], row["new_classification"]) for row in changes if row["model"] == name}
        assert labels == {("fp_fn", "tp")}
    assert all(row["rule"] for row in changes)
