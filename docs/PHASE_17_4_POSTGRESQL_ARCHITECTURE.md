# Phase 17.4 PostgreSQL architecture

19 December 2026.

This phase designs the shared PostgreSQL serving store and adds an isolated schema, planner, and disposable-database tests. It does not migrate the live demo, does not change API or worker behaviour, and does not deploy anything.

## 1. Current implementation

The live store is still SQLite:

| Current object | Implementation fact |
| --- | --- |
| `api_keys` | `tenant_id`, SHA-256 `key_hash`, label, revocation. No organization table |
| `owned_documents` | Primary key `(tenant_id, document_id)`. No foreign key to jobs |
| `jobs` | `tenant_id` and `document_id`. No foreign key to ownership |
| `job_results` | Keyed by `job_id`. Evidence lives inside `fields_json` |
| `budget_reservations` | Keyed by job. No organization column. Holds are global |
| `provider_responses` | Stores provider `content` |
| `documents` in `documents.sqlite` | Global content-hash index. Blob GC reads this file, not `owned_documents` |
| Worker read | `documents.get(job.document_id)` with no ownership re-check |

Phase 17.3 identity modules remain isolated from this serving path.

## 2. Target database

One shared PostgreSQL database. Every tenant-owned row carries `organization_id`. Research SQLite files stay separate.

Schema files:

- `db/postgres/001_schema.sql`
- `db/postgres/002_roles_and_rls.sql`
- `db/postgres/003_worker_claim.sql`

### Tables

| Table | Ownership | Notes |
| --- | --- | --- |
| `organizations` | self | `id` is the current `tenant_id` after migration |
| `users` | none | Human identity. No passwords |
| `memberships` | `organization_id` | One active membership per user and organization. One active owner |
| `api_credentials` | `organization_id` | Hash only. `legacy_migrated` or `organization_service` |
| `blob_objects` | none | Physical object metadata keyed by SHA-256 |
| `owned_documents` | `organization_id` | `(organization_id, document_id)` plus `blob_sha256` |
| `jobs` | `organization_id` | Composite FK to `owned_documents` |
| `job_results` | `organization_id` | Current result payload, including `fields_json` |
| `evidence_records` | `organization_id` | Normalized quotes for later extraction from `fields_json` |
| `budget_reservations` | `organization_id` | Same states as today, including `uncertain` |
| `organization_budgets` | `organization_id` | Tenant cap |
| `platform_budget` | platform | Global cap |
| `usage_ledger` | `organization_id` | Append-only accounting |
| `provider_responses` | `organization_id` | Bound to job and reservation |
| `audit_events` | optional `organization_id` | Hash-chained admin events |
| `migration_runs` | none | Idempotent migration bookkeeping |

`users` and `blob_objects` are not tenant-row tables. A user becomes tenant-visible through membership. A blob becomes readable only after an ownership check.

## 3. Keys, constraints, and deletes

- Primary keys are stable text ids, matching current serving ids where possible.
- `api_credentials.key_hash` is unique.
- `owned_documents` primary key is `(organization_id, document_id)`.
- `jobs(organization_id, document_id)` references `owned_documents`. A job cannot point at another organization's document.
- Deletes are `ON DELETE RESTRICT`. Organization removal cannot silently erase contracts.
- Partial unique indexes keep one active membership and one active owner.

## 4. Indexes

- `jobs (status, created_at)` for claim
- `jobs (organization_id, created_at)` for tenant lists
- `owned_documents (blob_sha256)` for reference counts
- `budget_reservations (organization_id, state)` for holds
- `usage_ledger (organization_id, created_at)`
- `audit_events (organization_id, occurred_at)`
- `evidence_records (organization_id, job_id)`

## 5. Transaction boundaries

Keep the current serving rules:

- Authenticate, then write ownership or jobs in one transaction.
- Claim a job with `FOR UPDATE SKIP LOCKED`.
- Reserve budget under row locks on the organization budget and the platform budget.
- Mark dispatch before the provider call.
- Store the provider response before returning it to the pipeline.
- Uncertain dispatched work stays held. It is not blindly retried.

`NUMERIC(20, 10)` replaces the current text decimals. Migration must convert values exactly and reject malformed amounts.

## 6. Roles

| Role | Purpose | RLS |
| --- | --- | --- |
| `contractiq_migrator` | Schema changes and copy | `BYPASSRLS` |
| `contractiq_app` | API requests | enforced |
| `contractiq_worker` | Job execution | enforced after claim |
| `contractiq_operator` | Limited admin reads | no customer document grants in this design |

The application role is not the table owner and cannot bypass RLS.

## 7. What this phase does not do

- No live SQLite migration
- No serving integration
- No connection pool in the API
- No cloud database
- Evidence rows are designed, not backfilled from historical results

Disposable PostgreSQL tests apply this schema in Docker. The live demo continues to use SQLite.
