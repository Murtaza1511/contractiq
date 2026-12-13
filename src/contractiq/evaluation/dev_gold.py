"""Development labels for scoring. This module is not imported by extraction.

It refuses the official test JSON and the combined CUADv1 JSON. Rows in
master_clauses.csv whose contract id was not requested are not turned into
gold objects.
"""

import csv
from dataclasses import dataclass
from pathlib import Path

from contractiq.catalog.fields import load_catalog
from contractiq.gold.load import gold_document_from_row, load_squad_json
from contractiq.gold.records import GoldDocument
from contractiq.identity import normalize_contract_id

_ALLOWED_TRAIN = "train_separate_questions.json"
_ALLOWED_CSV = "master_clauses.csv"
_SEALED = {"test.json", "CUADv1.json"}


@dataclass(frozen=True)
class DevelopmentGold:
    contract_id: str
    csv_document: GoldDocument
    train_spans: dict[str, list[str]]


def load_development_gold(
    csv_path: Path,
    train_json_path: Path,
    contract_ids: list[str],
    dev_ids: set[str],
) -> list[DevelopmentGold]:
    if csv_path.name in _SEALED or train_json_path.name in _SEALED:
        raise ValueError(f"sealed file is not an input to development scoring: {train_json_path.name}")
    if csv_path.name != _ALLOWED_CSV:
        raise ValueError(f"development scoring reads {_ALLOWED_CSV}")
    if train_json_path.name != _ALLOWED_TRAIN:
        raise ValueError(f"development scoring reads {_ALLOWED_TRAIN}")
    unknown = [contract_id for contract_id in contract_ids if contract_id not in dev_ids]
    if unknown:
        raise ValueError(f"contract ids are outside the frozen development split: {unknown}")
    wanted = set(contract_ids)
    csv_documents = _csv_for_ids(csv_path, wanted)
    train_documents = {
        document.contract_id: document
        for document in load_squad_json(train_json_path, source_kind="train_json")
        if document.contract_id in wanted
    }
    missing = [contract_id for contract_id in contract_ids if contract_id not in csv_documents]
    if missing:
        raise ValueError(f"development CSV has no row for {missing}")
    missing_train = [contract_id for contract_id in contract_ids if contract_id not in train_documents]
    if missing_train:
        raise ValueError(f"training JSON has no contract for {missing_train}")
    loaded: list[DevelopmentGold] = []
    for contract_id in contract_ids:
        train = train_documents[contract_id]
        spans = {
            field_id: [span.text for span in field.spans]
            for field_id, field in train.fields.items()
        }
        loaded.append(
            DevelopmentGold(
                contract_id=contract_id,
                csv_document=csv_documents[contract_id],
                train_spans=spans,
            )
        )
    return loaded


def _csv_for_ids(path: Path, wanted: set[str]) -> dict[str, GoldDocument]:
    catalog_ids = [spec.field_id for spec in load_catalog().fields]
    found: dict[str, GoldDocument] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path} has no header")
        fieldnames = list(reader.fieldnames)
        for row_number, row in enumerate(reader, start=2):
            contract_id = normalize_contract_id(row.get("Filename") or "")
            if contract_id not in wanted:
                continue
            found[contract_id] = gold_document_from_row(
                row,
                fieldnames,
                row_number=row_number,
                catalog_ids=catalog_ids,
            )
    return found
