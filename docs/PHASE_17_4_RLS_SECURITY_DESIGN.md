# Phase 17.4 RLS security design

19 December 2026.

Row-level security is a second boundary. Application authorization from Phase 17.3 remains required. Adding `organization_id` columns alone does not isolate tenants.

## 1. Tenant context

Each request or worker transaction must set:

```sql
BEGIN;
SELECT set_config('app.organization_id', resolved_organization_id, true);
-- queries
COMMIT;
```

`set_config(..., true)` is transaction-local, equivalent to `SET LOCAL`. The organization id comes from the authenticated credential or membership, or from the stored job after a worker claim. It never comes from a client field.

## 2. Fail closed

Policies use:

```sql
organization_id = NULLIF(current_setting('app.organization_id', true), '')
```

If the setting is missing, `current_setting(..., true)` returns NULL, `NULLIF` stays NULL, and the comparison is unknown. The query returns no tenant rows. Disposable tests confirmed that `contractiq_app` sees zero `owned_documents` and zero `jobs` without context.

## 3. Connection-pool leakage

A pooled connection can retain session state. `SET LOCAL` / `set_config(..., true)` ends with the transaction. The next borrower must begin a new transaction and set context again.

The isolation test committed an `org-a` transaction, then queried again as `contractiq_app` with no context and saw zero rows.

Never use session-level `SET app.organization_id` on a pooled connection.

## 4. Roles

- `contractiq_app`, `contractiq_worker`, and `contractiq_operator` are `NOBYPASSRLS`.
- `FORCE ROW LEVEL SECURITY` is set so table owners cannot skip policies by accident.
- Superuser and `contractiq_migrator` are migration tools, not request roles.
- Tests confirmed `contractiq_app` is neither superuser nor `BYPASSRLS`.

## 5. Worker context

`claim_next_job` is `SECURITY DEFINER` with a pinned `search_path`. It returns `job_id`, `organization_id`, and `document_id` from the stored job. The worker then sets `app.organization_id` to that stored value.

The worker role cannot read `job_results` until that context is set. After context is set, it sees only that organization's result.

The live worker does not call this function yet.

## 6. Joins, subqueries, and ownership

RLS applies to each table in a join. A forgotten predicate on one side still cannot reveal another organization's rows when both tables are protected.

The composite foreign key from `jobs` to `owned_documents(organization_id, document_id)` blocks a cross-organization job even if a migrator session bypasses RLS. Disposable tests rejected that insert.

Results, reservations, provider responses, and evidence rows carry the same `organization_id` as the job. Serving integration must copy that value from the job row, not from the client.

## 7. Policy examples

```sql
CREATE POLICY owned_documents_isolation ON owned_documents
    FOR ALL TO contractiq_app, contractiq_worker
    USING (organization_id = NULLIF(current_setting('app.organization_id', true), ''))
    WITH CHECK (organization_id = NULLIF(current_setting('app.organization_id', true), ''));
```

A write that sets another organization's id fails `WITH CHECK`. The disposable test attempted that insert as `org-a` and PostgreSQL rejected it.

## 8. What RLS does not do

- It does not authenticate API keys.
- It does not enforce owner/admin/member roles.
- It does not replace the worker ownership check before a blob read.
- It does not protect `blob_objects` by itself. Object reads still need an ownership row.
- It does not run on the current SQLite demo.

Application checks and RLS are both required after serving integration.
