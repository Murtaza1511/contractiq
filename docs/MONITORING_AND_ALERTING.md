# Monitoring and alerting

Public HTTP stays on two routes. `GET /health` returns `{"status":"ok"}`. `GET /ready` returns `{"status":"ready"}` when SQLite answers and the blob directory is a real directory. Neither route returns queue depth, budget, disk, or backup detail. There is no public metrics port.

Operators read the serving directory:

```bash
python -m contractiq.ops.health
python -m contractiq.ops.health --check
```

In Compose, run that inside the API or worker container so the pid check sees the worker namespace. `os.kill(pid, 0)` from the host does not see a container pid. `--check` exits 1 when `alerts` is non-empty.

## Report fields

`diagnose` returns database reachability (`quick_check`), blob directory mode, free bytes, disk `ok` or `low` against `CONTRACTIQ_MIN_FREE_BYTES`, last backup status and age, the configured serving budget amount, worker `running` / `stopped` / `stale` / `unreadable`, queued job count, oldest queued age, failed job count, `outcome_unknown` count, provider-failure count, debited USD, and uncertain USD.

Provider failures are failed jobs whose `error_code` is outside the local set: `invalid_pdf`, `not_found`, `storage_rejected`, `unsupported_context`, `quota_documents`, `quota_storage`, `quota_jobs`, `quota_daily`, and `needs_ocr`. A parse failure is counted in `failed_jobs` and does not by itself raise `provider_failures`.

## Alerts

| Alert | Condition |
| --- | --- |
| `database_unavailable` | SQLite missing, unreadable, or `quick_check` failed |
| `worker_stopped` | `worker.json` missing, unreadable, or the pid is not running |
| `disk_low` | free space below `CONTRACTIQ_MIN_FREE_BYTES` (default 100 MiB) |
| `backup_failed` | `latest.json` status `failed` |
| `backup_missing` | no readable `ok` or `failed` status |
| `backup_stale` | status `ok` and age above `CONTRACTIQ_BACKUP_MAX_AGE_SECONDS` (default 172800, 48 hours) |
| `outcome_unknown` | one or more uncertain jobs |
| `provider_failures` | one or more provider-classified failures |
| `queue_stale` | oldest queued job older than `CONTRACTIQ_QUEUE_MAX_AGE_SECONDS` (default 900) |

`failed_jobs` is reported and is not its own alert, so a stored invalid PDF does not page forever.

The command prints JSON. It does not include contract text, extraction fields, API keys, or the provider key. `tests/test_phase11_operations.py` checks that a fresh tree reports `worker_stopped` and `backup_missing` and that the payload has no sentinel and no `sk-or-`.

## What an operator does with an alert

- `outcome_unknown`: leave the reservation. Inspect with the local admin command. Reconcile only when a stored generation id matches. Do not submit the document again to clear the hold.
- `backup_failed` or `backup_stale`: run `python -m contractiq.ops.schedule` and read `latest.json`. The schedule itself is still installed by the operator. See `docs/SCHEDULED_BACKUPS.md`.
- `disk_low`: uploads already fail with HTTP 503 `disk_low`. Free space or expand the volume before deleting anything. Blob deletion is the dry-run command in `docs/BLOB_GARBAGE_COLLECTION.md`.
- `provider_failures`: read `error_code` on the job row. Shut the budget if the failure is auth or payment. See `docs/INCIDENT_RESPONSE.md`.
- `database_unavailable`: stop the API and worker, then follow `docs/ROLLBACK_PROCEDURE.md` if the file is corrupt.

There is no external pager in this phase. `--check` is the hook a local launchd or cron job can call. Its exit code is the alert.
