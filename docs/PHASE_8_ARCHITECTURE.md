# Phase 8 architecture

The extraction engine stays the implementation of parsing, context, the provider call, schema checks, and evidence checks. This phase adds a serving layer around it. The serving layer does not score fields and does not read gold labels.

Prompt v001, schema 1.0.0, and evaluation v2.1 stay frozen. Neither model alias is selected as a production winner. A request may name one of the two research aliases. The default is `~openai/gpt-luna-latest`.

## Layout

| Piece | Responsibility |
| --- | --- |
| `contractiq.api` | HTTP, API keys, tenant checks, job rows, the budget ledger, the worker, and recovery |
| `contractiq.ingestion.DocumentRepository` | Original PDF bytes and the SHA-256 document id. Unchanged |
| `contractiq.extraction.ExtractionPipeline` | One document extraction. Unchanged behavior. The API passes a ledger that implements the same `reserve` / `commit` methods |
| `ExperimentStore` | Research runs. The API does not open those databases |

Serving state lives in a new SQLite file, `serving.sqlite`. Document bytes live in the existing blob store, addressed by digest. Historical experiment files are not opened and not migrated.

## Request lifecycle

1. `POST /api/v1/documents` authenticates the caller, streams the upload to a temporary file, and stops if the size exceeds the configured cap (also bounded by the 64 MiB ingestion cap).
2. `DocumentRepository.add_pdf` checks the name, the header, and the digest. The serving layer then records `(tenant_id, document_id)`.
3. The same tenant uploading the same bytes again receives the existing document id. A different tenant uploading those bytes gets a separate ownership row and the same content-addressed blob. Lookups always include the tenant.
4. `POST /api/v1/documents/{document_id}/extractions` checks ownership and that the deployment budget can still hold a minimum reservation (the priced output reserve times the safety multiplier). It inserts a job in `queued` and returns `202` with the job id. It does not call a model.
5. A separate worker process claims the job. The HTTP handler does not wait for extraction and does not use an in-process background task as the durability mechanism.

`GET /health` does not check dependencies and does not require a key. `GET /ready` opens the serving database and checks that the blob directory exists. It does not call a model. Both are unauthenticated so a process supervisor can probe them. They return no tenant data.

## Job lifecycle

States: `queued`, `reserved`, `running`, `completed`, `failed`, `outcome_unknown`.

| From | To | When |
| --- | --- | --- |
| `queued` | `reserved` | The ledger inserts a reservation. The provider has not been contacted |
| `queued` | `failed` | Parse failure, OCR floor, context limit, or the estimate does not fit, before any provider call |
| `reserved` | `running` | The worker marks the provider call as dispatched immediately before `complete()` |
| `reserved` | `queued` | The lease expired and the provider was not dispatched. The reservation is released |
| `reserved` | `failed` | A known local failure after reserve and before dispatch |
| `running` | `completed` | The pipeline returned and the result row committed |
| `running` | `failed` | The pipeline returned a known failure (`provider_error`, `budget_exhausted`) or a caught local exception after the outcome was observed |
| `running` | `outcome_unknown` | The lease expired after dispatch and the result row was not committed |
| `outcome_unknown` | `completed` | An operator runs reconcile against a stored provider response. This does not call the model |

Any other transition is rejected. `completed`, `failed`, and `outcome_unknown` are not claimed by the worker. Uncertain jobs are not retried.

A lease (`lease_owner`, `lease_expires_at`) is set when a worker claims a `queued` job. The claim is one `UPDATE ... WHERE status = 'queued'` under `BEGIN IMMEDIATE`. A second worker's update matches zero rows. The lease is extended when the provider call is marked dispatched, so a live call is not recovered underneath itself.

## Authentication

API keys are created by a local admin command, not by an HTTP route. The command prints the plaintext key once. The database stores `key_id`, `tenant_id`, a label, and the SHA-256 of the key. Comparison uses `hmac.compare_digest` on the hashes. Revocation sets `revoked_at`. A revoked key is rejected even when the hash matches. The plaintext key is not logged and not written to the database.

