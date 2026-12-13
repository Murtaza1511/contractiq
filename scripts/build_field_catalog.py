"""Build the checked-in 41-field catalog from the official CUAD files.

The master CSV decides field ids and whether the stored answer is Yes/No.
category_descriptions.csv supplies the annotator description. The active
set is the approved 13-field list and is not inferred from the files.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contractiq.catalog.fields import ACTIVE_FIELD_IDS

RAW = ROOT / "data" / "raw" / "cuad"
OUTPUT = ROOT / "src" / "contractiq" / "catalog" / "fields.json"


def _clean(value: str, prefix: str) -> str:
    text = value.strip()
    if text.startswith(prefix):
        text = text[len(prefix) :]
    return " ".join(text.split())


def _key(value: str) -> str:
    return "".join(character for character in value.casefold() if character.isalnum())


def main() -> None:
    with (RAW / "master_clauses.csv").open(newline="", encoding="utf-8") as handle:
        header = next(csv.reader(handle))
    field_ids = [name for name in header if name != "Filename" and "Answer" not in name]
    if len(field_ids) != 41:
        raise SystemExit(f"expected 41 clause columns, found {len(field_ids)}")

    descriptions: dict[str, dict[str, str]] = {}
    with (RAW / "category_descriptions.csv").open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            category = _clean(row["Category (incl. context and answer)"], "Category:")
            descriptions[_key(category)] = {
                "description": _clean(row["Description"], "Description:"),
                "answer_format": _clean(row["Answer Format"], "Answer Format:"),
                "group": _clean(row["Group"], "Group:"),
            }

    answers: dict[str, set[str]] = {field_id: set() for field_id in field_ids}
    with (RAW / "master_clauses.csv").open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            for field_id in field_ids:
                answer_key = next(
                    name
                    for name in row
                    if name == f"{field_id}-Answer" or name == f"{field_id}- Answer"
                )
                text = row[answer_key].strip()
                if text:
                    answers[field_id].add(text)

    active = set(ACTIVE_FIELD_IDS)
    fields = []
    for field_id in field_ids:
        meta = descriptions.get(_key(field_id))
        if meta is None:
            raise SystemExit(f"no category description for {field_id}")
        observed = answers[field_id]
        yes_no = observed <= {"Yes", "No"} and bool(observed)
        notes = None
        if field_id == "Warranty Duration":
            notes = (
                "category_descriptions.csv calls the answer a duration. "
                "The master CSV stores Yes/No. The catalog follows the CSV."
            )
        if field_id == "Affiliate License-Licensee" and not meta["answer_format"]:
            notes = "category_descriptions.csv leaves the answer format blank. The CSV stores Yes/No."
        group = meta["group"]
        fields.append(
            {
                "field_id": field_id,
                "task": "clause_presence" if yes_no else "normalized_value",
                "description": meta["description"],
                "answer_format": meta["answer_format"] or ("Yes/No" if yes_no else ""),
                "group": None if group in {"", "-"} else group,
                "active": field_id in active,
                "notes": notes,
            }
        )
    active_ids = {field["field_id"] for field in fields if field["active"]}
    if active_ids != set(ACTIVE_FIELD_IDS):
        raise SystemExit(f"active fields resolved to {sorted(active_ids)}")
    payload = {
        "version": "cuad-v1",
        "attribution": (
            "Field text from CUAD v1 (The Atticus Project), CC BY 4.0. "
            "https://www.atticusprojectai.org/cuad"
        ),
        "fields": fields,
    }
    OUTPUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
