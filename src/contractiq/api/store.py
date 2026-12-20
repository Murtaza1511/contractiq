"""Serving SQLite database. Experiment databases are not opened here."""

import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from contractiq.api.errors import ApiError
from contractiq.api.keys import generate_api_key, hash_api_key, hashes_match
from contractiq.api.lease import require_lease
from contractiq.api.lifecycle import assert_transition
from contractiq.config import require_serving_budget
from contractiq.extraction.budget import diagnostic_provider_cost, settle_reservation
from contractiq.extraction.errors import BudgetExhausted

_SCHEMA = """
CREATE TABLE IF NOT EXISTS api_keys (
    key_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL,
    created_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS owned_documents (
    tenant_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (tenant_id, document_id)
);
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    status TEXT NOT NULL,
    error_code TEXT,
    lease_owner TEXT,
    lease_expires_at TEXT,
    provider_dispatched INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS budget_reservations (
    reservation_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs(job_id),
    estimated_usd TEXT NOT NULL,
    reserved_usd TEXT NOT NULL,
    provider_usd TEXT,
    debited_usd TEXT,
    state TEXT NOT NULL,
    note TEXT,
    dispatched INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS provider_responses (
    request_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs(job_id),
    reservation_id TEXT,
    generation_id TEXT,
    actual_model TEXT,
    provider TEXT,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    provider_usd TEXT,
    content TEXT NOT NULL,
    document_sha256 TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS job_results (
    job_id TEXT PRIMARY KEY REFERENCES jobs(job_id),
    prompt_sha1 TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    parser_name TEXT NOT NULL,
    parser_version TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    actual_model TEXT,
    generation_id TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    estimated_usd TEXT,
    provider_usd TEXT,
    debited_usd TEXT,
    fields_json TEXT NOT NULL,
    issues_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_claim ON jobs (status, created_at);
"""


@dataclass(frozen=True)
class Tenant:
    key_id: str
    tenant_id: str


@dataclass(frozen=True)
class OwnedDocument:
    tenant_id: str
    document_id: str
    filename: str
    sha256: str
    byte_size: int
    created_at: str


@dataclass(frozen=True)
class JobRecord:
    job_id: str
    tenant_id: str
    document_id: str
    requested_model: str
    status: str
    error_code: str | None
    lease_owner: str | None
    lease_expires_at: str | None
    provider_dispatched: bool
    created_at: str
    updated_at: str


def serving_cap(pilot: Decimal, development: Decimal, override: Decimal | None) -> Decimal:
    """Serving cap. The pilot and development amounts are not a fallback."""
    del pilot, development
    return require_serving_budget(override)


def _tenant_storage(connection: sqlite3.Connection, tenant_id: str) -> tuple[int, int]:
    row = connection.execute(
        """
        SELECT COUNT(*), COALESCE(SUM(byte_size), 0)
        FROM owned_documents
        WHERE tenant_id = ?
        """,
        (tenant_id,),
    ).fetchone()
    return int(row[0]), int(row[1])


def _migrate(connection: sqlite3.Connection) -> None:
    columns = {str(row["name"]) for row in connection.execute("PRAGMA table_info(provider_responses)")}
    if columns and "document_sha256" not in columns:
        connection.execute(
            "ALTER TABLE provider_responses ADD COLUMN document_sha256 TEXT NOT NULL DEFAULT ''"
        )
    reservation_columns = {str(row["name"]) for row in connection.execute("PRAGMA table_info(budget_reservations)")}
    if reservation_columns and "dispatched" not in reservation_columns:
        connection.execute(
            "ALTER TABLE budget_reservations ADD COLUMN dispatched INTEGER NOT NULL DEFAULT 0"
        )


class ServingStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.executescript(_SCHEMA)
            _migrate(connection)
        finally:
            connection.close()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            try:
                connection.rollback()
            except sqlite3.OperationalError:
                pass
            raise
        finally:
            connection.close()

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
        finally:
            connection.close()

    def ping(self) -> None:
        with self._read() as connection:
            connection.execute("SELECT 1").fetchone()

    def create_key(self, tenant_id: str, label: str, *, now: datetime | None = None) -> tuple[str, str]:
        if not tenant_id.strip() or not label.strip():
            raise ValueError("tenant id and label are required")
        plaintext = generate_api_key()
        key_id = uuid.uuid4().hex
        created = _iso(now)
        with self._tx() as connection:
            connection.execute(
                """
                INSERT INTO api_keys (key_id, tenant_id, key_hash, label, created_at, revoked_at)
                VALUES (?, ?, ?, ?, ?, NULL)
                """,
                (key_id, tenant_id, hash_api_key(plaintext), label, created),
            )
        return key_id, plaintext

    def revoke_key(self, key_id: str, *, now: datetime | None = None) -> None:
        with self._tx() as connection:
            row = connection.execute("SELECT key_id, revoked_at FROM api_keys WHERE key_id = ?", (key_id,)).fetchone()
            if row is None:
                raise ApiError(404, "not_found", "API key was not found.")
            if row["revoked_at"] is not None:
                return
            connection.execute(
                "UPDATE api_keys SET revoked_at = ? WHERE key_id = ?",
                (_iso(now), key_id),
            )

    def authenticate(self, plaintext: str) -> Tenant:
        presented = hash_api_key(plaintext)
        with self._read() as connection:
            row = connection.execute(
                "SELECT key_id, tenant_id, key_hash, revoked_at FROM api_keys WHERE key_hash = ?",
                (presented,),
            ).fetchone()
            try:
                matched = row is not None and hashes_match(str(row["key_hash"]), presented)
            except ValueError:
                matched = False
            if not matched:
                found = None
            else:
                found = (str(row["key_id"]), str(row["tenant_id"]), row["revoked_at"] is not None)
        if found is None:
            raise ApiError(401, "unauthorized", "API key is missing or invalid.")
        key_id, tenant_id, revoked = found
        if revoked:
            raise ApiError(401, "revoked", "API key has been revoked.")
        return Tenant(key_id=key_id, tenant_id=tenant_id)

    def record_document(
        self,
        *,
        tenant_id: str,
        document_id: str,
        filename: str,
        sha256: str,
        byte_size: int,
        now: datetime | None = None,
        max_documents: int | None = None,
        max_stored_bytes: int | None = None,
    ) -> tuple[OwnedDocument, bool]:
        created = _iso(now)
        with self._tx() as connection:
            existing = _owned_row(connection, tenant_id, document_id)
            if existing is not None:
                return _owned(existing), True
            count, total = _tenant_storage(connection, tenant_id)
            if max_documents is not None and count + 1 > max_documents:
                raise ApiError(409, "quota_documents", "The document quota cannot accept another upload.")
            if max_stored_bytes is not None and total + byte_size > max_stored_bytes:
                raise ApiError(409, "quota_storage", "The storage quota cannot accept this upload.")
            connection.execute(
                """
                INSERT INTO owned_documents (
                    tenant_id, document_id, filename, sha256, byte_size, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (tenant_id, document_id, filename, sha256, byte_size, created),
            )
            stored = _owned_row(connection, tenant_id, document_id)
            if stored is None:
                raise ApiError(500, "internal_error", "The request could not be completed.")
            return _owned(stored), False

    def document_for(self, tenant_id: str, document_id: str) -> OwnedDocument | None:
        with self._read() as connection:
            row = _owned_row(connection, tenant_id, document_id)
            if row is None:
                return None
            return _owned(row)

    def list_documents(self, tenant_id: str) -> list[OwnedDocument]:
        with self._read() as connection:
            rows = connection.execute(
                """
                SELECT * FROM owned_documents
                WHERE tenant_id = ?
                ORDER BY created_at DESC, document_id DESC
                """,
                (tenant_id,),
            ).fetchall()
            return [_owned(row) for row in rows]

    def latest_job_for_document(self, tenant_id: str, document_id: str) -> JobRecord | None:
        with self._read() as connection:
            row = connection.execute(
                """
                SELECT * FROM jobs
                WHERE tenant_id = ? AND document_id = ?
                ORDER BY created_at DESC, job_id DESC
                LIMIT 1
                """,
                (tenant_id, document_id),
            ).fetchone()
            if row is None:
                return None
            return _job(row)

    def object_key_for(self, tenant_id: str, document_id: str) -> str | None:
        owned = self.document_for(tenant_id, document_id)
        return None if owned is None else owned.sha256

    def delete_document(self, tenant_id: str, document_id: str, *, actor_id: str, now: datetime | None = None) -> str | None:
        del actor_id, now
        with self._tx() as connection:
            owned = _owned_row(connection, tenant_id, document_id)
            if owned is None:
                return None
            active = connection.execute(
                "SELECT 1 FROM jobs WHERE tenant_id = ? AND document_id = ? LIMIT 1",
                (tenant_id, document_id),
            ).fetchone()
            if active is not None:
                raise ApiError(409, "document_in_use", "The document is still referenced by a job.")
            connection.execute(
                "DELETE FROM owned_documents WHERE tenant_id = ? AND document_id = ?",
                (tenant_id, document_id),
            )
            remaining = connection.execute(
                "SELECT 1 FROM owned_documents WHERE document_id = ? LIMIT 1",
                (document_id,),
            ).fetchone()
            return None if remaining is not None else str(owned["sha256"])

    def create_job(
        self,
        *,
        tenant_id: str,
        document_id: str,
        requested_model: str,
        now: datetime | None = None,
        max_active_jobs: int | None = None,
        max_daily_jobs: int | None = None,
    ) -> JobRecord:
        job_id = uuid.uuid4().hex
        moment = now or datetime.now(UTC)
        created = _iso(moment)
        with self._tx() as connection:
            if max_active_jobs is not None:
                active = connection.execute(
                    """
                    SELECT COUNT(*) FROM jobs
                    WHERE tenant_id = ? AND status IN ('queued', 'reserved', 'running')
                    """,
                    (tenant_id,),
                ).fetchone()[0]
                if int(active) >= max_active_jobs:
                    raise ApiError(409, "quota_jobs", "The active job quota cannot accept another extraction.")
            if max_daily_jobs is not None:
                day_start = moment.astimezone(UTC).date()
                day = day_start.isoformat()
                next_day = (day_start + timedelta(days=1)).isoformat()
                daily = connection.execute(
                    """
                    SELECT COUNT(*) FROM jobs
                    WHERE tenant_id = ? AND created_at >= ? AND created_at < ?
                    """,
                    (tenant_id, day, next_day),
                ).fetchone()[0]
                if int(daily) >= max_daily_jobs:
                    raise ApiError(409, "quota_daily", "The daily extraction quota is exhausted.")
            connection.execute(
                """
                INSERT INTO jobs (
                    job_id, tenant_id, document_id, requested_model, status, error_code,
                    lease_owner, lease_expires_at, provider_dispatched, created_at, updated_at,
                    started_at, finished_at
                ) VALUES (?, ?, ?, ?, 'queued', NULL, NULL, NULL, 0, ?, ?, NULL, NULL)
                """,
                (job_id, tenant_id, document_id, requested_model, created, created),
            )
            row = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return _job(row)

    def job_for(self, tenant_id: str, job_id: str) -> JobRecord | None:
        with self._read() as connection:
            row = connection.execute(
                "SELECT * FROM jobs WHERE job_id = ? AND tenant_id = ?",
                (job_id, tenant_id),
            ).fetchone()
            if row is None:
                return None
            return _job(row)

    def job(self, job_id: str) -> JobRecord | None:
        with self._read() as connection:
            row = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                return None
            return _job(row)

    def result_for(self, tenant_id: str, job_id: str) -> dict | None:
        with self._read() as connection:
            row = connection.execute(
                """
                SELECT job_results.* FROM job_results
                JOIN jobs ON jobs.job_id = job_results.job_id
                WHERE job_results.job_id = ? AND jobs.tenant_id = ? AND jobs.status = 'completed'
                """,
                (job_id, tenant_id),
            ).fetchone()
            if row is None:
                return None
            return dict(row)

    def holds(self) -> Decimal:
        with self._read() as connection:
            return _holds(connection)

    def try_reserve(
        self,
        *,
        job_id: str,
        estimated_usd: Decimal,
        reserved_usd: Decimal,
        cap_usd: Decimal,
        now: datetime | None = None,
        lease_owner: str | None = None,
    ) -> str:
        stamp = _iso(now)
        with self._tx() as connection:
            job = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            _sqlite_lease(job, lease_owner, stamp)
            if str(job["status"]) == "queued":
                assert_transition("queued", "reserved")
            elif str(job["status"]) not in {"reserved", "running"}:
                raise InvalidJobState(str(job["status"]))
            held = _holds(connection)
            if held + reserved_usd > cap_usd:
                raise BudgetExhausted(str(held), str(reserved_usd), str(cap_usd))
            reservation_id = uuid.uuid4().hex
            connection.execute(
                """
                INSERT INTO budget_reservations (
                    reservation_id, job_id, estimated_usd, reserved_usd, provider_usd,
                    debited_usd, state, note, created_at, updated_at
                ) VALUES (?, ?, ?, ?, NULL, NULL, 'reserved', NULL, ?, ?)
                """,
                (reservation_id, job_id, str(estimated_usd), str(reserved_usd), stamp, stamp),
            )
            if str(job["status"]) == "queued":
                connection.execute(
                    """
                    UPDATE jobs
                    SET status = 'reserved', updated_at = ?, started_at = COALESCE(started_at, ?)
                    WHERE job_id = ?
                    """,
                    (stamp, stamp, job_id),
                )
        return reservation_id

    def commit_reservation(
        self,
        reservation_id: str,
        *,
        provider_usd: Decimal | None,
        input_tokens: int | None,
        output_tokens: int | None,
        rejected_before_work: bool,
        cost_malformed: bool = False,
        provider_cost_text: str | None = None,
        now: datetime | None = None,
        lease_owner: str | None = None,
    ) -> tuple[Decimal, Decimal, str]:
        """Return estimated, debited, and the note. Raises if the row is not open."""
        from contractiq.cost import CostEstimate
        from contractiq.extraction.budget import Reservation

        stamp = _iso(now)
        with self._tx() as connection:
            row = connection.execute(
                "SELECT * FROM budget_reservations WHERE reservation_id = ?",
                (reservation_id,),
            ).fetchone()
            if row is None or str(row["state"]) != "reserved":
                raise RuntimeError("budget reservation was already committed or was never opened")
            reserved = Decimal(str(row["reserved_usd"]))
            estimated = Decimal(str(row["estimated_usd"]))
            job = connection.execute(
                "SELECT requested_model, lease_owner, lease_expires_at FROM jobs WHERE job_id = ?",
                (row["job_id"],),
            ).fetchone()
            if job is not None:
                _sqlite_lease(job, lease_owner, stamp)
            model_id = str(job["requested_model"]) if job is not None else ""
            reservation = Reservation(
                estimate=CostEstimate(
                    model_id=model_id,
                    input_tokens=input_tokens or 0,
                    output_tokens=output_tokens or 0,
                    estimated_usd=estimated,
                    pricing_source="serving ledger",
                ),
                reserved_usd=reserved,
                token=reservation_id,
            )
            debited, note = settle_reservation(
                reservation,
                provider_usd=provider_usd,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                rejected_before_work=rejected_before_work,
                cost_malformed=cost_malformed,
            )
            if cost_malformed:
                stored_provider = diagnostic_provider_cost(provider_cost_text) if provider_cost_text is not None else None
            else:
                stored_provider = None if provider_usd is None else str(provider_usd)
            connection.execute(
                """
                UPDATE budget_reservations
                SET state = 'committed', provider_usd = ?, debited_usd = ?, note = ?, updated_at = ?
                WHERE reservation_id = ? AND state = 'reserved'
                """,
                (
                    stored_provider,
                    str(debited),
                    note,
                    stamp,
                    reservation_id,
                ),
            )
        return estimated, debited, note

    def claim_next(self, owner: str, *, now: datetime, lease_seconds: int) -> JobRecord | None:
        stamp = _iso(now)
        expires = _iso(now + timedelta(seconds=lease_seconds))
        with self._tx() as connection:
            row = connection.execute(
                """
                SELECT job_id FROM jobs
                WHERE status = 'queued'
                  AND provider_dispatched = 0
                  AND (lease_expires_at IS NULL OR lease_expires_at < ?)
                ORDER BY created_at
                LIMIT 1
                """,
                (stamp,),
            ).fetchone()
            if row is None:
                return None
            job_id = str(row["job_id"])
            updated = connection.execute(
                """
                UPDATE jobs
                SET lease_owner = ?, lease_expires_at = ?, updated_at = ?
                WHERE job_id = ?
                  AND status = 'queued'
                  AND provider_dispatched = 0
                  AND (lease_expires_at IS NULL OR lease_expires_at < ?)
                """,
                (owner, expires, stamp, job_id, stamp),
            )
            if updated.rowcount != 1:
                return None
            stored = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return _job(stored)

    def mark_dispatched(
        self,
        job_id: str,
        *,
        now: datetime,
        lease_seconds: int,
        lease_owner: str | None = None,
    ) -> None:
        stamp = _iso(now)
        expires = _iso(now + timedelta(seconds=lease_seconds))
        with self._tx() as connection:
            job = connection.execute(
                "SELECT status, lease_owner, lease_expires_at FROM jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            current_owner = None if job["lease_owner"] is None else str(job["lease_owner"])
            if not lease_owner or current_owner != lease_owner:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")
            expires_at = None if job["lease_expires_at"] is None else str(job["lease_expires_at"])
            if expires_at is None or expires_at < stamp:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")
            current = str(job["status"])
            if current != "running":
                assert_transition(current, "running")
            updated = connection.execute(
                """
                UPDATE jobs
                SET status = 'running', provider_dispatched = 1, lease_expires_at = ?, updated_at = ?
                WHERE job_id = ? AND lease_owner = ? AND lease_expires_at >= ?
                """,
                (expires, stamp, job_id, lease_owner, stamp),
            )
            if updated.rowcount != 1:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")
            connection.execute(
                """
                UPDATE budget_reservations
                SET dispatched = 1, updated_at = ?
                WHERE job_id = ? AND state = 'reserved'
                """,
                (stamp, job_id),
            )

    def open_reservation_id(self, job_id: str) -> str | None:
        with self._read() as connection:
            row = connection.execute(
                """
                SELECT reservation_id FROM budget_reservations
                WHERE job_id = ? AND state = 'reserved'
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (job_id,),
            ).fetchone()
            if row is None:
                return None
            return str(row["reservation_id"])

    def save_provider_response(
        self,
        *,
        request_id: str,
        job_id: str,
        reservation_id: str | None,
        generation_id: str | None,
        actual_model: str | None,
        provider: str | None,
        input_tokens: int,
        output_tokens: int,
        provider_usd: Decimal | str | None,
        content: str,
        document_sha256: str = "",
        now: datetime | None = None,
        lease_owner: str | None = None,
    ) -> None:
        stamp = _iso(now)
        with self._tx() as connection:
            job = connection.execute(
                "SELECT job_id, document_id, lease_owner, lease_expires_at FROM jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            _sqlite_lease(job, lease_owner, stamp)
            if document_sha256 and str(job["document_id"]) != document_sha256:
                raise ApiError(409, "reconcile_rejected", "The response is not bound to this document.")
            if reservation_id is not None:
                reservation = connection.execute(
                    "SELECT job_id FROM budget_reservations WHERE reservation_id = ?",
                    (reservation_id,),
                ).fetchone()
                if reservation is None or str(reservation["job_id"]) != job_id:
                    raise ApiError(409, "reconcile_rejected", "The reservation is not bound to this job.")
            connection.execute(
                """
                INSERT INTO provider_responses (
                    request_id, job_id, reservation_id, generation_id, actual_model, provider,
                    input_tokens, output_tokens, provider_usd, content, document_sha256, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request_id,
                    job_id,
                    reservation_id,
                    generation_id,
                    actual_model,
                    provider,
                    input_tokens,
                    output_tokens,
                    _stored_provider_text(provider_usd),
                    content,
                    document_sha256,
                    stamp,
                ),
            )

    def latest_response(self, job_id: str) -> dict | None:
        with self._read() as connection:
            row = connection.execute(
                """
                SELECT * FROM provider_responses
                WHERE job_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (job_id,),
            ).fetchone()
            if row is None:
                return None
            return dict(row)

    def has_provider_response(self, job_id: str) -> bool:
        return self.latest_response(job_id) is not None

    def interrupt_reason(self, job_id: str) -> str:
        with self._read() as connection:
            return _interrupt_reason(connection, job_id)

    def mark_outcome_unknown(
        self,
        job_id: str,
        error_code: str,
        *,
        now: datetime | None = None,
        lease_owner: str | None = None,
    ) -> None:
        stamp = _iso(now)
        with self._tx() as connection:
            job = connection.execute(
                "SELECT status, lease_owner, lease_expires_at FROM jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            _sqlite_lease(job, lease_owner, stamp)
            assert_transition(str(job["status"]), "outcome_unknown")
            updated = connection.execute(
                """
                UPDATE jobs
                SET status = 'outcome_unknown', error_code = ?, lease_owner = NULL, lease_expires_at = NULL,
                    updated_at = ?, finished_at = ?
                WHERE job_id = ? AND (lease_owner IS ? OR lease_owner = ?)
                """,
                (error_code, stamp, stamp, job_id, lease_owner, lease_owner),
            )
            if updated.rowcount != 1:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")
            _hold_or_release_open_reservations(connection, job_id, stamp)

    def fail_job(
        self,
        job_id: str,
        error_code: str,
        *,
        now: datetime | None = None,
        lease_owner: str | None = None,
    ) -> None:
        stamp = _iso(now)
        with self._tx() as connection:
            job = connection.execute(
                "SELECT status, lease_owner, lease_expires_at FROM jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            _sqlite_lease(job, lease_owner, stamp)
            assert_transition(str(job["status"]), "failed")
            updated = connection.execute(
                """
                UPDATE jobs
                SET status = 'failed', error_code = ?, lease_owner = NULL, lease_expires_at = NULL,
                    updated_at = ?, finished_at = ?
                WHERE job_id = ? AND (lease_owner IS ? OR lease_owner = ?)
                """,
                (error_code, stamp, stamp, job_id, lease_owner, lease_owner),
            )
            if updated.rowcount != 1:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")

    def complete_job(
        self,
        job_id: str,
        result: dict,
        *,
        now: datetime | None = None,
        lease_owner: str | None = None,
    ) -> None:
        stamp = _iso(now)
        with self._tx() as connection:
            job = connection.execute(
                "SELECT status, lease_owner, lease_expires_at FROM jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            _sqlite_lease(job, lease_owner, stamp)
            assert_transition(str(job["status"]), "completed")
            if str(result.get("job_id")) != job_id:
                raise ApiError(409, "reconcile_rejected", "The result is not bound to this job.")
            connection.execute(
                """
                INSERT INTO job_results (
                    job_id, prompt_sha1, schema_version, parser_name, parser_version, requested_model,
                    actual_model, generation_id, input_tokens, output_tokens, estimated_usd,
                    provider_usd, debited_usd, fields_json, issues_json
                ) VALUES (
                    :job_id, :prompt_sha1, :schema_version, :parser_name, :parser_version, :requested_model,
                    :actual_model, :generation_id, :input_tokens, :output_tokens, :estimated_usd,
                    :provider_usd, :debited_usd, :fields_json, :issues_json
                )
                """,
                result,
            )
            updated = connection.execute(
                """
                UPDATE jobs
                SET status = 'completed', error_code = NULL, lease_owner = NULL, lease_expires_at = NULL,
                    updated_at = ?, finished_at = ?
                WHERE job_id = ? AND (lease_owner IS ? OR lease_owner = ?)
                """,
                (stamp, stamp, job_id, lease_owner, lease_owner),
            )
            if updated.rowcount != 1:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")

    def renew_lease(self, job_id: str, *, lease_owner: str, now: datetime, lease_seconds: int) -> None:
        stamp = _iso(now)
        expires = _iso(now + timedelta(seconds=lease_seconds))
        with self._tx() as connection:
            job = connection.execute(
                "SELECT lease_owner, lease_expires_at FROM jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            _sqlite_lease(job, lease_owner, stamp)
            updated = connection.execute(
                """
                UPDATE jobs
                SET lease_expires_at = ?, updated_at = ?
                WHERE job_id = ? AND lease_owner = ? AND lease_expires_at >= ?
                """,
                (expires, stamp, job_id, lease_owner, stamp),
            )
            if updated.rowcount != 1:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")

    def recover(self, *, now: datetime) -> list[str]:
        """Expire leases. Uncertain provider calls are not queued again."""
        stamp = _iso(now)
        actions: list[str] = []
        with self._tx() as connection:
            rows = connection.execute(
                """
                SELECT * FROM jobs
                WHERE status IN ('queued', 'reserved', 'running')
                  AND lease_expires_at IS NOT NULL
                  AND lease_expires_at < ?
                """,
                (stamp,),
            ).fetchall()
            for row in rows:
                job_id = str(row["job_id"])
                current = str(row["status"])
                if int(row["provider_dispatched"]):
                    assert_transition(current, "outcome_unknown")
                    reason = _interrupt_reason(connection, job_id)
                    updated = connection.execute(
                        """
                        UPDATE jobs
                        SET status = 'outcome_unknown', error_code = ?, lease_owner = NULL,
                            lease_expires_at = NULL, updated_at = ?, finished_at = ?
                        WHERE job_id = ? AND lease_expires_at IS NOT NULL AND lease_expires_at < ?
                          AND provider_dispatched = 1
                        """,
                        (reason, stamp, stamp, job_id, stamp),
                    )
                    if updated.rowcount != 1:
                        continue
                    _hold_or_release_open_reservations(connection, job_id, stamp)
                    actions.append(f"{job_id} outcome_unknown")
                    continue
                if current == "queued":
                    updated = connection.execute(
                        """
                        UPDATE jobs
                        SET lease_owner = NULL, lease_expires_at = NULL, updated_at = ?
                        WHERE job_id = ? AND status = 'queued'
                          AND lease_expires_at IS NOT NULL AND lease_expires_at < ?
                        """,
                        (stamp, job_id, stamp),
                    )
                    if updated.rowcount != 1:
                        continue
                    actions.append(f"{job_id} lease_cleared")
                    continue
                assert_transition(current, "queued")
                connection.execute(
                    """
                    UPDATE budget_reservations
                    SET state = 'released', debited_usd = '0', note = 'released before dispatch', updated_at = ?
                    WHERE job_id = ? AND state = 'reserved'
                    """,
                    (stamp, job_id),
                )
                updated = connection.execute(
                    """
                    UPDATE jobs
                    SET status = 'queued', lease_owner = NULL, lease_expires_at = NULL,
                        provider_dispatched = 0, updated_at = ?
                    WHERE job_id = ? AND lease_expires_at IS NOT NULL AND lease_expires_at < ?
                      AND provider_dispatched = 0
                    """,
                    (stamp, job_id, stamp),
                )
                if updated.rowcount != 1:
                    continue
                actions.append(f"{job_id} requeued")
        return actions

    def settle_open_reservations(self, job_id: str, *, now: datetime | None = None) -> None:
        """Commit each open reservation from the response bound to that reservation. No model call."""
        stamp = _iso(now)
        with self._tx() as connection:
            responses = list(
                connection.execute(
                    """
                    SELECT * FROM provider_responses
                    WHERE job_id = ?
                    ORDER BY created_at, request_id
                    """,
                    (job_id,),
                )
            )
            rows = list(
                connection.execute(
                    """
                    SELECT * FROM budget_reservations
                    WHERE job_id = ? AND state IN ('reserved', 'uncertain')
                    ORDER BY created_at
                    """,
                    (job_id,),
                )
            )
            if not responses:
                raise ApiError(409, "outcome_unknown", "No stored provider response is available to reconcile.")
            job = connection.execute("SELECT requested_model FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            model_id = str(job["requested_model"]) if job is not None else ""
            from contractiq.cost import CostEstimate
            from contractiq.extraction.budget import Reservation

            for row in rows:
                response = _response_for_reservation(row, rows, responses)
                if response is None:
                    continue
                reserved = Decimal(str(row["reserved_usd"]))
                estimated = Decimal(str(row["estimated_usd"]))
                provider_usd, malformed, diagnostic = _parse_stored_cost(response["provider_usd"])
                reservation = Reservation(
                    estimate=CostEstimate(
                        model_id=model_id,
                        input_tokens=int(response["input_tokens"]),
                        output_tokens=int(response["output_tokens"]),
                        estimated_usd=estimated,
                        pricing_source="serving ledger",
                    ),
                    reserved_usd=reserved,
                    token=str(row["reservation_id"]),
                )
                debited, note = settle_reservation(
                    reservation,
                    provider_usd=provider_usd,
                    input_tokens=int(response["input_tokens"]),
                    output_tokens=int(response["output_tokens"]),
                    rejected_before_work=False,
                    cost_malformed=malformed,
                )
                connection.execute(
                    """
                    UPDATE budget_reservations
                    SET state = 'committed', provider_usd = ?, debited_usd = ?, note = ?, updated_at = ?
                    WHERE reservation_id = ? AND state IN ('reserved', 'uncertain')
                    """,
                    (
                        diagnostic if malformed else (None if provider_usd is None else str(provider_usd)),
                        str(debited),
                        note,
                        stamp,
                        row["reservation_id"],
                    ),
                )

    def open_reservations(self, job_id: str) -> list[dict]:
        with self._read() as connection:
            rows = connection.execute(
                """
                SELECT * FROM budget_reservations
                WHERE job_id = ? AND state IN ('reserved', 'uncertain')
                ORDER BY created_at
                """,
                (job_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def provider_responses(self, job_id: str) -> list[dict]:
        with self._read() as connection:
            rows = connection.execute(
                """
                SELECT * FROM provider_responses
                WHERE job_id = ?
                ORDER BY created_at, request_id
                """,
                (job_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def response_for_open_reservation(self, job_id: str, reservation_id: str) -> dict | None:
        open_rows = self.open_reservations(job_id)
        responses = self.provider_responses(job_id)
        row = next((item for item in open_rows if str(item["reservation_id"]) == reservation_id), None)
        if row is None:
            return None
        return _response_for_reservation(row, open_rows, responses)

    def debited_total(self, job_id: str) -> str | None:
        with self._read() as connection:
            rows = connection.execute(
                """
                SELECT debited_usd FROM budget_reservations
                WHERE job_id = ? AND state = 'committed' AND debited_usd IS NOT NULL
                """,
                (job_id,),
            ).fetchall()
            amounts = [Decimal(str(row["debited_usd"])) for row in rows]
        if not amounts:
            return None
        return str(sum(amounts, Decimal("0")))

    def reservation_states(self, job_id: str) -> list[str]:
        with self._read() as connection:
            rows = connection.execute(
                "SELECT state FROM budget_reservations WHERE job_id = ? ORDER BY created_at",
                (job_id,),
            ).fetchall()
            return [str(row["state"]) for row in rows]


class InvalidJobState(Exception):
    def __init__(self, status: str) -> None:
        super().__init__(status)
        self.status = status


def _iso(moment: datetime | None) -> str:
    current = moment or datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    return current.astimezone(UTC).isoformat()


def _holds(connection: sqlite3.Connection) -> Decimal:
    total = Decimal("0")
    for row in connection.execute("SELECT state, reserved_usd, debited_usd FROM budget_reservations"):
        state = str(row["state"])
        if state == "committed" and row["debited_usd"] is not None:
            total += Decimal(str(row["debited_usd"]))
        elif state in {"reserved", "uncertain"}:
            total += Decimal(str(row["reserved_usd"]))
    return total


def _response_count(connection: sqlite3.Connection, job_id: str) -> int:
    row = connection.execute(
        "SELECT COUNT(*) AS n FROM provider_responses WHERE job_id = ?",
        (job_id,),
    ).fetchone()
    return int(row["n"])


def _sqlite_lease(job: sqlite3.Row, lease_owner: str | None, stamp: str) -> None:
    require_lease(
        current_owner=None if job["lease_owner"] is None else str(job["lease_owner"]),
        expires_at=None if job["lease_expires_at"] is None else str(job["lease_expires_at"]),
        presented_owner=lease_owner,
        now=stamp,
    )


def _hold_or_release_open_reservations(connection: sqlite3.Connection, job_id: str, stamp: str) -> None:
    """A dispatched request stays held. A request that never left this process is released."""
    connection.execute(
        """
        UPDATE budget_reservations
        SET state = 'uncertain', updated_at = ?
        WHERE job_id = ? AND state = 'reserved' AND dispatched = 1
        """,
        (stamp, job_id),
    )
    connection.execute(
        """
        UPDATE budget_reservations
        SET state = 'released', debited_usd = '0', note = 'released before dispatch', updated_at = ?
        WHERE job_id = ? AND state = 'reserved' AND dispatched = 0
        """,
        (stamp, job_id),
    )


def _interrupt_reason(connection: sqlite3.Connection, job_id: str) -> str:
    reservations = list(
        connection.execute(
            """
            SELECT reservation_id, state FROM budget_reservations
            WHERE job_id = ?
            ORDER BY created_at
            """,
            (job_id,),
        )
    )
    open_rows = [row for row in reservations if str(row["state"]) == "reserved"]
    committed = [row for row in reservations if str(row["state"]) == "committed"]
    if committed and open_rows:
        bound = connection.execute(
            "SELECT 1 FROM provider_responses WHERE reservation_id = ?",
            (str(open_rows[-1]["reservation_id"]),),
        ).fetchone()
        if bound is None:
            return "repair_outcome_unconfirmed"
        return "repair_response_not_finalized"
    if _response_count(connection, job_id):
        return "response_not_finalized"
    return "provider_outcome_unconfirmed"


def _stored_provider_text(provider_usd: Decimal | str | None) -> str | None:
    if provider_usd is None:
        return None
    if isinstance(provider_usd, str):
        return diagnostic_provider_cost(provider_usd)
    return str(provider_usd)


def _parse_stored_cost(raw: object) -> tuple[Decimal | None, bool, str | None]:
    if raw is None:
        return None, False, None
    text = str(raw)
    try:
        return Decimal(text), False, text
    except InvalidOperation:
        return None, True, diagnostic_provider_cost(text)


def _response_for_reservation(row: object, open_rows: list, responses: list) -> dict | None:
    reservation_id = str(row["reservation_id"])
    bound = [dict(item) for item in responses if str(item["reservation_id"] or "") == reservation_id]
    if bound:
        return bound[-1]
    if len(open_rows) != 1 or len(responses) != 1:
        return None
    only = dict(responses[0])
    if str(only["reservation_id"] or "") not in {"", reservation_id}:
        return None
    return only


def _owned_row(connection: sqlite3.Connection, tenant_id: str, document_id: str) -> sqlite3.Row | None:
    return connection.execute(
        "SELECT * FROM owned_documents WHERE tenant_id = ? AND document_id = ?",
        (tenant_id, document_id),
    ).fetchone()


def _owned(row: sqlite3.Row) -> OwnedDocument:
    return OwnedDocument(
        tenant_id=str(row["tenant_id"]),
        document_id=str(row["document_id"]),
        filename=str(row["filename"]),
        sha256=str(row["sha256"]),
        byte_size=int(row["byte_size"]),
        created_at=str(row["created_at"]),
    )


def _job(row: sqlite3.Row) -> JobRecord:
    return JobRecord(
        job_id=str(row["job_id"]),
        tenant_id=str(row["tenant_id"]),
        document_id=str(row["document_id"]),
        requested_model=str(row["requested_model"]),
        status=str(row["status"]),
        error_code=None if row["error_code"] is None else str(row["error_code"]),
        lease_owner=None if row["lease_owner"] is None else str(row["lease_owner"]),
        lease_expires_at=None if row["lease_expires_at"] is None else str(row["lease_expires_at"]),
        provider_dispatched=bool(row["provider_dispatched"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )
