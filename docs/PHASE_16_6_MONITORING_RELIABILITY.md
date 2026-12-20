# Phase 16.6 monitoring reliability

`--check` now has one exit code per outcome, storage failures stay in the JSON, and a `PermissionError` from the worker pid is no longer treated as a healthy process. No LaunchAgent was loaded. No provider was called. The checkout's serving databases and backups were not opened.

Phase 16.5 recorded overlap as exit 0 and a signal permission error as `worker: running`. Those two results are the ones this phase changes. The public `/health` and `/ready` routes are unchanged.

## Exit codes

`python -m contractiq.ops.health --check` prints one JSON object. `outcome` and `exit_code` name the same result.

| Code | `outcome` | Meaning |
| --- | --- | --- |
| 0 | `healthy` | The check finished. `alerts` is empty. Permission checks passed |
| 1 | `alerts` | The check finished. `alerts` is non-empty |
| 2 | `skipped` | Another check holds `serving/.health.lock`. `diagnose` did not run |
| 3 | `unable` | The check did not finish. The alarm prints `health_check_timeout`. An unexpected exception prints `health_check_failed` and `error_type` |
| 4 | `permissions` | Settings failed validation, or the service user / serving-tree mode check failed, and `alerts` is empty |
| 64 |  | argparse rejected the command line. This is not a health result |

Exit 0 is the only healthy code. A skip is exit 2 with `skipped` set to `health_check_overlap` and `alerts` empty. A monitor that treats every exit 0 as success will not count a skip as success.

When alerts and a permission failure are both present, the exit is 1. `permission_failures` is still in the JSON, so the permission failure is not dropped. Exit 4 is only the case with no service alert: wrong `CONTRACTIQ_SERVICE_USER`, a serving tree `assert_serving_tree` rejects, or `ValidationError` while loading settings. A validation failure prints `error_type` `ValidationError` and `reason` `configuration_invalid`. It does not print the rejected value, and it does not create a data directory.

Without `--check`, the process prints the report and exits 0. The codes above apply to `--check`.

## Storage

`diagnose` does not create or repair `serving`. A missing path, a path whose parent cannot be searched, a database that cannot be opened, and a backup status file that cannot be parsed each produce a report.

| Condition | Field | Alert |
| --- | --- | --- |
| Serving directory absent | `database_reason` `missing`, `disk` `unavailable` | `database_unavailable`, `disk_unavailable`, `worker_stopped`, `backup_missing` |
| Serving path cannot be stat'd | `database_reason` `inaccessible` | same family, with `backup_inaccessible` instead of `backup_missing` |
| SQLite file mode blocks open | `database_reason` `inaccessible` | `database_unavailable` |
| File is not a database | `database_reason` `not_a_database` | `database_unavailable` |
| `quick_check` is not `ok` | `database_reason` `quick_check_failed` | `database_unavailable` |
| Backup directory or status file cannot be stat'd or read | `last_backup_status` `inaccessible` | `backup_inaccessible` |
| Status file is not JSON, or `status` is not `ok` or `failed` | `last_backup_status` `malformed` | `backup_malformed` |

The exception text is not copied into the report. A garbage database still leaves worker and backup results in the same object. Job counts stay null when the database cannot be read, so queue, provider, and `outcome_unknown` alerts are not invented for that run.

## Worker liveness

`os.kill(pid, 0)` answers existence. It does not answer responsiveness. The report field `worker_responsive` is `not_checked`. There is no heartbeat file and no new listener.

`/bin/ps -p <pid> -o uid=` supplies the owner. The uid is not printed. `worker_owner` is `expected` when it matches this process, `other` when it does not, and `unknown` when `ps` does not return a uid.

| Observation | `worker` | `worker_process` | Alert |
| --- | --- | --- | --- |
| No `worker.json` | `stopped` | `absent` | `worker_stopped` |
| `kill` raises `ProcessLookupError` | `stale` | `absent` | `worker_stopped` |
| JSON is unreadable, or the file cannot be read | `unreadable` | `unknown` | `worker_stopped` |
| `kill` succeeds and the uid matches | `running` | `present` | none |
| The process exists and the uid does not match | `not_owned` | `present` | `worker_not_owned` |
| `kill` raises `PermissionError` and the uid matches or is unknown | `unverified` | `present` | `worker_unverified` |

On Unix, `PermissionError` from `kill(pid, 0)` means the process exists and this user cannot signal it. That used to be reported as `running`. It is now `not_owned` or `unverified`.

`worker_activity` is `leased` when a job row has status `running`, and `idle` otherwise. A leased row with no live pid stays `worker_stopped`. The row is not evidence that a process is alive or that it is making progress.

## Alert lifecycle

