# Docker setup

These commands were run on this machine on 13 December 2026. The image tag was `contractiq:local`. Phase 10 did not call a model. Phase 11 called the provider twice through this stack; that record is `docs/PHASE_11_LIVE_VALIDATION.md`.

## Prerequisites

Docker Engine 29 and Compose v5 were used. The image is `python:3.12.16-slim-bookworm` pinned to `sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64`.

Copy the placeholder env files. Do not point Compose at the repository `.env`.

```bash
cp docker/staging.env.example docker/staging.env
cp docker/staging.worker.env.example docker/staging.worker.env
```

`docker/staging.env` sets the serving budget. `docker/staging.worker.env` sets `OPENROUTER_API_KEY=replace-me`. The API service does not load the worker file.

## Build and start

```bash
docker compose build
docker compose up -d
docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt /tmp/contractiq-caddy-root.crt
curl -fsS --cacert /tmp/contractiq-caddy-root.crt https://contractiq.localhost:8443/health
curl -fsS --cacert /tmp/contractiq-caddy-root.crt https://contractiq.localhost:8443/ready
docker compose exec api id
```

Observed results:

- The build completed and tagged `contractiq:local`.
- API health became `healthy` after `storage-init` exited 0. The proxy then started.
- `/health` through HTTPS returned `{"status":"ok"}`.
- `/ready` through HTTPS returned `{"status":"ready"}`.
- `id` printed `uid=10001(contractiq)`.

The API listens on `0.0.0.0:8000` inside its container network. Compose does not publish that port. Caddy publishes `127.0.0.1:8080` and `127.0.0.1:8443`. HTTP on 8080 redirects to HTTPS. The certificate is the local Caddy CA. See `docs/TLS_AND_REVERSE_PROXY.md`.

## Stop

```bash
docker compose down
```

`down` removes the containers and keeps the named volume `contractiq_contractiq-data`. The validation volume from this session was removed after the checks with `docker volume rm contractiq_contractiq-data`.

## What the image contains

The build context excludes `.env`, `data/`, `experiments/`, `tests/`, `docs/`, `scripts/`, PDFs, and SQLite files. Dependencies come from `requirements.lock` with `--require-hashes --no-deps`. Prompt v001 in the image hashed to `d4383e7256986c65d8e7a6ab9e2406ee1755b113`.