Clients send the key in the `X-API-Key` header. The API does not accept the key on a query string. Every document and extraction query includes the tenant id from the key. A missing row and another tenant's row both return `404`, so the API does not confirm that an id exists for someone else. Document ids are the SHA-256 of the file. Job ids are random. Neither is a guessable sequence.

Health and readiness stay unauthenticated. There is no user directory and no OAuth.

## Budget ledger

API execution does not use the in-memory `BudgetController` lock. `LedgerBudget` stores reservations in SQLite and is passed into `ExtractionPipeline` as the budget. `BudgetController` remains the in-memory gate for research scripts. Both call `settle_reservation` in `contractiq.extraction.budget` so the debit rules stay one implementation: provider cost when it is present and non-negative, zero when the provider rejects before work, the reserve when the cost is missing or negative. A negative number is stored as the reported provider cost and is not subtracted from the hold.

Amounts:

| State | Counts against the cap |
| --- | --- |
| `reserved` | `reserved_usd` |
| `committed` | `debited_usd` |
| `uncertain` | `reserved_usd` |
| `released` | none |

Reservation is one transaction: read the holds, reject the insert when the new hold would exceed the cap, then insert. SQLite `BEGIN IMMEDIATE` is the cross-process lock. The cap is the serving budget, defaulting to `min(pilot cap, development cap)`.

A job is refused at submission when the holds plus the minimum output reservation already exceed the cap. The worker's later `reserve` uses the real token estimate and refuses before `complete()` when that estimate does not fit.

## Crash recovery

`recover_expired_leases` runs at the start of each worker pass and can be run by the operator.

| Observed row | Meaning | Action |
| --- | --- | --- |
| `queued` or `reserved` or `running`, lease expired, `provider_dispatched = 0` | Provider call was not started | Release `reserved` rows and set the job back to `queued` |
| Dispatched, no result row, lease expired | Provider call may have started, or the response was not finalized | Set `outcome_unknown`. Move leftover `reserved` rows to `uncertain`. Do not release them and do not queue the job again |
| Result row committed | Completed | No recovery action |

The provider call is not exactly-once. Dispatch is marked in its own commit before `complete()` returns. A crash in that window cannot be distinguished from a provider accept, so the job stays uncertain.

When the provider response was stored and the result row was not, the operator command `reconcile` loads that stored response, runs the local assembler, commits any still-open reservation from the stored cost, and moves the job to `completed`. It refuses when no response was stored. It does not call a model.

## Security boundaries

- The API and the extraction package do not import `contractiq.gold` or `contractiq.evaluation`.
- Logs carry ids, states, and error codes. They do not carry the API key, the authorization header, document text, or extracted values.
- HTTP errors are a stable code and a fixed message. Stack traces and provider bodies are not response fields.
- Extracted fields are returned only to the owning tenant, and only from `GET .../result` after `completed`.
- The stored provider response exists so reconcile can finish without a second call. It is not an API field and it is not logged.

## Concurrency assumptions

SQLite in WAL mode with `BEGIN IMMEDIATE` serializes writers on one machine. Several worker processes on that machine share one database file. This does not extend to multiple hosts, a network filesystem, or a second replica of the file. Readers can use a snapshot under WAL. The busy timeout is 5 seconds. A lock that outlasts that timeout fails the operation instead of bypassing the cap.

The in-memory `BudgetController` is unchanged for research scripts. It is not the API gate.

## Migration strategy

New tables are created with `CREATE TABLE IF NOT EXISTS` in `serving.sqlite` only. The document blob schema is not altered. Experiment databases are not opened by the API, so they do not gain columns or tables. There is no backfill of historical runs.

## Deferred

- Docker, a frontend, and a hosted deployment.
- Redis, Celery, Kafka, and Kubernetes. One SQLite file covers the single-host worker model this phase needs.
- OAuth and a user-management system.
- OCR execution and semantic support. Those engine results pass through as they are today (`needs_ocr`, `not_evaluated`).
- Choosing a production model.
- Multi-host budget coordination.
- Automatic retry of `outcome_unknown`.
