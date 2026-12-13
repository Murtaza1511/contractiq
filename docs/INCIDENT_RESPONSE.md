# Incident response

Local staging. The API is on loopback through Caddy. This runbook does not include a public status page.

## First minutes

1. `curl --cacert /tmp/contractiq-caddy-root.crt https://contractiq.localhost:8443/health` and the same for `/ready`.
2. `docker compose ps` and `docker compose logs --tail 100 api worker proxy`.
3. `docker compose exec worker python -m contractiq.ops.health --check`.
4. Record job ids, error codes, generation ids, and reservation states. Do not copy `fields_json`, PDF bytes, API keys, or `OPENROUTER_API_KEY` into the notes.

Logs are allowed to contain ids and error codes. A log line that contains `sk-or-` or `%PDF` is itself an incident.

## Provider budget shutdown

If jobs are failing with authentication or payment errors, or spend is above the serving budget:

1. Replace the worker env file with `OPENROUTER_API_KEY=replace-me`.
2. Recreate the worker.
3. Read `budget_debited_usd` and `budget_uncertain_usd` from the operator health command.
4. Compare a credits read with the sum of `debited_usd` since the last known usage. Credits can lag by one read, as they did in Phase 8.5 and at the start of the Phase 11 check. A later read that still disagrees with the ledger is the inconsistency to investigate. Do not send another completion while that is open.
5. Leave uncertain reservations committed to the cap.

## Outcome unknown

A job in `outcome_unknown` may have been charged. Recovery will not queue it again.

1. Read `provider_responses.generation_id` for that job id. Do not read `content`.
2. If the generation id is present and well formed, `python -m contractiq.api.admin reconcile --job-id JOB_ID --generation-id GEN_ID` finishes from the stored response. It does not call the model.
3. If reconcile returns `reconcile_rejected`, the stored response failed assembly or the ids did not match. The hold stays.
4. Do not upload the same PDF again to "retry" an uncertain job until the hold is understood. A new job reserves more budget.

## Database errors

`database_unavailable` or `PRAGMA integrity_check` other than `ok`:

1. Stop the API and the worker.
2. Do not delete the SQLite files.
3. Follow `docs/ROLLBACK_PROCEDURE.md` from the newest sealed backup.
4. If no sealed backup opens, stop. A WAL file without its `-shm` in a read-only directory is not a restorable snapshot.

## Disk full

Uploads fail with HTTP 503 `disk_low` before the body is stored when free space is under 100 MiB. Health reports `disk_low`.

1. Stop new uploads.
2. `python -m contractiq.ops.blobs` and read the dry-run report.
3. `--delete` only after the report lists hashes you have checked against the document index.
4. Do not delete a file that the dry run kept as referenced.

## API-key compromise

1. `revoke-key` for that key id.
2. Create a new key for the tenant.
3. Confirm a request with the old key returns unauthorized.
4. Confirm another tenant's documents still return 404 for this tenant.

## Proxy or TLS failure

If HTTPS fails the handshake, confirm `auto_https` was not turned off and the client uses the Caddy local root from `caddy-data`. If HTTP does not redirect, the proxy container is down or port 8080 is not bound to loopback. The API should stay unpublished. A direct `127.0.0.1:8000` connection should be refused.

## After the incident

Write the job ids, generation ids, debit amounts, and the backup id used for any restore. Run `python -m contractiq.ops.health --check` after the stack is back. Run the test suite before the next image is treated as the staging image. Do not mark the system production-ready from an incident recovery.
