# Showcase local setup

Phase S3.1. Local SQLite workspace. AWS, Docker, and PostgreSQL are not required.

## Requirements

- macOS on Apple Silicon, or another machine with Python 3.12
- The project virtualenv at `.venv`
- About 20 MiB of free disk for the showcase runtime
- No API key for the default offline mode

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

The container image still installs `requirements.lock`. The editable install is the local developer path.

## Configuration

The showcase start command sets:

- `CONTRACTIQ_DATA_DIR=data/showcase-demo`
- `CONTRACTIQ_DATABASE_BACKEND=sqlite`
- `CONTRACTIQ_OBJECT_STORAGE_BACKEND=local`
- `CONTRACTIQ_REQUIRE_TLS=false`
- `CONTRACTIQ_SERVING_BUDGET_USD=1`
- `CONTRACTIQ_EXTRACTION_PROVIDER=offline`
- `CONTRACTIQ_SHOWCASE_UI=true`

Those values are also listed in `demo/showcase.env.example`. Do not put a real key in that file.

The runtime refuses:

- `data/serving` as the showcase data directory
- any path containing `contractiq-demo`
- the authoritative demo directory outside this repository

## Start

From the repository root:

```bash
.venv/bin/python -m contractiq.showcase start --detach
```

This starts the API on `http://127.0.0.1:8765` and the worker. Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/) for the local dashboard. The runtime creates `data/showcase-demo/`, writes a local API key to `data/showcase-demo/.demo-api-key` with mode `0600`, and does not print the key. The browser never receives that key.

Foreground start, which stops on Ctrl-C:

```bash
.venv/bin/python -m contractiq.showcase start
```

## Stop

```bash
.venv/bin/python -m contractiq.showcase stop
```

## Reset the workspace

Stop the application first, then clear only the showcase data directory:

```bash
.venv/bin/python -m contractiq.showcase reset
```

This does not modify `data/serving` or the authoritative demo directory.

## Live OpenRouter mode

Offline mode is the default. To use a real provider:

```bash
export OPENROUTER_API_KEY
.venv/bin/python -m contractiq.showcase start --live --detach
```

The key is read from the environment. It is not written into the showcase example file, the README, or process output. Live mode spends provider budget.

## What this setup does not do

- It does not start Docker.
- It does not open PostgreSQL.
- It does not use the historical demo databases dated 13 December 2026.
- It does not deploy the application.

UI notes: [docs/SHOWCASE_UI.md](SHOWCASE_UI.md).
