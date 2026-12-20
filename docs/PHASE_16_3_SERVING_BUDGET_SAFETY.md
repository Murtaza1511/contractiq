# Phase 16.3 serving retry and budget safety

Fake transport only. No OpenRouter call, no credit spend, and no live `complete()`. Historical predictions, prompts, schemas, and evaluation v1, v2, and v2.1 were not changed. Research scripts were not changed. Uncertain reservations are not released automatically.

Phase 16.2 measured the previous serving behavior and did not change it. This phase changes the worker client and the serving settlement that follows a dispatched failure. The measurements in `docs/PHASE_16_2_PROVIDER_RETRY_AUDIT.md` remain the record of that earlier behavior.

## Before and after

Before this phase, `worker.main` built `OpenRouterModel` with `max_retries=settings.max_retries`. The default of that setting is 2, so one logical serving call could POST three times after `mark_dispatched`. When `complete()` raised, the pipeline committed the reservation. Classified auth, payment, bad-request, and structured-output failures debited 0. Other provider failures debited the reserve. The job was then `failed`.

After this phase the worker uses `serving_client`. That client forces `max_retries=0` after any override. `DispatchingModel` sets `preserve_unsettled_failure`. On that model, a `ProviderError` or any other exception from `complete()` is logged by classification or exception type and re-raised with no `commit`. `execute_job` already calls `_record_interrupted` for an escaping exception. Once `provider_dispatched` is set, that marks the job `outcome_unknown` and moves a still-`reserved` row to `uncertain`. The hold stays `reserved_usd`. `debited_usd` stays null.

A completion that returns is unchanged: the response is stored, the reservation is committed, and schema repair is a later logical request.

| Step | Before | After, serving worker |
| --- | --- | --- |
| Reserve | Before `complete()`, amount is the request estimate times the safety multiplier | Same |
| Dispatch | `mark_dispatched` commits `running` and `provider_dispatched = 1` before the first POST | Same |
| HTTP | Up to `max_retries + 1` POSTs, default 3, for timeout and 408, 429, 500, 502, 503, 504 | One POST. `max_retries` is 0, so the retry predicate is false on the first attempt |
| Provider exception after dispatch | Commit. Auth-class statuses debit 0. Other failures debit the reserve. Job `failed` | No commit. Job `outcome_unknown`. Reservation `uncertain` for the reserved amount |
| Stored 200 | Commit the provider cost, or the reserve when the cost is missing or negative | Same, and a cost above the reserve is labeled as an overrun |
| Repair | Second `complete()` after its own `reserve()` | Same. The second POST happens only after that reserve succeeds |

## Serving and research retry configuration

`Settings.max_retries` still defaults to 2 (`CONTRACTIQ_MAX_RETRIES`). `serving_client` does not read it. It sets `max_retries` to 0, applies caller overrides, then sets `max_retries` to 0 again. A test passed `max_retries=5` and read `_max_retries == 0`.

`scripts/run_pilot.py`, `scripts/run_dev_eval.py`, `scripts/run_experiment_6a.py`, and `scripts/run_experiment_6b.py` still contain `max_retries=settings.max_retries`. `worker.py` does not. A research `OpenRouterModel` built with `settings.max_retries` raised `TimeoutError` into the client three times and then raised `ProviderError` classification `timeout`.

`run_once` still accepts whatever model the caller passes. The one-POST guarantee is `worker.main` through `serving_client`. A client built with `max_retries=2` and passed into `run_once` still made three timeout attempts in the Phase 16.1 test. After those attempts the serving wrapper now leaves the reservation uncertain instead of committing it.

## Post-dispatch classification

`OpenRouterModel._send` retries only while `attempt < max_retries`. With 0, these results each produced one POST, then `ProviderError`, then an uncertain hold:

