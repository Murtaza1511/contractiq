# API reference

The serving process and the worker are separate. Creating an extraction does not call a model. Run the worker when jobs should execute.

Neither `~openai/gpt-luna-latest` nor `~openai/gpt-terra-latest` is a selected production winner. A request may name one of those two aliases. The default is the primary alias.

The examples below use a placeholder key. It is not a credential.

## Run locally

```bash
python -m contractiq.api.admin create-key --tenant local --label dev
uvicorn contractiq.api.main:create_app --factory
python -m contractiq.api.worker
```

`create-key` prints `key_id` and `api_key` once. Store the key outside the database. Revoke it with:

```bash
python -m contractiq.api.admin revoke-key --key-id KEY_ID
```

The worker reads `OPENROUTER_API_KEY` and exits before constructing a provider client when that value is empty. `--once` claims at most one job.

Lease recovery and local reconcile:

```bash
python -m contractiq.api.admin recover
python -m contractiq.api.admin reconcile --job-id JOB_ID
```

Data lives under `CONTRACTIQ_DATA_DIR/serving/` (`serving.sqlite`, `documents.sqlite`, and `blobs/`). The upload cap is `CONTRACTIQ_UPLOAD_MAX_BYTES`, also bounded by the 64 MiB ingestion cap. The worker requires `CONTRACTIQ_SERVING_BUDGET_USD` to be a positive finite decimal. The research pilot and development caps do not fill that variable. The lease is `CONTRACTIQ_SERVING_LEASE_SECONDS` (default 600).

## Authentication

Send `X-API-Key`. Health and readiness do not require it. Other routes do.

| Status | Code | When |
| --- | --- | --- |
| 401 | `unauthorized` | The header is missing or does not match a stored hash |
| 401 | `revoked` | The hash matches a revoked key |

## Endpoints

### `GET /health`

Returns `{"status": "ok"}`. It does not check the database and does not call a model.

### `GET /ready`

Returns `{"status": "ready"}` when the serving database answers and the blob directory exists. Otherwise `503` and `not_ready`.

### `POST /api/v1/documents`

Multipart field `file`. A new document returns `201`. The same tenant uploading the same bytes again returns `200` with `"duplicate": true` and the original document id.

```json
{
  "document_id": "…",
  "filename": "contract.pdf",
  "sha256": "…",
  "byte_size": 1200,
  "created_at": "…",
  "duplicate": false
}
```

| Status | Code |
| --- | --- |
| 400 | `invalid_pdf` |
| 400 | `unsafe_filename` |
| 413 | `payload_too_large` |

### `GET /api/v1/documents/{document_id}`

Returns the caller's ownership row. Another tenant's document is `404` `not_found`. The response does not include the blob path.

### `POST /api/v1/documents/{document_id}/extractions`

Body, optional:

```json
{"model": "~openai/gpt-luna-latest"}
```

Returns `202`:

```json
{
  "extraction_id": "…",
  "document_id": "…",
  "status": "queued",
  "requested_model": "~openai/gpt-luna-latest"
}
```

| Status | Code |
| --- | --- |
| 400 | `model_not_allowed` |
| 404 | `not_found` |
| 409 | `budget_exhausted` |

### `GET /api/v1/extractions/{extraction_id}`

Returns status, model alias, error code, and timestamps. Status is one of `queued`, `reserved`, `running`, `completed`, `failed`, `outcome_unknown`.

### `GET /api/v1/extractions/{extraction_id}/result`

Returns the structured fields only when the job is `completed`. The payload includes prompt SHA-1, schema version, parser name and version, requested and actual model, generation id, token counts, estimated cost, provider cost, and debited cost.

| Status | Code |
| --- | --- |
| 409 | `result_not_ready` |
| 409 | `outcome_unknown` |

Field `state` uses the engine values `absent`, `present`, `extraction_failed`, `evidence_unsupported`, and `not_evaluated`. `semantic_support` stays `not_evaluated`.

## Errors

Errors are `{"error": {"code": "…", "message": "…"}}`. Messages are fixed. Responses do not include stack traces, provider bodies, or document text. A validation failure is `422` `invalid_request`. An unexpected failure is `500` `internal_error`.
