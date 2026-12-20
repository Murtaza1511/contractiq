# Phase 16.4 multi-request recovery

Fake transport only. No OpenRouter call, no credit spend, and no live `complete()`. Historical predictions, prompts, schemas, and evaluation results were not changed. Research scripts still pass `settings.max_retries`. An uncertain reservation is not released, and an uncertain provider request is not sent again.

## Request lifecycle

A serving extraction can make two logical requests. The first is the extraction. The second is the schema repair. Each one reserves, dispatches, stores, and settles on its own.

| Step | Initial request | Repair request |
| --- | --- | --- |
| Reserve | Before the first POST. Amount is that prompt's estimate times the safety multiplier | Before the repair POST. The repair prompt is longer, so its reserve is larger |
| Dispatch | `mark_dispatched` sets the job's `provider_dispatched` and sets `dispatched = 1` on the open reservation | Same call, on the repair reservation only. The first reservation is already committed |
| HTTP | One POST. The serving client has `max_retries = 0` | One POST, with a new `X-Request-Id` |
| Store | One `provider_responses` row. Primary key is `request_id`. `reservation_id` is the first reservation | A second row. Inserting the first `request_id` again raises `IntegrityError` and leaves the first content in place |
| Settle | Commit that reservation from its own cost | Commit the repair reservation from the repair response only |

`provider_responses` already kept both rows. Reconcile used to read the newest row by `created_at` and apply that cost to every open reservation. It now loads the response whose `reservation_id` matches the open reservation. One stored response with a null `reservation_id` can still finish a job that has exactly one open reservation. That is the existing single-request operator path. A response bound to a different reservation is not used.

## Repair fails after the first response is stored

Measured with fake costs `0.01` on the schema-invalid body and a repair timeout:

- 2 POSTs, 2 request ids.
- Job `outcome_unknown` / `repair_outcome_unconfirmed`.
- First reservation `committed` at `0.01`, `dispatched = 1`.
- Repair reservation `uncertain` at its own reserve, `debited_usd` null, `dispatched = 1`. The repair reserve is larger than the first.
- One response row. Content is the invalid body. Generation id `gen-initial`.
- A new process called the provider 0 times. The job stayed `outcome_unknown`.
- Reconcile raises `An uncertain request has no stored response.` The first debit stays `0.01`. The repair hold stays. The stored content is unchanged.

The invalid body is not assembled into a completed extraction. The repair is not sent again. Manual recovery needs a stored repair response. This phase does not invent one.

Measured when the repair response is stored and the process is then `SIGKILL`ed, before the repair reservation is committed:

- Provider calls stay 2. The recovery process calls 0 times.
- Job `outcome_unknown` / `repair_response_not_finalized`.
- First reservation stays `committed` at `0.01`. Repair reservation is `uncertain` until reconcile.
- Two response rows, generations `gen-initial` and `gen-repair`, different request ids. The first content stays `{"fields":[]}`.
- Reconcile with `expected_generation_id` `gen-initial` is rejected. The debits do not change.
- A repair row whose `document_sha256` is not the job's document is rejected.
- Reconcile with `gen-repair` commits the repair reservation at `0.02` and completes the job. The result generation id is `gen-repair`.
- A second reconcile is rejected. `complete_job` raises `InvalidTransition`. The result JSON and both debits stay put.

A repair reservation that exists but was never dispatched is released with debit 0 and the note `released before dispatch`. The first debit stays. The job is `outcome_unknown` / `repair_outcome_unconfirmed` and is not queued again. That release is the pre-dispatch rule. It is not a release of an uncertain row.

When the repair reserve does not fit, or the first debit is already above the cap, the repair POST is not made. The first response and the first debit stay. Fake cost `0.0000001` under a cap equal to the first reserve: one POST, one committed row, job `failed` / `budget_exhausted`. Fake cost `0.01` above that same cap: debit `0.01`, note says the provider cost exceeded the reserve, and the next `try_reserve` of `0.0000001` raises `BudgetExhausted`.

## Serving retry enforcement

`run_once` and `execute_job` call `require_serving_retry_limit` before a job is claimed and before `execute_job` enters its interrupt handler. A client that exposes `_max_retries` or `max_retries` other than 0 raises `ServingRetryError`. No HTTP call is made. The job stays `queued` with `provider_dispatched` false.

`serving_client` still forces `max_retries` to 0 after overrides. A call that passed `max_retries=5` read back 0.

