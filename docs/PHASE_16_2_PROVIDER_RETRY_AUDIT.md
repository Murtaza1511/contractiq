# Phase 16.2 provider retry and budget audit

Fake transport only. No OpenRouter call, no credit spend, and no live `complete()`. Production code was not changed. This audit does not add a retry policy or a release policy.

`max_retries` is `2` in every measured job. That is `OpenRouterModel`'s default and `CONTRACTIQ_MAX_RETRIES`'s default. The worker, `scripts/run_pilot.py`, `scripts/run_dev_eval.py`, `scripts/run_experiment_6a.py`, and `scripts/run_experiment_6b.py` all pass `settings.max_retries` into the client. Changing the shared default would change research runs as well as serving.

## Code path

`DispatchingModel.complete` commits `provider_dispatched = 1` and status `running` before it calls the inner client. The fake transport observed that flag, and a `reserved` ledger row, on every HTTP attempt before a response was returned.

`OpenRouterModel.complete` builds one POST body and one `X-Request-Id`, then `_send` may call the transport more than once with that same object. One pipeline `complete()` is one logical request. It can contain up to `max_retries + 1` HTTP attempts. With `max_retries` 2, a retryable failure is 3 HTTP attempts and 1 logical request.

Retries run only inside `_send`, after dispatch:

| Transport result | Another HTTP attempt |
| --- | --- |
| `ConnectionFailed` | No. One attempt, then `ProviderError("connection")`. |
| `TimeoutError` | Yes, while the attempt index is below `max_retries`. Then `ProviderError("timeout")`. |
| HTTP 408, 429, 500, 502, 503, 504 | Yes, under the same limit. |
| Any other status | No. |
| HTTP 200 | No. The body is parsed after `_send` returns. |

`Retry-After` replaces the backoff when it parses as a number from 0 through 30. Without it, the sleeps are `1.0` then `2.0`. A scripted `Retry-After: 4` slept `4.0` and stopped after one retry when `max_retries` was 1.

The retry decision does not read a generation id. `_completion` parses `id` only from a 200 body, and only after `_send` has returned. A 500 body containing `gen-hidden` produced no `provider_responses` row.

A schema failure is not an HTTP retry. The pipeline stores the completion, commits that call's reservation, and then makes a second `complete()` with a new request id. That second call is the repair.

Reservation timing:

1. `LedgerBudget.reserve` runs before `complete()`, once per logical request. The amount is the snapshot price for the estimated input plus the 4096-token output reserve, times the safety multiplier 2.
2. On this fictional page the first reserve is `0.0044304` (estimate `0.0022152`).
3. The provider cost is known only from a parsed 200 usage object: `usage.cost`, otherwise `usage.cost_details.upstream_inference_cost`.
4. `commit_reservation` runs after `complete()` returns, or inside the pipeline's handler when `complete()` raises.
5. A missing or unparsable cost does not become a token-priced substitute. A negative cost does not reduce the hold. The debit is then the reserve.
6. `auth`, `payment`, `bad_request`, and `structured_output_unavailable` debit 0. Those classifications are assigned from the HTTP status and a slice of the body. They are assigned after dispatch.

`OpenRouterModel.reported_cost` can GET `/generation?id=...`. The serving wrapper `DispatchingModel` does not expose that method. A serving job whose 200 body had a generation id and no cost made 1 POST, no GET, and debited the reserve. Calling `reported_cost` on the client directly did one GET and returned the scripted `0.03`. A scripted `total_cost` of `not-a-decimal` raises `InvalidOperation` on that direct call. The serving path never reached it.

## Retry matrix

Cap `1.00`. Denominator for retryable failures: 3 HTTP attempts, 1 logical request. The transport confirmed dispatch was already committed on attempt 1 of 3. Acceptance is what this process can prove. An HTTP status is not treated as proof that a model ran.

