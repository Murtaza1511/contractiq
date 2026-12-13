# Phase 11 backup validation

Date: 13 December 2026. The API and the worker were stopped before the backup and the restore. The checks ran in one-off containers as uid 10001 against the volume `contractiq_contractiq-data`.

## WAL and shared memory

The live serving database stays in WAL mode. SQLite then keeps committed frames in `serving.sqlite-wal` and a shared index in `serving.sqlite-shm`. Opening that database, including `mode=ro`, needs the shared-memory file. If the directory cannot be written and `-shm` is absent, SQLite returns `unable to open database file`. That is why Phase 10 could not open a WAL backup from a read-only mount.

A raw copy of the database file without a checkpoint is not a consistent snapshot: frames can still sit only in the WAL. This phase does not treat a read-only raw copy of the live WAL pair as a backup.

`backup_serving` uses the SQLite backup API, which copies a consistent state, and then seals the copy only:

- `PRAGMA journal_mode=DELETE` on the copy
- `PRAGMA wal_checkpoint(TRUNCATE)` on the copy
- delete regular `-wal` and `-shm` files beside the copy
- refuse symlink sidecars
- `PRAGMA integrity_check`

The live file is not switched to DELETE. The next API connection sets WAL again.

## Sealed backup while the stack was stopped

`python -m contractiq.ops.schedule` printed `backup_status=ok`.

| Check | Result |
| --- | --- |
| Backup id | `20261213T045549125549Z` |
| `latest.json` | `status` `ok` |
| Snapshot `journal_mode` | `delete` |
| Snapshot `integrity_check` | `ok` |
| Snapshot `-wal` or `-shm` | absent |
| Live `journal_mode` after the backup | `wal` |
| Sealed file copied into a mode `0555` directory and opened `mode=ro` | opened, `journal_mode=delete`, `integrity_check=ok` |
| Live database plus its `-wal`, with no `-shm`, in a mode `0555` directory, opened `mode=ro` | `OperationalError: unable to open database file` |

The sealed snapshot is the artifact to restore. The live WAL file is not.

## Interrupted backup

On a throwaway backup root inside the container tmpfs, one schedule completed. A second call raised `RuntimeError` from the pre-publish hook. Observed:

- The first completed directory remained: `20261213T045606284340Z`.
- The second name was not published.
- A dot directory `.20261213T045606285928Z.partial` remained.
- `latest.json` was `status` `failed`, `error_type` `RuntimeError`.

The CLI maps `BackupError` to `backup_status=failed` and exit 1. Any other exception still writes `latest.json` as `failed` and then propagates, so the process exit is non-zero. Restore from a completed directory whose name does not start with `.`. A failed `latest.json` means the newest attempt did not publish. The previous completed directory stays.

`tests/test_phase95_operations.py` covers the `BackupError` interrupt, retention, and the rule that the last completed backup is kept. That test does not replace the container measurement above.

## Restore into an empty directory

`restore_serving` copied backup `20261213T045549125549Z` into `/tmp/restored`, which did not exist. The original deployment was stopped. The original serving directory was not the destination.

| Check | Result |
| --- | --- |
| Restored `journal_mode` | `delete` (the sealed copy; the API sets WAL on the next open) |
| Restored `integrity_check` | `ok` |
| Jobs | both live job ids, both `completed`, both `~openai/gpt-luna-latest` |
| Ledger | both reservations `committed`, debits `0.001322425` and `0.000958175` |
| Results | prompt `d4383e7256986c65d8e7a6ab9e2406ee1755b113`, schema `1.0.0`, same generation ids and token counts as the live rows |
| Blob SHA-256 | `810079a0c81dd298527b7cce01325e460f867d7a7684e2b14c54aafba340c847` (37875 bytes) and `eaf48d5a5ce3284e47cfe34351dd39a6ed874cc4ada28a859e9413440ea63a0f` (41044 bytes), each matching `document_id` |
| Original job count after restore | 2 |

Extraction metadata was read from `job_results` columns other than `fields_json` and `issues_json`. Contract text was not printed.

Uncertain reservations are copied as they are. The seal does not release a hold. The unit test `test_backup_snapshot_is_readable_without_wal_sidecars` keeps an `uncertain` reservation across a mode `0555` restore.