`Settings.max_retries` remains 2. `scripts/run_pilot.py`, `scripts/run_dev_eval.py`, `scripts/run_experiment_6a.py`, and `scripts/run_experiment_6b.py` still pass `settings.max_retries`. A research `OpenRouterModel` built with that value made 3 transport calls on `TimeoutError`.

A model that does not declare a retry count is not rejected. The serving tests that use a fake `complete()` still run. Research code does not call `run_once` or `execute_job`.

## Cost metadata

These words are different amounts:

| Term | Where it lives | Meaning |
| --- | --- | --- |
| Provider-reported cost | `provider_responses.provider_usd`, and the reservation's `provider_usd` when it is a real decimal | The usage cost token from that response |
| Reserved amount | `reserved_usd` | Estimate times the safety multiplier, held before the POST |
| Committed debit | `debited_usd` on a `committed` row | The amount added to spend for that request |
| Uncertain amount | `reserved_usd` while `state` is `uncertain` | The hold kept because dispatch happened and the outcome is not settled |
| Available budget | Cap minus `holds()` | `holds()` is committed debits plus `reserved` and `uncertain` amounts |

The cap stops a later `try_reserve`. It does not cancel a provider charge that already exceeded the reserve. That charge is stored as the debit.

| Reported cost | Debit | Note | Response row |
| --- | --- | --- | --- |
| Non-negative decimal, including one above the reserve | That decimal | `debited the provider usage cost`, or the overrun note when it exceeds the reserve | The decimal |
| Missing | The reserve | `provider omitted cost; debited the reserve` | Null. Serving does not call `/generation` |
| Negative, fake `-1` | The reserve, which stays positive | `provider cost was negative; debited the reserve` | `-1` |
| Malformed, fake `not-a-decimal` | The reserve | `provider cost was malformed; debited the reserve` | The short token, when it is at most 64 characters and has no newline |
| Malformed and too long to keep, such as page text in the cost field | The reserve | The same malformed note | Null. The page text is not copied into the ledger |

A schema-valid body with a malformed cost is stored and the job can complete. The debit is the reserve, not zero. A research pipeline does not use this settlement. It still raises `InvalidOperation`, debits the reserve through the existing unexpected-error path, and records `provider omitted cost; debited the reserve`. That call made 1 HTTP attempt.

## Reconciliation

Reconcile reads the response bound to the unfinished reservation.

- Repeated reconcile of a completed job is rejected. The debit is unchanged.
- `expected_generation_id` is compared with that response, not with another request's generation id.
- `document_sha256` on that response must match the job's document.
- A response whose `job_id` was pointed at a different job, while its `reservation_id` still names the original reservation, is not assembled.
- Initial and repair rows do not overwrite each other.
- A completed result cannot be replaced.
- An uncertain repair with no stored response stays held.

Logs for the timeout and malformed runs did not contain the dummy key, the page text, the secret marker, the invalid body, or the token `not-a-decimal`. The interrupt log carries the job id, document id, and the error code.

## Test evidence

`.venv/bin/pytest -o addopts= --tb=line -q` from the repository root: 330 passed, 1 Starlette `TestClient` warning, 9.27s. No live provider test was run.

`tests/test_multi_request_recovery_16_4.py` covers the repair timeout, the killed repair after its response is stored, independent settlement, a repair blocked by the cap, a first-request overrun, missing, negative, and malformed costs, the research malformed path, both serving entry points, a fake client with no retry attribute, release of an undispatched repair reservation, and a repeated request id.

## Remaining limitations

Research clients still retry. One research `complete()` can issue `max_retries + 1` HTTP attempts under one reservation. Research auth can still debit 0 after the request is sent. A research malformed cost fails the extract and uses the omitted-cost note.

The retry guard reads `_max_retries` or `max_retries` on the object passed to `run_once` and `execute_job`. A wrapper that retries and does not expose either attribute is not detected. `serving_client` remains the worker's constructor.

No live process was killed during a billed read. `SIGTERM` does not abort an in-flight socket read. `X-Request-Id` is a local id. There is no `Idempotency-Key`, and provider deduplication is unverified.

The job has one `provider_dispatched` flag. Per-request dispatch is the reservation's `dispatched` column. An uncertain repair with no stored response cannot be completed from the invalid first body. The hold stays until a repair response is stored. A stored repair body that fails schema is not assembled and is not settled by that rejection.

A missing completion cost debits the reserve. The worker does not look up `/generation`.

Glyph recovery and production `semantic_support` were not reopened.
