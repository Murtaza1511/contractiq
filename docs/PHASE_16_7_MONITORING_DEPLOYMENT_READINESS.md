# Phase 16.7 — Monitoring deployment and alert lifecycle

## 1. Executive summary

Phase 16.7 adds an append-only alert lifecycle, splits failure classes that Phase 16.6 collapsed, and treats worker responsiveness as a local heartbeat rather than pid existence. The macOS LaunchAgent template was audited and was not loaded.

`python -m contractiq.ops.health --check` still prints the health JSON and uses the same exit codes. A healthy check no longer writes a snapshot into `serving/health-alerts.jsonl`. The file now receives one `opened` line when a known alert appears and one `recovered` line when it disappears. Repeating the same check does not append another opening.

Deployment recommendation: **READY FOR LOCAL MANUAL TESTING**. This is not a production recommendation. The LaunchAgent was not executed.

## 2. Existing Phase 16.6 behaviour verified

The current code was read before these changes. These Phase 16.6 behaviours are still true:

- Exit codes remain 0 healthy, 1 alerts, 2 overlap skipped, 3 unable to finish, 4 permission or configuration failure, and 64 invalid arguments. Alerts still win when a permission failure is also present.
- An overlap skip still returns `{"alerts": [], "outcome": "skipped", "skipped": "health_check_overlap"}` and does not diagnose. That path does not update alert history, so an empty skip cannot recover an open alert.
- The health command still does not create `serving/`. Storage failures stay structured (`missing`, `inaccessible`, `symlink`, `not_a_database`, and the backup reasons from 16.6).
- Worker ownership still uses `os.kill(pid, 0)` and `ps`. `PermissionError` is still not a running worker.
- `invalid_pdf` and the other local codes remain counters. They do not raise `provider_failures`.
- Public `GET /health` and `GET /ready` are unchanged. No provider call was added.

Three Phase 16.6 statements are no longer the current behaviour. The Phase 16.6 report is left as the record of that earlier design.

- `budget_exhausted` was counted inside `provider_failures`. It now has its own counter and alert.
- Every `--check` appended the full report. `--check` now appends only `opened` and `recovered` events, and a healthy no-op does not create the JSONL file.
- `worker_responsive` was always `not_checked`. A missing or dead worker is now `not_running`. A live worker is `responsive`, `stale`, or `invalid` from `heartbeat_at`. `not_checked` remains when the process cannot be judged (`not_owned`, `unverified`).

Tests updated because of those three changes:

- `tests/test_operations_16_5.py`: the mixed failure fixture now expects `provider_failures == 1`, `budget_exhausted_jobs == 1`, and both alerts. `local_failures` stays 1.
- `tests/test_operations_16_6.py`: a healthy `--check` expects `notification == "unchanged"`. The secret-redaction check removes `worker.json` first so an `opened` event exists to inspect. A missing worker file expects `worker_responsive == "not_running"`.

## 3. Design decisions

The smallest store that meets the lifecycle rules is the existing JSONL file plus an exclusive `flock` on `serving/.alert-history.lock`. No second database was added.

Fingerprint is the alert name. These alerts are process-wide conditions (`provider_failures` means "at least one current `provider_error` job"), so the relevant scope is the serving directory, not a job id. Job ids, paths, amounts, and messages are not written. An unknown alert string is rejected and is not copied into the defect report.

History is updated only after a completed diagnosis. Skip, configuration failure, timeout, and an unexpected exception do not sync history. A notification write failure sets `notification` to `failed` and leaves the exit code on the health result.

Job-sourced alerts (`outcome_unknown`, `provider_failures`, `budget_exhausted`, `unclassified_failure`, `queue_stale`) are held while `database != ok`. Missing counts are not treated as recovery.

The worker heartbeat is three fields in `serving/worker.json`: `pid`, `started_at`, and `heartbeat_at`. The file is replaced with `os.replace` after a mode `0600` temporary file. The same pid keeps its original `started_at`.

## 4. Alert lifecycle state model

Each known alert is either absent from the open set or present in it. The JSONL file is the only memory. Lines are never deleted or rewritten. A new check appends.

| Observation | History action |
| --- | --- |
| Alert active, not in the open set | Append `{"event":"opened","alert":NAME,"fingerprint":NAME,"at":ISO}` |
| Alert active, already open | Append nothing |
| Alert absent, currently open | Append `recovered` and drop it from the open set |
| Alert absent, not open | Append nothing |
| Recovered alert becomes active again | Append a new `opened` |
| Database unreadable and the alert is job-sourced | Leave the previous open/closed state unchanged |

