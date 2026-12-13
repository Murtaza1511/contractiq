# Phase 9 security audit

Reviewed on 2026-12-13. No model API was called. Prompt v001, schema 1.0.0, evaluator v2.1, and historical artifacts were not modified.

Findings are either confirmed in this codebase or theoretical. Fixes landed in this phase are marked fixed. Residual items were left in place because changing them would break a frozen default or would need a deployment control this phase does not add.

## Critical

None confirmed. There is no unauthenticated path that reads another tenant's document, extraction, or result.

## High

### H1. Blob paths and partial files could leave document storage. Confirmed. Fixed.

`documents.blob_path` was opened as stored. A partial upload file was written with `Path.write_bytes`, which follows a symlink. A process that can write the document database, or plant a symlink in the blob directory, could make the worker read a file outside that directory or write through the partial-file symlink.

The store now refuses symlinks, keeps blob names inside the blob directory, and writes the partial file with `O_NOFOLLOW` and `O_EXCL`. The worker and reconcile both open blobs through that check. A path outside the directory fails the job as `storage_rejected` and does not call a model.

This is a local integrity bug. It is not a remote unauthenticated bypass.

### H2. The serving cap falls back to the research budget. Confirmed. Not changed.

If `CONTRACTIQ_SERVING_BUDGET_USD` is unset, the cap is `min(pilot, development)`, which is $5 with the current defaults. Phase 8.5 had to set the variable to enforce $2. A process started without it will accept spend up to that research cap.

The default was left unchanged so existing research scripts and the Phase 8 contract stay the same. A deployment must set the serving cap explicitly. The API does not refuse to boot without it.

## Medium

### M1. A missing provider cost was replaced with a token-price estimate. Confirmed. Fixed.

When the provider omitted `usage.cost` but returned token counts, the ledger debited a freshly computed snapshot price. That could be lower than the reserve and would release the safety margin without a bill.

A missing cost now debits the reserve. `provider_usd` stays null. The debit is not presented as a provider bill. Uncertain reservations are still not released.

### M2. A stored provider response was not bound to the document. Confirmed. Fixed.

`provider_responses` recorded a job id and a body, and reconcile trusted the latest row for that job. A row whose job id was rewritten could be assembled against a different document.

New responses store `document_sha256`. Reconcile rejects a document mismatch, a missing or malformed generation id, and an operator-supplied generation id that does not match the stored one. A second reconcile is rejected because the job is no longer `outcome_unknown`. A body that fails assembly does not complete the job and does not release the uncertain hold. A reservation id from another job is rejected at save time.

Existing databases gain the new column. They do not gain foreign keys; SQLite cannot add those without rebuilding the table. Databases created after this phase enforce foreign keys from reservations, responses, and results to jobs. Document bytes live in a second database, so that link stays in application code.

### M3. JSON parse failures embedded a payload fragment. Confirmed. Fixed.

`json.JSONDecodeError` text was stored on the issue. That text can include a piece of the model body. The stored detail is now the fixed string `JSON parse failed`.

### M4. Interactive API docs were enabled by default. Confirmed. Fixed.

`/docs`, `/redoc`, and `/openapi.json` are off unless `CONTRACTIQ_EXPOSE_API_DOCS` is true. They do not contain contract text. They do describe the surface.

### M5. Administrative commands have no separate authentication. Confirmed. Residual.

`python -m contractiq.api.admin` can create a key, revoke a key, recover leases, and reconcile a job. It is a local process with the data directory, not an HTTP route. The HTTP API returns 404 for admin paths. Anyone who can write the serving database can already do the same things. The data directory must be readable and writable only by the service account.

### M6. A valid key can fill the disk. Confirmed. Residual.

Each upload is capped at 64 MiB and must start with `%PDF-`. There is no per-tenant count or byte quota. This is an operational limit, not an authentication bypass.

### M7. The budget lock is one SQLite file on one machine. Confirmed. Residual.

`BEGIN IMMEDIATE` serializes writers that share that file. Two hosts, or a network filesystem that does not honor SQLite locks, can both pass the cap. Uncertain amounts stay in the hold until reconcile. They are not released automatically.

## Low

### L1. API key hashes are unsalted SHA-256. Residual.

`secrets.token_urlsafe(32)` is 256 bits. Offline guessing of that space is not practical. A pepper was not added, because it would invalidate every existing key. Comparison uses `hmac.compare_digest` on the stored hash after a lookup by hash. A corrupted hash of a different length is treated as an invalid key.

### L2. A revoked key is distinguishable from an unknown key. Accepted.

Both responses are 401. The codes differ (`revoked` and `unauthorized`). The caller must already possess the key. The messages do not include the key.

### L3. Health and readiness are unauthenticated. Accepted.

They return `ok` or `ready`, or a fixed 503. They do not return filenames, document ids, or balances.

## Theoretical

- A hostile PDF can still reach pypdfium2 after the `%PDF-` check. The OSV query on 2026-12-13 reported no advisory for `pypdfium2` 5.15.2. The worker does not sandbox the parser.
- A kill inside a live `complete()`, while the request is on the wire, was not reproduced. Lease recovery covers the rows that kill would leave behind. Phase 8.5 did not kill a paid call, and this phase did not create one.
- OpenRouter's account-usage total lagged individual generation records during Phase 8.5. That behavior is outside this process. The ledger keeps the completion's `usage.cost` and does not invent a replacement.

## Areas reviewed without a confirmed vulnerability

- Key generation, storage, revocation, and timing-safe comparison.
- Tenant filters on document, job, and result reads. A cross-tenant id returns 404.
- Filename checks reject a path, a backslash, `.`, `..`, and a null byte. The stored blob name is the SHA-256.
- Duplicate uploads return the existing document id for that tenant. The blob is content-addressed.
- Provider errors redact `sk-or-` and `Bearer` tokens. HTTP 500 bodies and logs carry the exception type, not the exception text.
- Dispatch is committed before the provider call returns. `outcome_unknown` is not claimed again.
- A second commit of the same reservation raises and does not change the hold.
- Negative provider cost debits the reserve.
- The worker refuses to start when `OPENROUTER_API_KEY` is empty. Importing the API does not construct a provider client.
