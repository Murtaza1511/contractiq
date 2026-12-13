"""SQLite experiment log. Document rows and field rows are separate tables."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    requested_model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    parser_name TEXT NOT NULL,
    parser_version TEXT NOT NULL,
    context_strategy TEXT NOT NULL,
    pilot_budget_usd TEXT NOT NULL,
    dev_budget_usd TEXT NOT NULL,
    status TEXT NOT NULL,
    spent_usd TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    prompt_sha1 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS run_documents (
    run_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    contract_id TEXT,
    status TEXT NOT NULL,
    context_strategy TEXT,
    context_token_estimate INTEGER,
    context_coverage REAL,
    duration_ms INTEGER,
    validation_json TEXT NOT NULL,
    PRIMARY KEY (run_id, document_id)
);
CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    window_index INTEGER NOT NULL,
    repair INTEGER NOT NULL,
    status TEXT NOT NULL,
    error_class TEXT,
    error_detail TEXT,
    requested_model TEXT NOT NULL,
    actual_model TEXT,
    generation_id TEXT,
    provider TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    estimated_usd TEXT,
    reserved_usd TEXT,
    provider_usd TEXT,
    debited_usd TEXT,
    duration_ms INTEGER,
    schema_valid INTEGER,
    context_token_estimate INTEGER,
    context_coverage REAL
);
CREATE TABLE IF NOT EXISTS field_results (
    run_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    field_id TEXT NOT NULL,
    state TEXT NOT NULL,
    value_json TEXT,
    model_confidence REAL,
    failure_detail TEXT,
    evidence_json TEXT NOT NULL,
    PRIMARY KEY (run_id, document_id, field_id)
);
"""

_RUN_COLUMNS = (
    "run_id",
    "requested_model",
    "prompt_version",
    "schema_version",
    "parser_name",
    "parser_version",
    "context_strategy",
    "pilot_budget_usd",
    "dev_budget_usd",
    "status",
    "spent_usd",
    "started_at",
    "finished_at",
)


class ExperimentStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._conn = sqlite3.connect(path, timeout=5.0, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        self._conn.close()

    def create_run(self, row: dict) -> None:
        available = set(self._columns("runs"))
        columns = [name for name in _RUN_COLUMNS if name in available]
        missing = [name for name in columns if name not in row]
        if missing:
            raise KeyError(f"run row is missing {missing}")
        payload = {name: row[name] for name in columns}
        if "prompt_sha1" in available and "prompt_sha1" in row:
            columns.append("prompt_sha1")
            payload["prompt_sha1"] = row["prompt_sha1"]
        names = ", ".join(columns)
        marks = ", ".join(f":{name}" for name in columns)
        with self._transaction():
            self._conn.execute(f"INSERT INTO runs ({names}) VALUES ({marks})", payload)

    def finish_run(self, run_id: str, *, status: str, spent_usd: str, finished_at: str) -> None:
        with self._transaction():
            self._conn.execute(
                "UPDATE runs SET status = ?, spent_usd = ?, finished_at = ? WHERE run_id = ?",
                (status, spent_usd, finished_at, run_id),
            )

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        except Exception:
            try:
                self._conn.rollback()
            except sqlite3.OperationalError:
                pass
            raise
        else:
            self._conn.commit()

    def _columns(self, table: str) -> list[str]:
        if table not in {"runs", "run_documents", "requests", "field_results"}:
            raise ValueError(table)
        return [str(row[1]) for row in self._conn.execute(f"PRAGMA table_info({table})")]

    def save_document(self, row: dict) -> None:
        with self._transaction():
            self._insert_document(row)

    def save_document_result(self, document: dict, fields: list[dict]) -> None:
        """Insert the document and every field, or leave neither committed."""
        with self._transaction():
            self._insert_document(document)
            for row in fields:
                self._insert_field(row)

    def document_status(self, run_id: str, document_id: str) -> str | None:
        row = self._conn.execute(
            "SELECT status FROM run_documents WHERE run_id = ? AND document_id = ?",
            (run_id, document_id),
        ).fetchone()
        if row is None:
            return None
        return str(row["status"])

    def _insert_document(self, row: dict) -> None:
        self._conn.execute(
            """
            INSERT INTO run_documents (
                run_id, document_id, contract_id, status, context_strategy,
                context_token_estimate, context_coverage, duration_ms, validation_json
            ) VALUES (
                :run_id, :document_id, :contract_id, :status, :context_strategy,
                :context_token_estimate, :context_coverage, :duration_ms, :validation_json
            )
            """,
            row,
        )

    def save_request(self, row: dict) -> None:
        with self._transaction():
            self._conn.execute(
            """
            INSERT INTO requests (
                request_id, run_id, document_id, window_index, repair, status, error_class,
                error_detail, requested_model, actual_model, generation_id, provider,
                input_tokens, output_tokens, estimated_usd, reserved_usd, provider_usd,
                debited_usd, duration_ms, schema_valid, context_token_estimate, context_coverage
            ) VALUES (
                :request_id, :run_id, :document_id, :window_index, :repair, :status, :error_class,
                :error_detail, :requested_model, :actual_model, :generation_id, :provider,
                :input_tokens, :output_tokens, :estimated_usd, :reserved_usd, :provider_usd,
                :debited_usd, :duration_ms, :schema_valid, :context_token_estimate, :context_coverage
            )
            """,
            row,
            )

    def save_field(self, row: dict) -> None:
        with self._transaction():
            self._insert_field(row)

    def _insert_field(self, row: dict) -> None:
        self._conn.execute(
            """
            INSERT INTO field_results (
                run_id, document_id, field_id, state, value_json, model_confidence,
                failure_detail, evidence_json
            ) VALUES (
                :run_id, :document_id, :field_id, :state, :value_json, :model_confidence,
                :failure_detail, :evidence_json
            )
            """,
            row,
            )

    def requests_for(self, run_id: str) -> list[sqlite3.Row]:
        return list(self._conn.execute("SELECT * FROM requests WHERE run_id = ?", (run_id,)))

    def fields_for(self, run_id: str) -> list[sqlite3.Row]:
        return list(self._conn.execute("SELECT * FROM field_results WHERE run_id = ?", (run_id,)))

    def run(self, run_id: str) -> sqlite3.Row | None:
        return self._conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()


def dump_model(value: object) -> str:
    return json.dumps(value, default=str)
