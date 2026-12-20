# Phase 17.3 identity architecture

19 December 2026.

This phase designs and implements the minimum organization identity and authorization foundation. It does not migrate SQLite to PostgreSQL, does not change the live serving database, and does not change current API-key authentication. Nothing was committed or pushed.

## 1. Current architecture

The live serving path still uses the Phase 8 model:

| Concern | Current implementation |
| --- | --- |
| Authentication | `X-API-Key` hashed with SHA-256 and compared with `hmac.compare_digest` |
| Tenant identity | `api_keys.tenant_id` on the matched key. The client cannot choose the tenant |
| Documents and jobs | `owned_documents` and `jobs` store `tenant_id`. Public reads filter on that value |
| Results | Joined through `jobs.tenant_id` |
| Admin | Local CLI can create or revoke any key, recover leases, and reconcile jobs |
| Worker | Loads a blob by `job.document_id`. It does not re-check `owned_documents` |
| Budget | `ServingStore.holds()` sums every reservation. The cap is global |
| Users and organizations | None. A tenant is a free string created by `admin.create-key` |

Revoked keys fail closed. Unknown and revoked keys are distinguishable. There is no expiry, no `last_used_at`, and no organization record.

This phase leaves that serving path unchanged so the current demo continues to work.

## 2. Identity model

The isolated foundation lives in `src/contractiq/access/`. It is not imported by `contractiq.api.main`, `dependencies`, `store`, or `worker`.

### Organizations

| Field | Meaning |
| --- | --- |
| `id` | Stable organization identifier |
| `name` | Display name |
| `status` | `active` or `suspended` |
| `created_at` | Creation time |
| `updated_at` | Last status change |

A suspended organization rejects human binding and machine authentication.

### Users

| Field | Meaning |
| --- | --- |
| `id` | Stable user identifier |
| `email` | Unique login email, stored lowercase |
| `status` | `active` or `disabled` |
| `created_at` | Creation time |
| `updated_at` | Last status change |
| `idp_subject` | Optional subject from a future identity provider |

Users do not have passwords in this model. A disabled user cannot bind to an organization.

### Memberships

| Field | Meaning |
| --- | --- |
| `id` | Membership identifier |
| `organization_id` | Organization |
| `user_id` | User |
| `role` | `owner`, `admin`, or `member` |
| `status` | `active` or `removed` |
| `created_at` | Creation time |

One active membership is allowed per user and organization. An organization has one active owner in this minimum model. The last owner cannot be removed or downgraded.

### API credentials

The proposed credential record is:

| Field | Meaning |
| --- | --- |
| `id` | Credential identifier. Current serving uses `key_id` |
| `organization_id` | Owning organization. Current serving uses `tenant_id` |
| `name` | Label |
| `key_hash` | SHA-256 of the plaintext key |
| `status` | `active` or `revoked` |
| `created_at` | Creation time |
| `expires_at` | Optional expiry |
| `last_used_at` | Last successful authentication |
| `revoked_at` | Revocation time |

Plaintext keys are generated once, returned to the caller, and never stored. The isolated directory reuses `contractiq.api.keys`.

### Should credentials stay in `api_keys`?

Yes, for the live demo. `api_keys` already stores a hash, tenant, label, creation time, and revocation time. Replacing that table now would be an incomplete migration and could break current authentication.

Recommended path:

1. Keep `api_keys` as the live serving table until PostgreSQL.
2. Treat `tenant_id` as the future `organization_id`.
3. Add the missing credential columns during the PostgreSQL migration, not in this phase.
4. Keep the isolated credential model as the target shape.

A separate credential entity is the production target. The current table is the compatibility source.

## 3. Authentication design

Three identities must stay distinct.

| Kind | Proof | What it identifies |
| --- | --- | --- |
| Human user | Future managed identity provider session or token | A person |
| Organization membership | Active membership row after the person is verified | Role inside one organization |
| Machine credential | Hashed API key | An organization service credential |

API-key possession is not human user identity. A key does not create a user, and a user login does not mint a key.

### Human authentication recommendation

Do not implement password storage or a custom authentication protocol.

Compare:

| Option | Operational cost | Security notes |
| --- | --- | --- |
| Managed identity provider with OIDC | Lowest for a small team | Password reset, MFA, and session revocation stay with the provider |
| Self-hosted OIDC | Higher | More control, more patching and availability work |
| Custom passwords in ContractIQ | Lowest to start, highest later | Password storage, reset, MFA, and breach response become this project's problem |

Least operationally expensive secure option: a managed OIDC-compatible identity provider for humans, plus the existing hashed API keys for machines. This phase does not integrate a provider. `bind_verified_human` accepts a user id only after an external verifier has already authenticated that person.

### Machine authentication

The isolated authenticator hashes the presented key, looks up the credential, then checks revocation, expiry, and organization status. Organization id comes from the stored credential. It is never taken from the request body or URL.

## 4. Authorization

`contractiq.access.authorization.authorize` is the centralized decision point for the isolated model.

Rules:

- Every tenant-owned resource has an organization id in storage.
- A client-supplied organization id is ignored.
- Cross-organization reads return `not_found`, matching the current public API.
- Membership, credential, user, and organization status are re-read on each check.
- Machine credentials keep the current data-plane scopes only.
- Operator actions cannot read customer documents or results.

Worker execution is a separate principal. `validate_job_execution` requires the stored job organization, the stored job document, and an ownership row for that same organization.

The live worker does not call this check yet. That remains a serving integration task after this foundation.

## 5. Audit events

The isolated audit log is append-only and hash-chained. It records:

- credential creation and revocation
- membership add, remove, and role change
- organization creation and suspension
- user creation and disable

It stores actor, organization, action, target, outcome, and non-sensitive metadata. It rejects keys such as `api_key`, `plaintext`, `content`, `fields`, and provider payload names. Document contents, extracted values, secrets, and provider payloads are out of scope.

Tampering with a stored event breaks `AuditLog.verify()`.

## 6. What is implemented now

Implemented in isolation:

- organization, user, membership, credential, and audit records
- machine authentication with revoke, expiry, and organization suspension
- human binding after external verification
- role and scope authorization
- worker ownership validation
- legacy migration planner that does not open `serving.sqlite`

Not implemented in this phase:

- live FastAPI wiring
- SQLite schema changes
- PostgreSQL tables or RLS
- managed identity provider integration
- tenant budgets
- public credential-management API

## 7. PostgreSQL later

When serving moves to PostgreSQL:

- persist these tables with foreign keys
- put `organization_id` on tenant-owned rows
- keep application authorization
- add RLS as a backstop, not as the only check

Application checks remain required because the worker, operator tools, and future background jobs will not all share one request-scoped database role.
