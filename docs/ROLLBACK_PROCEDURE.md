# Rollback

Use this when a new image fails health, the worker will not stay up, or a restore is required. Stay on loopback. Do not point DNS at the machine as part of rollback.

## Failed deployment

1. Stop queueing work. Leave the proxy bound to `127.0.0.1`.
2. `docker compose stop api worker proxy`.
3. If the previous image tag is still local, retag it to `contractiq:local` or check out the previous source and `docker compose build`.
4. `docker compose up -d` and run the health checks in `docs/STAGING_DEPLOYMENT.md`.
5. `docker compose exec worker python -m contractiq.ops.health --check`.

A failed container does not roll the SQLite files back. If the new process wrote jobs, those rows remain. Restore only when the files themselves are wrong.

## Database restoration

Do this with the API and the worker stopped so nothing writes the live files during the copy.

1. `docker compose stop api worker proxy`.
2. Identify the newest completed backup directory under `/var/lib/contractiq/serving/backups/` whose name does not start with `.` and whose sibling `latest.json` is not the only evidence. A `failed` status means the newest attempt did not publish. Use the earlier completed directory.
3. Confirm that directory's `serving.sqlite` opens `mode=ro` and `PRAGMA journal_mode` is `delete`. A WAL file in a read-only directory is not the backup artifact. See `docs/PHASE_11_BACKUP_VALIDATION.md`.
4. Restore into an empty directory, not over the live serving directory. `restore_serving` refuses a destination that already exists.
5. Check restored document hashes against the blob bytes, the job count, reservation states, and prompt SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113`.
6. Replace the live `serving` directory with the restored tree only after those checks. Keep the broken tree under another name until the new process is healthy.
7. `docker compose up -d` and run health checks.

Uncertain reservations come back as uncertain. Do not delete them to make the budget look free.

The Phase 11 restore into `/tmp/restored` was done while the original containers were stopped. It recovered both completed jobs, both committed debits, both blob hashes, and the frozen prompt hash. The original directory still had two jobs afterward because the restore target was empty and separate.

## API-key revocation

From the API container, or any process that can open the serving database as the service user:

```bash
docker compose exec api python -m contractiq.api.admin revoke-key --key-id KEY_ID
```

Revocation is immediate for the next request. The hash remains. Create a replacement with `create-key` if the tenant still needs access. Revocation does not delete documents or jobs.

## Provider budget shutdown

To stop new spend:

1. Write `OPENROUTER_API_KEY=replace-me` into `docker/staging.worker.env`, or remove the real key at the provider.
2. `docker compose up -d --force-recreate --no-deps worker`.
3. Leave `outcome_unknown` rows and their reservations in place.
4. Set `CONTRACTIQ_SERVING_BUDGET_USD` only by editing `docker/staging.env` and recreating the API and worker. An empty or non-finite value makes the worker exit before it calls the provider.

Queued jobs that have not been dispatched can be left queued. They will fail or sit until a worker with a valid key and remaining budget claims them. Do not drop a reservation whose state is uncertain.

## Image rollback does not roll back data

The volume `contractiq-data` outlives the containers. Rolling back the image without restoring the database keeps the new rows. Take the backup in the upgrade step before `docker compose up` of a new image.
