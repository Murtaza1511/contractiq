# Phase 17.10 operational readiness

19 December 2026.

This separates implemented monitoring from documented monitoring. Production readiness remains **NOT READY**.

## 1. Health and readiness

| Check | What the code does | Class |
| --- | --- | --- |
| `GET /health` | Returns `{"status":"ok"}`. Does not touch the database | Verified implemented |
| `GET /ready` | Pings the serving store and object store or blob directory | Verified implemented |
| Compose API healthcheck | Calls `/ready` | Verified implemented |
| Compose worker healthcheck | Reads `worker.json` and checks that the PID exists | Verified implemented |
| Worker heartbeat freshness | Operator `diagnose` checks heartbeat age. Container healthcheck does not | Implemented but insufficiently tested |
| PostgreSQL connectivity | `/ready` and `diagnose_postgres` ping the store | Verified implemented |

## 2. Operator diagnostics

SQLite `diagnose` reports database, disk, backup freshness, worker heartbeat, queue age, budget exhaustion, provider failures, and `outcome_unknown`.

PostgreSQL `diagnose_postgres` pings the database, then fills job fields with `_empty_jobs()`. Queue depth, stuck jobs, budget exhaustion, and uncertain outcomes are therefore not measured on the PostgreSQL operator path. Class: Implemented but insufficiently tested.

Cleanup failure and deletion backlog are not health alerts. Class: Not implemented.

## 3. Implemented versus documented monitoring

| Signal | Implemented | Documented only |
| --- | --- | --- |
| Local health JSON and `health-alerts.jsonl` | Yes | |
| Public health kept minimal | Yes | |
| Worker unresponsive detection in operator diagnose | Yes | |
| Backup stale or failed in operator diagnose | Yes | |
| Disk pressure | Yes | |
| CloudWatch or equivalent alarms | | Yes |
| Pager or email delivery | | Yes |
| PostgreSQL queue and stuck-job metrics | | Yes, and currently empty in `diagnose_postgres` |
| Object cleanup failure alarm | | Yes |
| Restore verification as a scheduled drill | Local tests only | Cloud drill |

Alert delivery off the task filesystem is Not implemented. Class for cloud paging: Blocked by external infrastructure.

## 4. Failure handling that operations can rely on

- Provider retries stay off after dispatch
- `outcome_unknown` is not automatically retried
- Lease expiry recovery requeues undispatched work and marks dispatched work uncertain
- Cleanup uses leases and a five-attempt limit
- Backup publish is a directory rename; failure leaves the previous copy
- Worker loop logs `error_type` only and continues

These are Verified implemented in local or disposable tests. They are not a staffed on-call system.

## 5. Recovery operations

| Item | Status | Class |
| --- | --- | --- |
| Local restore into an empty directory | Implemented | Verified implemented |
| Encrypted backup restore with test key | Implemented | Verified implemented |
| Scheduled backup encryption | Only if `CONTRACTIQ_BACKUP_ENCRYPT=true` | Implemented but insufficiently tested |
| Scheduled coordinated object backup | Not the scheduled path | Not implemented |
| Off-host backup | Absent | Not implemented |
| Measured RPO/RTO | Not measured | Designed only |
| Key recovery procedure | Documented; offline copy required | Designed only |

## 6. CI and release gate

Local workflow file `.github/workflows/ci.yml` defines five jobs: secret scan, static checks, tests, dependency audit, container build. Permissions are `contents: read`. The workflow does not reference repository secrets.

| Check | Blocking if the workflow ran? | Current class |
| --- | --- | --- |
| Gitleaks | Yes | Verified implemented locally; GitHub run Blocked because nothing was pushed |
| Static checks | Yes | Verified implemented |
| Pytest | Yes | Verified implemented locally |
| pip-audit Critical/High | Yes | Verified implemented locally in Phase 17.9 |
| Container user and provider-key separation | Yes | Verified implemented in the script |
| Ruff / Hadolint | No | Designed only as informational |
| Branch protection | No | Not implemented |
| CUAD corpus tests on hosted CI | Deselected when corpus is absent | Verified implemented as an exclusion |

Local baseline on 19 December 2026: **462 passed**. That count includes Docker-backed PostgreSQL and S3 tests when Docker is available. Those tests skip if Docker is unavailable. Hosted CI cannot load gitignored CUAD files, so seven corpus tests are deselected there. The full local suite remains required before release.

PostgreSQL and object-storage integration tests exist. They are environment-dependent. They are not a substitute for a staging restore drill.

## 7. Operational verdict

Local diagnostics and container healthchecks exist. Cloud monitoring, PostgreSQL queue metrics, cleanup alarms, off-host backup, and enforced CI do not. The service is not operationally ready for controlled cloud staging.
