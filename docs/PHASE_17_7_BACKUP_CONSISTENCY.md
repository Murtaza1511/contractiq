# Phase 17.7 backup consistency

19 December 2026.

This document reviews Phase 17.6 backup behaviour and designs a consistent recovery point for PostgreSQL plus private object storage. Object backup, versioning, encryption, and restore of a remote bucket were not implemented or tested in this phase. Point-in-time recovery and disaster-recovery guarantees are not claimed.

Production readiness remains **NOT READY**.

## 1. Phase 17.6 backup behaviour

SQLite backup still snapshots `serving.sqlite` and `documents.sqlite`, then copies local blobs whose filenames match the SHA-256 of the bytes.

PostgreSQL backup still writes:

- `contractiq.sql` from `pg_dump`
- hash-checked local `{sha256}.pdf` files from a blob directory
- `manifest.json` with `backend: postgres`, `encrypted: false`, and `pitr: false`

That PostgreSQL blob copy assumes the old local layout. Organization-prefixed object keys are not collected by `backup_postgres`. A PostgreSQL deployment that stores objects under `org/{organization_id}/sha256/{sha256}`, or in an S3-compatible bucket, is therefore not covered by the 17.6 blob copy.

Live demo backup directories were not used.

## 2. Consistent recovery point

A usable recovery point needs both:

1. Database metadata: organizations, ownership, jobs, `blob_objects.storage_key`, and `object_cleanup`.
2. Object bytes for every committed `storage_key`.

Recommended order for a future drill:

1. Quiesce writes or accept a documented RPO window.
2. Snapshot or version the object store first, or enable bucket versioning so later deletes do not destroy the bytes referenced by the database snapshot.
3. Take the database snapshot or logical dump after the object snapshot starts.
4. Record the object snapshot id, database snapshot id, and timestamp in one manifest.
5. Restore the database first into an empty target.
6. Restore objects second.
7. Reconcile: every `blob_objects.storage_key` must exist and match `sha256` and `byte_size`. Extra objects with no ownership row are orphans.

Restoring objects before the database can make a newly restored API serve keys that the old database does not own. Restoring the database first fails closed: missing objects produce `storage_rejected` rather than another tenant's bytes.

## 3. Versioning, retention, and encryption

| Control | Design | Status in this phase |
| --- | --- | --- |
| Object versioning | Keep prior versions so a delete or overwrite after the database snapshot can still be recovered | Not enabled. Not tested |
| Retention | Keep object versions and database backups for the same agreed window | Not configured |
| Encryption | Encrypt database backups and objects with managed keys | Not enabled |
| Public access | Block public ACLs and anonymous reads | Application puts request a private ACL. AWS public-access-block was not configured |
| Manifest | Record backend, object snapshot id, encryption, and `pitr: false` unless PITR was actually tested | Current manifests still describe local blobs |

Versioning is the practical substitute for a distributed snapshot. It is not a substitute for a tested restore.

## 4. Reconciliation

After restore, or on a schedule:

- Missing object: ownership row exists, object `head` or hash check fails. Mark the document unreadable. Do not invent bytes.
- Orphan object: object exists, no `blob_objects` row and no live cleanup intent. Delete only after a grace period and an operator confirmation, matching the existing local blob GC caution.
- Cleanup backlog: drain `object_cleanup` after restore so staging and deleted keys do not remain billable.
- Hash mismatch: treat as corruption. Do not parse.

Cross-organization keys make this reconciliation tenant-scoped. A missing `org/org-a/...` object does not affect `org/org-b/...`.

## 5. What remains untested

- Object-store snapshot or version restore
- Combined database and object restore
- Encrypted backup restore
- AWS S3 versioning, Object Lock, and replication
- PITR
- Measured RPO or RTO
- Backup of organization-prefixed local object files

Until those drills exist, backup consistency for private object storage is a design, not an operational guarantee.
