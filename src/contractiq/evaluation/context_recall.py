"""How much gold wording was inside the text shown to a model.

This is a coverage measurement. It is not field F1, and it does not call a model.
A span counts as recalled when its whitespace-collapsed text occurs inside the
whitespace-collapsed context.
"""

from pydantic import BaseModel

from contractiq.validation.evidence import collapse_whitespace


class ContextRecall(BaseModel):
    gold_span_count: int
    recalled_count: int
    recall: float | None


def context_recall(gold_spans: list[str], shown_text: str) -> ContextRecall:
    considered = [span for span in gold_spans if span.strip()]
    shown, _ = collapse_whitespace(shown_text)
    recalled = 0
    for span in considered:
        collapsed, _ = collapse_whitespace(span)
        if collapsed and collapsed in shown:
            recalled += 1
    recall = recalled / len(considered) if considered else None
    return ContextRecall(
        gold_span_count=len(considered),
        recalled_count=recalled,
        recall=recall,
    )
