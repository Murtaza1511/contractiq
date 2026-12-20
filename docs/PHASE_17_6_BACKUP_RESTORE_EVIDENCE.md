# Phase 17.6 backup and restore evidence

19 December 2026.

This phase adds a PostgreSQL logical backup and restore path for disposable databases, and keeps the existing SQLite snapshot path. Live demo backup directories were not modified. Point-in-time recovery is not claimed. Backup encryption is not enabled. Nothing was committed or pushed.

Production readiness remains **NOT READY**.

## 1. What was investigated

| Topic | Finding |
| --- | --- |
| Consistent database snapshot | SQLite still uses the online backup API and seals the copy out of WAL. PostgreSQL uses a plain `pg_dump` of one database |
| Blob consistency | Local blobs are copied only when the filename matches the SHA-256 of the bytes |
| Backup encryption | Not implemented. Manifest records `encrypted: false` |
| Backup retention | Existing schedule retention still keeps at least one completed directory and deletes older completed copies |
| Restore validation | Backend must match. PostgreSQL restore requires target confirmation. Blob hashes are checked again |
| Point-in-time recovery | Requires WAL archiving or a managed PITR service. That configuration is absent and was not tested |
| Backup monitoring | Health still reads `latest.json` for status and age. There is no off-host alert |

## 2. SQLite path

`backup_serving` still snapshots `serving.sqlite` and `documents.sqlite`, copies hash-matched blobs, and now writes `manifest.json` with `backend: sqlite`, `encrypted: false`, and `pitr: false`.

`restore_serving` still restores into an empty directory. If a manifest is present, its backend must be `sqlite`. Older backups without a manifest still restore.

Existing Phase 9, Phase 11, and Phase 16 backup tests passed on temporary directories.

## 3. PostgreSQL path

`backup_postgres` writes:

- `contractiq.sql`
- hash-checked local blobs
- `manifest.json` with `backend: postgres`, `encrypted: false`, `pitr: false`, and a non-secret `dsn_label`

`restore_postgres` refuses a backend mismatch and a confirmation mismatch. It then applies the dump and restores blobs.

Disposable tests used Docker `pg_dump` and `psql` inside `postgres:16-alpine`. The host did not have `pg_dump` on `PATH`. `dump_postgres` therefore requires a host `pg_dump` for a non-Docker scheduled backup. That host tool was not used in this run.

The restore test:

1. Created a job on a disposable database.
2. Wrote a backup under `tmp_path`.
3. Dropped and restored the disposable schema from the dump.
4. Read the job back through `PostgresServingStore`.
5. Confirmed health reported `backend=postgres` and `database=ok`.
6. Confirmed a wrong restore confirmation was refused.

The live demo backup directory was not used as a source or destination.

## 4. What this does not prove

- Point-in-time recovery
- Encrypted backups
- Off-host retention
- Restore of a managed cloud database
- Blob storage outside the local filesystem
- A measured RPO or RTO

A future cloud deployment still needs managed snapshots or WAL archiving, encrypted backup storage, and a restore drill on that environment.

## 5. Commands and results

```text
.venv/bin/pytest -o addopts= --tb=line -q
.venv/bin/python scripts/ci/static_checks.py
```

| Suite | Result |
| --- | --- |
| Full local suite | 424 passed, 1 Starlette deprecation warning |
| `tests/test_postgres_17_4.py`, `tests/test_postgres_serving_17_5.py`, `tests/test_worker_fencing_17_6.py` | 31 passed |
| SQLite serving, backup, recovery, and worker files listed in the phase report | 113 passed |
| Static checks | `compile_ok`, `import_ok`, `lock_ok packages=32`, `yaml_ok`, `compose_ok`, `scripts_ok` |

No leftover `contractiq-pg-*` container remained after the recorded runs.
