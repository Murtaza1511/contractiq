-- ContractIQ PostgreSQL serving schema. Phase 17.4.
-- This file is the target schema. It is not applied to the live demo.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE organizations (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('active', 'suspended')),
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('active', 'disabled')),
    idp_subject TEXT UNIQUE,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE memberships (
    id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    role TEXT NOT NULL CHECK (role IN ('owner', 'admin', 'member')),
    status TEXT NOT NULL CHECK (status IN ('active', 'removed')),
    created_at TIMESTAMPTZ NOT NULL
);

CREATE UNIQUE INDEX memberships_one_active
    ON memberships (organization_id, user_id)
    WHERE status = 'active';

CREATE UNIQUE INDEX memberships_one_active_owner
    ON memberships (organization_id)
    WHERE status = 'active' AND role = 'owner';

CREATE TABLE api_credentials (
    id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    name TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('active', 'revoked')),
    kind TEXT NOT NULL CHECK (kind IN ('legacy_migrated', 'organization_service')),
    scopes TEXT[] NOT NULL,
    created_by_user_id TEXT REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ,
    last_used_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ,
    CHECK (
        (status = 'revoked' AND revoked_at IS NOT NULL)
        OR (status = 'active' AND revoked_at IS NULL)
    )
);

CREATE TABLE blob_objects (
    sha256 TEXT PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    byte_size BIGINT NOT NULL CHECK (byte_size > 0),
    storage_key TEXT NOT NULL UNIQUE,
    encryption_key_id TEXT,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE owned_documents (
    organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    document_id TEXT NOT NULL,
    blob_sha256 TEXT NOT NULL REFERENCES blob_objects(sha256) ON DELETE RESTRICT,
    filename TEXT NOT NULL,
    byte_size BIGINT NOT NULL CHECK (byte_size > 0),
    created_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (organization_id, document_id)
);

CREATE INDEX owned_documents_blob ON owned_documents (blob_sha256);

CREATE TABLE jobs (
    job_id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    status TEXT NOT NULL,
    error_code TEXT,
    lease_owner TEXT,
    lease_expires_at TIMESTAMPTZ,
    provider_dispatched BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    FOREIGN KEY (organization_id, document_id)
        REFERENCES owned_documents (organization_id, document_id)
        ON DELETE RESTRICT
);

CREATE INDEX jobs_claim ON jobs (status, created_at);
CREATE INDEX jobs_organization ON jobs (organization_id, created_at);

CREATE TABLE budget_reservations (
    reservation_id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE RESTRICT,
    estimated_usd NUMERIC(20, 10) NOT NULL,
    reserved_usd NUMERIC(20, 10) NOT NULL,
    provider_usd NUMERIC(20, 10),
    debited_usd NUMERIC(20, 10),
    state TEXT NOT NULL CHECK (state IN ('reserved', 'committed', 'released', 'uncertain')),
    note TEXT,
    dispatched BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX budget_reservations_org_state ON budget_reservations (organization_id, state);

CREATE TABLE provider_responses (
    request_id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE RESTRICT,
    reservation_id TEXT REFERENCES budget_reservations(reservation_id) ON DELETE RESTRICT,
    generation_id TEXT,
    actual_model TEXT,
    provider TEXT,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    provider_usd NUMERIC(20, 10),
    content TEXT NOT NULL,
    document_sha256 TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE job_results (
    job_id TEXT PRIMARY KEY REFERENCES jobs(job_id) ON DELETE RESTRICT,
    organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    prompt_sha1 TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    parser_name TEXT NOT NULL,
    parser_version TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    actual_model TEXT,
    generation_id TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    estimated_usd NUMERIC(20, 10),
    provider_usd NUMERIC(20, 10),
    debited_usd NUMERIC(20, 10),
    fields_json TEXT NOT NULL,
    issues_json TEXT NOT NULL
);

CREATE TABLE evidence_records (
    id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE RESTRICT,
    field_id TEXT NOT NULL,
    quote TEXT NOT NULL,
    page INTEGER,
    start_offset INTEGER,
    end_offset INTEGER,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX evidence_records_job ON evidence_records (organization_id, job_id);

CREATE TABLE organization_budgets (
    organization_id TEXT PRIMARY KEY REFERENCES organizations(id) ON DELETE RESTRICT,
    cap_usd NUMERIC(20, 10) NOT NULL CHECK (cap_usd >= 0),
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE platform_budget (
    id SMALLINT PRIMARY KEY CHECK (id = 1),
    cap_usd NUMERIC(20, 10) NOT NULL CHECK (cap_usd >= 0),
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE usage_ledger (
    entry_id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    job_id TEXT REFERENCES jobs(job_id) ON DELETE RESTRICT,
    reservation_id TEXT REFERENCES budget_reservations(reservation_id) ON DELETE RESTRICT,
    entry_type TEXT NOT NULL CHECK (entry_type IN ('reserve', 'commit', 'release', 'uncertain_hold', 'adjustment')),
    amount_usd NUMERIC(20, 10) NOT NULL,
    actor_kind TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX usage_ledger_org ON usage_ledger (organization_id, created_at);

CREATE TABLE audit_events (
    event_id TEXT PRIMARY KEY,
    occurred_at TIMESTAMPTZ NOT NULL,
    actor_kind TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    organization_id TEXT REFERENCES organizations(id) ON DELETE RESTRICT,
    action TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    outcome TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    prev_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL
);

CREATE INDEX audit_events_org ON audit_events (organization_id, occurred_at);

CREATE TABLE migration_runs (
    run_id TEXT PRIMARY KEY,
    source_fingerprint TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('planned', 'validated', 'applied', 'rolled_back', 'failed')),
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    notes TEXT
);
