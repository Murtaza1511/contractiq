# Phase 17.7 storage security tests

19 December 2026.

Tests used temporary directories, disposable PostgreSQL containers, and a disposable S3-compatible container. The live demo database was not opened. No provider call was made. Nothing was committed or pushed.

Production readiness remains **NOT READY**.

## 1. Environment

| Item | Observed value |
| --- | --- |
| Python | `.venv/bin/python` 3.12 |
| Docker | Available |
| PostgreSQL | Disposable `postgres:16-alpine` containers |
| S3-compatible service | Disposable `scality/s3server:latest` containers named `contractiq-s3-17-7-*` |
| MinIO | Image pull was denied earlier in this phase. MinIO tests were not run |
| LocalStack | Community 3.8 started, but unsigned GET returned 200 and invalid credentials were accepted. It was not used as private-bucket evidence |
| SQLite tests | `tmp_path` files only |
| Live demo database | Not used |
| Provider | Not called |

## 2. Commands

```text
.venv/bin/pytest -o addopts= --tb=line -q tests/test_object_storage_17_7.py
.venv/bin/pytest -o addopts= --tb=line -q
.venv/bin/python scripts/ci/static_checks.py
```

## 3. Required checks

| Required check | Evidence |
| --- | --- |
| Private bucket access | Signed put/get succeeded. Unsigned GET returned 401 or 403. Invalid credentials failed closed |
| Organization-prefixed keys | PostgreSQL local and S3 uploads stored `org/{organization_id}/sha256/{sha256}` |
| Unauthorized reads | Other tenant received 404 for document metadata. Worker materialize for the other tenant raised `not_found` |
| Unauthorized deletes | Other tenant received 404. Object remained until the owner deleted it |
| Missing objects | Worker materialize raised `storage_rejected` |
| Hash mismatch | Tampered stored object failed worker integrity checks. Upload verification refused a corrupted final object |
| Upload interruption | Interrupted put left no ownership row and no cleanup backlog after compensation |
| Database failure after object upload | Ownership was not committed. Final object was removed. Cleanup drained |
| Orphan cleanup | Crash simulation left an uncommitted object and cleanup row. Drain removed both |
| Concurrent deletion | Two deleters left no ownership row. Object was absent after cleanup |
| Worker download and temporary-file cleanup | Worker parsed a downloaded S3 object through a fake model. Temporary path was gone after the job |
| SQLite local storage regression | SQLite upload, cross-tenant 404, and owner delete still used local `DocumentRepository` files |
| No silent S3 fallback | Unreachable S3 configuration raised `unavailable` |
| SQLite refuses S3 | `open_object_store` raised when SQLite was paired with S3 |

## 4. Upload and deletion failure evidence

`tests/test_object_storage_17_7.py` covers:

- `test_database_failure_after_upload_leaves_cleanup_row`
- `test_crash_between_storage_and_database_is_reconciled`
- `test_upload_interruption_and_hash_mismatch_leave_no_owned_document`
- `test_hash_mismatch_and_missing_object_fail_closed`
- `test_deletion_blocks_active_jobs_and_is_idempotent_for_missing`
- `test_concurrent_deletion_of_one_document`
- `test_sqlite_local_upload_and_delete_remain_tenant_scoped`

Deletion while a job exists returned 409. The other tenant's delete returned 404.

## 5. What Scality S3 Server does not prove about AWS S3

A passing disposable test does not prove:

- AWS IAM and bucket-policy evaluation
- S3 Block Public Access
- SSE-S3 or SSE-KMS
- Object versioning and delete markers
- Strong consistency behaviour under AWS regional failover
- CloudTrail data events
- VPC endpoint policy
- Presigned URL expiry
- AWS SigV4 edge cases beyond the requests used here

Those items remain to be validated against AWS after a private bucket exists. This phase did not create AWS resources.

## 6. Results

| Suite | Result |
| --- | --- |
| Full local suite | 438 passed, 1 Starlette deprecation warning |
| `tests/test_object_storage_17_7.py` | 14 passed |
| S3-compatible tests that started Scality S3 Server | 3 passed: private bucket, PostgreSQL upload/download/unauthorized delete, worker download and temporary-file cleanup |
| SQLite serving, security, operations, and ingestion files in the regression command | 78 collected; all passed in the 123-pass regression run |
| `tests/test_postgres_17_4.py`, `tests/test_postgres_serving_17_5.py`, `tests/test_worker_fencing_17_6.py` | 31 collected; all passed in the 123-pass regression run |
| Static checks | `compile_ok`, `import_ok`, `lock_ok packages=32`, `yaml_ok`, `compose_ok`, `scripts_ok` |

The dedicated regression command was:

```text
.venv/bin/pytest -o addopts= --tb=line -q tests/test_object_storage_17_7.py tests/test_phase8_serving.py tests/test_phase9_security.py tests/test_phase11_operations.py tests/test_operations_16_5.py tests/test_operations_16_6.py tests/test_operations_16_7.py tests/test_parsing_and_ingestion.py tests/test_postgres_17_4.py tests/test_postgres_serving_17_5.py tests/test_worker_fencing_17_6.py
```

That command reported 123 passed.

No leftover `contractiq-s3-17-7-*` or `contractiq-pg-*` container remained after the recorded runs.
