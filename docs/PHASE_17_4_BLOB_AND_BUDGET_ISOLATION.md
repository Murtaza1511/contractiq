# Phase 17.4 blob and budget isolation

19 December 2026.

This document analyses the current content-addressed store and global budget, then records the PostgreSQL-era design. Live blob directories and serving budgets were not changed.

## 1. Current blob design

`DocumentRepository` stores PDFs as `{sha256}.pdf`. `documents.sqlite` is a global index with no tenant column. `owned_documents` is the tenant boundary for API reads. Two tenants uploading the same bytes share one blob and keep separate ownership rows and filenames.

Blob GC currently treats a hash as referenced if it appears in the global `documents` table. It does not count `owned_documents`. The worker reads `documents.get(job.document_id)` and does not re-check ownership.

Knowing a document id is not enough to read another tenant's API record today, because public reads filter by tenant. The bytes themselves are still shared on disk.

## 2. Isolation issues

| Issue | Current risk | Required rule |
| --- | --- | --- |
| Cross-organization deduplication | Shared bytes and a global index | Ownership check before every read |
| Existence leakage | A global hash can reveal that some tenant stored the file if a future API is careless | Public reads stay 404 without ownership |
| Tenant deletion | Removing one ownership row must not delete bytes still owned by another tenant | Delete the object only when no ownership remains |
| Worker read | Job row is trusted | Re-check `owned_documents` for the job organization |
| Object storage | Local directory | Private bucket, no public ACL |
| Encryption | Not applied by the app | Managed encryption at rest |
| Signed URLs | Not used | Short expiry, issued only after ownership check |

## 3. Recommended initial blob approach

Use organization-prefixed private object keys for new SaaS writes:

`org/{organization_id}/sha256/{sha256}`

Keep SHA-256 for integrity. Do not serve an object because the hash is known. Issue a worker read or a short-lived signed URL only after the ownership row matches the caller's organization.

This duplicates bytes when two organizations upload the same PDF. That is acceptable for the first production version. It makes deletion, incident response, and signed URLs tenant-scoped. Cross-organization deduplication can be reconsidered later with tenant-scoped data keys.

During legacy migration, copy each ownership to its organization prefix even if the current demo shares one local file. Do not drop either tenant's document.

Physical deletion happens only when `owned_documents` has no remaining row for that organization object, and no legal hold remains.

## 4. Current budget design

`ServingStore.holds()` sums every reservation. `request_extraction` compares that total with `CONTRACTIQ_SERVING_BUDGET_USD`. Document and job quotas are per tenant. Spend is global. One tenant can exhaust the serving budget for everyone.

Reservation states already include `reserved`, `committed`, `released`, and `uncertain`. A dispatched uncertain job stays held and is not blindly retried.

## 5. Organization accounting model

Keep the global platform cap and add an organization cap.

Reservation transaction:

1. `SELECT ... FROM organization_budgets WHERE organization_id = $1 FOR UPDATE`
2. `SELECT ... FROM platform_budget WHERE id = 1 FOR UPDATE`
3. Compute organization holds and platform holds.
4. Reject if either cap would be exceeded.
5. Insert the reservation and a `usage_ledger` reserve row.
6. Commit.

Commit writes provider cost, debited amount, and a ledger commit row. Release returns unused reserved amount. Uncertain dispatched outcomes write `uncertain_hold` and keep the reserved amount in holds.

Administrative adjustments require an operator actor and an audit event. They cannot rewrite extraction retry behaviour.

Concurrency safety comes from row locks, not from application memory. Two API tasks must share PostgreSQL before this model is live.

## 6. What stays unchanged now

- Live serving budget remains global.
- Extraction `max_retries=0` remains in force.
- No provider calls were made in this phase.
- No organization budget rows were written to the demo database.
