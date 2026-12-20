# Phase 17.3 migration strategy

19 December 2026.

This strategy moves the current tenant API-key model to organizations without changing the live SQLite database in this phase.

## 1. Compatibility rule

The current demo must keep working:

- `X-API-Key` authentication stays in `ServingStore.authenticate`
- `api_keys.tenant_id` remains the live tenant identifier
- public document, job, and result reads stay tenant-scoped
- the local admin CLI continues to create and revoke keys
- historical experiment data is untouched

This phase does not alter `serving.sqlite`.

## 2. Mapping

| Current value | Future value |
| --- | --- |
| `api_keys.tenant_id` | `organizations.id` |
| `api_keys.key_id` | credential `id` |
| `api_keys.key_hash` | credential `key_hash` |
| `api_keys.label` | credential `name` |
| `api_keys.created_at` | credential `created_at` |
| `api_keys.revoked_at` | credential `revoked_at` and status |
| `owned_documents.tenant_id` | `organization_id` |
| `jobs.tenant_id` | `organization_id` |

Each distinct current tenant string becomes one organization with the same identifier. That keeps existing ownership rows valid.

## 3. Credential ceiling

Existing API credentials must not silently gain broader permissions.

Current keys can:

- upload and read documents owned by their tenant
- create jobs
- read job status and results

Current keys cannot:

- manage members
- create or revoke other keys through the public API
- suspend an organization
- read another tenant's resources

Migrated credentials therefore receive only `LEGACY_SERVICE_SCOPES`:

- `document.upload`
- `document.read`
- `job.create`
- `job.read`
- `result.read`

They are machine credentials of kind `legacy_migrated`. No human user is created from a key. A later owner invitation is a separate operator or identity-provider step.

`contractiq.access.migration.plan_legacy_migration` builds this plan from in-memory rows. It does not open the live database.

## 4. Staged migration

### Stage A — this phase

- Isolated identity modules and tests
- Documentation of the target model
- Live serving unchanged

### Stage B — PostgreSQL serving store

- Create organization, user, membership, credential, and audit tables
- Copy `api_keys` into credentials with the legacy scope ceiling
- Copy distinct `tenant_id` values into organizations
- Add `organization_id` beside or in place of `tenant_id` on ownership and jobs
- Keep dual-read during cutover if needed: authenticate the hash, then resolve organization

### Stage C — serving integration

- API authentication returns an organization principal
- Authorization uses the centralized checker
- Worker validates job and document organization before reading a blob
- Admin CLI writes audit events
- Existing demo keys continue to authenticate

### Stage D — human identity

- Integrate a managed OIDC provider
- Invite the first owner for each organization
- Keep machine credentials separate from human sessions

Do not start Stage B in this phase.

## 5. Cutover checks

Before any live credential is treated as an organization credential:

1. Every current `tenant_id` has one organization row.
2. Every current key hash maps to one credential.
3. Revoked keys remain revoked.
4. Migrated credentials cannot call membership or credential actions.
5. Cross-organization document, job, and result reads still fail closed.
6. The demo key still uploads, extracts, and reads its own results.
7. Rollback restores the previous API process without rewriting experiment databases.

## 6. What this phase refuses to do

- No SQLite `ALTER TABLE` on the live serving database
- No rewrite of `api_keys`
- No automatic creation of owner users from demo keys
- No expansion of demo key permissions
- No PostgreSQL migration
- No change to extraction, prompts, or evaluation
