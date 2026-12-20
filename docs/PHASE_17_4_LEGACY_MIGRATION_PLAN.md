# Phase 17.4 legacy migration plan

19 December 2026.

This plan copies the current SQLite serving model into PostgreSQL later. This phase only plans and validates against disposable fixtures. Live serving files were not opened.

## 1. Source-to-target mapping

| Source | Target |
| --- | --- |
| distinct `api_keys.tenant_id`, `owned_documents.tenant_id`, `jobs.tenant_id` | `organizations.id` |
| `api_keys.key_id` | `api_credentials.id` |
| `api_keys.key_hash` | `api_credentials.key_hash` |
| `api_keys.label` | `api_credentials.name` |
| `api_keys.revoked_at` | credential status and `revoked_at` |
| `owned_documents` | `owned_documents` with `organization_id` and `blob_sha256` |
| `documents.sqlite` hashes | `blob_objects` |
| `jobs.tenant_id` | `jobs.organization_id` |
| `job_results` | `job_results` plus `organization_id` copied from the job |
| `budget_reservations` | reservations plus `organization_id` copied from the job |
| `provider_responses` | responses plus `organization_id` copied from the job |
| current global cap | `platform_budget` |

Migrated credentials use kind `legacy_migrated` and the current data-plane scopes only. No key becomes a user. No key receives owner or admin scopes.

## 2. Ordering

1. Create roles and schema.
2. Insert organizations from distinct tenant ids.
3. Insert blob objects from the document index.
4. Insert owned documents.
5. Insert jobs. Stop if a job has no ownership row.
6. Insert results, reservations, and provider responses, copying organization from the job.
7. Insert credentials.
8. Insert organization budget rows only after an operator sets caps. Do not invent a tenant cap from the global value without review.
9. Validate counts and checksums.
10. Switch serving only after validation.

Users and memberships are not created from keys. Human owners are invited later.

## 3. Idempotency

`migration_runs.source_fingerprint` is a SHA-256 of the source files. A repeated plan with the same fingerprint is a no-op after a successful apply. Target inserts use the current primary keys so a retry cannot create a second copy of the same key or job.

## 4. Validation and reconciliation

Compare:

- organization count to distinct tenant ids
- credential count and key-hash set
- owned document count
- job, result, reservation, and response counts
- blob hash set
- revoked key count

Also verify:

- every job joins to `owned_documents`
- every result and reservation joins to a job
- migrated scopes exclude membership and credential administration
- no plaintext key is written

`contractiq.persistence.migrate_plan.plan_from_sqlite` performs the read-only checks on an explicit fixture path. It refuses live serving and demo paths.

## 5. Orphans and duplicates

Current SQLite has no foreign key from jobs to ownership. An orphan job blocks cutover. The planner records it and does not invent an organization or document.

The same PDF hash may be owned by two organizations. Both ownership rows are kept. Current local storage shares one blob. The recommended SaaS write path stores organization-prefixed objects, so migration copies bytes per ownership rather than dropping a tenant's file.

A missing blob for an owned hash also blocks cutover.

## 6. Rollback

Until cutover, SQLite remains authoritative. Rollback is: keep the API and worker on SQLite, leave PostgreSQL unused, and do not rewrite experiment databases.

After a future cutover, rollback restores the previous process configuration and the pre-cutover SQLite backup. PostgreSQL is not written back into historical research files.

## 7. Cutover and downtime

Recommended later cutover:

1. Announce a short write pause.
2. Stop API writes and worker claims.
3. Copy from a consistent SQLite backup, not from a live writer.
4. Validate.
5. Start API and worker against PostgreSQL.
6. Keep the SQLite backup until the new store is accepted.

This phase does not perform that cutover.

## 8. Evidence from this phase

Fixture planning mapped two tenants that share one content hash, created zero users, and kept legacy scopes. An orphan job blocked the plan. Live demo paths were refused.
