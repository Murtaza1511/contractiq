"""CUAD span overlap, following the authors' evaluate.py rule."""

_PUNCTUATION = (".", ",", ";", ":")


def _words(text: str) -> set[str]:
    cleaned = text
    for token in _PUNCTUATION:
        cleaned = cleaned.replace(token, "")
    cleaned = cleaned.lower().replace("/", " ")
    return set(cleaned.split(" "))


def jaccard(left: str, right: str) -> float:
    left_words = _words(left)
    right_words = _words(right)
    union = left_words | right_words
    if not union:
        return 0.0
    return len(left_words & right_words) / len(union)


def parties_match(gold: str, prediction: str, *, threshold: float = 0.5) -> bool:
    """Parties also match when the gold string is a substring of the prediction."""
    return jaccard(gold, prediction) >= threshold or gold in prediction
