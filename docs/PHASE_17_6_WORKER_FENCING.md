# Phase 17.6 worker lifecycle fencing

19 December 2026.

This phase fences every worker-owned job and reservation transition on SQLite and PostgreSQL. A stale worker cannot dispatch, store a provider response, complete, fail, reserve, or commit after another worker holds the lease. Uncertain provider outcomes stay uncertain. Provider retry policy was not changed. Live SQLite data was not migrated. Nothing was committed or pushed.

Production readiness remains **NOT READY**.

## 1. Behaviour at the start of this phase

Phase 17.5 left this state:

| Operation | SQLite | PostgreSQL |
| --- | --- | --- |
| Claim | Sets `lease_owner` and `lease_expires_at` | `claim_next_job` sets the same fields |
| Lease renewal | No dedicated renew path. Dispatch extended the lease | Same |
| `mark_dispatched` | Required matching unexpired `lease_owner` | Same |
| Store provider response | Bound to job and document. No lease check | Same |
| `complete_job` | Updated by `job_id`. No lease check | Same |
| Fail / outcome unknown | Updated by `job_id`. No lease check | Same |
| Reserve / commit | Job id only. No lease check | Same |
| Recover expired jobs | Requeued undispatched work. Dispatched work became `outcome_unknown` | Same rule through `list_expired_leases` |
| Heartbeat | Process file `worker.json`. Not a job mutation | Same local file |

A worker that lost its lease after dispatch could still attempt completion writes. That was GAP-010.

## 2. Fencing rule

`contractiq.api.lease.require_lease` is the shared check.

- The job id must match.
- If the job has a `lease_owner`, the caller must present that same owner.
- The lease must still be unexpired at the mutation time.
- A job with no lease may be changed only by an operator or reconcile path that does not present a worker owner.
- Presenting a worker owner against an unleased job is `409 lease_lost`.
- The check runs inside the same transaction as the write. PostgreSQL also locks the job row with `FOR UPDATE`. Dispatch and renew also require `lease_owner` and `lease_expires_at` in the `UPDATE` predicate.

Stale workers receive `lease_lost`. They do not overwrite the current owner's status, reservation, response, or result.

## 3. Operations now fenced

| Operation | Fence |
| --- | --- |
| Claim | Atomic claim of a queued, undispatched job whose lease is absent or expired |
| Mark running / reserve | `try_reserve` requires the current unexpired owner when a lease exists |
| Mark dispatched | Matching unexpired owner. Also extends the lease |
| Store provider response | Matching unexpired owner. Response remains bound to job, reservation, and document hash |
| Complete job | Matching unexpired owner. Result `job_id` must match |
| Fail job | Matching unexpired owner |
| Mark outcome unknown | Matching unexpired owner. Dispatched reservations stay held |
| Commit reservation | Matching unexpired owner of the reservation's job |
| Renew lease | Matching unexpired owner. Used at the start of `_run` |
| Recover expired jobs | Recovery is an operator/worker recovery action, not a leased worker write. The update requires the lease to still be expired |

Worker heartbeat remains the process file `worker.json`. It is not a job-row mutation. Health still reads that file for heartbeat freshness.

`LedgerBudget` and `DispatchingModel` now receive the claimed `lease_owner` and the same clock used by claim and dispatch. A historical test clock no longer expires a lease against wall-clock time during reserve or commit.

## 4. Crash and uncertain outcomes

These rules are unchanged:

- Crash or lease expiry before dispatch requeues the job and releases the open reservation.
- Crash or lease expiry after dispatch marks `outcome_unknown` and holds the reservation.
- A provider response that never reached persistence is the same uncertain case. Recovery does not call the provider and does not requeue the job.
- Duplicate recovery of the same expired lease is a no-op after the first recovery.
- Concurrent recovery updates require the lease to still be expired, so one job is requeued once.

Reconcile remains an operator action. It finishes an `outcome_unknown` job from a stored response and does not call a model. After recovery the lease is already clear, so reconcile does not present a worker owner.

## 5. Tests

Disposable PostgreSQL tests in `tests/test_worker_fencing_17_6.py` cover:

- Worker A claims, the lease expires, Worker B reclaims, and Worker A cannot dispatch, store a response, complete, fail, reserve, or commit.
- Worker B then completes successfully.
- Crash before dispatch requeues and releases.
- Crash after dispatch holds the uncertain reservation and does not requeue.
- A response lost before persistence stays `outcome_unknown`.
- Duplicate and concurrent recovery requeue once.
- An expired lease blocks completion during long processing.

SQLite recovery and worker tests were re-run. Provider calls were not made. Fake stores and deterministic clocks were used.

## 6. Remaining limits

- Blobs remain local files. `documents.sqlite` is still the local document index.
- SQLite remains the default demo backend.
- Multiple cloud workers are still undeployed.
- Production readiness remains **NOT READY**.
