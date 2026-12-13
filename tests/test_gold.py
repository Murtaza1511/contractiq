import json
from pathlib import Path

import pytest

from contractiq.gold.integrity import load_checksums, verify_checksums
from contractiq.gold.load import gold_document_from_row, load_master_clauses, load_squad_json
from contractiq.gold.manifest import DEV_SPLIT_SEED, build_split
from contractiq.identity import normalize_contract_id
from contractiq.validation.evidence import collapse_whitespace

ROOT = Path(__file__).resolve().parents[1]


def _norm(text: str) -> str:
    collapsed, _ = collapse_whitespace(text)
    return collapsed


def test_checksums_match_the_downloaded_files(cuad_root: Path, manifest_dir: Path) -> None:
    problems = verify_checksums(cuad_root, load_checksums(manifest_dir / "dataset_checksums.json"))
    assert problems == []


def test_contract_ids_join_csv_to_both_json_splits(cuad_root: Path) -> None:
    csv_docs = {doc.contract_id: doc for doc in load_master_clauses(cuad_root / "master_clauses.csv")}
    train = load_squad_json(cuad_root / "train_separate_questions.json", source_kind="train_json")
    test = load_squad_json(cuad_root / "test.json", source_kind="test_json")
    assert len(csv_docs) == 510
    assert len(train) == 408
    assert len(test) == 102
    train_ids = {doc.contract_id for doc in train}
    test_ids = {doc.contract_id for doc in test}
    assert train_ids.isdisjoint(test_ids)
    assert train_ids | test_ids == set(csv_docs)
    odd_name = "KALLOINC_11_03_2011-EX-10.1-STRATEGIC ALLIANCE AGREEMENT.PDF'"
    assert normalize_contract_id(odd_name) in csv_docs or any(
        doc.source_name.endswith("'") or "&" in doc.source_name for doc in csv_docs.values()
    )


def test_empty_clauses_multiple_answers_and_presence_consistency(cuad_root: Path) -> None:
    csv_docs = {doc.contract_id: doc for doc in load_master_clauses(cuad_root / "master_clauses.csv")}
    test = load_squad_json(cuad_root / "test.json", source_kind="test_json")
    train = load_squad_json(cuad_root / "train_separate_questions.json", source_kind="train_json")

    empty = next(doc for doc in csv_docs.values() if not doc.fields["Source Code Escrow"].spans)
    assert empty.fields["Source Code Escrow"].answer == "No"

    parties = [doc for doc in test if len(doc.fields["Parties"].spans) > 1]
    assert len(parties) == 101
    assert all(not doc.fields["Price Restrictions"].spans for doc in test)

    omitted = sum(
        "<omitted>" in span.text
        for doc in csv_docs.values()
        for field in doc.fields.values()
        for span in field.spans
    )
    assert omitted > 0

    for doc in (*test, *train):
        csv_doc = csv_docs[doc.contract_id]
        for field_id, gold in doc.fields.items():
            assert bool(gold.spans) == bool(csv_doc.fields[field_id].spans)
        json_name = {_norm(span.text) for span in doc.fields["Document Name"].spans}
        csv_name = {_norm(span.text) for span in csv_doc.fields["Document Name"].spans}
        # Span order differs between the CSV and the JSON. The texts match as a set.
        assert json_name == csv_name


def test_missing_clause_column_is_rejected() -> None:
    from contractiq.catalog.fields import load_catalog

    ids = [spec.field_id for spec in load_catalog().fields]
    row: dict[str, str | None] = {"Filename": "Example Agreement.pdf"}
    fieldnames = ["Filename"]
    for field_id in ids:
        if field_id == "Parties":
            continue
        row[field_id] = "[]"
        row[f"{field_id}-Answer"] = ""
        fieldnames.extend([field_id, f"{field_id}-Answer"])
    with pytest.raises(ValueError, match="Parties"):
        gold_document_from_row(row, fieldnames, row_number=2, catalog_ids=ids)


def test_dev_manifest_is_82_and_sealed_from_test(cuad_root: Path, manifest_dir: Path) -> None:
    manifest = json.loads((manifest_dir / "dev_split.json").read_text(encoding="utf-8"))
    train = load_squad_json(cuad_root / "train_separate_questions.json", source_kind="train_json")
    test = load_squad_json(cuad_root / "test.json", source_kind="test_json")
    assignment = build_split([doc.contract_id for doc in train])
    assert manifest["seed"] == DEV_SPLIT_SEED == assignment.seed
    assert [item["contract_id"] for item in manifest["dev"]] == list(assignment.dev)
    assert [item["contract_id"] for item in manifest["dev_train"]] == list(assignment.dev_train)
    assert len(manifest["dev"]) == 82
    assert len(manifest["dev_train"]) == 326
    dev_ids = {item["contract_id"] for item in manifest["dev"]}
    rest_ids = {item["contract_id"] for item in manifest["dev_train"]}
    test_ids = {doc.contract_id for doc in test}
    assert dev_ids.isdisjoint(rest_ids)
    assert dev_ids.isdisjoint(test_ids)
    assert rest_ids.isdisjoint(test_ids)
    assert dev_ids | rest_ids == {doc.contract_id for doc in train}
    sample = manifest["dev"][0]
    assert sample["train_title"]
    assert sample["csv_filename"].lower().endswith(".pdf")
