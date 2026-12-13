# Staging deployment

Single host. Loopback proxy. No public DNS and no public certificate. Read `docs/PHASE_11_STAGING_AUDIT.md` and `docs/TLS_AND_REVERSE_PROXY.md` with this runbook.

## Pre-deployment checks

- Prompt file `prompts/extraction/v001.md` still hashes to `d4383e7256986c65d8e7a6ab9e2406ee1755b113`.
- `SCHEMA_VERSION` is `1.0.0`. Evaluator `EVALUATION_VERSION` is `v2.1`.
- `docker/staging.env` exists, is gitignored, and sets `CONTRACTIQ_SERVING_BUDGET_USD` to a finite positive decimal. The example value is `1`.
- `docker/staging.worker.env` exists, is gitignored, and sets `OPENROUTER_API_KEY`. The example value is `replace-me`. A worker with that placeholder starts and will fail the provider call if a job is queued. Put a real key there only for a controlled run, then write the placeholder back.
- Compose does not reference the repository `.env`.
- OpenRouter credits remaining cover the serving budget before any completion. If the credits endpoint cannot be read, do not queue a job.
- The documents to upload are in the `dev` list of `data/manifests/dev_split.json`. The sealed test set stays unused.
- Free space on the Docker disk is above the 100 MiB floor, with room for the PDFs and backups.
- A completed backup already exists, or this is the first start and the volume is empty.

## Configuration the stack sets explicitly

Compose sets these on the API and the worker so the daily cap is not the library default of unset:

| Variable | Staging value |
| --- | --- |
| `CONTRACTIQ_TENANT_MAX_DAILY_JOBS` | `200` |
| `CONTRACTIQ_TENANT_MAX_ACTIVE_JOBS` | `20` |
| `CONTRACTIQ_TENANT_MAX_DOCUMENTS` | `1000` |
| `CONTRACTIQ_TENANT_MAX_STORED_BYTES` | `1073741824` |
| `CONTRACTIQ_UPLOAD_MAX_BYTES` | `67108864` |
| `CONTRACTIQ_SERVING_BUDGET_USD` | from `docker/staging.env` |

Library defaults that Compose does not override: minimum free bytes 100 MiB, blob grace 3600 seconds, backup max age 172800 seconds, queue max age 900 seconds, backup retention 7 from the env file.

Research scripts keep their own pilot and development caps. They do not read the serving budget as their cap.

## Start

```bash
cp docker/staging.env.example docker/staging.env
cp docker/staging.worker.env.example docker/staging.worker.env
docker compose build
docker compose up -d
docker compose ps
docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt /tmp/contractiq-caddy-root.crt
curl -fsS --cacert /tmp/contractiq-caddy-root.crt https://contractiq.localhost:8443/health
curl -fsS --cacert /tmp/contractiq-caddy-root.crt https://contractiq.localhost:8443/ready
docker compose exec api id
docker compose exec worker python -m contractiq.ops.health
```

Startup order is `storage-init`, then API and worker, then the proxy after the API is healthy. `id` is `uid=10001(contractiq)`. Health is `{"status":"ok"}`. Ready is `{"status":"ready"}`.

The worker health check reads `worker.json` and signals that pid. A missing budget or a missing provider key exits 1 before the status file is written.

## After start

Create a tenant key from inside the API container. The plaintext is printed once.

```bash
docker compose exec api python -m contractiq.api.admin create-key --tenant staging --label primary
```

Take a backup before the next image upgrade:

```bash
docker compose exec worker python -m contractiq.ops.schedule
```

Require `backup_status=ok` and `latest.json` status `ok`.

## Upgrade

1. `docker compose exec worker python -m contractiq.ops.schedule` and keep the completed directory.
2. `docker compose build`.
3. `docker compose up -d`.
4. Repeat the health, ready, `id`, and `python -m contractiq.ops.health` checks.
5. Confirm the worker becomes healthy and `worker.json` exists.
6. If health fails, follow `docs/ROLLBACK_PROCEDURE.md` before queueing work.

## Stop

```bash
docker compose stop
```

The worker finishes the current job or exits on the 190 second grace, then removes `worker.json`. The volume remains. `docker compose down` removes containers and keeps the volume. `docker compose down -v` also removes the volume and the backups stored on it.
