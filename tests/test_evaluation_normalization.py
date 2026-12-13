"""Evaluation v2 comparisons. These tests do not call a model or read test labels."""

from datetime import date

from contractiq.evaluation.normalization import (
    DateStatus,
    Equivalence,
    calibrated_label,
    compare_values,
    parse_party_span,
    read_date,
    read_duration,
)


def test_two_digit_us_date_matches_iso_when_the_day_cannot_be_a_month() -> None:
    reading = read_date("4/14/15")
    assert reading.status is DateStatus.RESOLVED
    assert reading.canonical == date(2015, 4, 14)
    assert reading.original == "4/14/15"
    compared = compare_values("Agreement Date", "2015-04-14", "4/14/15")
    assert compared.equivalence is Equivalence.NORMALIZED
    assert compared.rule == "canonical_calendar_date"
    assert compared.gold_original == "4/14/15"
    assert compared.predicted_original == "2015-04-14"


def test_written_and_ordinal_dates_use_the_same_calendar_day() -> None:
    assert read_date("April 14, 2015").canonical == date(2015, 4, 14)
    assert read_date("14 April 2015").canonical == date(2015, 4, 14)
    assert read_date("14th day of April, 2015").canonical == date(2015, 4, 14)
    assert compare_values("Effective Date", "14th day of April, 2015", "2015-04-14").matches


def test_ambiguous_numeric_dates_are_not_equated() -> None:
    reading = read_date("01/02/15")
    assert reading.status is DateStatus.AMBIGUOUS
    assert reading.canonical is None
    compared = compare_values("Agreement Date", "2015-01-02", "01/02/15")
    assert compared.equivalence is Equivalence.UNCERTAIN
    assert not compared.matches


def test_day_month_order_is_not_substituted_for_an_invalid_month() -> None:
    reading = read_date("14/04/2015")
    assert reading.status is DateStatus.INVALID
    compared = compare_values("Agreement Date", "2015-04-14", "14/04/2015")
    assert compared.equivalence is Equivalence.NOT_EQUIVALENT


def test_two_digit_year_window_is_fixed() -> None:
    assert read_date("4/14/69").canonical == date(2069, 4, 14)
    assert read_date("4/14/70").canonical == date(1970, 4, 14)


def test_invalid_and_incomplete_dates_do_not_match() -> None:
    assert read_date("02/31/2015").status is DateStatus.INVALID
    assert read_date("February 29, 2015").status is DateStatus.INVALID
    assert read_date("February 29, 2016").canonical == date(2016, 2, 29)
    assert read_date("08/[]/2019").status is DateStatus.INCOMPLETE
    assert read_date("August __, 2019").status is DateStatus.INCOMPLETE
    assert not compare_values("Agreement Date", "2019-08-01", "08/[]/2019").matches
    assert not compare_values("Expiration Date", "2015-04-14", "2015-04-15").matches


def test_quoted_defined_term_matches_the_legal_name_only() -> None:
    gold = 'ABC Corporation ("the Company")'
    span = parse_party_span(gold)
    assert span.legal_name == "ABC Corporation"
    assert span.defined_terms == ("the Company",)
    assert span.full_span == gold
    compared = compare_values("Parties", ["ABC Corporation"], gold)
    assert compared.equivalence is Equivalence.NORMALIZED
    assert compared.rule == "legal_entity_name"


def test_unquoted_parenthetical_stays_uncertain() -> None:
    assert parse_party_span("ABC Corporation (the Company)").kind == "uncertain_parenthetical"
    assert parse_party_span("ABC Corporation (Delaware)").kind == "uncertain_parenthetical"
    compared = compare_values("Parties", "ABC Corporation", "ABC Corporation (the Company)")
    assert compared.equivalence is Equivalence.UNCERTAIN
    assert not compared.matches


def test_multiple_parties_match_as_a_set_and_ignore_collective_tags() -> None:
    gold = (
        'PennTex North Louisiana Operating, LLC ("Carrier"); '
        'MRD Operating LLC ("Shipper") (collectively the "Parties")'
    )
    compared = compare_values(
        "Parties",
        ["MRD Operating LLC", "PennTex North Louisiana Operating, LLC"],
        gold,
    )
    assert compared.matches
    missing = compare_values("Parties", ["MRD Operating LLC"], gold)
    assert missing.equivalence is Equivalence.NOT_EQUIVALENT


def test_shared_defined_term_does_not_make_different_companies_equal() -> None:
    left = ['ABC Corporation ("Company")']
    right = 'XYZ Inc ("Company")'
    compared = compare_values("Parties", left, right)
    assert compared.equivalence is Equivalence.NOT_EQUIVALENT


def test_repeated_title_can_be_correct_while_evidence_stays_ambiguous() -> None:
    compared = compare_values("Document Name", "Services Agreement", "SERVICES AGREEMENT")
    assert compared.equivalence is Equivalence.EXACT
    label = calibrated_label(
        task="normalized_value",
        gold_positive=True,
        gold_answer_missing=False,
        predicted="Services Agreement",
        comparison=compared,
    )
    assert label == "tp"
    rejected = compare_values(
        "Document Name",
        "Transfer and Servicing Agreement",
        "TRANSFER AND SERVICING AGREEMENT, d",
    )
    assert not rejected.matches


def test_written_durations_match_without_converting_units() -> None:
    assert compare_values("Notice Period To Terminate Renewal", "30 days", "thirty (30) days").matches
    assert compare_values("Notice Period To Terminate Renewal", "thirty days", "30 days").matches
    assert compare_values(
        "Renewal Term",
        "Successive one (1) calendar year",
        "successive 1 year",
    ).matches
    months = compare_values("Renewal Term", "180 days", "6 months")
    assert months.equivalence is Equivalence.NOT_EQUIVALENT
    business = compare_values("Notice Period To Terminate Renewal", "30 business days", "30 days")
    assert business.equivalence is Equivalence.NOT_EQUIVALENT


def test_conflicting_duration_digits_are_uncertain() -> None:
    reading = read_duration("thirty (31) days")
    assert reading.status == "uncertain"
    compared = compare_values("Notice Period To Terminate Renewal", "thirty (31) days", "30 days")
    assert compared.equivalence is Equivalence.UNCERTAIN


def test_perpetual_is_not_rewritten_as_a_number_of_days() -> None:
    compared = compare_values("Expiration Date", "99 years", "perpetual")
    assert not compared.matches
    same = compare_values("Expiration Date", "Perpetual", "perpetual")
    assert same.equivalence is Equivalence.EXACT
