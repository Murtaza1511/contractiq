# Backup operations

Use this with `docs/BACKUP_AND_RESTORE.md` and `docs/SCHEDULED_BACKUPS.md`.

## Success

`serving/backups/latest.json`:

```json
{"status": "ok", "backup_id": "20261213T021500000000Z", "finished_at": "2026-12-13T02:15:01+00:00", "error_type": null}
```

The directory `serving/backups/<backup_id>/` contains `serving.sqlite`, `documents.sqlite`, and `blobs/<sha256>.pdf`. The process printed `backup_status=ok` and exited 0.

Confirm a restore in a temporary directory with `restore_serving` before you delete older copies by hand. Retention already drops older completed directories. Do not delete the newest one.

## Failure

`latest.json` has `"status": "failed"` and an `error_type` such as `BackupError`. The stdout line is `backup_status=failed` and the exit code is 1. The previous timestamped directory is still the last known-good copy. A `.partial` directory may remain. It is not a restore source. The next successful run publishes a new timestamp and updates `latest.json`.

Do not copy a partial directory over a completed one. Do not parse contract text out of a failed backup to diagnose it. The status file is not supposed to contain filenames or document bytes.

## Integrity

Publication happens only after both databases pass `PRAGMA integrity_check` and every blob hash matches the document index. A hash mismatch or a blob path outside `blobs/` aborts publication.

## Restore

Stop the worker. Restore into an empty directory, run `permissions prepare` on that tree as the service account, point `CONTRACTIQ_DATA_DIR` at its parent, and start the worker only after `permissions check` succeeds. Compare one restored blob to the hash in `documents.sqlite` before serving traffic.

## Tests

`tests/test_phase95_operations.py` covers an interrupted publish, retention down to one remaining directory, hash presence inside the published blobs, and the absence of contract text in `latest.json`.