`notification` is `written` when at least one line was appended, `unchanged` when history was readable and no line was needed, `failed` when the lock or write failed, and `not_requested` for skip, timeout, validation, and an unfinished check.

Parse rules:

- A missing file is `missing`. An empty file is `empty`. Neither creates a JSONL line by itself.
- Whitespace-only lines are ignored.
- A final line with no newline that is not valid JSON is a non-blocking `truncated` defect. Complete lines before it are used. The next successful append starts with a newline so that fragment becomes its own line.
- A newline-terminated line that is invalid JSON, has the wrong shape, or names an unknown alert is blocking. `status` is `malformed`, `open` is null, and nothing is appended. The raw line is not copied into the report. Line number and reason (`json`, `shape`, or `encoding`) are the only defect fields.
- After a torn tail has been isolated by a newline, the following check sees that fragment as a complete malformed line and pauses further transitions until the file is repaired. The fragment is kept.

Concurrent `--check` processes take the history lock for the read-and-append. Two simultaneous opens of the same alert produced one `opened` line in the test. The lock is per process. The overlap lock on `.health.lock` still skips a second full diagnosis. The history lock covers a direct history update that does not hold the health lock.

## 5. Alert classification table

Historical job rows are not rewritten. Classification is a read of `jobs.status` and `jobs.error_code`.

| Class | Alert | Rule | Group |
| --- | --- | --- | --- |
| Infrastructure | `database_unavailable`, `disk_low`, `disk_unavailable` | Storage or free-space check failed | `current`, `infrastructure` |
| Worker | `worker_stopped`, `worker_not_owned`, `worker_unverified`, `worker_unresponsive`, `worker_heartbeat_invalid` | Process or heartbeat check failed | `current`, `worker` |
| Provider | `provider_failures` | One or more `failed` jobs with `error_code` `provider_error` | `unresolved`, `provider` |
| Budget | `budget_exhausted` | One or more `failed` jobs with `error_code` `budget_exhausted` | `unresolved`, `budget` |
| Unknown provider outcome | `outcome_unknown` | One or more jobs in `outcome_unknown` | `unresolved`, `uncertain` |
| Local input | none | `invalid_pdf`, `not_found`, `storage_rejected`, `unsupported_context`, quota codes, `needs_ocr` increment `local_failures` only | counter |
| Other failed job | `unclassified_failure` | `failed` with a code outside the three sets above, including `unexpected` | `unresolved`, `other` |
| Backup | `backup_failed`, `backup_missing`, `backup_inaccessible`, `backup_malformed`, `backup_unreadable`, `backup_stale` | `latest.json` status or age | `current`, `backup` |
| Queue | `queue_stale` | Oldest `queued` job older than `CONTRACTIQ_QUEUE_MAX_AGE_SECONDS` (default 900) | `current`, `queue` |

`failed_jobs` remains the total. A running SQLite row sets `worker_activity` to `leased` and is not proof the process is alive.

## 6. Worker responsiveness findings

The worker writes `worker.json` once before the loop and again after every iteration, including after an iteration exception, before it sleeps or returns. Shutdown still deletes the file. The signal handler does not write the heartbeat.

The health check never reports `responsive` from pid existence alone.

| Signal | `worker` | `worker_responsive` | Alert |
| --- | --- | --- | --- |
| File missing | `stopped` | `not_running` | `worker_stopped` |
| Pid not alive | `stale` | `not_running` | `worker_stopped` |
| File unreadable | `unreadable` | `inaccessible` | `worker_stopped` |
| File is not a worker object | `unreadable` | `invalid` | `worker_stopped` |
| Pid alive, `heartbeat_at` missing, naive, unparseable, or more than 5 seconds in the future | `running` | `invalid` | `worker_heartbeat_invalid` |
| Pid alive, heartbeat older than the limit | `running` | `stale` | `worker_unresponsive` |
| Pid alive, heartbeat age within the limit | `running` | `responsive` | none from the heartbeat |
| Pid exists but is not owned, or cannot be signalled | `not_owned` or `unverified` | `not_checked` | `worker_not_owned` or `worker_unverified` |

The limit used by `--check` is `int(CONTRACTIQ_REQUEST_TIMEOUT_S) + 120`. The default timeout is 180, so the default limit is 300 seconds. `diagnose` defaults to 300 when a caller does not pass the limit.

A heartbeat older than the limit is the protection against a reused pid: the new process does not refresh `heartbeat_at`. That protection starts only after the freshness window. Inside the window, a reused pid can still look responsive. `ps` start time was not parsed.

