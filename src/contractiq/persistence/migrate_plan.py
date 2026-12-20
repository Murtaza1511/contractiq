"""Plan a SQLite-to-PostgreSQL migration without writing either live store.

The planner opens source files read-only. It refuses live serving and demo paths.
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from contractiq.access.models import LEGACY_SERVICE_SCOPES
from contractiq.persistence.live_guard import assert_not_live_path

LEGACY_SCOPES = tuple(sorted(LEGACY_SERVICE_SCOPES))


@dataclass(frozen=True)
class PlannedOrganization:
    organization_id: str
    name: str
    source_tenant_id: str


@dataclass(frozen=True)
class PlannedCredential:
    credential_id: str
    organization_id: str
    name: str
    key_hash: str
    kind: str
    scopes: tuple[str, ...]
    status: str
    created_at: str
    revoked_at: str | None


@dataclass(frozen=True)
class OrphanRecord:
    kind: str
    record_id: str
    tenant_id: str
    detail: str


@dataclass
class MigrationPlan:
    organizations: list[PlannedOrganization] = field(default_factory=list)
    credentials: list[PlannedCredential] = field(default_factory=list)
    owned_documents: int = 0
    jobs: int = 0
    results: int = 0
    reservations: int = 0
    provider_responses: int = 0
    blob_hashes: int = 0
    duplicate_hashes_across_organizations: int = 0
    orphans: list[OrphanRecord] = field(default_factory=list)
    users_created: int = 0
    source_fingerprint: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return bool(self.orphans)


def _connect_readonly(path: Path) -> sqlite3.Connection:
    resolved = assert_not_live_path(path)
    if not resolved.is_file():
        raise FileNotFoundError(resolved)
    connection = sqlite3.connect(f"file:{resolved}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _fingerprint(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def plan_from_sqlite(*, serving_db: Path, documents_db: Path | None = None) -> MigrationPlan:
    serving_path = assert_not_live_path(serving_db)
    document_path = assert_not_live_path(documents_db) if documents_db is not None else None
    plan = MigrationPlan()
    serving = _connect_readonly(serving_path)
    try:
        tenants: set[str] = set()
        for row in serving.execute("SELECT key_id, tenant_id, key_hash, label, created_at, revoked_at FROM api_keys"):
            tenant_id = str(row["tenant_id"]).strip()
            if not tenant_id:
                plan.orphans.append(OrphanRecord("api_key", str(row["key_id"]), "", "empty tenant_id"))
                continue
            tenants.add(tenant_id)
            revoked_at = None if row["revoked_at"] is None else str(row["revoked_at"])
            plan.credentials.append(
                PlannedCredential(
                    credential_id=str(row["key_id"]),
                    organization_id=tenant_id,
                    name=str(row["label"]),
                    key_hash=str(row["key_hash"]),
                    kind="legacy_migrated",
                    scopes=LEGACY_SCOPES,
                    status="revoked" if revoked_at else "active",
                    created_at=str(row["created_at"]),
                    revoked_at=revoked_at,
                )
            )
        owned = {
            (str(row["tenant_id"]), str(row["document_id"])): row
            for row in serving.execute("SELECT tenant_id, document_id, sha256 FROM owned_documents")
        }
        plan.owned_documents = len(owned)
        for tenant_id, _document_id in owned:
            if tenant_id.strip():
                tenants.add(tenant_id)
            else:
                plan.orphans.append(OrphanRecord("owned_document", _document_id, tenant_id, "empty tenant_id"))
        hash_orgs: dict[str, set[str]] = {}
        for (tenant_id, _document_id), row in owned.items():
            hash_orgs.setdefault(str(row["sha256"]), set()).add(tenant_id)
        plan.duplicate_hashes_across_organizations = sum(1 for orgs in hash_orgs.values() if len(orgs) > 1)
        jobs = list(serving.execute("SELECT job_id, tenant_id, document_id FROM jobs"))
        plan.jobs = len(jobs)
        for row in jobs:
            tenant_id = str(row["tenant_id"])
            document_id = str(row["document_id"])
            tenants.add(tenant_id)
            if (tenant_id, document_id) not in owned:
                plan.orphans.append(
                    OrphanRecord(
                        "job",
                        str(row["job_id"]),
                        tenant_id,
                        "job has no matching owned_documents row",
                    )
                )
        plan.results = serving.execute("SELECT COUNT(*) FROM job_results").fetchone()[0]
        plan.reservations = serving.execute("SELECT COUNT(*) FROM budget_reservations").fetchone()[0]
        plan.provider_responses = serving.execute("SELECT COUNT(*) FROM provider_responses").fetchone()[0]
        job_ids = {str(row["job_id"]) for row in jobs}
        for row in serving.execute("SELECT job_id FROM job_results"):
            if str(row["job_id"]) not in job_ids:
                plan.orphans.append(OrphanRecord("job_result", str(row["job_id"]), "", "result has no job"))
        for row in serving.execute("SELECT reservation_id, job_id FROM budget_reservations"):
            if str(row["job_id"]) not in job_ids:
                plan.orphans.append(
                    OrphanRecord("reservation", str(row["reservation_id"]), "", "reservation has no job")
                )
        for tenant_id in sorted(tenants):
            if not tenant_id.strip():
                continue
            plan.organizations.append(
                PlannedOrganization(organization_id=tenant_id, name=tenant_id, source_tenant_id=tenant_id)
            )
    finally:
        serving.close()

    blob_hashes: set[str] = set()
    paths = [serving_path]
    if document_path is not None:
        paths.append(document_path)
        documents = _connect_readonly(document_path)
        try:
            blob_hashes = {str(row["sha256"]) for row in documents.execute("SELECT sha256 FROM documents")}
        finally:
            documents.close()
        owned_hashes = {str(row["sha256"]) for row in owned.values()}
        missing_blobs = sorted(owned_hashes - blob_hashes)
        for sha256 in missing_blobs:
            plan.orphans.append(OrphanRecord("blob", sha256, "", "owned document hash is missing from the document index"))
    plan.blob_hashes = len(blob_hashes)
    plan.users_created = 0
    plan.source_fingerprint = _fingerprint(paths)
    plan.notes = [
        "Existing tenant_id values become organization ids.",
        "API keys become legacy_migrated machine credentials with data-plane scopes only.",
        "No human user is created from an API key.",
        "Duplicate content hashes across organizations keep every ownership row.",
        "Orphaned jobs or blobs block cutover. Ownership is not invented.",
        "Live serving databases are not modified.",
    ]
    return plan
