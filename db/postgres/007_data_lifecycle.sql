-- Data lifecycle, deletion outbox, and cleanup leases. Phase 17.8.
-- Disposable schemas apply this after 001-006. Live data is not migrated.

ALTER TABLE owned_documents
    ADD COLUMN deletion_status TEXT NOT NULL DEFAULT 'active'
    CHECK (deletion_status IN ('active', 'pending', 'deleted'));
ALTER TABLE owned_documents
    ALTER COLUMN blob_sha256 DROP NOT NULL;

ALTER TABLE object_cleanup
    ADD COLUMN status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'processing', 'completed', 'failed'));
ALTER TABLE object_cleanup
    ADD COLUMN lease_owner TEXT;
ALTER TABLE object_cleanup
    ADD COLUMN lease_expires_at TIMESTAMPTZ;
ALTER TABLE object_cleanup
    ADD COLUMN last_error TEXT;
ALTER TABLE object_cleanup
    ADD COLUMN updated_at TIMESTAMPTZ;
UPDATE object_cleanup SET updated_at = created_at WHERE updated_at IS NULL;
ALTER TABLE object_cleanup
    ALTER COLUMN updated_at SET NOT NULL;
ALTER TABLE object_cleanup
    ALTER COLUMN updated_at SET DEFAULT NOW();

CREATE INDEX object_cleanup_status ON object_cleanup (status, lease_expires_at);

CREATE TABLE document_deletions (
    deletion_id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    document_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'processing', 'waiting_jobs', 'completed', 'failed')),
    lease_owner TEXT,
    lease_expires_at TIMESTAMPTZ,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE UNIQUE INDEX document_deletions_one_open
    ON document_deletions (organization_id, document_id)
    WHERE status IN ('pending', 'processing', 'waiting_jobs', 'failed');

CREATE INDEX document_deletions_org ON document_deletions (organization_id, status, created_at);

ALTER TABLE document_deletions ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_deletions FORCE ROW LEVEL SECURITY;

CREATE POLICY document_deletions_isolation ON document_deletions
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY document_deletions_operator ON document_deletions
    FOR ALL TO contractiq_operator
    USING (true)
    WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE, DELETE ON document_deletions
TO contractiq_app, contractiq_worker, contractiq_operator;

GRANT SELECT, INSERT, UPDATE, DELETE ON object_cleanup
TO contractiq_operator;

CREATE OR REPLACE FUNCTION list_open_deletion_organizations()
RETURNS TABLE (organization_id TEXT)
LANGUAGE sql
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT DISTINCT document_deletions.organization_id
    FROM document_deletions
    WHERE status IN ('pending', 'processing', 'waiting_jobs')
$$;

REVOKE ALL ON FUNCTION list_open_deletion_organizations() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION list_open_deletion_organizations() TO contractiq_worker, contractiq_operator;
