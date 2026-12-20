# Showcase UI

Phase S3.1, with the S5 results-page wrap fix. Browser interface for the local ContractIQ workspace.

## What it is

A static HTML, CSS, and JavaScript application served by the same local FastAPI process as the API. There is no React, Vite, or Node build.

The product surface is a contract workspace: add an agreement, extract key terms, and review the supporting clauses. It does not add billing, accounts, or administration.

## Architecture

The public API still requires `X-API-Key`. The browser never receives that key.

When the showcase runtime starts, it sets `CONTRACTIQ_SHOWCASE_UI=true`. The API then serves:

- `GET /` — workspace
- `GET /showcase/assets/app.css`
- `GET /showcase/assets/app.js`
- `/showcase/...` gateway routes

The gateway reads the local key from `data/showcase-demo/.demo-api-key` and uses the existing upload, extraction, status, and result behaviour. Direct `/api/v1/...` requests still need the header.

The gateway is refused when:

- `CONTRACTIQ_SHOWCASE_UI` is false
- `CONTRACTIQ_REQUIRE_TLS` is true
- the database is not SQLite
- object storage is not local
- the request is not from the local machine

Mutating gateway requests also require `X-ContractIQ-Showcase: 1`.

The public API has no document-list endpoint. The workspace list is assembled by the local gateway from the showcase SQLite store.

## Start

```bash
.venv/bin/python -m contractiq.showcase start --detach
```

Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/).

Stop:

```bash
.venv/bin/python -m contractiq.showcase stop
```

## Modes

Default start uses the offline provider. The main screens do not show warning banners. Results keep a **Run details** section with:

- Run type: `Demo run` or `Live model run`
- Provider label
- Requested and actual model names

A demo run uses `actual_model=contractiq-offline-demo`. That is not presented as live model output.

Live mode:

```bash
export OPENROUTER_API_KEY
.venv/bin/python -m contractiq.showcase start --live --detach
```

Opening the workspace does not call a provider. A live extraction starts only when a job is submitted.

## Screens

- Workspace: recent contracts and real extraction status
- Add contract: file picker, drag and drop, sample agreement
- Progress: API statuses shown in plain language
- Review: 13 fields, values, exact quotes, quote checks, and issues

Semantic support is shown as returned. The current value is not evaluated.

On the sample agreement, Renewal Term and Notice Period To Terminate Renewal keep a located quote whose extracted value does not appear in that passage. The review page keeps those warnings visible.

## Repeat a walkthrough

Restarting the application keeps existing workspace data. Uploading the sample agreement again reuses the same document.

To start from an empty workspace:

```bash
.venv/bin/python -m contractiq.showcase stop
.venv/bin/python -m contractiq.showcase reset
.venv/bin/python -m contractiq.showcase start --detach
```

Reset only clears `data/showcase-demo`. It refuses `data/serving` and the authoritative demo directory. It does not run while the application is still started.

## Limitations

- Loopback only
- No frontend build pipeline
- No OCR extraction
- No semantic entailment
- Generation ids are omitted from the showcase result payload