The heartbeat is not updated during `run_once`. A provider call that runs longer than the limit looks unresponsive even though the process still exists. That is the intended stale signal, not a second liveness probe.

## 7. LaunchAgent audit findings

`deploy/macos/com.contractiq.health.plist` was not modified and was not loaded. `launchctl bootstrap` and `launchctl load` were not run.

Verified on this machine:

- `plutil -lint` printed `OK`.
- `launchctl print gui/<uid>/com.contractiq.health` exited 113: the service was not in that user domain.
- `ProgramArguments` is the absolute path `.venv/bin/python`, then `-m contractiq.ops.health --check`. That interpreter exists, is executable, and imports `contractiq.ops.health` when its working directory is `/tmp`.
- `WorkingDirectory` is `/tmp`. Settings load `.env` from the process working directory, so this job does not read the repository `.env`.
- `EnvironmentVariables` sets `CONTRACTIQ_DATA_DIR` to this checkout's `data` directory and `PATH` to `/usr/bin:/bin`. `OPENROUTER_API_KEY` is not set.
- `data/` exists and is mode `0755`. `data/serving/` does not exist. The health command will not create it.
- `StandardOutPath` is `data/health.out` and `StandardErrorPath` is `data/health.err`. Neither file exists. Their parent `data/` does exist.
- There is no `UserName`. The `launchd.plist` manual says that for agents `UserName` is ignored. The domain for this login user is `gui/<uid>`.
- `StartInterval` is 900 and `RunAtLoad` is false.
- `ProcessType` is `Background`. `ExitTimeOut` is 60.

Verified from the `launchd.plist` manual, not by running the agent:

- `StartInterval` starts the job every N seconds. A firing is missed if the system is asleep, and a firing is missed if the job is already running. launchd itself will not overlap one health job with the next interval. The flock still matters for a second manual start.
- `ExitTimeOut` is the wait between `SIGTERM` and `SIGKILL` when the job is stopped. Zero means infinity. It is not a run-time limit. The health process uses its own 60-second `SIGALRM`.
- `ProcessType` `Background` applies resource limits so the job does not disrupt the user. `Standard` is the unset equivalent.
- `StandardOutPath` maps stdout to the file and creates the file if it is missing, with ownership from `UserName`/`GroupName` when those are set and permissions from `Umask` when that is set. The manual does not say the parent directory is created. This plist has no `Umask` and no `UserName`.
- `StandardErrorPath` is opened read-write. The same create-if-missing wording applies. The manual text that was read does not define a size limit or rotation.
- `KeepAlive` defaults to false. `SuccessfulExit` restarts a job only when it is inside a `KeepAlive` dictionary. This plist has no `KeepAlive`, so a nonzero health exit is not a restart condition. The manual does not say a nonzero status disables later `StartInterval` runs. That later-run behaviour was not observed.
- `ThrottleInterval` defaults to not spawning more than once every 10 seconds. 900 is above that default.
- `AbandonProcessGroup` is unset, so when the job dies launchd kills remaining processes in that process group.

Not verified, because the agent was not loaded:

- Whether launchd truncates or appends `health.out` on each start.
- The mode of log files launchd would create.
- That a nonzero exit is followed by another run 900 seconds later.
- That a missing `data/` directory prevents log open. The directory currently exists, so that failure was not reproduced. The manual does not say launchd creates the parent.
- Behaviour under sleep, or while a previous health process is still inside the 60-second alarm.

## 8. Operator runbook

The lifecycle file says whether a condition is active. `opened` without a later `recovered` is active. `recovered` is historical until a later `opened`. `alert_history.status` of `malformed` means new transitions are paused. Repair the bad line by appending a corrected record or by replacing the file only after copying it aside. Do not truncate it as a first step.

