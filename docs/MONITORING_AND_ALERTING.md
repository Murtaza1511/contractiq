# Monitoring and alerting

Public HTTP stays on two routes. `GET /health` returns `{"status":"ok"}`. `GET /ready` returns `{"status":"ready"}` when SQLite answers and the blob directory is a real directory. Neither route returns queue depth, budget, disk, or backup detail. There is no public metrics port.

Operators read the serving directory:

```bash
python -m contractiq.ops.health
python -m contractiq.ops.health --check
```

In Compose, run that inside the API or worker container so the pid check sees the worker namespace. `os.kill(pid, 0)` from the host does not see a container pid. `--check` exit codes are 0 healthy, 1 alerts, 2 overlap skipped, 3 unable to finish, 4 permission or configuration failure, and 64 invalid arguments. Alerts take precedence over a permission failure.

## Report fields

`diagnose` returns database reachability (`quick_check`), blob directory mode, free bytes, disk `ok` or `low` against `CONTRACTIQ_MIN_FREE_BYTES`, last backup status and age, the configured serving budget amount, worker state, worker responsiveness, queued job count, oldest queued age, failed job count, separate failure counters, debited USD, and uncertain USD.

Failure counters are explicit. `local_failures` counts `invalid_pdf`, `not_found`, `storage_rejected`, `unsupported_context`, `quota_documents`, `quota_storage`, `quota_jobs`, `quota_daily`, and `needs_ocr`. Those do not raise `provider_failures`. `provider_failures` counts `provider_error` only. `budget_exhausted_jobs` counts `budget_exhausted` only. Any other `failed` code increments `unclassified_failures`. `failed_jobs` is the total and is not itself an alert.

## Alerts

| Alert | Condition |
| --- | --- |
| `database_unavailable` | SQLite missing, unreadable, or `quick_check` failed |
| `worker_stopped` | `worker.json` missing, unreadable, or the pid is not running |
| `worker_unresponsive` | pid is alive and `heartbeat_at` is older than `CONTRACTIQ_REQUEST_TIMEOUT_S` + 120 seconds |
| `worker_heartbeat_invalid` | pid is alive and `heartbeat_at` is missing or not a timezone-aware timestamp |
| `worker_not_owned` / `worker_unverified` | pid exists but ownership or signalling does not match this user |
| `disk_low` | free space below `CONTRACTIQ_MIN_FREE_BYTES` (default 100 MiB) |
| `disk_unavailable` | free space could not be read |
| `backup_failed` | `latest.json` status `failed` |
| `backup_missing` | no readable `ok` or `failed` status |
| `backup_inaccessible` / `backup_malformed` / `backup_unreadable` | backup status cannot be trusted |
| `backup_stale` | status `ok` and age above `CONTRACTIQ_BACKUP_MAX_AGE_SECONDS` (default 172800, 48 hours) |
| `outcome_unknown` | one or more uncertain jobs |
| `provider_failures` | one or more jobs failed with `provider_error` |
| `budget_exhausted` | one or more jobs failed with `budget_exhausted` |
| `unclassified_failure` | one or more failed jobs use another code |
| `queue_stale` | oldest queued job older than `CONTRACTIQ_QUEUE_MAX_AGE_SECONDS` (default 900) |

A live pid is not reported as responsive. The worker writes `pid`, `started_at`, and `heartbeat_at` in `serving/worker.json` before its loop and after each iteration. The heartbeat is not refreshed while one job is inside a provider call. The freshness limit is the configured request timeout plus 120 seconds (300 seconds at the default timeout of 180).

`--check` appends `opened` and `recovered` lines to `serving/health-alerts.jsonl`. It does not append a line when the open set is unchanged, and it does not rewrite earlier lines. A repeated condition stays open. Recovery is a later `recovered` line. The same condition can open again after recovery. Job alerts are held, not recovered, while the database is unreadable. The lifecycle and operator steps are in `docs/PHASE_16_7_MONITORING_DEPLOYMENT_READINESS.md`.

The command prints JSON. It does not include contract text, extraction fields, API keys, or the provider key. `tests/test_phase11_operations.py` checks that a fresh tree reports `worker_stopped` and `backup_missing` and that the payload has no sentinel and no `sk-or-`.

## What an operator does with an alert

- `outcome_unknown`: leave the reservation. Do not submit the document again. Reconcile only from a stored response, as in `docs/OPERATIONS_RUNBOOK.md`.
- `budget_exhausted`: this is the configured `CONTRACTIQ_SERVING_BUDGET_USD` cap, not the provider account balance. Do not raise the cap to force the job through.
- `backup_failed` or `backup_stale`: read `latest.json` and keep the last completed backup directory. See `docs/SCHEDULED_BACKUPS.md`.
- `disk_low`: uploads already fail with HTTP 503 `disk_low`. Free space before deleting anything.
- `provider_failures`: read `error_code` on the job row. This alert is `provider_error` only.
- `worker_stopped`, `worker_unresponsive`, and an inaccessible worker file are different states. A running SQLite row does not mean the process is alive.
- `database_unavailable`: stop writers before any restore. Do not delete or recreate `serving.sqlite` from this alert alone.

There is no external pager. `--check` is the local hook. The macOS template in `deploy/macos/com.contractiq.health.plist` is not installed by the health command.
