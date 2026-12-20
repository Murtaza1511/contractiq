# Phase 16.5 operational monitoring

The health check already existed. This phase measured its alerts, corrected two reporting bugs, and added a lock so a second `--check` does not run while the first still holds it. No schedule was installed. No provider was called. The serving databases and backup directories under the checkout were not opened.

`GET /health` still returns `{"status":"ok"}`. `GET /ready` still pings SQLite and checks that the blob directory is a real directory. Neither route runs `diagnose`. No metrics port was added.

## Reporting corrections

`budget_debited_usd` summed `budget_reservations` rows whose `state` was `debited`. The ledger never writes that state. A committed reservation stores the spend on `debited_usd` with `state = 'committed'`. The query now uses `committed`. A row left in a `debited` state is not included. Uncertain spend is still `reserved_usd` where `state = 'uncertain'`.

`Path.is_symlink()` raises `PermissionError` when a parent directory is mode `000`. That abort happened inside `diagnose`, so an unreadable backup directory produced a traceback instead of an alert. Stat failures on the database, worker file, and backup status file are now treated as not usable. An unreadable backup status file is reported as `missing`, and the other checks still run.

## Alert matrix

There is no severity field. `python -m contractiq.ops.health --check` prints the JSON report and exits 1 when `alerts` is non-empty. It exits 0 when `alerts` is empty. `diagnose` always builds the full report before it builds `alerts`, except when the serving directory itself does not exist: `disk_usage` then raises `FileNotFoundError` and no report is printed.

| Alert | Trigger | Exit | Actionable | False result |
| --- | --- | --- | --- | --- |
| `database_unavailable` | `serving.sqlite` is missing, a symlink, unreadable, not a database, or `PRAGMA quick_check` is not `ok` | 1 | Yes. The file or the volume needs a look | A symlink to a healthy file is refused. Job counts are null, so queue, failure, and uncertain alerts do not fire for that run |
| `worker_stopped` | `worker.json` is missing, a symlink, unreadable, or `os.kill(pid, 0)` raises `ProcessLookupError` | 1 | Yes when the worker process is gone | `stopped`, `stale`, and `unreadable` share this one name. `PermissionError` from `os.kill` is reported as `running`, so a pid the checker cannot signal does not alert. A pid from another pid namespace can look dead |
| `disk_low` | Free bytes on the blob directory, or on the serving directory when `blobs` is not a real directory, are below `CONTRACTIQ_MIN_FREE_BYTES` (default 100 MiB) | 1 | Yes | The threshold is a fixed byte count. A small volume trips it while the application is otherwise healthy |
| `backup_failed` | `backups/latest.json` has `status` `failed` | 1 | Yes. The previous completed directory is still the restore candidate | The status stays `failed` until a later backup publishes `ok`, so the alert repeats |
| `backup_missing` | The status file is absent, a symlink, unreadable, or its `status` is neither `ok` nor `failed` | 1 | Yes, as "the status file cannot be used" | An inaccessible directory, bad JSON, and a missing file all use this name. A failed backup does not |
| `backup_stale` | `status` is `ok` and the age is missing or greater than `CONTRACTIQ_BACKUP_MAX_AGE_SECONDS` (default 172800) | 1 | Yes when the last good backup is old | A successful status with an unparseable `finished_at` alerts, because the age is null. The clock is the wall clock |
| `outcome_unknown` | At least one job has status `outcome_unknown` | 1 | Yes. The reservation is held until an operator reconciles it | There is no age window. One job left in that status alerts on every later check |
| `provider_failures` | At least one `failed` job has an `error_code` outside the local set | 1 | Yes for a provider error | There is no count greater than 1 and no time window. `budget_exhausted` is outside the local set, so a budget refusal is counted as a provider failure. `failed_jobs` is reported and is not itself an alert. `invalid_pdf` does not alert |
| `queue_stale` | The oldest `queued` job's `created_at` is older than `CONTRACTIQ_QUEUE_MAX_AGE_SECONDS` (default 900) | 1 | Yes when a job is stuck | An unparseable `created_at` produces no age and no alert. The clock is the wall clock |
| `health_check_timeout` | `--check` is still running after 60 seconds | 1 | Yes if a check is stuck | Printed by the alarm handler, not by `diagnose`. It replaces the report for that process |

