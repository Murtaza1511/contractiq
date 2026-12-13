"""Freeze the 82-contract development split.

The manifest stores ids and source names only. It does not copy annotations.
Regenerating it must reproduce data/manifests/dev_split.json exactly, apart
from nothing: the file is canonical once written, and tests compare a fresh
build to the committed file.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contractiq.gold.integrity import sha256_file
from contractiq.gold.load import load_master_clauses, load_squad_json
from contractiq.gold.manifest import DEV_SPLIT_SEED, DEV_SPLIT_SIZE, build_split

RAW = ROOT / "data" / "raw" / "cuad"
OUTPUT = ROOT / "data" / "manifests" / "dev_split.json"


def _entry(contract_id: str, titles: dict[str, str], filenames: dict[str, str]) -> dict[str, str]:
    return {
        "contract_id": contract_id,
        "train_title": titles[contract_id],
        "csv_filename": filenames[contract_id],
    }


def build_payload() -> dict[str, object]:
    csv_docs = load_master_clauses(RAW / "master_clauses.csv")
    train_docs = load_squad_json(RAW / "train_separate_questions.json", source_kind="train_json")
    test_docs = load_squad_json(RAW / "test.json", source_kind="test_json")
    filenames = {document.contract_id: document.source_name for document in csv_docs}
    titles = {document.contract_id: document.source_name for document in train_docs}
    test_ids = {document.contract_id for document in test_docs}
    missing = [contract_id for contract_id in titles if contract_id not in filenames]
    if missing:
        raise SystemExit(f"{len(missing)} training titles did not join to the CSV")
    leaked = sorted(set(titles) & test_ids)
    if leaked:
        raise SystemExit(f"training ids overlap the test set: {leaked[:5]}")
    assignment = build_split(list(titles))
    if set(assignment.dev) & test_ids or set(assignment.dev_train) & test_ids:
        raise SystemExit("development split overlaps the sealed test set")
    if len(assignment.dev) != 82 or len(assignment.dev_train) != 326:
        raise SystemExit("split sizes are not 82 and 326")
    hashed = {
        name: sha256_file(RAW / name)
        for name in (
            "master_clauses.csv",
            "train_separate_questions.json",
            "test.json",
            "CUADv1.json",
        )
    }
    return {
        "dataset_version": "cuad-v1",
        "algorithm": "sha256-rank",
        "algorithm_detail": (
            "Sort the 408 official training contract ids by "
            'SHA-256 hex of "{seed}:{contract_id}", then by the id. '
            "The first 82 are dev. The remaining 326 are dev_train."
        ),
        "seed": DEV_SPLIT_SEED,
        "dev_size": DEV_SPLIT_SIZE,
        "dataset_sha256": hashed,
        "dev": [_entry(contract_id, titles, filenames) for contract_id in assignment.dev],
        "dev_train": [_entry(contract_id, titles, filenames) for contract_id in assignment.dev_train],
        "test_contract_count": len(test_ids),
        "overlap_with_test": 0,
    }


def main() -> None:
    payload = build_payload()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, indent=2) + "\n"
    OUTPUT.write_text(encoded, encoding="utf-8")
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    print(f"wrote {OUTPUT}")
    print(f"dev {len(payload['dev'])} dev_train {len(payload['dev_train'])} sha256 {digest}")


if __name__ == "__main__":
    main()
