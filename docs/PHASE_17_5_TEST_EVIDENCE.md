# Phase 17.5 test evidence

19 December 2026.

Tests used disposable databases only. The live demo database was not opened. No provider call was made.

## Environment

| Item | Observed value |
| --- | --- |
| Python | `.venv/bin/python` 3.12 |
| Docker | Available |
| PostgreSQL | Disposable `postgres:16-alpine` containers named `contractiq-pg-17-4-*` |
| Database | Container database `contractiq` on `127.0.0.1`, discarded after each test module or function |
| SQLite tests | `tmp_path` files only |
| Live demo database | Not used |
| Provider | Not called |

If Docker or PostgreSQL had been unavailable, the PostgreSQL tests would have been skipped and reported as not run. That did not happen in this run.

## Commands

```text
.venv/bin/pytest -o addopts= --tb=line -q
.venv/bin/python scripts/ci/static_checks.py
```

## Results

| Suite | Result |
| --- | --- |
| Full local suite | 415 passed, 1 Starlette deprecation warning |
| `tests/test_postgres_17_4.py` and `tests/test_postgres_serving_17_5.py` | 22 passed |
| Static checks | `compile_ok`, `import_ok`, `lock_ok packages=32`, `yaml_ok`, `compose_ok`, `scripts_ok` |

The full suite includes the existing SQLite serving, recovery, identity, and CI tests.

## Phase 17.5 coverage

| Required check | Test |
| --- | --- |
| SQLite backward compatibility | `test_sqlite_demo_backend_still_authenticates_and_isolates_tenants` |
| Lease-owner fencing on SQLite | `test_sqlite_stale_worker_cannot_dispatch_after_lease_expires` |
| API authentication and tenant resolution | `test_postgres_api_auth_documents_jobs_and_cross_tenant_reads` |
| Organization-scoped document creation | same API test, upload as `org-a` |
| Cross-tenant document, job, and result access | same API test, `org-b` receives 404 |
| Credential revocation and expiry | `test_postgres_revocation_expiry_and_suspension_fail_closed` |
| Organization suspension | same revocation test |
| RLS with missing context | `test_postgres_rls_missing_context_and_pool_reuse` |
| Reused pooled connection context reset | same RLS test, second query after a scoped read sees zero rows |
| Job claim concurrency | `test_postgres_claim_concurrency_ownership_and_lease_fencing` |
| Worker ownership mismatch | `test_sqlite_worker_refuses_a_job_without_matching_ownership` and `test_postgres_job_create_requires_matching_ownership` |
| Lease-owner fencing on PostgreSQL | claim concurrency test, stale `worker-a` cannot dispatch after `worker-b` reclaims |
| Reservation concurrency | `test_postgres_reservation_concurrency_respects_the_organization_cap` |
| Commit, release, and uncertain-hold accounting | `test_postgres_organization_budget_commit_release_and_uncertain_hold` |

The SQLite fencing test proves that a worker without the current lease cannot dispatch after expiry and reclaim.

## Database used

PostgreSQL integration tests started a fresh Docker container, applied `db/postgres/001_schema.sql` through `004_serving_runtime.sql`, connected as `contractiq_app` or `contractiq_worker`, and removed the container afterwards. No leftover `contractiq-pg-*` container remained after the recorded runs.

## Not run

- Live SQLite migration
- Cloud deployment
- Object-storage integration
- Human OIDC login
- Provider calls
- Hosted GitHub Actions, which were not started from this workspace

## Verdict for this evidence

The local suite and disposable PostgreSQL tests passed. Production readiness remains **NOT READY**.