The local failure codes are `invalid_pdf`, `not_found`, `storage_rejected`, `unsupported_context`, `quota_documents`, `quota_storage`, `quota_jobs`, `quota_daily`, and `needs_ocr`.

`blob_permissions` is `private`, `open`, or `unavailable`. It is not an alert. A mode `0644` database fails `python -m contractiq.ops.permissions check` and still produces an empty `alerts` list when the other checks are healthy.

## Scheduling

This machine is macOS. The login account measured for this checkout was a local user account. `command -v flock` found no binary. The overlap lock is `fcntl.flock` inside `--check`.

`docs/SCHEDULED_BACKUPS.md` is a backup job. It runs `contractiq.ops.schedule` with `/usr/bin/python3`, a checkout working directory, and no lock. That plist is the wrong command for a health check. It was not changed.

The health plist is `deploy/macos/com.contractiq.health.plist`. It was not copied into `~/Library/LaunchAgents` and it was not bootstrapped. `launchctl print gui/<uid>/com.contractiq.health` exited 113: the service is not in that domain.

The plist is a user LaunchAgent:

- Program is `<repo>/.venv/bin/python -m contractiq.ops.health --check`.
- `WorkingDirectory` is `/tmp`. From `/tmp`, that interpreter imports `contractiq` from `src/contractiq`. A checkout working directory would load the repo `.env` into the process. The plist does not set `OPENROUTER_API_KEY`.
- `CONTRACTIQ_DATA_DIR` is the checkout `data` directory. `PATH` is `/usr/bin:/bin`.
- `StartInterval` is 900 seconds. `RunAtLoad` is false.
- The process arms `SIGALRM` for `HEALTH_TIMEOUT_SECONDS` (60) only when `--check` runs and `serving` is a real directory. `ExitTimeOut` 60 is launchd's wait between `SIGTERM` and `SIGKILL` when the job is stopped. It is not the run limit.
- Standard output and error go to `data/serving/health.out` and `health.err`. Those files are created when the job runs. The report has no API key field and no filesystem path.
- No `UserName` key. A user agent runs as the account that bootstraps it. Root is not required.

While the first `--check` holds `serving/.health.lock` (mode `0600`), a second `--check` prints `{"alerts": [], "skipped": "health_check_overlap"}` and exits 0. It does not call `diagnose`. Exit 0 here means the second process did not start a check. It does not mean the system is healthy. The lock file stays after the check and contains no secret.

Install later, as the service account, only after the data directory in the plist is the one you intend:

```bash
id -u
python -m contractiq.ops.permissions prepare
python -m contractiq.ops.permissions check
cp deploy/macos/com.contractiq.health.plist ~/Library/LaunchAgents/com.contractiq.health.plist
launchctl bootstrap gui/$UID ~/Library/LaunchAgents/com.contractiq.health.plist
```

Use the virtualenv interpreter for the two permission commands, and set `CONTRACTIQ_DATA_DIR` if it is not `data` under the current directory. `prepare` changes modes on that tree. It does not change ownership. Do not use `sudo`. Do not put the provider key in the plist. `launchctl kickstart gui/$UID/com.contractiq.health` runs one check immediately. This phase did not run `prepare`, `bootstrap`, or `kickstart`.

## Permissions

Phase 9.5 modes are unchanged: directories `0700`, files `0600`. `prepare_serving_tree` creates `serving`, `blobs`, and `backups` and applies those modes. It does not `chown`. `assert_serving_tree` rejects a symlink, a missing directory, group or other permission bits, and a uid that is not the current process. `assert_service_identity("")` returns. A configured name that is not `getpass.getuser()` raises `ServingPermissionError`. The worker calls both asserts. `diagnose` does not.

Measured on temporary trees:

- A prepared tree, a live pid, a fresh `latest.json`, and an empty database produce no alerts. `--check` exits 0.
- Mode `0644` on `serving.sqlite` fails the permission check with "other users". `diagnose` still reads the file and does not alert.
- Mode `000` on `backups` is reported as `backup_missing`. The mode was restored in the test.
- A worker pid of 2000000000 is `stale` and alerts `worker_stopped`.
- A serving directory with no database, blobs, or backups alerts `database_unavailable`, `worker_stopped`, and `backup_missing`.
- A missing serving directory raises `FileNotFoundError` before any alert.
- `assert_service_identity("not-the-current-user")` raises. The health command does not switch users and does not make that check.

