# Phase 17.5 PostgreSQL serving integration

19 December 2026.

This phase wires the Phase 17.4 PostgreSQL schema into the serving API and worker behind an explicit backend switch. The SQLite demo remains the default. Live SQLite data was not migrated. Object storage, cloud deployment, and human login were not started. Nothing was committed or pushed.

Production readiness remains **NOT READY**.

## 1. Compatibility boundaries

The current repository, not the historical notes, defined the boundary:

| Surface | SQLite demo | PostgreSQL serving |
| --- | --- | --- |
| Default backend | `CONTRACTIQ_DATABASE_BACKEND=sqlite` | Opt-in only |
| Store | `ServingStore` at `data_dir/serving/serving.sqlite` | `PostgresServingStore` |
| API routes | Call store methods. No SQL | Same routes. No SQL |
| Auth | Hashed `X-API-Key` | Hashed credential resolved through `resolve_api_credential` |
| Tenant identity | Key `tenant_id` | Credential `organization_id` |
| Budget | Global `holds()` vs `CONTRACTIQ_SERVING_BUDGET_USD` | Organization cap under the platform cap |
| Blobs | Local `documents.sqlite` and `{sha256}.pdf` | Same local blob store. Ownership lives in PostgreSQL |
| Admin CLI | SQLite | Still SQLite |
| Backup | SQLite snapshot | Still SQLite |
| Human login | None | Still unimplemented |

The authoritative demo directory and its database were not opened by tests, migrations, or this phase.

## 2. Persistence boundary

`open_serving_store` selects the backend. Routes continue to call store methods.

PostgreSQL access goes through `PostgresPool`:

- Connections are checked out from a bounded pool.
- Each unit of work uses an explicit transaction.
- Organization context is `set_config('app.organization_id', ..., true)`, which is transaction-local.
- Missing context fails closed. Tenant policies compare against `NULLIF(current_setting('app.organization_id', true), '')`.
- Connections run `DISCARD ALL` before returning to the pool. A failed reset closes the connection.
- Serving roles are `contractiq_app` and `contractiq_worker`, both `NOBYPASSRLS`.
- `contractiq_migrator` remains the separate `BYPASSRLS` administrative role.

Authentication and worker recovery cannot set organization context until the credential or expired job is known. Those lookups use `SECURITY DEFINER` functions with a pinned `search_path`:

- `resolve_api_credential`
- `claim_next_job`
- `list_expired_leases`
- `lookup_job`
- `platform_holds`

`EXECUTE` on those functions is granted only to the roles that need them.

## 3. API integration

When the PostgreSQL backend is selected, the API persists:

- Organization-bound machine credentials
- Document ownership
- Job creation and retrieval
- Result retrieval
- Platform and organization budget checks

Organization identity comes from the verified credential. Routes still pass `tenant.tenant_id` from `authenticate`. A client-supplied organization id is not accepted.

Cross-organization document, job, and result reads remain `404 not_found`.

`create_job` checks ownership and inserts the job in one transaction. A job without a matching ownership row is not created. Upload still writes the local blob first, then records ownership. A failed ownership write leaves an unreferenced local blob, which is not visible through the API. Private object storage remains a later phase.

## 4. Worker integration

The worker claims through `claim_next_job`. Organization context is taken from the claimed job row.

Before reading a blob, the worker checks `document_for(job.tenant_id, job.document_id)`. A missing ownership row fails the job as `not_found` and does not call the provider.

`mark_dispatched` now requires the current unexpired `lease_owner`. A stale worker receives `409 lease_lost`. The previous implementation updated by `job_id` alone.

If a test injects a clock into `run_once`, dispatch uses that same clock. Production dispatch still uses wall-clock time.

Uncertain outcomes are unchanged:

- After dispatch, a lost or unconfirmed provider result becomes `outcome_unknown`.
- The reservation is held as `uncertain`.
- The worker does not retry the provider call.
- Serving clients still use `max_retries=0`.

PostgreSQL reconciliation through `settle_open_reservations` is not enabled in this phase. Operator reconcile remains the SQLite admin path.

## 5. Organization budgets

PostgreSQL reservation locks the platform budget row and the organization budget row, then checks both caps in one transaction.

- Platform maximum remains available.
- Organization caps are enforced beneath it.
- Concurrent reservations cannot both consume the last remaining organization capacity.
- Commit, release, and uncertain holds keep the existing ledger meanings.
- Provider cost is written against the job's organization.
- `set_organization_budget` writes an audit event.

The SQLite demo still uses the global serving budget.

## 6. Identity boundary

Phase 17.3 distinctions are preserved:

- Human authentication is not inferred from an API key.
- Organization membership is not a machine credential.
- Machine credentials authenticate serving requests.

PostgreSQL `create_key` stores `legacy_migrated` credentials with `LEGACY_SERVICE_SCOPES` only: document upload and read, job create and read, result read. Those keys do not receive membership, credential-admin, or operator scopes.

Human login through a managed identity provider is **unimplemented**. `bind_verified_human` still requires an already verified user and does not check a password. This phase does not add custom password authentication.

## 7. What did not change

- Prompt `v001`
- Schema `1.0.0`
- Parser behaviour
- Serving retry policy
- Semantic support, which remains `not_evaluated`
- OCR, which remains detection only
- Historical CUAD results and evaluation logic
- Live SQLite demo data

## 8. Remaining limitations

- The default demo is still SQLite.
- Live data has not been migrated.
- Blobs remain on local disk.
- Admin, backup, and reconcile CLIs still open SQLite.
- Human OIDC login is unimplemented.
- PostgreSQL operator reconcile is unimplemented.
- Audit event hashes are recorded, but the chain is not yet a verified append-only ledger.
- Disposable PostgreSQL uses local Docker trust authentication. Production role passwords and network controls are unset.
- Two API processes and two worker processes have not been deployed against a shared cloud database.

Stop here. Do not begin live migration or cloud deployment.
