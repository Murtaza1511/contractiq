# Phase 17.6 operational tooling

19 December 2026.

This phase makes admin, backup, restore, reconcile, schedule, and health select the configured serving backend explicitly. PostgreSQL does not fall back to SQLite. Live demo paths are refused for backup and restore. Nothing was committed or pushed.

Production readiness remains **NOT READY**.

## 1. Behaviour at the start of this phase

Admin, backup, restore, health, and schedule opened SQLite files under `data_dir/serving/`. PostgreSQL serving existed for the API and worker, but operator commands still used the demo database. A PostgreSQL configuration could therefore inspect or mutate the wrong store.

## 2. Backend selection

`require_backend` accepts only `sqlite` or `postgres`. If the backend is `postgres` and `CONTRACTIQ_DATABASE_URL` is empty, the command fails. It does not open `serving.sqlite`.

`open_serving_store` follows the same rule.

| Command | SQLite | PostgreSQL |
| --- | --- | --- |
| `python -m contractiq.api.admin` | Opens `serving.sqlite` | Opens `PostgresServingStore` with role `operator` |
| `python -m contractiq.ops.health` | Diagnoses `serving.sqlite` | Pings PostgreSQL. Does not open `serving.sqlite` |
| `python -m contractiq.ops.schedule` | SQLite snapshot backup | Logical dump plus local blobs |
| Worker / API | Default SQLite | Explicit PostgreSQL URL |

Admin prints `backend=sqlite` or `backend=postgres` before the command result. Schedule prints the same backend line.

Each process must receive the database login that matches its role. The API uses the app login. The worker uses the worker login. Admin and health use the operator login. `CONTRACTIQ_DATABASE_URL` is still one URL per process. There is no separate operator URL setting.

## 3. Operator privileges

`db/postgres/005_operator_runtime.sql` gives `contractiq_operator` login, table grants, and operator RLS policies. The role remains `NOBYPASSRLS`. Cross-tenant operator reads use those policies or `SECURITY DEFINER` lookups:

- `lookup_job`
- `lookup_credential_organization`
- `list_expired_leases`
- `platform_holds`

Customer API credentials still resolve one organization. Operator reconcile is refused unless the store role is `operator`. Reconcile still checks document ownership before reading a local blob.

## 4. Health

SQLite diagnostics now include `backend=sqlite`.

PostgreSQL diagnostics include:

- `backend=postgres`
- database connectivity through `ping`
- worker heartbeat from `worker.json`
- backup freshness from `backups/latest.json`

PostgreSQL health does not yet fill queue, failure, or uncertain-job counts. Those fields stay at the empty defaults, and `worker_activity` is `unknown`.

## 5. Commands that remain SQLite-file tools

These commands still operate on local files. They were not given a PostgreSQL document index:

- `python -m contractiq.ops.blobs` reads `documents.sqlite`
- `python -m contractiq.ops.permissions` checks local serving files
- Upload, worker parse, and reconcile still read local `{sha256}.pdf` blobs and `documents.sqlite`

That matches the phase exclusion: blobs were not moved to object storage.

## 6. Destructive actions

PostgreSQL restore requires `--` confirmation through `confirm_target` matching `expected_target`. A mismatch raises `BackupError` before any apply.

SQLite restore still writes only into a directory that does not already exist. Confirmation is accepted when supplied. Existing SQLite restore callers that omit confirmation continue to work.

Backup and restore refuse the repository live `data/serving` tree and `contractiq-demo` paths. Disposable test directories remain allowed.

## 7. Unimplemented operator actions

- Human OIDC login
- Membership-gated key creation
- Encrypted backup archives
- Off-host backup copy
- PostgreSQL job-count health fields
- A dedicated restore CLI with a required confirmation flag for SQLite
- Cloud monitoring and paging

## 8. Tests

`test_postgres_backend_does_not_fall_back_to_sqlite` shows that a PostgreSQL backend without a URL fails closed, while the default SQLite settings still open `ServingStore`.

`test_postgres_backup_restore_and_backend_health` checks backend identity, connectivity, and restore confirmation on a disposable database.

Existing SQLite admin, backup, health, and schedule tests passed.