| Serving result | HTTP POSTs | Job | Reservation | Debit |
| --- | ---: | --- | --- | --- |
| `TimeoutError` | 1 | `outcome_unknown` / `provider_outcome_unconfirmed` | `uncertain`, amount equals the computed reserve | none |
| HTTP 408 | 1 | same | same | none |
| HTTP 429 | 1 | same | same | none |
| HTTP 500 | 1 | same | same | none |
| HTTP 502 | 1 | same | same | none |
| HTTP 503 | 1 | same | same | none |
| HTTP 504 | 1 | same | same | none |
| `ConnectionFailed` | 1 | same | same | none |

The reserve in those rows equals `estimate_cost` for the rendered first request, times `cost_safety_multiplier` 2. The tests compare the ledger to that computation. They do not embed a fixed page reserve. `holds()` equals that reserved amount. `committed` and `released` are 0. No `provider_responses` row is written. Logs from these runs did not contain the dummy key or the page text.

A second `run_once` in a new process, with a transport that fails if called, left the timeout job `outcome_unknown`. Its hold did not change and `debited_usd` stayed null. `claim_next` only takes `queued` jobs with `provider_dispatched = 0`.

## Authentication and zero cost

`mark_dispatched` commits before the status is known. The client classifies HTTP 401 and 403 as `auth` from the status code. This repository has no provider document that shows a 401 or 403 means the request was not executed or was not billed. A serving 401 therefore does not debit 0.

Measured serving 401: 1 POST, job `outcome_unknown`, one `uncertain` row, `debited_usd` null, hold equal to `reserved_usd`. The dummy key was placed in the response body and did not appear in the logs.

The same serving settlement applies to every post-dispatch `ProviderError`, including 403, 402, 400, and a 404 body that contains `parameter`. Zero cost is not established for those statuses after dispatch, so the Phase 16.2 tests now expect an uncertain hold of the reserve rather than a committed 0. A plain 404 follows the same hold.

The zero-cost path remains the research pipeline, which does not set `preserve_unsettled_failure`. A direct `ExtractionPipeline` auth failure still returns `provider_error`, spends 0, and records `provider rejected the request before work; debited 0`. That classification is `rejected_before_work` inside `settle_reservation`. Serving does not take that branch.

A reservation is released only when the request was not dispatched. A lease that expires before `mark_dispatched` still returns the job to `queued`, sets the row to `released`, and leaves `holds()` at 0. A parser failure still fails the job as `invalid_pdf` with no reservation. That case is the existing Phase 16.1 parser test, which still passes.

## Schema repair

Repair is a second logical request. `_call` estimates the repair prompt, multiplies by the safety multiplier, and calls `reserve` before `model.complete`. `DispatchingModel` marks that second request dispatched only after the reserve exists.

Measured repair, fake costs `0.01` then `0.02`:

- 2 POSTs and 2 distinct `X-Request-Id` values.
- Job `completed`.
- Two `committed` rows.
- The first `reserved_usd` equals the computed first-request reserve. The second is larger.
- Debits are `0.01` and `0.02`. Each debit is greater than its own reserve.
- Both notes are `provider cost exceeded the reserve; debited the provider usage cost`.
- `holds()` is `0.03`.
- Two response rows.

Repair blocked when the cap is the first computed reserve and the first fake cost is `0.0000001`:

- 1 POST. The repair transport event was not queued, and no second call occurred.
- Job `failed` / `budget_exhausted`.
- The first row is `committed` for `0.0000001`, which is below that row's `reserved_usd`.
- The first response row is kept.

`BudgetExhausted` on the repair reserve is caught by the existing extract path. It does not send the repair request and it does not roll back the first commit.

## Cost overrun

`settle_reservation` debits a non-negative provider cost even when it is larger than `reserved_usd`. The note is then `provider cost exceeded the reserve; debited the provider usage cost`. The debit is the provider cost. It is not capped at the reserve.

Measured with the cap set to the computed first reserve and a schema-invalid body whose fake cost is `0.01`:

- 1 POST. Repair was not sent, because the committed debit already exceeded the cap.
- Job `failed` / `budget_exhausted`.
- `debited_usd` is `0.01`, which is greater than `reserved_usd` and greater than the cap.
- `holds()` is `0.01`.
- A later `try_reserve` of `0.0000001` against the same cap raises `BudgetExhausted`.