| Alert | What happened | Evidence | First look | Safe step | Do not |
| --- | --- | --- | --- | --- | --- |
| `outcome_unknown` | A provider request may have been sent and the local outcome was not finished | Job status, reservation `uncertain`, interrupt reason on the row | One job's stored response, if any | Reconcile only from a stored response and matching document hash | Retry the document to "see what happened." That can send another paid request |
| `budget_exhausted` | The local serving cap could not reserve the next call | `budget_exhausted_jobs`, `CONTRACTIQ_SERVING_BUDGET_USD` | `budget_reservations` states. `committed` and `uncertain` count | Leave `uncertain` rows in place. Decide whether the cap is the intended ceiling | Treat this as an empty provider account, or raise the cap only to force one job |
| `provider_failures` | A finished job stored `provider_error` | That `error_code` and the reservation state | The job row and the provider error class in logs (`error_type` only) | Decide from the stored outcome whether another submission is acceptable | Read every `failed` row as an upstream outage. Local and budget failures are separate |
| `unclassified_failure` | A `failed` job used a code outside the local, budget, and `provider_error` sets | `unclassified_failures` and the row's `error_code` | That code | Treat `unexpected` as an application failure | Relabel it as `provider_error` in the database |
| `backup_failed` and the other backup alerts | The latest backup record is failed, stale, missing, or unreadable | `latest.json` status and `backup_reason` | The newest completed backup directory | Keep that directory. Run a new backup only after the reason is understood | Delete the last good copy or the `.partial` directory as a repair |
| `database_unavailable` | SQLite could not be opened or `quick_check` failed | `database_reason` | File type, permissions, and whether writers are still running | Stop writers before any restore from a backup | Delete or recreate `serving.sqlite`, or run a destructive SQLite recovery from this alert |
| `worker_stopped` | No live owned process matches `worker.json` | `worker` `stopped` or `stale`, `worker_responsive` `not_running` | Whether the worker process was meant to be up | Start one worker with `python -m contractiq.api.worker` after permissions check | Start a second worker against the same directory to "wake" the first |
| `worker_unresponsive` | The pid is alive and the heartbeat is older than the limit | `worker` `running`, `worker_responsive` `stale`, age in seconds | Whether a job is inside a provider call | Wait out one request timeout before restarting. Then use the normal stop signal | Treat the pid alone as healthy, or kill the process on the first stale sample during a long call |
| `worker_heartbeat_invalid` | The pid is alive and `heartbeat_at` is missing or not a timezone-aware timestamp | `worker_responsive` `invalid` | `worker.json` shape, not its document contents | Restart the worker so it rewrites the file | Invent a timestamp by hand |
| Inaccessible worker file | The status file cannot be read | `worker` `unreadable`, `worker_responsive` `inaccessible` | Ownership and mode of `worker.json` | Restore mode `0600` for the service user | Report the worker as stopped solely because `ps` was not consulted |
| `queue_stale` | A job has been `queued` longer than the configured age | `oldest_queued_age_seconds` | Worker state first. A stopped worker explains a growing queue | Start or repair the worker. Leave the job `queued` | Mark the job failed to clear the alert |
| `disk_low` / `disk_unavailable` | Free space is low or could not be read | `free_bytes`, `disk_reason` | Volume free space | Free space before deleting blobs. Use the dry-run garbage-collection command | Delete backups or the database to silence the alert |

`invalid_pdf` and the other local codes stay in `local_failures`. They mean the worker did not need a provider call for that failure. They are not an outage.

No step above repairs a job, a reservation, or a backup by itself. The health command does not change those rows.

## 9. Simulation results

`tests/test_operations_16_7.py::test_monitoring_simulation_covers_failure_recovery_and_recurrence` runs this sequence on a temporary serving tree. Jobs and reservations are fixtures. The reservation note contained the markers `PHASE16_7_CONTRACT_TEXT` and `sk-or-v1-phase167-do-not-log`. Neither marker appeared in the health JSON or in `health-alerts.jsonl`. No provider client was constructed.

| Step | Condition | Exit | History event |
| --- | --- | --- | --- |
| 1 | Fresh worker, fresh backup, no failing jobs | 0 `healthy` | none; history `missing`; notification `unchanged`; `worker_responsive` `responsive` |
| 2 | `worker.json` removed | 1 | `opened` `worker_stopped`; responsive `not_running` |
| 3 | Dead pid written into `worker.json` | 1 | no new line; `worker` `stale`; still one `worker_stopped` opening |
| 4 | Live pid with heartbeat `2020-01-01` | 1 | `recovered` `worker_stopped`, then `opened` `worker_unresponsive` |
| 5 | One `failed` / `provider_error` job | 1 | `opened` `provider_failures`; `budget_exhausted` absent |
| 6 | One `failed` / `budget_exhausted` job | 1 | `opened` `budget_exhausted`; provider opening count stays 1; provider count stays 1 |
| 7 | One `outcome_unknown` job | 1 | `opened` `outcome_unknown` in group `uncertain` |
| 8 | `latest.json` status `failed` | 1 | `opened` `backup_failed` |
| 9 | One `queued` job from 2020 | 1 | `opened` `queue_stale` |
| 10 | Fresh heartbeat, backup `ok`, fixture sets every job to `completed` | 0 | `recovered` for `worker_unresponsive`, `provider_failures`, `budget_exhausted`, `outcome_unknown`, `backup_failed`, and `queue_stale`; no `opened` |
| 11 | Fixture sets the provider job back to `failed` / `provider_error` | 1 | a second `opened` `provider_failures`; one matching `recovered` remains |

