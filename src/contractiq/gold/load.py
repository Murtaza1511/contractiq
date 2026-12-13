"""Load CUAD CSV and SQuAD JSON without editing either file."""

import ast
import csv
import json
from pathlib import Path

from contractiq.catalog.fields import load_catalog
from contractiq.gold.records import GoldDocument, GoldField, GoldSpan
from contractiq.identity import normalize_contract_id

_ANSWER_SUFFIXES = ("-Answer", "- Answer")


def load_master_clauses(path: Path) -> list[GoldDocument]:
    """Parse master_clauses.csv. Clause cells are Python literals, not JSON."""
    catalog_ids = [spec.field_id for spec in load_catalog().fields]
    documents: list[GoldDocument] = []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path} has no header")
        fieldnames = list(reader.fieldnames)
        if fieldnames[0] != "Filename":
            raise ValueError("master_clauses.csv must start with Filename")
        for row_number, row in enumerate(reader, start=2):
            documents.append(
                gold_document_from_row(row, fieldnames, row_number=row_number, catalog_ids=catalog_ids)
            )
    if len(documents) != 510:
        raise ValueError(f"expected 510 CSV contracts, found {len(documents)}")
    ids = [document.contract_id for document in documents]
    if len(set(ids)) != len(ids):
        raise ValueError("normalized CSV contract ids are not unique")
    return documents


def gold_document_from_row(
    row: dict[str, str | None],
    fieldnames: list[str],
    *,
    row_number: int,
    catalog_ids: list[str],
) -> GoldDocument:
    filename = row["Filename"] or ""
    fields: dict[str, GoldField] = {}
    for field_id in catalog_ids:
        clause_raw = row.get(field_id)
        if clause_raw is None:
            raise ValueError(f"row {row_number} is missing clause column {field_id!r}")
        answer_key = _answer_key(fieldnames, field_id)
        answer_raw = (row.get(answer_key) or "").strip()
        fields[field_id] = GoldField(
            field_id=field_id,
            spans=[GoldSpan(text=text) for text in _parse_clause_cell(clause_raw, field_id, row_number)],
            answer=answer_raw or None,
        )
    return GoldDocument(
        contract_id=normalize_contract_id(filename),
        source_name=filename,
        source_kind="csv",
        fields=fields,
    )


def load_squad_json(path: Path, *, source_kind: str) -> list[GoldDocument]:
    """Load train_separate_questions.json or test.json."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    contracts = payload["data"]
    merged: dict[str, GoldDocument] = {}
    for contract in contracts:
        title = contract["title"]
        contract_id = normalize_contract_id(title)
        paragraphs = contract["paragraphs"]
        if len(paragraphs) != 1:
            raise ValueError(f"{title} has {len(paragraphs)} paragraphs; expected 1")
        document = merged.get(contract_id)
        if document is None:
            document = GoldDocument(
                contract_id=contract_id,
                source_name=title,
                source_kind=source_kind,
                fields={},
            )
            merged[contract_id] = document
        for qa in paragraphs[0]["qas"]:
            field_id = _field_id_from_qid(qa["id"], title)
            answers = qa.get("answers") or []
            impossible = bool(qa.get("is_impossible"))
            if impossible == bool(answers):
                raise ValueError(f"{qa['id']} disagrees between is_impossible and answers")
            incoming = [
                GoldSpan(text=answer["text"], answer_start=answer.get("answer_start"))
                for answer in answers
            ]
            existing = document.fields.get(field_id)
            if existing is None:
                document.fields[field_id] = GoldField(field_id=field_id, spans=incoming)
            else:
                existing.spans.extend(incoming)
    documents = list(merged.values())
    expected = {"train_json": 408, "test_json": 102}[source_kind]
    if len(documents) != expected:
        raise ValueError(f"{source_kind} has {len(documents)} contracts, expected {expected}")
    return documents


def _answer_key(fieldnames: list[str], field_id: str) -> str:
    for name in fieldnames:
        for suffix in _ANSWER_SUFFIXES:
            if name == f"{field_id}{suffix}":
                return name
    raise ValueError(f"no answer column for {field_id}")


def _parse_clause_cell(raw: str, field_id: str, row_number: int) -> list[str]:
    try:
        value = ast.literal_eval(raw.strip())
    except (SyntaxError, ValueError) as exc:
        raise ValueError(f"row {row_number} {field_id} clause is not a Python literal") from exc
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"row {row_number} {field_id} clause must be a list of strings")
    return value


def _field_id_from_qid(qid: str, title: str) -> str:
    prefix = f"{title}__"
    if not qid.startswith(prefix):
        raise ValueError(f"question id {qid!r} does not start with the contract title")
    rest = qid[len(prefix) :]
    # train_separate_questions.json appends _0, _1, ... for each span.
    head, separator, tail = rest.rpartition("_")
    if separator and tail.isdigit():
        return head
    return rest
