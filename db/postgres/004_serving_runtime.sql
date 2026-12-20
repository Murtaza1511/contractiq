-- Serving runtime helpers. Phase 17.5.
-- Authentication and cross-tenant worker recovery cannot set organization
-- context until the credential or expired job has been resolved.

ALTER ROLE contractiq_app LOGIN;
ALTER ROLE contractiq_worker LOGIN;
ALTER ROLE contractiq_migrator LOGIN;
ALTER ROLE contractiq_operator LOGIN;

GRANT SELECT, INSERT, UPDATE ON platform_budget TO contractiq_app, contractiq_worker, contractiq_migrator;
GRANT SELECT, INSERT, UPDATE ON organization_budgets TO contractiq_app, contractiq_worker, contractiq_operator;
GRANT SELECT, INSERT ON blob_objects TO contractiq_app, contractiq_worker;
GRANT SELECT ON users TO contractiq_app, contractiq_worker;

CREATE OR REPLACE FUNCTION resolve_api_credential(p_key_hash TEXT)
RETURNS TABLE (
    credential_id TEXT,
    organization_id TEXT,
    key_hash TEXT,
    status TEXT,
    expires_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ,
    organization_status TEXT,
    scopes TEXT[]
)
LANGUAGE sql
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        c.id,
        c.organization_id,
        c.key_hash,
        c.status,
        c.expires_at,
        c.revoked_at,
        o.status,
        c.scopes
    FROM api_credentials c
    JOIN organizations o ON o.id = c.organization_id
    WHERE c.key_hash = p_key_hash
$$;

CREATE OR REPLACE FUNCTION list_expired_leases(p_now TIMESTAMPTZ)
RETURNS TABLE (
    job_id TEXT,
    organization_id TEXT,
    status TEXT,
    provider_dispatched BOOLEAN
)
LANGUAGE sql
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT jobs.job_id, jobs.organization_id, jobs.status, jobs.provider_dispatched
    FROM jobs
    WHERE jobs.status IN ('queued', 'reserved', 'running')
      AND jobs.lease_expires_at IS NOT NULL
      AND jobs.lease_expires_at < p_now
$$;

CREATE OR REPLACE FUNCTION lookup_job(p_job_id TEXT)
RETURNS TABLE (
    job_id TEXT,
    organization_id TEXT,
    document_id TEXT,
    requested_model TEXT,
    status TEXT,
    error_code TEXT,
    lease_owner TEXT,
    lease_expires_at TIMESTAMPTZ,
    provider_dispatched BOOLEAN,
    created_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ
)
LANGUAGE sql
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        jobs.job_id,
        jobs.organization_id,
        jobs.document_id,
        jobs.requested_model,
        jobs.status,
        jobs.error_code,
        jobs.lease_owner,
        jobs.lease_expires_at,
        jobs.provider_dispatched,
        jobs.created_at,
        jobs.updated_at
    FROM jobs
    WHERE jobs.job_id = p_job_id
$$;

CREATE OR REPLACE FUNCTION platform_holds()
RETURNS NUMERIC
LANGUAGE sql
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT COALESCE(SUM(
        CASE
            WHEN state = 'committed' AND debited_usd IS NOT NULL THEN debited_usd
            WHEN state IN ('reserved', 'uncertain') THEN reserved_usd
            ELSE 0
        END
    ), 0)
    FROM budget_reservations
$$;

REVOKE ALL ON FUNCTION resolve_api_credential(TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION list_expired_leases(TIMESTAMPTZ) FROM PUBLIC;
REVOKE ALL ON FUNCTION lookup_job(TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION resolve_api_credential(TEXT) TO contractiq_app;
GRANT EXECUTE ON FUNCTION list_expired_leases(TIMESTAMPTZ) TO contractiq_worker;
GRANT EXECUTE ON FUNCTION lookup_job(TEXT) TO contractiq_worker, contractiq_operator;
GRANT EXECUTE ON FUNCTION claim_next_job(TEXT, INTEGER, TIMESTAMPTZ) TO contractiq_worker;
REVOKE ALL ON FUNCTION platform_holds() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION platform_holds() TO contractiq_app, contractiq_worker;