The SQL updates in steps 10 and 11 are fixture-only. The health command does not update job rows.

## 10. Test results

New tests in `tests/test_operations_16_7.py`:

- First observation, five repeated checks, recovery, and recurrence.
- Empty history versus a missing file.
- Truncated final line, then the isolated fragment blocking the next check.
- Malformed middle line: no append, secret text absent from the report, original line kept.
- Two simultaneous history updates produce one `opened` line.
- `health-alerts.jsonl` replaced by a directory: notification `failed`, exit code still 0 on a healthy tree.
- Database replaced after `provider_failures` opened: no `recovered` line for that alert.
- `invalid_pdf`, `provider_error`, `budget_exhausted`, `unexpected`, and `outcome_unknown` stay in different counters and groups.
- Fresh, stale, missing, and unreadable heartbeats. Pid existence without `heartbeat_at` is `invalid`, not `responsive`.
- The simulation in section 9.

Command:

```bash
.venv/bin/pytest -o addopts= --tb=line -q
```

Result: **373 passed, 1 Starlette `TestClient` warning, 13.77 seconds**. The focused 16.5, 16.6, and 16.7 file run was 43 passed.

`plutil -lint deploy/macos/com.contractiq.health.plist` printed `OK`.

`pyproject.toml` does not configure Ruff or mypy. Those checks were not invented.

## 11. Security and privacy review

Event lines contain `event`, `alert`, `fingerprint`, and `at`. Fingerprint equals the known alert name. Defects contain a line number and a reason code. Notification errors are an exception class name or `directory` / `symlink`.

The parser does not copy a malformed line into the JSON report. A planted key and a planted contract marker in a reservation note stayed out of stdout and out of new history lines. A planted key used as an alert name was rejected and was not echoed.

History writes use `O_APPEND | O_CREAT | O_WRONLY | O_NOFOLLOW` and mode `0600`. The command does not follow a symlink and does not create `serving/` in order to write the file. The health overlap lock and the history lock are separate. Skip and failure paths that did not finish a diagnosis do not append, so they cannot clear an open alert.

The heartbeat file is mode `0600` and holds a pid and two timestamps. It has no job payload.

The LaunchAgent environment does not include the provider key. Its working directory is `/tmp`, so it does not load the repository `.env`. The template still points at this checkout. It was not installed.

## 12. Remaining limitations

Fixed:

- Repeated checks no longer append a duplicate opening for an alert that is still active.
- Recovery and a later recurrence are separate events.
- `budget_exhausted` is not reported as a provider outage.
- `invalid_pdf` is not a provider failure.
- A live pid without a fresh heartbeat is not reported as responsive.
- A database outage does not recover job alerts whose counts can no longer be read.

Mitigated:

- Concurrent history updates share an exclusive flock. Two processes opening the same alert appended one line in the test.
- A torn final line is isolated and does not erase earlier events. The next check then pauses on that fragment until a person repairs the file.
- A history write failure does not change the exit code.
- Pid reuse is visible as a stale heartbeat only after the freshness window.

Unresolved:

- The heartbeat is not refreshed during an in-flight job. A call longer than the timeout plus 120 seconds alerts `worker_unresponsive` while the process is still working.
- Inside the freshness window, a recycled pid can still look responsive.
- `not_checked` remains for a process that exists but is not owned or cannot be signalled. Freshness is not judged in those states.
- There is still no per-job acknowledgement. `provider_failures` stays open until no current job has `provider_error`. That is the row state, not an operator acceptance flag.
- A malformed history line pauses transitions. The health command will not rewrite the file to skip it.
- The LaunchAgent has not been executed. Log append-versus-truncate, created file mode, and the next run after a nonzero exit were not observed.
- The plist paths are this checkout. `data/` is mode `0755`. Log files do not exist yet.
- No log rotation or size limit is configured.
- `queue_stale` uses the existing 900-second setting. No new age window was added for failed jobs.
- Public HTTP health is still only `{"status":"ok"}` and `{"status":"ready"}`.

## 13. Explicit deployment recommendation

**READY FOR LOCAL MANUAL TESTING**

Run `python -m contractiq.ops.health --check` by hand against a prepared serving directory and read `serving/health-alerts.jsonl` before anyone loads the LaunchAgent. Do not treat this checkout template as a scheduled production monitor. The agent was not loaded in this phase, and several launchd behaviours above are manual statements rather than observed runs.
