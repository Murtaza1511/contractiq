# Phase 17.3 authorization matrix

19 December 2026.

This matrix describes the isolated Phase 17.3 model. The live demo API still authorizes by tenant API key only.

## Principals

| Principal | How it is established | Organization source |
| --- | --- | --- |
| Human | External identity verification, then active membership | Membership row |
| Machine | Hashed API credential | Credential row |
| Operator | Local operator identity, later a separate admin path | None. Operator actions are not customer data access |
| Worker | Worker process identity | Stored job row |

A request header, body field, or URL segment is not an organization proof.

## Role and credential matrix

`allow` means the isolated authorizer permits the action on a resource in the principal's organization. Cross-organization access is `not_found` for customer principals.

| Action | Owner | Admin | Member | Machine credential | Operator | Worker |
| --- | --- | --- | --- | --- | --- | --- |
| `document.upload` | allow | allow | allow | allow | deny | deny |
| `document.read` | allow | allow | allow | allow | deny | deny |
| `job.create` | allow | allow | allow | allow | deny | deny |
| `job.read` | allow | allow | allow | allow | deny | deny |
| `result.read` | allow | allow | allow | allow | deny | deny |
| `organization.read` | allow | allow | allow | deny | allow | deny |
| `credential.create` | allow | allow | deny | deny | allow | deny |
| `credential.revoke` | allow | allow | deny | deny | allow | deny |
| `credential.list` | allow | allow | deny | deny | allow | deny |
| `membership.add` | allow | allow | deny | deny | allow | deny |
| `membership.remove` | allow | allow, members only | deny | deny | allow | deny |
| `membership.change_role` | allow | allow, members only | deny | deny | allow | deny |
| `membership.list` | allow | allow | deny | deny | allow | deny |
| `budget.read` | allow | allow | deny | deny | allow | deny |
| `usage.read` | allow | allow | deny | deny | allow | deny |
| `audit.read` | allow | allow | deny | deny | allow | deny |
| `organization.suspend` | deny | deny | deny | deny | allow | deny |
| `admin.recover` | deny | deny | deny | deny | allow | deny |
| `admin.reconcile` | deny | deny | deny | deny | allow | deny |
| `worker.execute` | deny | deny | deny | deny | deny | allow, after ownership check |

Machine credentials use the current tenant-key ceiling: document and job data-plane actions only. They do not receive owner or admin rights.

## Resource rules

| Resource | Organization context | Customer read rule |
| --- | --- | --- |
| Documents | `owned_documents` equivalent, keyed by organization and document id | Principal organization must own the document |
| Jobs | Job row organization | Job organization must match the principal |
| Results | Same job organization | Same as jobs, and only after completion in the live API |
| API credentials | Credential organization | Owner or admin of that organization |
| Budgets | Organization budget record, later | Owner or admin. Current serving budget is still global |
| Usage records | Organization usage, later | Owner or admin |
| Audit events | Event organization | Owner or admin of that organization |
| Administrative operations | Operator path | Customer credentials cannot call them |
| Worker execution | Job organization plus document ownership | Worker only |

## Fail-closed conditions

| Condition | Result |
| --- | --- |
| Missing or unknown API key | `unauthorized` |
| Revoked credential | `revoked` |
| Expired credential | `expired` |
| Suspended organization | `organization_disabled` |
| Disabled user | `unauthorized` |
| Removed membership | `forbidden` |
| Role downgrade | Next check uses the new role |
| Cross-organization document, job, or result | `not_found` |
| Guessed identifier in another organization | `not_found` |
| Worker job and document organizations differ | `ownership_mismatch` |
| Client-supplied organization id | Ignored |

## Checks that stay in the application

These checks must remain in application code even after PostgreSQL:

- authenticate the credential or human session
- resolve organization from stored identity, never from the client
- enforce role and credential scopes
- re-check revocation, expiry, membership, and organization status
- worker ownership validation before blob read and provider dispatch
- operator actions on a separate path
- audit writes for sensitive administrative actions
- hide foreign resources as `not_found`

## Checks that PostgreSQL RLS will later enforce

RLS is a backstop for forgotten predicates. It should later cover:

- `SELECT`, `INSERT`, `UPDATE`, and `DELETE` on tenant-owned tables using the request organization
- denial of rows whose `organization_id` does not match the session setting
- worker role limited to the claimed job's organization where practical

RLS will not replace:

- human identity proof
- role decisions
- credential hashing
- worker lease fencing
- operator authentication

SQLite cannot provide this backstop. That is one reason serving authorization stays on the current tenant filters until the PostgreSQL phase.
