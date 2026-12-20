# Phase 17.7 document lifecycle

19 December 2026.

This phase adds a tenant-safe upload, worker read, deletion, and cleanup path for PostgreSQL object storage. SQLite keeps the previous local ingestion path, with a new tenant-scoped delete route. Cross-system atomic transactions are not claimed.

Production readiness remains **NOT READY**.

## 1. Upload

SQLite still writes through `DocumentRepository.add_pdf`, then records `owned_documents`.

PostgreSQL with an object store:

1. Stream the upload to a temporary file with the configured size limit.
2. Reject a missing `%PDF-` header.
3. Hash the file with SHA-256 while reading 1 MiB blocks.
4. If this organization already owns the digest, reuse that document. Recreate the object only if it is missing.
5. Record a staging cleanup row, write the staging key, and verify size and hash.
6. Record an uncommitted-object cleanup row, write the final organization-prefixed key, and verify size and hash.
7. Commit `blob_objects` and `owned_documents` only after those checks.
8. Drain cleanup for that organization. Staging objects are deleted. A committed final object is kept.

The organization id is the authenticated tenant. The client cannot choose the object key.

## 2. Failure matrix

Storage and PostgreSQL are separate systems. Compensation and reconciliation are explicit.

| Failure | Immediate result | Reconciliation |
| --- | --- | --- |
| Object upload failure | No ownership row. Staging cleanup is drained | Drain deletes any leftover staging key |
| Hash or size mismatch after write | Upload fails. Ownership is not committed | Final and staging keys are deleted if no document row exists |
| Database transaction failure after object write | Upload fails. Final object is deleted when no ownership row exists | `object_cleanup` retains the key until drain succeeds |
| Process crash between storage write and database commit | Staging and uncommitted final keys remain in `object_cleanup` | Later drain, including the worker path after a claim, deletes unowned keys |
| Duplicate upload in the same organization | Existing ownership row is returned. HTTP 200 | Object is recreated only if missing |
| Concurrent deletion of one document | Ownership row is removed once. A second delete returns 404 | Cleanup is idempotent. Missing objects are treated as already deleted |

A crash can leave an untracked object only if both the cleanup insert and the later drain fail. The cleanup row is written before the corresponding object put, so a successful database write of that intent is enough for later reconciliation.

## 3. Worker read

The worker still claims with the existing PostgreSQL lease logic. After a claim it may drain that organization's cleanup rows.

For each job:

1. Derive the organization from the stored job.
2. Load `owned_documents` for that organization and document id.
3. Resolve `storage_key` from `blob_objects` for the same organization.
4. Download to a `0600` temporary file.
5. Check size and SHA-256 against the ownership row.
6. Parse with the existing parser.
7. Unlink the temporary file on success, error, or cancellation of the context manager.

Lease fencing and uncertain provider outcomes are unchanged. Parser and extraction behaviour are unchanged.

SQLite workers still read the local `DocumentRepository` blob after the ownership check.

## 4. Deletion

`DELETE /api/v1/documents/{document_id}` requires the owning tenant.

- Another tenant receives 404.
- A missing document receives 404. Repeat deletes are therefore safe for the caller that no longer owns the row.
- Deletion is refused with 409 while any job row still references the document. The jobs foreign key is `ON DELETE RESTRICT`, and completed jobs still hold that reference.
- PostgreSQL deletes ownership in one transaction. If no remaining ownership row in that organization references the digest, `blob_objects` is deleted and a cleanup row is written.
- Physical deletion happens after that transaction. Drain retries if the object delete fails.
- SQLite removes the ownership row and unlinks the local `{sha256}.pdf` only when no tenant still owns that digest.
- Audit events record `document_deleted` with actor, organization, and document id. They do not store contract text or secrets. The current PostgreSQL audit hash fields are placeholders, not a verified hash chain.

Cross-organization copies are independent. Deleting organization A's document does not delete organization B's object.

## 5. Cleanup outbox

`object_cleanup` is a tenant-scoped outbox, not a distributed workflow.

Reasons currently recorded:

- `staging_upload`
- `uncommitted_object`
- `document_deleted`

Drain skips physical deletion when the organization still owns the digest named by a final key. Staging keys are always eligible for deletion.

## 6. Remaining lifecycle gaps

- Job results and provider responses are retained while any job row exists. Full customer deletion of extraction history is unfinished.
- Legal hold is not implemented.
- Backup copies are not expired by this delete path.
- SQLite still shares bytes across tenants.
- Encryption, retention policy, and export remain later work.
