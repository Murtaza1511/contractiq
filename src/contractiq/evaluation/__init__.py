"""Evaluation helpers. This package may read gold. Extraction code may not."""

from contractiq.evaluation.context_recall import ContextRecall, context_recall
from contractiq.evaluation.jaccard import jaccard, parties_match

__all__ = ["ContextRecall", "context_recall", "jaccard", "parties_match"]
