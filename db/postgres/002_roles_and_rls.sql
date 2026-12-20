-- Roles and row-level security. Phase 17.4.
-- Application roles must not bypass RLS. Migrator is separate.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'contractiq_migrator') THEN
        CREATE ROLE contractiq_migrator NOINHERIT NOSUPERUSER BYPASSRLS NOCREATEDB NOCREATEROLE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'contractiq_app') THEN
        CREATE ROLE contractiq_app NOINHERIT NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'contractiq_worker') THEN
        CREATE ROLE contractiq_worker NOINHERIT NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'contractiq_operator') THEN
        CREATE ROLE contractiq_operator NOINHERIT NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO contractiq_app, contractiq_worker, contractiq_operator, contractiq_migrator;

GRANT SELECT, INSERT, UPDATE, DELETE ON
    organizations, users, memberships, api_credentials, blob_objects, owned_documents,
    jobs, budget_reservations, provider_responses, job_results, evidence_records,
    organization_budgets, usage_ledger, audit_events
TO contractiq_app, contractiq_worker;

GRANT SELECT ON platform_budget TO contractiq_app, contractiq_worker;
GRANT SELECT, INSERT ON audit_events, usage_ledger TO contractiq_operator;
GRANT SELECT ON organizations, memberships, api_credentials, jobs, organization_budgets, usage_ledger, audit_events
TO contractiq_operator;

ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organizations FORCE ROW LEVEL SECURITY;
ALTER TABLE memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE memberships FORCE ROW LEVEL SECURITY;
ALTER TABLE api_credentials ENABLE ROW LEVEL SECURITY;
ALTER TABLE api_credentials FORCE ROW LEVEL SECURITY;
ALTER TABLE owned_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE owned_documents FORCE ROW LEVEL SECURITY;
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs FORCE ROW LEVEL SECURITY;
ALTER TABLE budget_reservations ENABLE ROW LEVEL SECURITY;
ALTER TABLE budget_reservations FORCE ROW LEVEL SECURITY;
ALTER TABLE provider_responses ENABLE ROW LEVEL SECURITY;
ALTER TABLE provider_responses FORCE ROW LEVEL SECURITY;
ALTER TABLE job_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_results FORCE ROW LEVEL SECURITY;
ALTER TABLE evidence_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE evidence_records FORCE ROW LEVEL SECURITY;
ALTER TABLE organization_budgets ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_budgets FORCE ROW LEVEL SECURITY;
ALTER TABLE usage_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_ledger FORCE ROW LEVEL SECURITY;
ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_events FORCE ROW LEVEL SECURITY;

-- users and blob_objects are not tenant-row tables. Access is mediated by
-- membership and ownership joins. Direct blob reads still require an ownership check
-- in the application. blob_objects has no organization_id on purpose.

CREATE POLICY organizations_isolation ON organizations
    FOR ALL TO contractiq_app, contractiq_worker
    USING (id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY memberships_isolation ON memberships
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY api_credentials_isolation ON api_credentials
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY owned_documents_isolation ON owned_documents
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY jobs_isolation ON jobs
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY budget_reservations_isolation ON budget_reservations
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY provider_responses_isolation ON provider_responses
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY job_results_isolation ON job_results
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY evidence_records_isolation ON evidence_records
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY organization_budgets_isolation ON organization_budgets
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY usage_ledger_isolation ON usage_ledger
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY audit_events_isolation ON audit_events
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));

CREATE POLICY organizations_operator ON organizations
    FOR SELECT TO contractiq_operator
    USING (true);

CREATE POLICY audit_events_operator ON audit_events
    FOR SELECT TO contractiq_operator
    USING (true);

-- Missing app.organization_id yields NULL. Comparisons fail closed and return no rows.
-- SET LOCAL must be used inside a transaction so pooled connections cannot leak context.
