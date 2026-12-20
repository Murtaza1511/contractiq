# Operations runbook

These steps assume the API and the worker are local processes. Do not expose the API on a public interface as part of this runbook. Do not print API keys, contract text, or extracted values into tickets or logs.

The serving directory is `$CONTRACTIQ_DATA_DIR/serving/`. It contains `serving.sqlite`, `documents.sqlite`, and `blobs/`.

## Logs

A useful line has `job_id`, `document_id`, `stage`, `status`, and sometimes `error_code` or `error_type`. It does not have the PDF text, field values, or the API key. If a line contains `sk-or-`, `Bearer`, or `ciq_`, treat the log stream as compromised and rotate the provider key and the affected tenant keys.

## Job failed

1. Read `error_code` from `GET /api/v1/extractions/{id}` with the owning tenant's key.
2. `invalid_pdf` and `storage_rejected` mean the worker did not call the model. `storage_rejected` means the blob path left the blob directory or was a symlink. Stop the worker and inspect the directory before retrying.
3. `budget_exhausted` means the cap cannot hold another reservation. Do not raise the cap to force a job through.
4. `provider_error` means the call failed and was not turned into a successful extraction. The ledger has already committed or released that attempt. Do not delete the reservation row.
5. A 500 from the API has the fixed body `internal_error`. Use `error_type` in the log, not a pasted exception.

## Worker restart

Start a second process only against the same serving directory on the same machine:

```bash
python -m contractiq.api.worker
```

On startup the worker expires leases. A job that was claimed and not dispatched returns to `queued` and its reservation is released. A job that was dispatched becomes `outcome_unknown` and is not claimed. An empty queue does not call the provider. The process exits immediately if `OPENROUTER_API_KEY` is empty.

`python -m contractiq.api.worker --once` handles at most one job.

## Uncertain outcome

`outcome_unknown` means a provider call may have happened and the result was not finished. The hold stays. Do not delete the row and do not queue the document again to "see what happened." That can pay for a second call.

`provider_outcome_unconfirmed` means no response body was stored. Do not reconcile it. There is nothing local to assemble.

`response_not_finalized` means a body is stored. Reconcile only that body.

## Reconciliation

Stop other workers, or let them run. They will not claim an `outcome_unknown` job.

```bash
python -m contractiq.api.admin reconcile --job-id JOB_ID --generation-id GENERATION_ID
```

The generation id must match the stored response. The stored document hash must match the job. A malformed body leaves the job uncertain and does not debit twice. Running the command again after success is rejected. This command does not call the provider.

Omit `--generation-id` only when you have already confirmed there is a single stored response and you accept that check being skipped. Prefer to pass it.

## Serving budget

The worker exits before it builds a provider client when `CONTRACTIQ_SERVING_BUDGET_USD` is missing, empty, not a decimal, zero, negative, NaN, or infinite. A successful start logs `serving_budget_configured` with that amount. The API can still answer `/health`. An extraction request without a serving cap returns 503 `budget_not_configured`. Research batch scripts do not read this variable. Their controller still uses the pilot and development caps.

Set the variable in the worker environment. Do not rely on the $5 research minimum.

## Directory permissions

Run `python -m contractiq.ops.permissions prepare` as the service account before the first worker start. It creates `serving/`, `blobs/`, and `backups/` and sets directories to `0700` and existing SQLite files to `0600`. It does not change the parent directory and it does not change ownership. `permissions check` and the worker both exit if the tree is a symlink, is writable by group or other, or is owned by another uid. See `docs/SERVICE_ACCOUNT_SETUP.md`.

## Scheduled backup

`python -m contractiq.ops.schedule` writes one timestamped directory under `serving/backups/` and `latest.json`. Exit status is 0 only after the directory is renamed into place. A failure leaves the previous completed directory and sets `latest.json` to `failed`. Retention never deletes the newest completed copy. Install the schedule from `docs/SCHEDULED_BACKUPS.md`. Watch `latest.json`, not only the scheduler's last start time.

`python -m contractiq.ops.health` prints database, permission, disk, backup age, budget, worker pid, and heartbeat fields. `--check` records alert openings and recoveries in `serving/health-alerts.jsonl`. Do not put that JSON on an unauthenticated URL. `/health` and `/ready` stay `{"status": "..."}`. Alert meanings are in `docs/MONITORING_AND_ALERTING.md`.

## Tenant quotas

Uploads and job creation return 409 `quota_documents`, `quota_storage`, `quota_jobs`, or `quota_daily`. The message does not include another tenant's usage. The global serving budget is a separate 409 `budget_exhausted`. Defaults and the accounting model are in `docs/TENANT_QUOTAS.md`.

## Budget exhaustion

`GET` is not required. The API returns 409 `budget_exhausted` when the next reservation cannot fit. Inspect reservation states in `budget_reservations`. `committed` and `uncertain` count against the cap. `released` does not. Do not flip `uncertain` to `released` by hand.

The cap is `CONTRACTIQ_SERVING_BUDGET_USD` when set, otherwise the research minimum. Set the variable before a live worker.

## Backup and restore

Stop writers if you want a quiet disk. Then use `backup_serving` and `restore_serving` as documented in `docs/BACKUP_AND_RESTORE.md`. Confirm the restored blob hashes equal the original bytes before pointing a process at the restored directory. Keep the copy on the same trust boundary as the serving directory.

## Revoke an API key

```bash
python -m contractiq.api.admin revoke-key --key-id KEY_ID
```

The plaintext is not required and is not stored. Later requests with that key return 401 `revoked`. Documents and blobs remain. Create a replacement with `create-key`. That command prints the new key once. Do not redirect that output into a log file.

## Incident response

1. Stop the worker so no further provider call starts.
2. Revoke the tenant key if it may have left the host.
3. If logs contain `sk-or-` or `Bearer`, rotate the OpenRouter key in the environment and restart only after the log path is closed.
4. If `storage_rejected` appears, do not delete the database. Preserve it and the blob directory for review.
5. Take a backup with `backup_serving` before any repair.
6. Do not requeue `outcome_unknown` jobs. Reconcile only when a response body and its generation id are both present.
7. Record job ids, error codes, and debit totals. Leave contract text out of the record.
