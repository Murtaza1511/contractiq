"""PostgreSQL serving store. Tenant context is transaction-local. SQLite remains the demo default."""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from contractiq.access.models import LEGACY_SERVICE_SCOPES
from contractiq.api.errors import ApiError
from contractiq.api.keys import generate_api_key, hash_api_key, hashes_match
from contractiq.api.lease import require_lease
from contractiq.api.lifecycle import assert_transition
from contractiq.api.store import InvalidJobState, JobRecord, OwnedDocument, Tenant
from contractiq.extraction.budget import diagnostic_provider_cost, settle_reservation
from contractiq.extraction.errors import BudgetExhausted
from contractiq.persistence.pool import PostgresPool


def _iso(moment: datetime | None) -> str:
    current = moment or datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    return current.astimezone(UTC).isoformat()


def _as_datetime(value: object) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    parsed = datetime.fromisoformat(str(value))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _text(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return _as_datetime(value).isoformat()
    return str(value)


class PostgresServingStore:
    def __init__(self, dsn: str, *, role: str = "app", pool: PostgresPool | None = None) -> None:
        if role not in {"app", "worker", "operator"}:
            raise ValueError("role must be app, worker, or operator")
        self.role = role
        self.pool = pool or PostgresPool(dsn)
        self._local = threading.local()

    def close(self) -> None:
        self.pool.close()

    def bind_organization(self, organization_id: str) -> None:
        self._local.organization_id = organization_id

    def current_organization(self) -> str | None:
        return getattr(self._local, "organization_id", None)

    def ping(self) -> None:
        with self.pool.connection() as connection:
            connection.execute("SELECT 1")

    def ensure_organization(self, organization_id: str, *, cap_usd: Decimal, now: datetime | None = None) -> None:
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(organization_id) as connection:
            connection.execute(
                """
                INSERT INTO organizations (id, name, status, created_at, updated_at)
                VALUES (%s, %s, 'active', %s, %s)
                ON CONFLICT (id) DO UPDATE SET status = 'active', updated_at = EXCLUDED.updated_at
                """,
                (organization_id, organization_id, stamp, stamp),
            )
            connection.execute(
                """
                INSERT INTO organization_budgets (organization_id, cap_usd, updated_at)
                VALUES (%s, %s, %s)
                ON CONFLICT (organization_id) DO NOTHING
                """,
                (organization_id, cap_usd, stamp),
            )
        self.bind_organization(organization_id)

    def set_platform_budget(self, cap_usd: Decimal, *, now: datetime | None = None) -> None:
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction() as connection:
            connection.execute(
                """
                INSERT INTO platform_budget (id, cap_usd, updated_at)
                VALUES (1, %s, %s)
                ON CONFLICT (id) DO UPDATE SET cap_usd = EXCLUDED.cap_usd, updated_at = EXCLUDED.updated_at
                """,
                (cap_usd, stamp),
            )

    def set_organization_budget(
        self,
        organization_id: str,
        cap_usd: Decimal,
        *,
        actor_id: str,
        now: datetime | None = None,
    ) -> None:
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(organization_id) as connection:
            connection.execute(
                """
                INSERT INTO organization_budgets (organization_id, cap_usd, updated_at)
                VALUES (%s, %s, %s)
                ON CONFLICT (organization_id) DO UPDATE SET cap_usd = EXCLUDED.cap_usd, updated_at = EXCLUDED.updated_at
                """,
                (organization_id, cap_usd, stamp),
            )
            connection.execute(
                """
                INSERT INTO audit_events (
                    event_id, occurred_at, actor_kind, actor_id, organization_id, action,
                    target_type, target_id, outcome, metadata, prev_hash, event_hash
                ) VALUES (%s, %s, 'operator', %s, %s, 'budget.adjust', 'organization_budget', %s, 'allowed', '{}'::jsonb, %s, %s)
                """,
                (uuid.uuid4().hex, stamp, actor_id, organization_id, organization_id, "0" * 64, uuid.uuid4().hex),
            )

    def suspend_organization(self, organization_id: str, *, now: datetime | None = None) -> None:
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(organization_id) as connection:
            connection.execute(
                "UPDATE organizations SET status = 'suspended', updated_at = %s WHERE id = %s",
                (stamp, organization_id),
            )

    def create_key(self, tenant_id: str, label: str, *, now: datetime | None = None) -> tuple[str, str]:
        if not tenant_id.strip() or not label.strip():
            raise ValueError("tenant id and label are required")
        plaintext = generate_api_key()
        key_id = uuid.uuid4().hex
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(tenant_id) as connection:
            connection.execute(
                """
                INSERT INTO api_credentials (
                    id, organization_id, name, key_hash, status, kind, scopes, created_at
                ) VALUES (%s, %s, %s, %s, 'active', 'legacy_migrated', %s, %s)
                """,
                (key_id, tenant_id, label, hash_api_key(plaintext), list(LEGACY_SERVICE_SCOPES), stamp),
            )
        return key_id, plaintext

    def revoke_key(self, key_id: str, *, now: datetime | None = None) -> None:
        organization_id = self.current_organization()
        if not organization_id and self.role == "operator":
            with self.pool.transaction() as connection:
                found = connection.execute("SELECT lookup_credential_organization(%s) AS organization_id", (key_id,)).fetchone()
            if found is None or found["organization_id"] is None:
                raise ApiError(404, "not_found", "API key was not found.")
            organization_id = str(found["organization_id"])
            self.bind_organization(organization_id)
        if not organization_id:
            raise ApiError(401, "unauthorized", "API key is missing or invalid.")
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(organization_id) as connection:
            row = connection.execute(
                "SELECT id, status FROM api_credentials WHERE id = %s",
                (key_id,),
            ).fetchone()
            if row is None:
                raise ApiError(404, "not_found", "API key was not found.")
            if row["status"] == "revoked":
                return
            connection.execute(
                "UPDATE api_credentials SET status = 'revoked', revoked_at = %s WHERE id = %s",
                (stamp, key_id),
            )

    def authenticate(self, plaintext: str) -> Tenant:
        presented = hash_api_key(plaintext)
        with self.pool.transaction() as connection:
            row = connection.execute("SELECT * FROM resolve_api_credential(%s)", (presented,)).fetchone()
        try:
            matched = row is not None and hashes_match(str(row["key_hash"]), presented)
        except ValueError:
            matched = False
        if not matched or row is None:
            raise ApiError(401, "unauthorized", "API key is missing or invalid.")
        if row["status"] == "revoked" or row["revoked_at"] is not None:
            raise ApiError(401, "revoked", "API key has been revoked.")
        if row["expires_at"] is not None and _as_datetime(row["expires_at"]) <= datetime.now(UTC):
            raise ApiError(401, "expired", "API key has expired.")
        if row["organization_status"] != "active":
            raise ApiError(401, "organization_disabled", "The organization is not active.")
        organization_id = str(row["organization_id"])
        self.bind_organization(organization_id)
        with self.pool.transaction(organization_id) as connection:
            connection.execute(
                "UPDATE api_credentials SET last_used_at = %s WHERE id = %s",
                (datetime.now(UTC), row["credential_id"]),
            )
        return Tenant(key_id=str(row["credential_id"]), tenant_id=organization_id)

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
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(tenant_id) as connection:
            existing = connection.execute(
                "SELECT * FROM owned_documents WHERE organization_id = %s AND document_id = %s",
                (tenant_id, document_id),
            ).fetchone()
            if existing is not None:
                status = str(existing["deletion_status"])
                if status == "pending":
                    raise ApiError(409, "deletion_pending", "The document is being deleted.")
                if status == "deleted":
                    connection.execute(
                        """
                        INSERT INTO blob_objects (organization_id, sha256, byte_size, storage_key, created_at)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (organization_id, sha256) DO NOTHING
                        """,
                        (tenant_id, sha256, byte_size, f"org/{tenant_id}/sha256/{sha256}", stamp),
                    )
                    connection.execute(
                        """
                        UPDATE owned_documents
                        SET filename = %s, byte_size = %s, blob_sha256 = %s, deletion_status = 'active', created_at = %s
                        WHERE organization_id = %s AND document_id = %s
                        """,
                        (filename, byte_size, sha256, stamp, tenant_id, document_id),
                    )
                    stored = connection.execute(
                        "SELECT * FROM owned_documents WHERE organization_id = %s AND document_id = %s",
                        (tenant_id, document_id),
                    ).fetchone()
                    return _owned(stored), False
                return _owned(existing), True
            totals = connection.execute(
                """
                SELECT COUNT(*) AS n, COALESCE(SUM(byte_size), 0) AS bytes
                FROM owned_documents
                WHERE organization_id = %s AND deletion_status = 'active'
                """,
                (tenant_id,),
            ).fetchone()
            if max_documents is not None and int(totals["n"]) + 1 > max_documents:
                raise ApiError(409, "quota_documents", "The document quota cannot accept another upload.")
            if max_stored_bytes is not None and int(totals["bytes"]) + byte_size > max_stored_bytes:
                raise ApiError(409, "quota_storage", "The storage quota cannot accept this upload.")
            connection.execute(
                """
                INSERT INTO blob_objects (organization_id, sha256, byte_size, storage_key, created_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (organization_id, sha256) DO NOTHING
                """,
                (tenant_id, sha256, byte_size, f"org/{tenant_id}/sha256/{sha256}", stamp),
            )
            connection.execute(
                """
                INSERT INTO owned_documents (
                    organization_id, document_id, blob_sha256, filename, byte_size, created_at, deletion_status
                ) VALUES (%s, %s, %s, %s, %s, %s, 'active')
                """,
                (tenant_id, document_id, sha256, filename, byte_size, stamp),
            )
            stored = connection.execute(
                "SELECT * FROM owned_documents WHERE organization_id = %s AND document_id = %s",
                (tenant_id, document_id),
            ).fetchone()
            return _owned(stored), False

    def document_for(self, tenant_id: str, document_id: str) -> OwnedDocument | None:
        with self.pool.transaction(tenant_id) as connection:
            row = connection.execute(
                """
                SELECT * FROM owned_documents
                WHERE organization_id = %s AND document_id = %s AND deletion_status = 'active'
                """,
                (tenant_id, document_id),
            ).fetchone()
            return None if row is None else _owned(row)

    def object_key_for(self, tenant_id: str, document_id: str) -> str | None:
        with self.pool.transaction(tenant_id) as connection:
            row = connection.execute(
                """
                SELECT blob.storage_key
                FROM owned_documents owned
                JOIN blob_objects blob
                  ON blob.organization_id = owned.organization_id
                 AND blob.sha256 = owned.blob_sha256
                WHERE owned.organization_id = %s AND owned.document_id = %s
                  AND owned.deletion_status = 'active'
                """,
                (tenant_id, document_id),
            ).fetchone()
            return None if row is None else str(row["storage_key"])

    def enqueue_cleanup(self, tenant_id: str, storage_key: str, reason: str, *, now: datetime | None = None) -> str:
        cleanup_id = uuid.uuid4().hex
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(tenant_id) as connection:
            connection.execute(
                """
                INSERT INTO object_cleanup (
                    cleanup_id, organization_id, storage_key, reason, created_at, status, attempts, updated_at
                ) VALUES (%s, %s, %s, %s, %s, 'pending', 0, %s)
                """,
                (cleanup_id, tenant_id, storage_key, reason, stamp, stamp),
            )
        return cleanup_id

    def list_cleanup(self, tenant_id: str) -> list[dict]:
        with self.pool.transaction(tenant_id) as connection:
            rows = connection.execute(
                """
                SELECT cleanup_id, storage_key, reason, status, attempts, lease_owner, lease_expires_at, last_error
                FROM object_cleanup
                WHERE organization_id = %s AND status IN ('pending', 'processing')
                ORDER BY created_at
                """,
                (tenant_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def finish_cleanup(self, tenant_id: str, cleanup_id: str) -> None:
        with self.pool.transaction(tenant_id) as connection:
            connection.execute(
                """
                UPDATE object_cleanup
                SET status = 'completed', lease_owner = NULL, lease_expires_at = NULL, updated_at = NOW()
                WHERE organization_id = %s AND cleanup_id = %s
                """,
                (tenant_id, cleanup_id),
            )

    def object_key_referenced(self, tenant_id: str, storage_key: str) -> bool:
        with self.pool.transaction(tenant_id) as connection:
            row = connection.execute(
                """
                SELECT 1
                FROM blob_objects blob
                JOIN owned_documents owned
                  ON owned.organization_id = blob.organization_id
                 AND owned.blob_sha256 = blob.sha256
                WHERE blob.organization_id = %s AND blob.storage_key = %s
                  AND owned.deletion_status IN ('active', 'pending')
                LIMIT 1
                """,
                (tenant_id, storage_key),
            ).fetchone()
            return row is not None

    def list_blob_objects(self, tenant_id: str | None = None) -> list[dict]:
        if tenant_id is None:
            with self.pool.transaction() as connection:
                rows = connection.execute(
                    "SELECT organization_id, sha256, byte_size, storage_key FROM blob_objects ORDER BY organization_id, sha256"
                ).fetchall()
                return [dict(row) for row in rows]
        with self.pool.transaction(tenant_id) as connection:
            rows = connection.execute(
                """
                SELECT organization_id, sha256, byte_size, storage_key
                FROM blob_objects WHERE organization_id = %s ORDER BY sha256
                """,
                (tenant_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_owned_documents(self, tenant_id: str) -> list[dict]:
        with self.pool.transaction(tenant_id) as connection:
            rows = connection.execute(
                """
                SELECT document_id, filename, blob_sha256 AS sha256, byte_size, created_at
                FROM owned_documents
                WHERE organization_id = %s AND deletion_status = 'active'
                ORDER BY created_at
                """,
                (tenant_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_jobs(self, tenant_id: str) -> list[dict]:
        with self.pool.transaction(tenant_id) as connection:
            rows = connection.execute(
                """
                SELECT job_id, document_id, status, requested_model
                FROM jobs WHERE organization_id = %s ORDER BY created_at
                """,
                (tenant_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def record_export_audit(self, tenant_id: str, actor_id: str) -> None:
        stamp = datetime.now(UTC)
        with self.pool.transaction(tenant_id) as connection:
            connection.execute(
                """
                INSERT INTO audit_events (
                    event_id, occurred_at, actor_kind, actor_id, organization_id, action,
                    target_type, target_id, outcome, metadata, prev_hash, event_hash
                ) VALUES (%s, %s, 'api_credential', %s, %s, 'tenant_export', 'organization', %s, 'ok', '{}'::jsonb, %s, %s)
                """,
                (uuid.uuid4().hex, stamp, actor_id, tenant_id, tenant_id, "0" * 64, "0" * 64),
            )

    def cleanup_stats(self, tenant_id: str) -> dict[str, int]:
        with self.pool.transaction(tenant_id) as connection:
            rows = connection.execute(
                "SELECT status, COUNT(*) AS n FROM object_cleanup WHERE organization_id = %s GROUP BY status",
                (tenant_id,),
            ).fetchall()
            stats = {"pending": 0, "processing": 0, "completed": 0, "failed": 0}
            for row in rows:
                stats[str(row["status"])] = int(row["n"])
            return stats

    def request_deletion(self, tenant_id: str, document_id: str, *, actor_id: str, now: datetime | None = None) -> dict:
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(tenant_id) as connection:
            owned = connection.execute(
                """
                SELECT document_id, deletion_status FROM owned_documents
                WHERE organization_id = %s AND document_id = %s
                FOR UPDATE
                """,
                (tenant_id, document_id),
            ).fetchone()
            if owned is None or str(owned["deletion_status"]) == "deleted":
                raise ApiError(404, "not_found", "Document was not found.")
            existing = connection.execute(
                """
                SELECT * FROM document_deletions
                WHERE organization_id = %s AND document_id = %s
                  AND status IN ('pending', 'processing', 'waiting_jobs', 'failed')
                ORDER BY created_at DESC LIMIT 1
                """,
                (tenant_id, document_id),
            ).fetchone()
            if existing is not None:
                return dict(existing)
            deletion_id = uuid.uuid4().hex
            connection.execute(
                """
                UPDATE owned_documents SET deletion_status = 'pending'
                WHERE organization_id = %s AND document_id = %s
                """,
                (tenant_id, document_id),
            )
            connection.execute(
                """
                INSERT INTO document_deletions (
                    deletion_id, organization_id, document_id, actor_id, status, attempts, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, 'pending', 0, %s, %s)
                """,
                (deletion_id, tenant_id, document_id, actor_id, stamp, stamp),
            )
            connection.execute(
                """
                INSERT INTO audit_events (
                    event_id, occurred_at, actor_kind, actor_id, organization_id, action,
                    target_type, target_id, outcome, metadata, prev_hash, event_hash
                ) VALUES (%s, %s, 'api_credential', %s, %s, 'document_deletion_requested', 'document', %s, 'ok', '{}'::jsonb, %s, %s)
                """,
                (uuid.uuid4().hex, stamp, actor_id, tenant_id, document_id, "0" * 64, "0" * 64),
            )
            row = connection.execute(
                "SELECT * FROM document_deletions WHERE deletion_id = %s",
                (deletion_id,),
            ).fetchone()
            return dict(row)

    def deletion_for(self, tenant_id: str, document_id: str) -> dict | None:
        with self.pool.transaction(tenant_id) as connection:
            row = connection.execute(
                """
                SELECT * FROM document_deletions
                WHERE organization_id = %s AND document_id = %s
                ORDER BY created_at DESC LIMIT 1
                """,
                (tenant_id, document_id),
            ).fetchone()
            return None if row is None else dict(row)

    def list_open_deletion_organizations(self) -> list[str]:
        if self.role not in {"worker", "operator"}:
            return []
        with self.pool.transaction() as connection:
            rows = connection.execute("SELECT organization_id FROM list_open_deletion_organizations()").fetchall()
            return [str(row["organization_id"]) for row in rows]

    def list_open_deletions(self, tenant_id: str) -> list[dict]:
        with self.pool.transaction(tenant_id) as connection:
            rows = connection.execute(
                """
                SELECT * FROM document_deletions
                WHERE organization_id = %s AND status IN ('pending', 'processing', 'waiting_jobs')
                ORDER BY created_at
                """,
                (tenant_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def delete_document(self, tenant_id: str, document_id: str, *, actor_id: str, now: datetime | None = None) -> str | None:
        """Compatibility wrapper. Prefer request_deletion plus process_deletion."""
        self.request_deletion(tenant_id, document_id, actor_id=actor_id, now=now)
        return None

    def claim_cleanup(
        self,
        tenant_id: str,
        cleanup_id: str,
        *,
        owner: str,
        now: datetime | None = None,
        lease_seconds: int = 30,
        max_attempts: int = 5,
    ) -> dict | None:
        stamp = _as_datetime(now or datetime.now(UTC))
        expires = stamp + timedelta(seconds=lease_seconds)
        with self.pool.transaction(tenant_id) as connection:
            row = connection.execute(
                """
                SELECT * FROM object_cleanup
                WHERE organization_id = %s AND cleanup_id = %s
                FOR UPDATE
                """,
                (tenant_id, cleanup_id),
            ).fetchone()
            if row is None or str(row["status"]) in {"completed", "failed"}:
                return None
            if int(row["attempts"]) >= max_attempts:
                connection.execute(
                    """
                    UPDATE object_cleanup
                    SET status = 'failed', last_error = 'retry_limit', lease_owner = NULL,
                        lease_expires_at = NULL, updated_at = %s
                    WHERE cleanup_id = %s
                    """,
                    (stamp, cleanup_id),
                )
                return None
            lease_expires = row["lease_expires_at"]
            if (
                str(row["status"]) == "processing"
                and lease_expires is not None
                and _as_datetime(lease_expires) >= stamp
                and str(row["lease_owner"]) != owner
            ):
                return None
            updated = connection.execute(
                """
                UPDATE object_cleanup
                SET status = 'processing', lease_owner = %s, lease_expires_at = %s,
                    attempts = attempts + 1, updated_at = %s
                WHERE cleanup_id = %s
                """,
                (owner, expires, stamp, cleanup_id),
            )
            if updated.rowcount != 1:
                return None
            claimed = connection.execute(
                "SELECT * FROM object_cleanup WHERE cleanup_id = %s",
                (cleanup_id,),
            ).fetchone()
            return dict(claimed)

    def fail_cleanup(self, tenant_id: str, cleanup_id: str, error: str, *, owner: str, max_attempts: int = 5) -> None:
        with self.pool.transaction(tenant_id) as connection:
            row = connection.execute(
                "SELECT attempts, lease_owner FROM object_cleanup WHERE organization_id = %s AND cleanup_id = %s FOR UPDATE",
                (tenant_id, cleanup_id),
            ).fetchone()
            if row is None or str(row["lease_owner"]) != owner:
                return
            status = "failed" if int(row["attempts"]) >= max_attempts else "pending"
            connection.execute(
                """
                UPDATE object_cleanup
                SET status = %s, last_error = %s, lease_owner = NULL, lease_expires_at = NULL, updated_at = NOW()
                WHERE cleanup_id = %s AND lease_owner = %s
                """,
                (status, error, cleanup_id, owner),
            )

    def process_deletion(
        self,
        tenant_id: str,
        document_id: str,
        *,
        owner: str,
        now: datetime | None = None,
        lease_seconds: int = 30,
    ) -> dict:
        stamp = _as_datetime(now or datetime.now(UTC))
        expires = stamp + timedelta(seconds=lease_seconds)
        with self.pool.transaction(tenant_id) as connection:
            deletion = connection.execute(
                """
                SELECT * FROM document_deletions
                WHERE organization_id = %s AND document_id = %s
                ORDER BY created_at DESC LIMIT 1
                FOR UPDATE
                """,
                (tenant_id, document_id),
            ).fetchone()
            if deletion is None:
                raise ApiError(404, "not_found", "Document was not found.")
            if str(deletion["status"]) == "completed":
                return dict(deletion)
            lease_expires = deletion["lease_expires_at"]
            if (
                str(deletion["status"]) == "processing"
                and lease_expires is not None
                and _as_datetime(lease_expires) >= stamp
                and str(deletion["lease_owner"]) != owner
            ):
                return dict(deletion)
            connection.execute(
                """
                UPDATE document_deletions
                SET status = 'processing', lease_owner = %s, lease_expires_at = %s,
                    attempts = attempts + 1, updated_at = %s
                WHERE deletion_id = %s
                """,
                (owner, expires, stamp, deletion["deletion_id"]),
            )
            jobs = list(
                connection.execute(
                    """
                    SELECT job_id, status, provider_dispatched, lease_owner, lease_expires_at
                    FROM jobs
                    WHERE organization_id = %s AND document_id = %s
                    FOR UPDATE
                    """,
                    (tenant_id, document_id),
                )
            )
            waiting = False
            for job in jobs:
                status = str(job["status"])
                dispatched = bool(job["provider_dispatched"])
                lease_live = (
                    job["lease_expires_at"] is not None and _as_datetime(job["lease_expires_at"]) >= stamp
                )
                if status == "queued" and not dispatched and lease_live:
                    waiting = True
                    continue
                if status == "queued" and not dispatched:
                    connection.execute(
                        """
                        UPDATE jobs
                        SET status = 'failed', error_code = 'document_deleted', lease_owner = NULL,
                            lease_expires_at = NULL, updated_at = %s, finished_at = %s
                        WHERE job_id = %s AND status = 'queued' AND provider_dispatched = FALSE
                        """,
                        (stamp, stamp, job["job_id"]),
                    )
                    continue
                if status in {"reserved", "running"} and (lease_live or dispatched):
                    waiting = True
                    continue
                if status in {"reserved", "running"} and not dispatched and not lease_live:
                    connection.execute(
                        """
                        UPDATE jobs
                        SET status = 'failed', error_code = 'document_deleted', lease_owner = NULL,
                            lease_expires_at = NULL, updated_at = %s, finished_at = %s
                        WHERE job_id = %s AND provider_dispatched = FALSE
                        """,
                        (stamp, stamp, job["job_id"]),
                    )
                    continue
                if status == "running" and dispatched and not lease_live:
                    waiting = True
            if waiting:
                connection.execute(
                    """
                    UPDATE document_deletions
                    SET status = 'waiting_jobs', lease_owner = NULL, lease_expires_at = NULL, updated_at = %s
                    WHERE deletion_id = %s
                    """,
                    (stamp, deletion["deletion_id"]),
                )
                current = connection.execute(
                    "SELECT * FROM document_deletions WHERE deletion_id = %s",
                    (deletion["deletion_id"],),
                ).fetchone()
                return dict(current)
            job_ids = [str(job["job_id"]) for job in jobs]
            if job_ids:
                connection.execute(
                    "UPDATE provider_responses SET content = '' WHERE organization_id = %s AND job_id = ANY(%s)",
                    (tenant_id, job_ids),
                )
                connection.execute(
                    """
                    UPDATE job_results
                    SET fields_json = '[]', issues_json = '[]'
                    WHERE organization_id = %s AND job_id = ANY(%s)
                    """,
                    (tenant_id, job_ids),
                )
                connection.execute(
                    "DELETE FROM evidence_records WHERE organization_id = %s AND job_id = ANY(%s)",
                    (tenant_id, job_ids),
                )
            owned = connection.execute(
                """
                SELECT owned.blob_sha256, blob.storage_key
                FROM owned_documents owned
                LEFT JOIN blob_objects blob
                  ON blob.organization_id = owned.organization_id
                 AND blob.sha256 = owned.blob_sha256
                WHERE owned.organization_id = %s AND owned.document_id = %s
                FOR UPDATE OF owned
                """,
                (tenant_id, document_id),
            ).fetchone()
            connection.execute(
                """
                UPDATE owned_documents
                SET deletion_status = 'deleted', filename = 'deleted', blob_sha256 = NULL
                WHERE organization_id = %s AND document_id = %s
                """,
                (tenant_id, document_id),
            )
            storage_key = None if owned is None or owned["storage_key"] is None else str(owned["storage_key"])
            if owned is not None:
                remaining = connection.execute(
                    """
                    SELECT 1 FROM owned_documents
                    WHERE organization_id = %s AND blob_sha256 = %s AND deletion_status IN ('active', 'pending')
                    LIMIT 1
                    """,
                    (tenant_id, owned["blob_sha256"]),
                ).fetchone()
                if remaining is None:
                    connection.execute(
                        "DELETE FROM blob_objects WHERE organization_id = %s AND sha256 = %s",
                        (tenant_id, owned["blob_sha256"]),
                    )
                    if storage_key:
                        connection.execute(
                            """
                            INSERT INTO object_cleanup (
                                cleanup_id, organization_id, storage_key, reason, created_at, status, attempts, updated_at
                            ) VALUES (%s, %s, %s, 'document_deleted', %s, 'pending', 0, %s)
                            """,
                            (uuid.uuid4().hex, tenant_id, storage_key, stamp, stamp),
                        )
            connection.execute(
                """
                INSERT INTO audit_events (
                    event_id, occurred_at, actor_kind, actor_id, organization_id, action,
                    target_type, target_id, outcome, metadata, prev_hash, event_hash
                ) VALUES (%s, %s, 'system', %s, %s, 'document_deleted', 'document', %s, 'ok', '{}'::jsonb, %s, %s)
                """,
                (uuid.uuid4().hex, stamp, owner, tenant_id, document_id, "0" * 64, "0" * 64),
            )
            connection.execute(
                """
                UPDATE document_deletions
                SET status = 'completed', lease_owner = NULL, lease_expires_at = NULL, updated_at = %s
                WHERE deletion_id = %s
                """,
                (stamp, deletion["deletion_id"]),
            )
            current = connection.execute(
                "SELECT * FROM document_deletions WHERE deletion_id = %s",
                (deletion["deletion_id"],),
            ).fetchone()
            result = dict(current)
            result["storage_key"] = storage_key
            return result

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
        stamp = _as_datetime(moment)
        with self.pool.transaction(tenant_id) as connection:
            owned = connection.execute(
                """
                SELECT deletion_status FROM owned_documents
                WHERE organization_id = %s AND document_id = %s
                """,
                (tenant_id, document_id),
            ).fetchone()
            if owned is None or str(owned["deletion_status"]) == "deleted":
                raise ApiError(404, "not_found", "Document was not found.")
            if str(owned["deletion_status"]) != "active":
                raise ApiError(409, "deletion_pending", "The document is being deleted.")
            if max_active_jobs is not None:
                active = connection.execute(
                    """
                    SELECT COUNT(*) AS n FROM jobs
                    WHERE organization_id = %s AND status IN ('queued', 'reserved', 'running')
                    """,
                    (tenant_id,),
                ).fetchone()
                if int(active["n"]) >= max_active_jobs:
                    raise ApiError(409, "quota_jobs", "The active job quota cannot accept another extraction.")
            if max_daily_jobs is not None:
                day_start = moment.astimezone(UTC).date()
                daily = connection.execute(
                    """
                    SELECT COUNT(*) AS n FROM jobs
                    WHERE organization_id = %s AND created_at >= %s AND created_at < %s
                    """,
                    (tenant_id, day_start.isoformat(), (day_start + timedelta(days=1)).isoformat()),
                ).fetchone()
                if int(daily["n"]) >= max_daily_jobs:
                    raise ApiError(409, "quota_daily", "The daily extraction quota is exhausted.")
            connection.execute(
                """
                INSERT INTO jobs (
                    job_id, organization_id, document_id, requested_model, status, provider_dispatched,
                    created_at, updated_at
                ) VALUES (%s, %s, %s, %s, 'queued', FALSE, %s, %s)
                """,
                (job_id, tenant_id, document_id, requested_model, stamp, stamp),
            )
            row = connection.execute("SELECT * FROM jobs WHERE job_id = %s", (job_id,)).fetchone()
            return _job(row)

    def job_for(self, tenant_id: str, job_id: str) -> JobRecord | None:
        with self.pool.transaction(tenant_id) as connection:
            row = connection.execute(
                "SELECT * FROM jobs WHERE job_id = %s AND organization_id = %s",
                (job_id, tenant_id),
            ).fetchone()
            return None if row is None else _job(row)

    def job(self, job_id: str) -> JobRecord | None:
        if self.role in {"worker", "operator"}:
            with self.pool.transaction() as connection:
                row = connection.execute("SELECT * FROM lookup_job(%s)", (job_id,)).fetchone()
            if row is None:
                return None
            self.bind_organization(str(row["organization_id"]))
            return _job(row)
        organization_id = self.current_organization()
        if not organization_id:
            return None
        return self.job_for(organization_id, job_id)

    def result_for(self, tenant_id: str, job_id: str) -> dict | None:
        with self.pool.transaction(tenant_id) as connection:
            row = connection.execute(
                """
                SELECT job_results.* FROM job_results
                JOIN jobs ON jobs.job_id = job_results.job_id
                WHERE job_results.job_id = %s AND jobs.organization_id = %s AND jobs.status = 'completed'
                """,
                (job_id, tenant_id),
            ).fetchone()
            return None if row is None else dict(row)

    def holds(self) -> Decimal:
        with self.pool.transaction() as connection:
            row = connection.execute("SELECT platform_holds() AS held").fetchone()
            return Decimal(str(row["held"]))

    def organization_holds(self, organization_id: str) -> Decimal:
        with self.pool.transaction(organization_id) as connection:
            return _holds(connection, organization_id)

    def organization_cap(self, organization_id: str) -> Decimal:
        with self.pool.transaction(organization_id) as connection:
            row = connection.execute(
                "SELECT cap_usd FROM organization_budgets WHERE organization_id = %s",
                (organization_id,),
            ).fetchone()
            if row is None:
                raise ApiError(503, "budget_not_configured", "The serving budget is not configured.")
            return Decimal(str(row["cap_usd"]))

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
        organization_id = self._organization_for_job(job_id)
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(organization_id) as connection:
            job = connection.execute("SELECT * FROM jobs WHERE job_id = %s FOR UPDATE", (job_id,)).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            _pg_lease(job, lease_owner, stamp)
            if str(job["status"]) == "queued":
                assert_transition("queued", "reserved")
            elif str(job["status"]) not in {"reserved", "running"}:
                raise InvalidJobState(str(job["status"]))
            platform = connection.execute("SELECT cap_usd FROM platform_budget WHERE id = 1 FOR UPDATE").fetchone()
            org_budget = connection.execute(
                "SELECT cap_usd FROM organization_budgets WHERE organization_id = %s FOR UPDATE",
                (organization_id,),
            ).fetchone()
            if platform is None or org_budget is None:
                raise ApiError(503, "budget_not_configured", "The serving budget is not configured.")
            platform_held = Decimal(str(connection.execute("SELECT platform_holds() AS held").fetchone()["held"]))
            org_held = _holds(connection, organization_id)
            platform_cap = min(cap_usd, Decimal(str(platform["cap_usd"])))
            if platform_held + reserved_usd > platform_cap:
                raise BudgetExhausted(str(platform_held), str(reserved_usd), str(platform_cap))
            if org_held + reserved_usd > Decimal(str(org_budget["cap_usd"])):
                raise BudgetExhausted(str(org_held), str(reserved_usd), str(org_budget["cap_usd"]))
            reservation_id = uuid.uuid4().hex
            connection.execute(
                """
                INSERT INTO budget_reservations (
                    reservation_id, organization_id, job_id, estimated_usd, reserved_usd, state,
                    dispatched, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, 'reserved', FALSE, %s, %s)
                """,
                (reservation_id, organization_id, job_id, estimated_usd, reserved_usd, stamp, stamp),
            )
            connection.execute(
                """
                INSERT INTO usage_ledger (
                    entry_id, organization_id, job_id, reservation_id, entry_type, amount_usd,
                    actor_kind, actor_id, created_at
                ) VALUES (%s, %s, %s, %s, 'reserve', %s, %s, %s, %s)
                """,
                (uuid.uuid4().hex, organization_id, job_id, reservation_id, reserved_usd, self.role, self.role, stamp),
            )
            if str(job["status"]) == "queued":
                connection.execute(
                    """
                    UPDATE jobs SET status = 'reserved', updated_at = %s, started_at = COALESCE(started_at, %s)
                    WHERE job_id = %s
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
        from contractiq.cost import CostEstimate
        from contractiq.extraction.budget import Reservation

        organization_id = self._require_organization()
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(organization_id) as connection:
            row = connection.execute(
                "SELECT * FROM budget_reservations WHERE reservation_id = %s FOR UPDATE",
                (reservation_id,),
            ).fetchone()
            if row is None or str(row["state"]) != "reserved":
                raise RuntimeError("budget reservation was already committed or was never opened")
            reserved = Decimal(str(row["reserved_usd"]))
            estimated = Decimal(str(row["estimated_usd"]))
            job = connection.execute(
                "SELECT requested_model, lease_owner, lease_expires_at FROM jobs WHERE job_id = %s FOR UPDATE",
                (row["job_id"],),
            ).fetchone()
            if job is not None:
                _pg_lease(job, lease_owner, stamp)
            reservation = Reservation(
                estimate=CostEstimate(
                    model_id="" if job is None else str(job["requested_model"]),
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
            stored_provider = (
                diagnostic_provider_cost(provider_cost_text)
                if cost_malformed and provider_cost_text is not None
                else (None if provider_usd is None else provider_usd)
            )
            connection.execute(
                """
                UPDATE budget_reservations
                SET state = 'committed', provider_usd = %s, debited_usd = %s, note = %s, updated_at = %s
                WHERE reservation_id = %s AND state = 'reserved'
                """,
                (stored_provider, debited, note, stamp, reservation_id),
            )
            connection.execute(
                """
                INSERT INTO usage_ledger (
                    entry_id, organization_id, job_id, reservation_id, entry_type, amount_usd,
                    actor_kind, actor_id, created_at
                ) VALUES (%s, %s, %s, %s, 'commit', %s, %s, %s, %s)
                """,
                (uuid.uuid4().hex, organization_id, row["job_id"], reservation_id, debited, self.role, self.role, stamp),
            )
        return estimated, debited, note

    def claim_next(self, owner: str, *, now: datetime, lease_seconds: int) -> JobRecord | None:
        with self.pool.transaction() as connection:
            row = connection.execute(
                "SELECT job_id, organization_id, document_id FROM claim_next_job(%s, %s, %s)",
                (owner, lease_seconds, now),
            ).fetchone()
        if row is None:
            return None
        self.bind_organization(str(row["organization_id"]))
        return self.job_for(str(row["organization_id"]), str(row["job_id"]))

    def mark_dispatched(
        self,
        job_id: str,
        *,
        now: datetime,
        lease_seconds: int,
        lease_owner: str | None = None,
    ) -> None:
        organization_id = self._organization_for_job(job_id)
        stamp = _as_datetime(now)
        expires = stamp + timedelta(seconds=lease_seconds)
        with self.pool.transaction(organization_id) as connection:
            job = connection.execute(
                "SELECT status, lease_owner, lease_expires_at FROM jobs WHERE job_id = %s FOR UPDATE",
                (job_id,),
            ).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            current_owner = None if job["lease_owner"] is None else str(job["lease_owner"])
            if not lease_owner or current_owner != lease_owner:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")
            if job["lease_expires_at"] is None or _as_datetime(job["lease_expires_at"]) < stamp:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")
            current = str(job["status"])
            if current != "running":
                assert_transition(current, "running")
            updated = connection.execute(
                """
                UPDATE jobs
                SET status = 'running', provider_dispatched = TRUE, lease_expires_at = %s, updated_at = %s
                WHERE job_id = %s AND lease_owner = %s AND lease_expires_at >= %s
                """,
                (expires, stamp, job_id, lease_owner, stamp),
            )
            if updated.rowcount != 1:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")
            connection.execute(
                """
                UPDATE budget_reservations SET dispatched = TRUE, updated_at = %s
                WHERE job_id = %s AND state = 'reserved'
                """,
                (stamp, job_id),
            )

    def open_reservation_id(self, job_id: str) -> str | None:
        organization_id = self._organization_for_job(job_id)
        with self.pool.transaction(organization_id) as connection:
            row = connection.execute(
                """
                SELECT reservation_id FROM budget_reservations
                WHERE job_id = %s AND state = 'reserved'
                ORDER BY created_at DESC LIMIT 1
                """,
                (job_id,),
            ).fetchone()
            return None if row is None else str(row["reservation_id"])

    def save_provider_response(self, **kwargs) -> None:
        job_id = str(kwargs["job_id"])
        organization_id = self._organization_for_job(job_id)
        document_sha256 = str(kwargs.get("document_sha256") or "")
        lease_owner = kwargs.get("lease_owner")
        stamp = _as_datetime(kwargs.get("now") or datetime.now(UTC))
        with self.pool.transaction(organization_id) as connection:
            job = connection.execute(
                "SELECT job_id, document_id, lease_owner, lease_expires_at FROM jobs WHERE job_id = %s FOR UPDATE",
                (job_id,),
            ).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            _pg_lease(job, None if lease_owner is None else str(lease_owner), stamp)
            if document_sha256 and str(job["document_id"]) != document_sha256:
                raise ApiError(409, "reconcile_rejected", "The response is not bound to this document.")
            reservation_id = kwargs.get("reservation_id")
            if reservation_id is not None:
                reservation = connection.execute(
                    "SELECT job_id FROM budget_reservations WHERE reservation_id = %s",
                    (reservation_id,),
                ).fetchone()
                if reservation is None or str(reservation["job_id"]) != job_id:
                    raise ApiError(409, "reconcile_rejected", "The reservation is not bound to this job.")
            connection.execute(
                """
                INSERT INTO provider_responses (
                    request_id, organization_id, job_id, reservation_id, generation_id, actual_model, provider,
                    input_tokens, output_tokens, provider_usd, content, document_sha256, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    kwargs["request_id"],
                    organization_id,
                    job_id,
                    reservation_id,
                    kwargs.get("generation_id"),
                    kwargs.get("actual_model"),
                    kwargs.get("provider"),
                    kwargs["input_tokens"],
                    kwargs["output_tokens"],
                    kwargs.get("provider_usd"),
                    kwargs["content"],
                    document_sha256,
                    stamp,
                ),
            )

    def latest_response(self, job_id: str) -> dict | None:
        organization_id = self._organization_for_job(job_id)
        with self.pool.transaction(organization_id) as connection:
            row = connection.execute(
                "SELECT * FROM provider_responses WHERE job_id = %s ORDER BY created_at DESC LIMIT 1",
                (job_id,),
            ).fetchone()
            return None if row is None else dict(row)

    def has_provider_response(self, job_id: str) -> bool:
        return self.latest_response(job_id) is not None

    def interrupt_reason(self, job_id: str) -> str:
        organization_id = self._organization_for_job(job_id)
        with self.pool.transaction(organization_id) as connection:
            return _interrupt_reason(connection, job_id)

    def mark_outcome_unknown(
        self,
        job_id: str,
        error_code: str,
        *,
        now: datetime | None = None,
        lease_owner: str | None = None,
    ) -> None:
        self._finish(job_id, "outcome_unknown", error_code, now=now, hold=True, lease_owner=lease_owner)

    def fail_job(
        self,
        job_id: str,
        error_code: str,
        *,
        now: datetime | None = None,
        lease_owner: str | None = None,
    ) -> None:
        self._finish(job_id, "failed", error_code, now=now, hold=False, lease_owner=lease_owner)

    def complete_job(
        self,
        job_id: str,
        result: dict,
        *,
        now: datetime | None = None,
        lease_owner: str | None = None,
    ) -> None:
        organization_id = self._organization_for_job(job_id)
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(organization_id) as connection:
            job = connection.execute(
                "SELECT status, lease_owner, lease_expires_at FROM jobs WHERE job_id = %s FOR UPDATE",
                (job_id,),
            ).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            _pg_lease(job, lease_owner, stamp)
            assert_transition(str(job["status"]), "completed")
            if str(result.get("job_id")) != job_id:
                raise ApiError(409, "reconcile_rejected", "The result is not bound to this job.")
            connection.execute(
                """
                INSERT INTO job_results (
                    job_id, organization_id, prompt_sha1, schema_version, parser_name, parser_version,
                    requested_model, actual_model, generation_id, input_tokens, output_tokens,
                    estimated_usd, provider_usd, debited_usd, fields_json, issues_json
                ) VALUES (
                    %(job_id)s, %(organization_id)s, %(prompt_sha1)s, %(schema_version)s, %(parser_name)s,
                    %(parser_version)s, %(requested_model)s, %(actual_model)s, %(generation_id)s,
                    %(input_tokens)s, %(output_tokens)s, %(estimated_usd)s, %(provider_usd)s,
                    %(debited_usd)s, %(fields_json)s, %(issues_json)s
                )
                """,
                {**result, "organization_id": organization_id},
            )
            updated = connection.execute(
                """
                UPDATE jobs
                SET status = 'completed', error_code = NULL, lease_owner = NULL, lease_expires_at = NULL,
                    updated_at = %s, finished_at = %s
                WHERE job_id = %s AND lease_owner IS NOT DISTINCT FROM %s
                """,
                (stamp, stamp, job_id, lease_owner),
            )
            if updated.rowcount != 1:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")

    def renew_lease(self, job_id: str, *, lease_owner: str, now: datetime, lease_seconds: int) -> None:
        organization_id = self._organization_for_job(job_id)
        stamp = _as_datetime(now)
        expires = stamp + timedelta(seconds=lease_seconds)
        with self.pool.transaction(organization_id) as connection:
            job = connection.execute(
                "SELECT lease_owner, lease_expires_at FROM jobs WHERE job_id = %s FOR UPDATE",
                (job_id,),
            ).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            _pg_lease(job, lease_owner, stamp)
            updated = connection.execute(
                """
                UPDATE jobs
                SET lease_expires_at = %s, updated_at = %s
                WHERE job_id = %s AND lease_owner = %s AND lease_expires_at >= %s
                """,
                (expires, stamp, job_id, lease_owner, stamp),
            )
            if updated.rowcount != 1:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")

    def recover(self, *, now: datetime) -> list[str]:
        stamp = _as_datetime(now)
        actions: list[str] = []
        with self.pool.transaction() as connection:
            rows = list(connection.execute("SELECT * FROM list_expired_leases(%s)", (stamp,)))
        for row in rows:
            job_id = str(row["job_id"])
            organization_id = str(row["organization_id"])
            self.bind_organization(organization_id)
            with self.pool.transaction(organization_id) as connection:
                current = connection.execute("SELECT * FROM jobs WHERE job_id = %s FOR UPDATE", (job_id,)).fetchone()
                if current is None:
                    continue
                if current["lease_expires_at"] is None or _as_datetime(current["lease_expires_at"]) >= stamp:
                    continue
                status = str(current["status"])
                if status not in {"queued", "reserved", "running"}:
                    continue
                if current["provider_dispatched"]:
                    assert_transition(status, "outcome_unknown")
                    reason = _interrupt_reason(connection, job_id)
                    updated = connection.execute(
                        """
                        UPDATE jobs
                        SET status = 'outcome_unknown', error_code = %s, lease_owner = NULL,
                            lease_expires_at = NULL, updated_at = %s, finished_at = %s
                        WHERE job_id = %s AND lease_expires_at IS NOT NULL AND lease_expires_at < %s
                          AND provider_dispatched = TRUE
                        """,
                        (reason, stamp, stamp, job_id, stamp),
                    )
                    if updated.rowcount != 1:
                        continue
                    _hold_or_release(connection, job_id, stamp)
                    actions.append(f"{job_id} outcome_unknown")
                    continue
                if status == "queued":
                    updated = connection.execute(
                        """
                        UPDATE jobs SET lease_owner = NULL, lease_expires_at = NULL, updated_at = %s
                        WHERE job_id = %s AND status = 'queued'
                          AND lease_expires_at IS NOT NULL AND lease_expires_at < %s
                        """,
                        (stamp, job_id, stamp),
                    )
                    if updated.rowcount != 1:
                        continue
                    actions.append(f"{job_id} lease_cleared")
                    continue
                assert_transition(status, "queued")
                connection.execute(
                    """
                    UPDATE budget_reservations
                    SET state = 'released', debited_usd = 0, note = 'released before dispatch', updated_at = %s
                    WHERE job_id = %s AND state = 'reserved'
                    """,
                    (stamp, job_id),
                )
                updated = connection.execute(
                    """
                    UPDATE jobs
                    SET status = 'queued', lease_owner = NULL, lease_expires_at = NULL,
                        provider_dispatched = FALSE, updated_at = %s
                    WHERE job_id = %s AND lease_expires_at IS NOT NULL AND lease_expires_at < %s
                      AND provider_dispatched = FALSE
                    """,
                    (stamp, job_id, stamp),
                )
                if updated.rowcount != 1:
                    continue
                actions.append(f"{job_id} requeued")
        return actions

    def settle_open_reservations(self, job_id: str, *, now: datetime | None = None) -> None:
        """Commit each open reservation from the response bound to that reservation. No model call."""
        if self.role != "operator":
            raise ApiError(403, "forbidden", "Reconciliation is an operator action.")
        organization_id = self._organization_for_job(job_id)
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(organization_id) as connection:
            job = connection.execute("SELECT status, requested_model FROM jobs WHERE job_id = %s FOR UPDATE", (job_id,)).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            if str(job["status"]) != "outcome_unknown":
                raise ApiError(409, "outcome_unknown", "Only an uncertain extraction can be reconciled.")
            responses = list(
                connection.execute(
                    "SELECT * FROM provider_responses WHERE job_id = %s ORDER BY created_at, request_id",
                    (job_id,),
                )
            )
            rows = list(
                connection.execute(
                    """
                    SELECT * FROM budget_reservations
                    WHERE job_id = %s AND state IN ('reserved', 'uncertain')
                    ORDER BY created_at
                    """,
                    (job_id,),
                )
            )
            if not responses:
                raise ApiError(409, "outcome_unknown", "No stored provider response is available to reconcile.")
            from contractiq.api.store import _parse_stored_cost, _response_for_reservation
            from contractiq.cost import CostEstimate
            from contractiq.extraction.budget import Reservation

            model_id = str(job["requested_model"])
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
                    SET state = 'committed', provider_usd = %s, debited_usd = %s, note = %s, updated_at = %s
                    WHERE reservation_id = %s AND state IN ('reserved', 'uncertain')
                    """,
                    (
                        diagnostic if malformed else (None if provider_usd is None else provider_usd),
                        debited,
                        note,
                        stamp,
                        row["reservation_id"],
                    ),
                )

    def open_reservations(self, job_id: str) -> list[dict]:
        organization_id = self._organization_for_job(job_id)
        with self.pool.transaction(organization_id) as connection:
            rows = connection.execute(
                "SELECT * FROM budget_reservations WHERE job_id = %s AND state IN ('reserved', 'uncertain') ORDER BY created_at",
                (job_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def provider_responses(self, job_id: str) -> list[dict]:
        organization_id = self._organization_for_job(job_id)
        with self.pool.transaction(organization_id) as connection:
            rows = connection.execute(
                "SELECT * FROM provider_responses WHERE job_id = %s ORDER BY created_at, request_id",
                (job_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def reservation_states(self, job_id: str) -> list[str]:
        organization_id = self._organization_for_job(job_id)
        with self.pool.transaction(organization_id) as connection:
            rows = connection.execute(
                "SELECT state FROM budget_reservations WHERE job_id = %s ORDER BY created_at",
                (job_id,),
            ).fetchall()
            return [str(row["state"]) for row in rows]

    def debited_total(self, job_id: str) -> str | None:
        organization_id = self._organization_for_job(job_id)
        with self.pool.transaction(organization_id) as connection:
            rows = connection.execute(
                "SELECT debited_usd FROM budget_reservations WHERE job_id = %s AND state = 'committed' AND debited_usd IS NOT NULL",
                (job_id,),
            ).fetchall()
        if not rows:
            return None
        return str(sum((Decimal(str(row["debited_usd"])) for row in rows), Decimal("0")))

    def expire_credential(self, key_id: str, expires_at: datetime) -> None:
        organization_id = self._require_organization()
        with self.pool.transaction(organization_id) as connection:
            connection.execute(
                "UPDATE api_credentials SET expires_at = %s WHERE id = %s",
                (expires_at, key_id),
            )

    def _finish(
        self,
        job_id: str,
        status: str,
        error_code: str,
        *,
        now: datetime | None,
        hold: bool,
        lease_owner: str | None,
    ) -> None:
        organization_id = self._organization_for_job(job_id)
        stamp = _as_datetime(now or datetime.now(UTC))
        with self.pool.transaction(organization_id) as connection:
            job = connection.execute(
                "SELECT status, lease_owner, lease_expires_at FROM jobs WHERE job_id = %s FOR UPDATE",
                (job_id,),
            ).fetchone()
            if job is None:
                raise ApiError(404, "not_found", "Extraction was not found.")
            _pg_lease(job, lease_owner, stamp)
            assert_transition(str(job["status"]), status)
            updated = connection.execute(
                """
                UPDATE jobs
                SET status = %s, error_code = %s, lease_owner = NULL, lease_expires_at = NULL,
                    updated_at = %s, finished_at = %s
                WHERE job_id = %s AND lease_owner IS NOT DISTINCT FROM %s
                """,
                (status, error_code, stamp, stamp, job_id, lease_owner),
            )
            if updated.rowcount != 1:
                raise ApiError(409, "lease_lost", "The worker does not hold the current lease.")
            if hold:
                _hold_or_release(connection, job_id, stamp)

    def _require_organization(self) -> str:
        organization_id = self.current_organization()
        if not organization_id:
            raise ApiError(401, "unauthorized", "API key is missing or invalid.")
        return organization_id

    def _organization_for_job(self, job_id: str) -> str:
        current = self.job(job_id)
        if current is None:
            raise ApiError(404, "not_found", "Extraction was not found.")
        self.bind_organization(current.tenant_id)
        return current.tenant_id


def _pg_lease(job: dict, lease_owner: str | None, stamp: datetime) -> None:
    expires = job["lease_expires_at"]
    require_lease(
        current_owner=None if job["lease_owner"] is None else str(job["lease_owner"]),
        expires_at=None if expires is None else _as_datetime(expires),
        presented_owner=lease_owner,
        now=stamp,
    )


def _owned(row: dict) -> OwnedDocument:
    return OwnedDocument(
        tenant_id=str(row["organization_id"]),
        document_id=str(row["document_id"]),
        filename=str(row["filename"]),
        sha256=str(row["blob_sha256"]),
        byte_size=int(row["byte_size"]),
        created_at=_text(row["created_at"]) or "",
    )


def _job(row: dict) -> JobRecord:
    return JobRecord(
        job_id=str(row["job_id"]),
        tenant_id=str(row["organization_id"]),
        document_id=str(row["document_id"]),
        requested_model=str(row["requested_model"]),
        status=str(row["status"]),
        error_code=None if row["error_code"] is None else str(row["error_code"]),
        lease_owner=None if row["lease_owner"] is None else str(row["lease_owner"]),
        lease_expires_at=_text(row["lease_expires_at"]),
        provider_dispatched=bool(row["provider_dispatched"]),
        created_at=_text(row["created_at"]) or "",
        updated_at=_text(row["updated_at"]) or "",
    )


def _holds(connection, organization_id: str | None) -> Decimal:
    if organization_id is None:
        rows = connection.execute("SELECT state, reserved_usd, debited_usd FROM budget_reservations").fetchall()
    else:
        rows = connection.execute(
            "SELECT state, reserved_usd, debited_usd FROM budget_reservations WHERE organization_id = %s",
            (organization_id,),
        ).fetchall()
    total = Decimal("0")
    for row in rows:
        state = str(row["state"])
        if state == "committed" and row["debited_usd"] is not None:
            total += Decimal(str(row["debited_usd"]))
        elif state in {"reserved", "uncertain"}:
            total += Decimal(str(row["reserved_usd"]))
    return total


def _hold_or_release(connection, job_id: str, stamp: datetime) -> None:
    connection.execute(
        """
        UPDATE budget_reservations SET state = 'uncertain', updated_at = %s
        WHERE job_id = %s AND state = 'reserved' AND dispatched = TRUE
        """,
        (stamp, job_id),
    )
    connection.execute(
        """
        UPDATE budget_reservations
        SET state = 'released', debited_usd = 0, note = 'released before dispatch', updated_at = %s
        WHERE job_id = %s AND state = 'reserved' AND dispatched = FALSE
        """,
        (stamp, job_id),
    )


def _interrupt_reason(connection, job_id: str) -> str:
    reservations = list(
        connection.execute(
            "SELECT reservation_id, state FROM budget_reservations WHERE job_id = %s ORDER BY created_at",
            (job_id,),
        )
    )
    open_rows = [row for row in reservations if str(row["state"]) == "reserved"]
    committed = [row for row in reservations if str(row["state"]) == "committed"]
    responses = connection.execute(
        "SELECT COUNT(*) AS n FROM provider_responses WHERE job_id = %s",
        (job_id,),
    ).fetchone()
    if committed and open_rows:
        bound = connection.execute(
            "SELECT 1 FROM provider_responses WHERE reservation_id = %s",
            (str(open_rows[-1]["reservation_id"]),),
        ).fetchone()
        if bound is None:
            return "repair_outcome_unconfirmed"
        return "repair_response_not_finalized"
    if int(responses["n"]):
        return "response_not_finalized"
    return "provider_outcome_unconfirmed"
