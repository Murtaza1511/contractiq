# Phase 17.8 object recovery

19 December 2026.

This phase hardens `object_cleanup` and adds a coordinated PostgreSQL plus object backup. The backup is not a frozen recovery point. PITR is not claimed. Production readiness remains **NOT READY**.

## 1. Cleanup states

`object_cleanup` now has `pending`, `processing`, `completed`, and `failed`.

A cleaner claims a row with `lease_owner` and `lease_expires_at`. A second cleaner cannot take a live lease. After expiry, another cleaner can reclaim the row. Each claim increments `attempts`. After five attempts the row becomes `failed`.

Before deleting an object, cleanup checks whether an active or pending ownership row still references that key. Referenced objects are not deleted.

Delete of a missing object is treated as success. Duplicate cleanup therefore does not damage a later upload of a different key. Same-key re-upload after deletion recreates the object under the same organization prefix.

## 2. Reconciliation

`reconcile_objects` lists organization-prefixed keys and compares them with `blob_objects`.

- Orphan object: present in storage, absent from `blob_objects`. A cleanup row is enqueued.
- Missing object: present in `blob_objects`, absent from storage. Reported. Bytes are not invented.

Cleanup stats are available from the store. Public `/ready` still only checks database and storage ping.

## 3. Coordinated backup

`backup_postgres_objects`:

1. Writes the database dump and records its SHA-256.
2. Copies each inventoried object.
3. Checks object SHA-256 and size against `blob_objects`.
4. Lists current keys and records unexpected objects.
5. Writes a manifest with `status`, missing keys, mismatched keys, `encrypted: false`, `pitr: false`, and `consistent_recovery_point: false`.

If any inventoried object is missing or mismatched, the backup is incomplete and the function raises.

Restore applies the dump, checks the dump hash, restores objects, and re-checks hashes. Confirmation mismatch is refused. Live demo paths are refused.

## 4. Concurrent uploads and deletions

The process inventories objects, dumps the database, then copies the inventory. It does not pause writers.

- An upload that commits after the dump may appear as an unexpected object.
- A deletion that removes an object after inventory may appear as a missing object and fail the backup.
- The manifest records those conditions. It does not claim a consistent recovery point.

A future deployment can add write quiesce or object versioning. Neither was enabled here.

## 5. What remains untested

- WAL archival and PITR
- Encrypted backup archives
- AWS S3 versioning and ListObjectsV2
- Restore into a managed cloud database
- Measured RPO or RTO

Scality S3 Server implements the legacy list API. The client uses that list call. AWS ListObjectsV2 remains unvalidated.