`alerts` is the list that selects exit 1. `alert_groups` splits that list:

- `current` — database, disk, worker, backup, and `queue_stale`. `queue_stale` still uses the existing `CONTRACTIQ_QUEUE_MAX_AGE_SECONDS` value. No new age cutoff was added.
- `unresolved` — `outcome_unknown` and `provider_failures`. The job row is still in that state.
- `events` — always `[]`.

`failed_jobs` and `local_failures` are counters. A failed job whose `error_code` is in the local set (`invalid_pdf`, `not_found`, `storage_rejected`, `unsupported_context`, the quota codes, `needs_ocr`) increments `local_failures` and does not alert. A non-local code, including `budget_exhausted`, increments `provider_failures` and alerts.

A later `latest.json` with `status` `ok` removes `backup_failed`. The older backup directory is left in place. A failed job row is not deleted and has no accepted or resolved column. `finished_at` is not used as a window, because a terminal `failed` status does not say the operator has accepted it. The same `provider_failures` alert is therefore still present on the next check. That limit is the data, not a chosen timeout.

The append-only file records each run. It does not suppress the next alert.

## Notification

The local record is `serving/health-alerts.jsonl`, mode `0600`, one JSON object per line, opened with `O_APPEND` and `O_NOFOLLOW`. `--check` writes it only when `serving` is already a real directory. The health command does not create that directory. A symlink is not followed.

The line is the same object printed to stdout, including `outcome` and `exit_code`. It has no API key, no exception text, and no filesystem path.

If the append fails, stdout still has the health result, `notification` is `failed`, and `notification_error` is the exception class name. The exit code stays the health exit. A timeout does not append; the alarm writes `notification` `not_requested` to stdout and exits 3. The `finally` path clears the alarm and releases the lock. A following check can acquire `serving/.health.lock`.

launchd's `StandardOutPath` and `StandardErrorPath` remain the capture for the process. They are not a substitute for the exit code. No mail, chat, or external notifier was added.

## Scheduling readiness

`deploy/macos/com.contractiq.health.plist` was not copied and not bootstrapped. `launchctl print gui/<uid>/com.contractiq.health` exited 113. `plutil -lint` reported the file OK.

Checked on this machine:

- The program is `<repo>/.venv/bin/python`, and that file is executable. From `/tmp` it imports `contractiq.ops.health`.
- `WorkingDirectory` is `/tmp`, so the repo `.env` is not loaded. The plist sets `CONTRACTIQ_DATA_DIR` and `PATH` only. It does not set `OPENROUTER_API_KEY`.
- The command is the interpreter plus `-m contractiq.ops.health --check`. It is not an interactive shell.
- There is no `UserName` key. A user agent runs as the account that bootstraps it. This login is a local user account. Root is not required.
- Overlap is the in-process `fcntl` lock. The plist does not start a second copy on its own; a second start exits 2.
- The process alarm is `HEALTH_TIMEOUT_SECONDS` (60). `ExitTimeOut` 60 is launchd's wait between `SIGTERM` and `SIGKILL` when the job is stopped. It is not the run limit.
- `StartInterval` is 900. `RunAtLoad` is false.

The log paths were `data/serving/health.out` and `health.err`. Those parents are the directory the check is diagnosing. If `serving` is missing, launchd cannot open the log and the process never prints the report. The paths are now `data/health.out` and `data/health.err`. `data/` still has to exist before bootstrap. The health command will not create it.

The backup plist in `docs/SCHEDULED_BACKUPS.md` was not changed.

## Tests

`tests/test_operations_16_6.py`: 11 passed. `tests/test_operations_16_5.py` was updated where it asserted the old overlap exit, the old timeout exit, a permission error as a healthy worker, an inaccessible backup reported as missing, and a missing serving directory raising `FileNotFoundError`.

Full suite: 364 passed, 1 Starlette `TestClient` warning, 13.10s. Command: `.venv/bin/pytest -o addopts= --tb=line -q`.

## Remaining limitations

- Exit 1 hides a simultaneous permission failure from a monitor that reads only the exit code. The JSON still lists `permission_failures`.
- `worker_responsive` is never measured. A live pid can be wedged.
- `ps` failing after a successful `kill` leaves `worker_owner` `unknown` and does not by itself alert.
- `provider_failures` and `outcome_unknown` repeat until the job status changes. There is no acknowledgement column, and no age cutoff was added.
- `budget_exhausted` remains inside `provider_failures`.
- `events` is empty. The alert file is a history of runs, not a latch that fires once.
- A syscall that does not deliver `SIGALRM` can hold the lock until that process dies.
- The LaunchAgent is not loaded. The plist paths are this checkout.
- No provider call was made, and no live serving file was modified.
