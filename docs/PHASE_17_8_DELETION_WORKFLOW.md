# Phase 17.8 deletion workflow

19 December 2026.

PostgreSQL document deletion is a durable state machine. SQLite keeps the earlier immediate delete for documents with no jobs. Production readiness remains **NOT READY**.

## 1. Request

`DELETE /api/v1/documents/{document_id}` requires the owning tenant. Another tenant receives 404.

The request:

1. Locks the ownership row.
2. Sets `owned_documents.deletion_status` to `pending`.
3. Inserts a `document_deletions` row.
4. Writes `document_deletion_requested` without contract text.
5. Tries to finish the deletion immediately.

New extraction jobs are refused while the document is pending. Reads of a pending or deleted document return 404.

## 2. Processing rules

The processor claims the deletion row with a lease.

| Job state | Action |
| --- | --- |
| Queued, not dispatched, no live lease | Mark failed with `document_deleted`. Do not call a provider |
| Queued or running with a live lease | Wait. Do not steal the worker lease |
| Dispatched and still running | Wait. Do not retry the provider |
| `outcome_unknown` | Leave the job uncertain. Do not retry. Continue content deletion |
| Completed or failed | Continue |

If any job must wait, the deletion status becomes `waiting_jobs` and the API returns 202. A later worker pass or repeated delete can finish it after lease recovery.

## 3. Derived data

When no job is still active:

- `provider_responses.content` is set to empty
- `job_results.fields_json` and `issues_json` are set to `[]`
- `evidence_records` for those jobs are deleted
- The ownership row is tombstoned: `deletion_status=deleted`, filename `deleted`, `blob_sha256` cleared
- `blob_objects` is removed when no active or pending owner remains
- Physical deletion is enqueued in `object_cleanup`
- Jobs, reservations, usage ledger rows, and audit events remain

Financial and security records are retained. Contract text in results and provider responses is removed.

## 4. Idempotency and crashes

A second delete request reuses the open deletion row. Concurrent processors are lease-fenced. If the process crashes, the deletion row remains pending or waiting and can be claimed again after lease expiry.

A completed deletion returns 404 on a later read. A later delete of a missing document returns 404.

## 5. SQLite

SQLite deletion still removes ownership and unlinks a local blob only when no job references the document and no other tenant owns the same digest. It does not anonymize results.

## 6. Remaining gaps

- Legal hold is not implemented
- Backup copies are not rewritten after deletion
- Provider-side copies are outside this service
- SQLite does not use this state machine
