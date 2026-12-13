# Backup and restore

The serving directory is the unit of backup:

- `serving.sqlite` holds keys, jobs, reservations, provider responses, and results.
- `documents.sqlite` holds the document index and blob paths.
- `blobs/` holds the original PDF bytes, named by SHA-256.

Experiment databases and the sealed CUAD files are not part of this copy. Do not upload a backup. It contains contract bytes, extracted values, and key hashes.

## Consistent copy

`backup_serving` uses SQLite's backup API for each database, which reads a committed snapshot. It then copies only the blobs named by that snapshot. Each blob must be a regular file inside `blobs/`, and its SHA-256 must equal both `document_id` and `sha256`. A symlink, a path outside `blobs/`, or a hash mismatch aborts the backup. Both restored database files must pass `PRAGMA integrity_check`.

`restore_serving` writes into an empty directory, copies the databases the same way, writes each blob, and rewrites `blob_path` to the new location. It checks the hash again before it commits those paths.

```python
from pathlib import Path
from contractiq.ops.backup import backup_serving, restore_serving

backup_serving(Path("data/serving"), Path("backups/2026-12-13"))
restore_serving(Path("backups/2026-12-13"), Path("restore/serving"))
```

The API and worker should be stopped, or at least not writing, if you need a quiet point. The SQLite backup API still produces a transactionally consistent database if a writer is active. The blob copy follows that snapshot, so a file uploaded after the database snapshot is not required for the rows in the copy.

## Verification performed

`tests/test_phase9_security.py::test_backup_and_restore_preserve_bytes_and_jobs` created a temporary serving directory, stored one PDF, created one job, backed it up, and restored it into a second empty directory. The restored bytes matched the upload, the SHA-256 matched `document_id`, and the job row was present. A second backup onto the same destination was rejected. No external service was used.

## What this does not do

- It does not encrypt the copy.
- It does not rotate or include the OpenRouter key. That key is not in SQLite.
- It does not rebuild foreign keys on a database created before Phase 9.
- It does not copy `data/processed`, prompts, or historical experiment outputs.
