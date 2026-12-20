-- Organization-prefixed object storage. Phase 17.7.
-- Cross-organization physical deduplication is disabled. Each organization
-- owns its own blob_objects row and private storage key.
-- Disposable schemas apply this after 001-005. Live data is not migrated.

ALTER TABLE owned_documents DROP CONSTRAINT IF EXISTS owned_documents_blob_sha256_fkey;

CREATE TABLE blob_objects_org (
    organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    sha256 TEXT NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    byte_size BIGINT NOT NULL CHECK (byte_size > 0),
    storage_key TEXT NOT NULL UNIQUE,
    encryption_key_id TEXT,
    created_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (organization_id, sha256)
);

INSERT INTO blob_objects_org (organization_id, sha256, byte_size, storage_key, encryption_key_id, created_at)
SELECT owned.organization_id, blob.sha256, blob.byte_size, blob.storage_key, blob.encryption_key_id, blob.created_at
FROM blob_objects blob
JOIN owned_documents owned ON owned.blob_sha256 = blob.sha256;

DROP TABLE blob_objects;
ALTER TABLE blob_objects_org RENAME TO blob_objects;

ALTER TABLE owned_documents
    ADD CONSTRAINT owned_documents_blob_fk
    FOREIGN KEY (organization_id, blob_sha256)
    REFERENCES blob_objects (organization_id, sha256)
    ON DELETE RESTRICT;

CREATE INDEX IF NOT EXISTS owned_documents_blob ON owned_documents (blob_sha256);

ALTER TABLE blob_objects ENABLE ROW LEVEL SECURITY;
ALTER TABLE blob_objects FORCE ROW LEVEL SECURITY;

CREATE POLICY blob_objects_isolation ON blob_objects
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY blob_objects_operator ON blob_objects
    FOR ALL TO contractiq_operator
    USING (true)
    WITH CHECK (true);

CREATE TABLE object_cleanup (
    cleanup_id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    storage_key TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX object_cleanup_org ON object_cleanup (organization_id, created_at);

ALTER TABLE object_cleanup ENABLE ROW LEVEL SECURITY;
ALTER TABLE object_cleanup FORCE ROW LEVEL SECURITY;

CREATE POLICY object_cleanup_isolation ON object_cleanup
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY object_cleanup_operator ON object_cleanup
    FOR ALL TO contractiq_operator
    USING (true)
    WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE, DELETE ON blob_objects, owned_documents, object_cleanup
TO contractiq_app, contractiq_worker, contractiq_operator;
