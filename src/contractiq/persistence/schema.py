"""Static inspection of the PostgreSQL schema files."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCHEMA_DIR = ROOT / "db" / "postgres"
SCHEMA_FILES = (
    SCHEMA_DIR / "001_schema.sql",
    SCHEMA_DIR / "002_roles_and_rls.sql",
    SCHEMA_DIR / "003_worker_claim.sql",
    SCHEMA_DIR / "004_serving_runtime.sql",
    SCHEMA_DIR / "005_operator_runtime.sql",
    SCHEMA_DIR / "006_object_storage.sql",
    SCHEMA_DIR / "007_data_lifecycle.sql",
)

TENANT_TABLES = (
    "organizations",
    "memberships",
    "api_credentials",
    "blob_objects",
    "owned_documents",
    "object_cleanup",
    "document_deletions",
    "jobs",
    "budget_reservations",
    "provider_responses",
    "job_results",
    "evidence_records",
    "organization_budgets",
    "usage_ledger",
    "audit_events",
)


def schema_sql() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in SCHEMA_FILES)


def validate_schema_text(sql: str | None = None) -> list[str]:
    text = sql if sql is not None else schema_sql()
    problems: list[str] = []
    if "organization_id" not in text:
        problems.append("organization_id is missing from the schema")
    for table in TENANT_TABLES:
        if f"CREATE TABLE {table}" not in text:
            problems.append(f"missing table {table}")
        if f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" not in text:
            problems.append(f"{table} does not enable RLS")
        if f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY" not in text:
            problems.append(f"{table} does not force RLS")
    if "NOBYPASSRLS" not in text:
        problems.append("application roles must be NOBYPASSRLS")
    if "BYPASSRLS" not in text:
        problems.append("migrator role should be separate and may bypass RLS")
    if "current_setting('app.organization_id', true)" not in text:
        problems.append("RLS policies must read transaction-local organization context")
    if "SET search_path = public" not in text:
        problems.append("claim function must pin search_path")
    if "SECURITY DEFINER" not in text:
        problems.append("worker claim must be a security definer function")
    if "FOREIGN KEY (organization_id, document_id)" not in text:
        problems.append("jobs must reference owned documents by organization and document")
    if "legacy_migrated" not in text:
        problems.append("credential kind must include legacy_migrated")
    if "ON DELETE RESTRICT" not in text:
        problems.append("tenant deletes must be restrictive")
    return problems