| Case | HTTP | Logical | Acceptance this process can prove | Retry | Repair | Ledger | Debit | Job |
| --- | ---: | ---: | --- | --- | --- | --- | ---: | --- |
| Connection failure, scripted before transmission | 1 | 1 | Uncertain. Same exception as a reset. | No | No | 1 committed | 0.0044304 | `failed` / `provider_error` |
| Connection reset, scripted after transmission | 1 | 1 | Uncertain. Identical outcome. | No | No | 1 committed | 0.0044304 | `failed` / `provider_error` |
| Read timeout | 3 | 1 | Uncertain | Yes | No | 1 committed | 0.0044304 | `failed` / `provider_error` |
| HTTP 408 | 3 | 1 | Uncertain | Yes | No | 1 committed | 0.0044304 | `failed` / `provider_error` |
| HTTP 429 | 3 | 1 | Uncertain | Yes | No | 1 committed | 0.0044304 | `failed` / `provider_error` |
| HTTP 500 | 3 | 1 | Uncertain | Yes | No | 1 committed | 0.0044304 | `failed` / `provider_error` |
| HTTP 502 | 3 | 1 | Uncertain | Yes | No | 1 committed | 0.0044304 | `failed` / `provider_error` |
| HTTP 503 | 3 | 1 | Uncertain | Yes | No | 1 committed | 0.0044304 | `failed` / `provider_error` |
| HTTP 504 | 3 | 1 | Uncertain | Yes | No | 1 committed | 0.0044304 | `failed` / `provider_error` |
| HTTP 401 | 1 | 1 | Status classified `auth`. Execution not proven. | No | No | 1 committed | 0 | `failed` / `provider_error` |
| HTTP 200, body `not-json` | 1 | 1 | Bytes received. No completion object stored. | No | No | 1 committed | 0.0044304 | `failed` / `provider_error` |
| HTTP 200, schema-invalid JSON, then a valid repair | 2 | 2 | First body stored. Second body stored. | No | Yes | 2 committed | 0.03 | `completed` |
| HTTP 200, valid extraction | 1 | 1 | Body stored. Generation `gen-ok`. | No | No | 1 committed | 0.01 | `completed` |

The two connection scripts differ only in the exception text. The client has no field for "bytes left the process." Both debit the reserve once. Three HTTP timeouts still produce one debit of `0.0044304`, not `0.0132912`.

The schema repair's fake costs were `0.01` and `0.02`. Its reserves were `0.0044304` and `0.0044408`. The second reserve is larger because the repair prompt adds the schema error. Neither reserve equals its debit. The sum of the debits is `0.03`. Available budget is `0.97`.

The same zero-debit classification, one HTTP attempt each, also occurred for 403, 402, 400, and 404 whose body contained `parameter`. A 404 body of `missing` was not in that set: one attempt, debit `0.0044304`.

## Budget matrix

Fake amounts are labeled. They are not provider invoices.

| Situation | HTTP | Reservations | Final debit | Hold after the call |
| --- | ---: | --- | ---: | --- |
| One success, fake cost `0.01` | 1 | 1, reserved `0.0044304` | 0.01 | committed 0.01 |
| Three HTTP 500s | 3 | 1 | 0.0044304 | one debit for three attempts |
| Three read timeouts | 3 | 1 | 0.0044304 | one debit for three attempts |
| HTTP 401 | 1 | 1 | 0 | committed 0, note says debited 0 |
| 200 with no cost and no generation id | 1 | 1 | 0.0044304 | omitted-cost note |
| 200 with generation id `gen-lookup` and no cost | 1 POST, 0 GET | 1 | 0.0044304 | serving does not call `reported_cost` |
| 200 with fake cost `-1` | 1 | 1 | 0.0044304 | response row stores `-1`; the hold is not reduced |
| 200 with `cost` `not-a-decimal` | 1 | 1 | 0.0044304 | `outcome_unknown` / `provider_outcome_unconfirmed`; nothing stored |
| Schema repair, fake costs `0.01` and `0.02` | 2 | 2 | 0.03 | both notes are the provider-cost note |
| Cap set to one reserve, `0.0044304`, schema-invalid body, fake cost `0.01` | 1 | 1 | 0.01 | repair was not sent; job `failed` / `budget_exhausted`; holds `0.01`, which is above the cap |
| `SIGKILL` after the response insert and before `commit_reservation` | 1 | 1 | 0 until reconcile, then 0.01 | see below |

The crash left status `running`, reservation `reserved` `0.0044304`, and a stored response whose `provider_usd` was already `0.01`. A second process recovered the job to `outcome_unknown` and `uncertain` `0.0044304`. It did not call the provider. The call count stayed 1. Reconcile then committed the stored `0.01` and completed the job. The cost was known in the response row before the debit existed.

