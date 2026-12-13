"""Contract identifiers shared by ingestion and the gold loader.

Normalization was checked against CUAD v1: it joined all 408 training titles
and all 102 test titles to the 510 CSV filenames, with no duplicate keys.
"""

import re

_PDF_SUFFIX = ".pdf"


def normalize_contract_id(value: str) -> str:
    """Map a CSV filename or a JSON title onto one stable contract id."""
    text = value.strip().strip("'").strip()
    if text.lower().endswith(_PDF_SUFFIX):
        text = text[: -len(_PDF_SUFFIX)]
    text = text.lower().replace("&", " ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())
