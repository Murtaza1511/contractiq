# Phase 17.8 data lifecycle

19 December 2026.

This document inventories data created by one customer document and distinguishes that data from historical CUAD research artifacts. Production readiness remains **NOT READY**.

## 1. What one customer document creates

Inspection of the current serving code found these records. Parsed contract text is not persisted as its own table. Evidence quotes currently live inside `job_results.fields_json`. The `evidence_records` table exists and is not written by the serving path.

| Item | Where it lives | Tenant ownership | Sensitivity | Retention now | Deletion now | Backup now | Dependencies |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Original uploaded document | Object store or SQLite blob | Owning organization | High. Full contract | Until deletion | Physical delete after ownership is gone | Coordinated object copy for PostgreSQL; SQLite copies local blobs | Object store, ownership row |
| Object metadata | `blob_objects` | Organization + SHA-256 | Medium. Key and hash | Until last active ownership | Row removed when no active or pending owner remains | Included in dump and inventory | Ownership row |
| Physical object | `org/{org}/sha256/{sha}` or `{sha}.pdf` | Organization prefix on PostgreSQL | High | Until cleanup succeeds | Cleanup outbox after metadata removal | Hash and size checked | Ownership and cleanup |
| Parsed text | Memory only during a job | Job organization | High | Process lifetime | Not stored | Not stored | Parser |
| Extraction job | `jobs` | Organization | Medium. Status and model | Kept for accounting | Tombstoned document remains referenced. Queued work is cancelled | Database dump | Document tombstone, lease |
| Provider request payload | Not stored as a separate row. The worker sends parsed text to the provider | Organization of the job | High | Provider-side, not controlled here | Cannot delete a provider copy from this codebase | Not in local backup | Provider contract |
| Provider response payload | `provider_responses.content` | Organization | High. Model output may quote the contract | Until deletion | Content replaced with empty string | Database dump | Job row |
| Extracted JSON | `job_results.fields_json` and `issues_json` | Organization | High | Until deletion | Replaced with `[]` | Database dump | Job row |
| Evidence records | `evidence_records` unused by serving; quotes also appear in result JSON | Organization | High | Until deletion | Rows deleted if present; result JSON cleared | Database dump | Job row |
| Logs and diagnostics | Structured logs with job and document ids | Operational | Low if text is omitted | Host log retention | Not rewritten by document deletion | Not in database backup | Logging config |
| Usage and billing | `budget_reservations`, `usage_ledger` | Organization | Medium. Amounts, not contract text | Kept | Not deleted | Database dump | Job row |
| Audit events | `audit_events` | Organization | Low. Action and ids | Kept | Minimal deletion and export events kept | Database dump | Actor id |
| Backups | Local backup directories | Operator | High. Full copies | Schedule retention | Not rewritten when a live document is deleted | This is the backup | Dump and objects |

## 2. Customer documents and CUAD research artifacts

Production customer documents are the serving uploads above. They are tenant-owned and may be deleted or exported.

Historical CUAD research artifacts are separate:

- `data/manifests/`, gold files, experiment databases, and evaluation outputs
- Frozen prompt v001, schema 1.0.0, and historical scores
- Official test split files that must not be scored in serving work

Those artifacts are not customer tenant data. This phase did not modify them, did not score the sealed test split, and did not treat them as exportable customer records.

## 3. SQLite demo boundary

SQLite remains the default demo backend. It still stores shared local blobs and does not implement the PostgreSQL deletion state machine, cleanup leases, or tenant export. Document deletion without jobs still works. Export on SQLite returns 501.

## 4. What this inventory does not claim

- Provider-side deletion
- Backup expiry after a live deletion
- Legal hold
- Regulatory compliance
