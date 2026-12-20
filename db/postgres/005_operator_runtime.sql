-- Operator runtime. Phase 17.6.
-- Operator access is distinct from customer API credentials.
-- The operator role remains NOBYPASSRLS. Cross-tenant operator reads use
-- explicit operator policies or SECURITY DEFINER lookups.

ALTER ROLE contractiq_operator LOGIN;

GRANT SELECT, INSERT, UPDATE ON
    organizations, api_credentials, blob_objects, owned_documents, jobs,
    budget_reservations, provider_responses, job_results, organization_budgets,
    usage_ledger, audit_events
TO contractiq_operator;
GRANT SELECT, INSERT, UPDATE ON platform_budget TO contractiq_operator;

CREATE POLICY organizations_operator_write ON organizations
    FOR ALL TO contractiq_operator
    USING (true)
    WITH CHECK (true);

CREATE POLICY api_credentials_operator ON api_credentials
    FOR ALL TO contractiq_operator
    USING (true)
    WITH CHECK (true);

CREATE POLICY jobs_operator ON jobs
    FOR ALL TO contractiq_operator
    USING (true)
    WITH CHECK (true);

CREATE POLICY owned_documents_operator ON owned_documents
    FOR SELECT TO contractiq_operator
    USING (true);

CREATE POLICY budget_reservations_operator ON budget_reservations
    FOR ALL TO contractiq_operator
    USING (true)
    WITH CHECK (true);

CREATE POLICY provider_responses_operator ON provider_responses
    FOR ALL TO contractiq_operator
    USING (true)
    WITH CHECK (true);

CREATE POLICY job_results_operator ON job_results
    FOR ALL TO contractiq_operator
    USING (true)
    WITH CHECK (true);

CREATE POLICY organization_budgets_operator ON organization_budgets
    FOR ALL TO contractiq_operator
    USING (true)
    WITH CHECK (true);

CREATE POLICY usage_ledger_operator ON usage_ledger
    FOR ALL TO contractiq_operator
    USING (true)
    WITH CHECK (true);

CREATE OR REPLACE FUNCTION lookup_credential_organization(p_credential_id TEXT)
RETURNS TEXT
LANGUAGE sql
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT organization_id FROM api_credentials WHERE id = p_credential_id
$$;

REVOKE ALL ON FUNCTION lookup_credential_organization(TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION lookup_credential_organization(TEXT) TO contractiq_operator;
GRANT EXECUTE ON FUNCTION list_expired_leases(TIMESTAMPTZ) TO contractiq_operator;
GRANT EXECUTE ON FUNCTION platform_holds() TO contractiq_operator;
