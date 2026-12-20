-- Worker claim helper. Organization context comes from the stored job row.
-- The caller must not pass a client organization id.

CREATE OR REPLACE FUNCTION claim_next_job(
    p_lease_owner TEXT,
    p_lease_seconds INTEGER,
    p_now TIMESTAMPTZ DEFAULT NOW()
)
RETURNS TABLE (job_id TEXT, organization_id TEXT, document_id TEXT)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    claimed jobs%ROWTYPE;
BEGIN
    IF p_lease_owner IS NULL OR length(trim(p_lease_owner)) = 0 THEN
        RAISE EXCEPTION 'lease owner is required';
    END IF;
    IF p_lease_seconds IS NULL OR p_lease_seconds <= 0 THEN
        RAISE EXCEPTION 'lease seconds must be positive';
    END IF;

    SELECT *
    INTO claimed
    FROM jobs
    WHERE status = 'queued'
      AND provider_dispatched = FALSE
      AND (lease_expires_at IS NULL OR lease_expires_at < p_now)
    ORDER BY created_at
    LIMIT 1
    FOR UPDATE SKIP LOCKED;

    IF NOT FOUND THEN
        RETURN;
    END IF;

    UPDATE jobs
    SET lease_owner = p_lease_owner,
        lease_expires_at = p_now + make_interval(secs => p_lease_seconds),
        updated_at = p_now
    WHERE jobs.job_id = claimed.job_id
      AND jobs.status = 'queued'
      AND jobs.provider_dispatched = FALSE;

    RETURN QUERY
    SELECT claimed.job_id, claimed.organization_id, claimed.document_id;
END;
$$;

REVOKE ALL ON FUNCTION claim_next_job(TEXT, INTEGER, TIMESTAMPTZ) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION claim_next_job(TEXT, INTEGER, TIMESTAMPTZ) TO contractiq_worker;

-- After a successful claim, the worker must:
--   BEGIN;
--   SELECT set_config('app.organization_id', claimed.organization_id, true);
--   -- read owned_documents and blob metadata for that organization only
--   COMMIT;
-- The organization id is taken from the function result, which is copied from the job row.
