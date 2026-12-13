# Phase 11 staging audit

Date: 13 December 2026. This audit describes the single-host Compose stack after the Phase 11 proxy change. It does not describe a public deployment.

## Deployment topology

One Docker Compose project, `contractiq`, on one machine.

| Process | Image | User | Network | Listener |
| --- | --- | --- | --- | --- |
| `storage-init` | `contractiq:local` | root, then `setpriv` to uid 10001 | none | none |
| `api` | `contractiq:local` | 10001 | `proxy` | container port 8000, no host publish |
| `worker` | `contractiq:local` | 10001 | `egress` | none |
| `proxy` | `caddy:2.10.2` | root with every capability dropped | `proxy` | host `127.0.0.1:8080` and `127.0.0.1:8443` |

`storage-init` creates `/var/lib/contractiq` on the named volume `contractiq-data`, changes ownership to `contractiq`, and runs `python -m contractiq.ops.permissions prepare`. It exits. The API and the worker then start. The proxy starts after the API health check passes.

The API and the worker share the volume and do not share a Docker network. The worker reaches OpenRouter through the `egress` network. It cannot resolve the API by Compose DNS. The API has no route onto `egress`.

While this stack was running, `curl` to `127.0.0.1:8000` was refused, and `docker inspect` showed no published ports on the worker.

## Trust boundaries

- Callers on the host reach ContractIQ only through Caddy on the loopback ports above.
- The API trusts `X-API-Key`. Keys are stored as SHA-256 and compared with `hmac.compare_digest`. A tenant reads only its own documents, jobs, and results.
- The worker trusts the local SQLite files and the provider key in its environment. It does not accept HTTP.
- `python -m contractiq.api.admin` and `python -m contractiq.ops.health` trust the operating-system user who can read the data directory. They are operator commands, not HTTP routes.
- Host root and the Docker daemon can read the named volume, container environment, and backup files. Container uid 10001 does not remove that host-root trust.

## Persistent storage

The named volume `contractiq-data` is mounted at `/var/lib/contractiq` for init, the API, and the worker. Serving state lives at `/var/lib/contractiq/serving/`:

- `serving.sqlite` — jobs, API-key hashes, budget reservations, provider metadata, extraction results
- `documents.sqlite` — document index
- `blobs/` — content-addressed PDFs
- `backups/` — sealed snapshots and `latest.json`
- `worker.json` — current worker pid, removed on shutdown

SQLite is not stored on the container root filesystem. That filesystem is read-only. `/tmp` is a tmpfs.

## Network exposure

Published sockets are `127.0.0.1:8080` and `127.0.0.1:8443`. Compose does not publish `0.0.0.0`. The API container port 8000 is reachable from the proxy container on the `proxy` network and from inside the API container. The worker has no listener.

This phase did not obtain a public certificate and did not open the host firewall.

## Secret handling

`docker/staging.env` holds `CONTRACTIQ_SERVING_BUDGET_USD` and backup retention. It is gitignored. The example file sets the budget to `1`.

`docker/staging.worker.env` holds `OPENROUTER_API_KEY`. It is gitignored. The example value is `replace-me`. Compose does not interpolate the repository `.env`, because that file contains the live provider key and Compose would substitute `${OPENROUTER_API_KEY}` from it.

The API service does not load the worker env file. The image build does not receive either file. After the live validation in this phase, `docker/staging.worker.env` was written back to `OPENROUTER_API_KEY=replace-me` and the worker container was recreated.

Tenant API keys are created by `python -m contractiq.api.admin create-key` inside the data directory. The plaintext is printed once. The database stores the SHA-256.

## SQLite and WAL

New connections to the serving database set `journal_mode=WAL`, `busy_timeout=5000`, and `foreign_keys=ON`. Writes that must be atomic use `BEGIN IMMEDIATE`. `documents.sqlite` is opened by the document repository and is typically in DELETE journal mode.

WAL keeps committed frames in `serving.sqlite-wal` and uses `serving.sqlite-shm` for the index. A process that opens a WAL database needs to create or map that shared-memory file beside the database. A read-only directory that contains a WAL database and no existing `-shm` file fails with `unable to open database file`. That is the Phase 10 read-only mount failure.

The backup command copies with the SQLite backup API and then seals the copy: `PRAGMA journal_mode=DELETE`, `wal_checkpoint(TRUNCATE)`, and removal of regular `-wal` and `-shm` files on the copy. The live database stays in WAL mode. Details and the measurements from this phase are in `docs/PHASE_11_BACKUP_VALIDATION.md`.

## Backup process

`python -m contractiq.ops.schedule` writes a timestamped directory under `serving/backups/` by snapshotting into `.{timestamp}.partial` and renaming it into place. `latest.json` records `ok` or `failed`. Retention keeps at least one completed directory. The command does not upload anywhere.

## Worker recovery

The worker records dispatch before it treats a provider call as returned. On startup, an expired lease that was never dispatched is queued again and its reservation is released. An expired lease that was dispatched becomes `outcome_unknown`. That reservation stays. Recovery does not call the provider. `python -m contractiq.api.admin reconcile` finishes one stored response locally.

`SIGTERM` sets a flag, lets the current job finish, and removes `worker.json`. Compose gives the worker 190 seconds.

## Resource limits

Compose sets, on the API and the worker:

- 1 CPU, 1 GiB memory, 256 processes
- read-only root, `cap_drop: ALL`, `no-new-privileges`
- explicit tenant limits: 200 jobs per UTC day, 20 active jobs, 1000 documents, 1 GiB stored, 64 MiB upload

The library default for the daily job limit remains unset, so unit tests and research scripts do not inherit the staging cap. The Compose file sets `CONTRACTIQ_TENANT_MAX_DAILY_JOBS=200` on both serving processes.

Uploads are rejected with `disk_low` when free space on the blob volume is below `CONTRACTIQ_MIN_FREE_BYTES` (default 100 MiB). The global serving budget is independent of these quotas. The staging example budget is USD 1.00.

Recommended production defaults, if a later phase deploys this same single host, stay at these explicit numbers until measurement says otherwise: daily jobs 200, active jobs 20, 1000 documents, 1 GiB stored, 64 MiB upload, 100 MiB free-space floor, 1 CPU, 1 GiB RAM, and a serving budget chosen by the operator and written in the env file. Raising memory or the budget without a measured queue is not part of this phase.

## Remaining security gaps

- FileVault is off on this Mac. The Docker volume is not encrypted. See `docs/ENCRYPTION_AT_REST.md`.
- The proxy process is root because the upstream Caddy binary carries `cap_net_bind_service` and cannot be executed after `cap_drop: ALL`. It has no Linux capabilities. See `docs/TLS_AND_REVERSE_PROXY.md`.
- The local Caddy CA is not a public certificate, and the host trust store was not modified.
- API-key hashes are unsalted SHA-256 of 256-bit random keys. There is no pepper or HSM.
- Admin and diagnostics are local filesystem commands.
- One SQLite file cannot be a correct budget across two hosts.
- A parser sandbox is not present.
- A kill during an in-flight provider `complete()` was not executed.
- Host root can read contracts, results, and the provider key of a running worker.

The system is not production-ready. The checklist is `docs/PRODUCTION_READINESS.md`.