One reservation does not cover the attempts this client can make. It is priced as one call. Retryable failures can send three HTTP requests under that single hold. A repair is a second logical request with its own reserve, opened only after the first call has returned. A provider cost larger than the reserve is still debited, including when that debit exceeds the cap.

## Failure classes

This is a proposed classification. It is not implemented.

| Class | Evidence required | Retry | Reservation | Job | Reconcile |
| --- | --- | --- | --- | --- | --- |
| A. Definitely not dispatched | `provider_dispatched` is 0 and there is no response row. Parser failure and lease expiry before `mark_dispatched` qualify. A connection error after dispatch does not. | Eligible under the existing pre-dispatch rule | Release | Requeue, or `failed` for a local parse error | Not applicable |
| B. Definitely rejected before execution | A provider document that this status is unbilled, plus no generation id. This repository does not contain that document. | Not eligible | Do not release on status alone | Leave the hold | No |
| C. Possibly accepted | Dispatch is committed and no completion was stored. Connection errors, timeouts, 408, 429, 500, 502, 503, 504, a non-JSON 200, and a 200 whose cost does not parse. | Not eligible | Keep the reserve on the cap | `outcome_unknown` is the crash label. A live `ProviderError` is `failed` today. | Only if a body was stored |
| D. Response received and stored | A `provider_responses` row bound to the job and document | Not eligible for that request | Commit the stored non-negative cost. A missing cost keeps the reserve. A negative cost keeps the reserve. | Complete from that body | Local, no model |
| E. Response received but invalid for extraction | A stored completion that fails schema or JSON-schema validation | Not an HTTP retry. A repair is a new logical request. | The first call is already committed. The repair needs its own reserve before it is sent. | Do not send the repair until that reserve is held | The first body can stay stored |

Class B is empty for this adapter. HTTP 401, 403, 402, 400, and a 404 that mentions `parameter` are what the code treats as rejected before work. The debit is 0 after dispatch. That is a measured behavior, not proof the provider did no work.

## Idempotency

The adapter sends `X-Request-Id` with the pipeline's local request id. HTTP retries of one `complete()` reuse that header because they reuse one prepared request. The body contains `seed` and does not contain an idempotency field. The client source has no `Idempotency-Key` and no `idempotency` string.

Nothing in this repository shows that the provider treats `X-Request-Id` or `seed` as a deduplication key. The client still performs a new HTTP call on each retry. A local id cannot prevent a second execution unless the provider guarantees it, and that guarantee was not verified. The repair call uses a new request id, so it would be a new execution even if the first id were deduplicated.

Safest fallback: after `mark_dispatched`, send one HTTP attempt and do not send another for that logical request. Do not add a client-generated id and treat it as protection.

## Uncertainties

- No live provider call. The fake transport decides the bytes and the exception. It does not show whether a real timeout billed a generation.
- `ConnectionFailed` does not distinguish "not sent" from "sent, then reset."
- Non-200 bodies are not parsed for a generation id, so a billed id in an error body would be ignored.
- Provider support for `X-Request-Id` deduplication is unverified.
- `SIGTERM` still does not abort an in-flight read. The crash row used `SIGKILL`.

## Production decision

No production change. The current retry and debit behavior is not safe under uncertain acceptance: three HTTP attempts can share one one-call reserve, a repair is a second billed request, and an authentication status after dispatch debits zero.

A later implementation, not this phase, would be limited to serving:

1. Construct the worker's client with `max_retries=0`. Leave `CONTRACTIQ_MAX_RETRIES` at 2 so research scripts keep their current client.
2. Decide separately whether a post-dispatch 401, 403, 402, 400, or structured-output 404 may debit zero. This audit does not supply proof that those statuses are unbilled.
3. Decide separately whether serving may send a schema repair. If it may, hold that second reserve before the first call. The repair reserve measured here is `0.0044408`, against a first reserve of `0.0044304`.

## Reproduce

```text
.venv/bin/pytest -o addopts= tests/test_provider_retry_audit_16_2.py --tb=short -q
.venv/bin/pytest -o addopts= --tb=line -q
```

The full suite for this phase was `300 passed, 1 warning` in 7.61s. The warning is the existing Starlette `TestClient` deprecation. Twenty-seven of those tests are this audit. The audit file alone was `27 passed` in 1.00s.
