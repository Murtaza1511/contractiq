# Phase 10 container architecture

Local staging runs the existing API and the existing worker as two processes. The image does not add a queue, a second database, or a provider call at startup.

## Process model

The API command is:

```text
python -m uvicorn contractiq.api.main:create_app --factory --host 0.0.0.0 --port 8000
```

`create_app` builds `ServingStore` and `DocumentRepository`. It does not import `OpenRouterModel`. Importing the API package does not call a model. Interactive docs stay off unless `CONTRACTIQ_EXPOSE_API_DOCS` is set.

The worker command is:

```text
python -m contractiq.api.worker
```

The worker loads settings, refuses an empty `OPENROUTER_API_KEY`, refuses a missing or unusable `CONTRACTIQ_SERVING_BUDGET_USD`, sets umask `077`, checks the service account and the serving tree, then constructs the provider client. The client is not used until a job is claimed. `SIGTERM` and `SIGINT` set a stop flag. The current job finishes, the loop exits, and `worker.json` is removed.

Configuration is Pydantic Settings. Environment variables override `docker/staging.env`. A repository `.env` is not copied into the image and is not listed as a Compose `env_file`. Research `BudgetController` is unchanged.

## Paths

`CONTRACTIQ_DATA_DIR` is `/var/lib/contractiq` inside both containers.

| Path | Role |
| --- | --- |
| `/var/lib/contractiq/serving/serving.sqlite` | Jobs, API-key hashes, budget ledger |
| `/var/lib/contractiq/serving/documents.sqlite` | Document index |
| `/var/lib/contractiq/serving/blobs/` | PDF bytes |
| `/var/lib/contractiq/serving/backups/` | Completed backups and `latest.json` |
| `/var/lib/contractiq/serving/worker.json` | Worker pid, removed on shutdown |

Prompt v001 is read from `/app/prompts/extraction/v001.md`. The package stays on `PYTHONPATH=/app/src` so `repository_root()` still resolves to `/app`. The image does not install the package into `site-packages`.

## Permissions

The runtime user is `contractiq`, uid `10001`. Directories in the serving tree are `0700`. Database and backup files are `0600`. The worker refuses a symlink, a group- or world-accessible path, or a path owned by another uid.

The application still does not `chown` an arbitrary directory. `storage-init` runs once as root, and only when `CONTRACTIQ_DATA_DIR` is exactly `/var/lib/contractiq`. It changes ownership of that mount, drops to uid `10001`, and runs `python -m contractiq.ops.permissions prepare`. API and worker start after that command exits 0.

## Health, logs, and shutdown

`GET /health` returns `{"status":"ok"}`. `GET /ready` returns `{"status":"ready"}` when SQLite answers and the blob directory is a real directory. Neither response includes disk, budget, or backup detail. Those stay on `python -m contractiq.ops.health`.

The worker writes JSON logs to stdout. The API uses uvicorn's stdout logs. Contract text and provider keys are not part of those lines.

Docker's `init` process forwards `SIGTERM`. The worker handles it and exits 0. Uvicorn completes application shutdown. On this machine Docker recorded API exit 143 after `Application shutdown complete`.

## Container mapping

| Process | Compose service | Starts when |
| --- | --- | --- |
| Directory prepare | `storage-init` | The data volume is mounted |
| FastAPI | `api` | `storage-init` has exited 0 |
| Durable worker | `worker` | `storage-init` has exited 0, and the budget and provider key are valid |

The worker does not wait for the API. The API does not start a worker. Both mount the same named volume, `contractiq-data`. There is no database container.
