from contractiq.evaluation.context_recall import context_recall
from contractiq.evaluation.jaccard import jaccard, parties_match


def test_jaccard_follows_the_cuad_normalization() -> None:
    assert jaccard("New York.", "new york") == 1
    assert jaccard("May 8, 2014", "May 8 2014") == 1
    score = jaccard("alpha beta", "alpha gamma")
    assert score == 1 / 3


def test_parties_substring_exception() -> None:
    assert parties_match("Dova", "Dova Pharmaceuticals, Inc.")
    assert not parties_match("Other Co", "Dova Pharmaceuticals, Inc.")


def test_context_recall_counts_spans_that_were_shown() -> None:
    shown = "The parties are Alpha LLC and Beta Inc. Governing law is Ohio."
    result = context_recall(["Alpha LLC", "Gamma Corp"], shown)
    assert result.gold_span_count == 2
    assert result.recalled_count == 1
    assert result.recall == 0.5
    empty = context_recall(["   "], shown)
    assert empty.gold_span_count == 0
    assert empty.recall is None
