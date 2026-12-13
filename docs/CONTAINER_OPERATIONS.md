# Container operations

Use this with `docs/DOCKER_SETUP.md`, `docs/BACKUP_OPERATIONS.md`, and `docs/SERVICE_ACCOUNT_SETUP.md`.

## Start order

`storage-init` prepares the volume. The API and the worker then start independently. The worker exits before it builds a provider client when the serving budget or the provider key is missing. Both of those exits were observed:

- Unset `CONTRACTIQ_SERVING_BUDGET_USD` printed `CONTRACTIQ_SERVING_BUDGET_USD is required to run serving` and exited 1.
- Unset `OPENROUTER_API_KEY` printed `OPENROUTER_API_KEY is required to run the worker` and exited 1.

The API serves `/health` without a provider key. Creating a job still requires a finite serving budget. The example in `docker/staging.env.example` sets that budget to `1`. Compose also sets the daily job limit to 200 on the API and the worker.

## Shared data

API and worker mount `contractiq-data` at `/var/lib/contractiq`. A stub PDF uploaded to the API was visible as one blob inside the worker container. The worker claimed the job and finished it as `failed` / `invalid_pdf` without an outbound request. Recreating the API container left that job readable. Restarting the worker left the job count at one.

The validation volume was deleted after those checks.

## Backup and restore

From a running worker container:

```bash
docker compose exec worker python -m contractiq.ops.schedule
```

That command was run. It printed `backup_status=ok`. `latest.json` contained `"status": "ok"` and did not contain `%PDF`. The file mode was `0600`.

Restore was run from the image into a new volume, `contractiq-restore`, as uid `10001`. The restored tree had one failed job, one document row, and one blob. That volume was then removed.

Phase 10 left the backup in WAL mode, and a read-only mount then failed with `unable to open database file` because SQLite could not create the shared-memory file. Phase 11 seals the snapshot to DELETE journal mode. The live database stays WAL. A sealed snapshot opened `mode=ro` from a non-writable directory. The live WAL file without `-shm` in that kind of directory still failed. See `docs/PHASE_11_BACKUP_VALIDATION.md`.

## Shutdown

`docker stop` on the worker sent signal 15. The log contained `worker_shutdown_requested`, the process exited 0, and `worker.json` was gone. `docker stop` on the API logged `Application shutdown complete` and `Finished server process`. Docker recorded exit code 143 for that stop.

`stop_grace_period` for the worker is 190 seconds, matching the request timeout plus a small margin. A job that is already inside `complete()` is allowed to finish before the process exits. Phase 11 completed two live jobs and then stopped the stack before the backup. A kill during the provider call itself was not run.

## Logs

```bash
docker compose logs api
docker compose logs worker
```

Worker lines are JSON. They include the configured budget amount. They do not include the provider key or document bytes. The local run's worker log contained neither `https://` nor `sk-or-`.

Detailed diagnostics stay on the operator command:

```bash
docker compose exec worker python -m contractiq.ops.health
```

That output is not added to `/health` or `/ready`.
