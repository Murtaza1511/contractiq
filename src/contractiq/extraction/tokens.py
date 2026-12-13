"""Conservative token estimates.

The OpenRouter aliases do not ship an offline tokenizer in this repository.
`ceil(characters / 3)` is larger than the usual four-characters-per-token
rule, so budget checks reserve more than a typical count. Provider usage
after the call is the measured figure. Estimates are not reported as usage.
"""

import math


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return math.ceil(len(text) / 3)