## Shadow log privacy

The 82-contract shadow study was not run. A one-page fixture was written under the test temporary directory. Its page text contained a page-text marker, an evidence-quote marker, an extracted-value marker, and `sk-or-v1-phase165-do-not-log`. The filename contained a filename marker. The glyph `U+2620` was appended to the file bytes and to the parsed page text passed into the shadow logger.

`log_shadow` writes `public_payload`: page counts, glyph counts, status counts, durations, and the two library versions, plus `job_id` and `document_id`. When logging is configured before `glyph_shadow` is imported, that line is JSON. None of the planted markers, the filename, the glyph, or the `\u2620` escape appeared.

A parser exception and a `pdfplumber.open` exception raised inside `inspect_document` are caught per page. The log records `confirmation_unavailable` or `pages_with_candidates`. The exception text is not logged.

`_maybe_shadow` catches a provider error and logs `glyph_shadow_failed` with `error_type` set to the class name. The serving logger is created when `executor` is imported, which is before `configure_logging` in the worker, so that line uses the console renderer. The planted provider message, the key, and the filename were absent. The parsed document object was returned unchanged.

## Backup failure

On a temporary serving tree, one scheduled backup published a completed directory. A second run raised `BackupError` from `before_publish`, before `os.replace`. The first directory's `serving.sqlite` bytes were unchanged. `latest.json` had `status` `failed` and `error_type` `BackupError`. The exception text was not in that file. One `.partial` directory remained and was not published. `diagnose` reported `backup_failed`. Two further `diagnose` calls did not change any file under the backup root.

## Tests

`tests/test_operations_16_5.py`: 23 passed.

Full suite: 353 passed, 1 Starlette `TestClient` warning, 9.84s. Command: `.venv/bin/pytest -o addopts= --tb=line -q`.

The simulations and their exits:

| Case | Result | Exit |
| --- | --- | --- |
| Healthy prepared tree | `alerts` empty | 0 |
| Worker file absent, stale pid, or unreadable JSON | `worker_stopped` | 1 for the absent and stale cases |
| `PermissionError` from `os.kill` | worker reported `running` | 0 |
| `latest.json` age above 10 seconds | `backup_stale` | covered by `diagnose` |
| No status file | `backup_missing` | 1 on the empty CLI tree |
| `status` `failed` | `backup_failed` | covered by `diagnose` |
| Free bytes 5, minimum 10 | `disk_low` | covered by `diagnose` |
| Uncertain reservation `0.02`, committed debit `0.01`, legacy `debited` row `9.99` | uncertain `0.02`, debited `0.01`, alert `outcome_unknown` | covered by `diagnose` |
| Queued job from 2020, max age 10 seconds | `queue_stale` | covered by `diagnose` |
| `invalid_pdf`, `provider_error`, and `budget_exhausted` | `failed_jobs` 3, `provider_failures` 2, alert `provider_failures` | covered by `diagnose` |
| Garbage SQLite file plus a failed backup | `database_unavailable`, `worker_stopped`, `backup_failed` in one report | 1 |
| Readable database with worker, disk, backup, uncertain, provider, and queue faults | all six alerts in one report | covered by `diagnose` |
| Second `--check` while the lock is held | `skipped` `health_check_overlap` | 0 |
| Alarm handler | `health_check_timeout` | 1 |

## Remaining limitations

- Nothing pages a person. The operator has to read the JSON or the launchd log.
- The health agent is not loaded. The plist points at this checkout's `data` directory and virtualenv. Those paths have to be edited if the checkout moves.
- Exit 0 on overlap is not a healthy report. A check stuck in a syscall that does not deliver `SIGALRM` can hold the lock until that process dies.
- `diagnose` does not enforce `0700` or the service-user name. `permissions check` does, and the worker calls it.
- `budget_exhausted` increments `provider_failures`.
- Failed and `outcome_unknown` jobs keep alerting until their status changes. There is no time window.
- Job alerts are omitted when the database is unreadable, because the counts are null.
- A missing serving directory raises `FileNotFoundError` instead of printing `database_unavailable`.
- Partial backup directories are not an alert. The alert is the `latest.json` status.
- `glyph_shadow_failed` is not JSON, because that logger is created before `configure_logging`. The line still carries the exception type rather than the message.
- No provider call was made, and no live serving file was modified.