The overrun stays on the ledger. The provider request is not rewritten as if it had not happened.

## Reconciliation

| Situation | HTTP | Final ledger | Job |
| --- | ---: | --- | --- |
| 200, fake cost `0.01`, valid body, cap `1.00` | 1 | `committed` at `0.01`, overrun note, because `0.01` exceeds the computed reserve | `completed` |
| 200, no cost and no generation id | 1 | `committed` at `reserved_usd`, note `provider omitted cost; debited the reserve`, `provider_usd` null | `completed` |
| 200, fake cost `-1` | 1 | `committed` at `reserved_usd`, `provider_usd` `-1`, note `provider cost was negative; debited the reserve`. The debit is positive | `completed` |
| 200, cost `not-a-decimal` | 1 | `uncertain` at `reserved_usd`, `debited_usd` null, no response row. `InvalidOperation` leaves `complete()` | `outcome_unknown` |
| Response stored, then `SIGKILL` before the process returns | 1 | `reserved` until a new process runs `recover`, then `uncertain`. Reconcile commits `0.01` | `running`, then `outcome_unknown`, then `completed` |
| Reconcile the same stored response again | 0 | Debit unchanged. `ApiError` code `outcome_unknown` | stays `completed` |
| `complete_job` after completion | 0 | Result JSON unchanged. `InvalidTransition` | stays `completed` |
| `commit_reservation` on an already committed row | 0 | `RuntimeError` matching `already committed` | unchanged |

The crash child used `serving_client` and a one-shot 200. The parent observed return code `-SIGKILL`, status `running`, and state `reserved`. The recovery process printed `{"calls": 1, "recover_calls": 0}`. Reconcile reads the stored response and does not call the provider. A negative or malformed cost never reduces recorded spend. A missing completion cost debits the reserve. Serving still does not call `reported_cost`, so a generation id on a body with no cost does not add a GET.

`settle_open_reservations` updates rows that are still `reserved` or `uncertain`. A second commit of the same reservation is rejected. `mark_outcome_unknown` only moves rows that are still `reserved`. It does not release them.

## Test evidence

`.venv/bin/pytest -o addopts= --tb=line -q` from the repository root: 319 passed, 1 Starlette `TestClient` warning, 8.39s. No live provider test was run.

`tests/test_serving_retry_budget_16_3.py` covers the serving one-POST cases, the research retry setting, the research auth debit of 0, separate repair reservation, repair blocked by the cap, cost above the reserve, missing, negative, and malformed cost, stored-response reconcile, reconcile twice, a restart that does not reclaim an uncertain job, a second commit rejection, no automatic release, and an immutable completed result. The restart and crash cases are subprocesses. `OPENROUTER_API_KEY` is removed from the child environment.

Phase 16.1 and Phase 16.2 serving assertions were updated to the new settlement. Their HTTP retry counts for a client constructed with `max_retries=2` are unchanged. Their jobs now end `outcome_unknown` with an uncertain hold instead of a committed failure or a zero debit.

## Remaining limitations

Research clients still retry. One research `complete()` can issue `max_retries + 1` HTTP attempts, and one reservation does not cover those attempts. The research auth path can still debit 0 after the client has sent the request, because research does not use `DispatchingModel`.

`run_once` does not itself force `max_retries=0`. Only `serving_client` does.

No live process was killed during a billed provider read. `SIGTERM` still does not abort an in-flight socket read. `X-Request-Id` is a local id reused across HTTP retries of one prepared request. There is no `Idempotency-Key`, and provider deduplication is unverified.

A serving 200 with no usage cost debits the reserve. The worker does not look up `/generation`.

An uncertain reservation with no stored response stays held. Nothing in this phase releases it. Enough of those holds can exhaust the cap.

If the first response is stored and the repair request then fails, the first reservation stays committed, the repair reservation becomes uncertain, and the job becomes `outcome_unknown` with `response_not_finalized` because a response row exists. That path follows `_record_interrupted`. It does not have a separate test in this file.

Glyph recovery and production `semantic_support` were not reopened.
