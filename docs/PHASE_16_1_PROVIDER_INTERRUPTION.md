# Phase 16.1 provider interruption

Fake transport only. No OpenRouter call, no credit spend, and no live `complete()`. Production recovery code was not changed. Stored predictions, prompts, schemas, and evaluation results were not changed.

The worker process under test is a new interpreter that calls `run_once` on the same SQLite file. `python -m contractiq.api.worker` was not started. That entrypoint always constructs `OpenRouterModel`, and a wrong claim would have sent a real request.

## Lifecycle

Each bullet is its own committed transaction, except the provider read, which holds no database lock.

1. `create_job` inserts `queued`. No reservation.
2. `claim_next` sets the lease and leaves the job `queued` with `provider_dispatched` 0. It does not select `outcome_unknown`.
3. Parsing and context happen before any reservation. A parser failure calls `fail_job` (`invalid_pdf`) and returns. The model is not called.
4. `LedgerBudget.reserve` inserts one `budget_reservations` row in state `reserved` and moves `queued` to `reserved` when that is still the status. The cap check counts committed debits plus `reserved` and `uncertain` holds.
5. `DispatchingModel.complete` calls `mark_dispatched` and commits `running` / `provider_dispatched` 1 before the inner client reads a response.
6. The provider read is outside a transaction.
7. `save_provider_response` inserts one row keyed by `request_id` and commits before assembly. A repeated `request_id` raises `IntegrityError` and leaves the first row in place. A new `request_id` appends a row. Reconcile reads the newest row.
8. The pipeline then calls `commit_reservation`. A usable non-negative provider cost becomes the debit. A missing cost debits the reserve. `auth`, `payment`, `bad_request`, and `structured_output_unavailable` debit 0. A second commit of the same row is rejected.
9. `complete_job` inserts `job_results` and moves the job to `completed`. `completed` and `failed` have no outbound transition. A second insert is rejected.
10. On the next worker start, `recover` expires leases. A dispatched lease becomes `outcome_unknown` and any still-`reserved` row becomes `uncertain`. A lease that was never dispatched is requeued and its reservation is `released` with debit 0. `claim_next` still requires `queued` and `provider_dispatched` 0.
11. `reconcile_job` checks the generation id and the stored document hash, settles `reserved` or `uncertain` rows from the stored response, then completes the job. It does not take a model.

`SIGTERM` in the production worker sets a flag between jobs. It does not abort an in-flight `complete()`. The crash case in this study is `SIGKILL`.

## Interruption points

| Point | What has committed | What recovery does |
| --- | --- | --- |
| Before reserve | Lease only, or a failed parse | Lease expiry clears the lease and leaves `queued`. A parse failure is `failed` and opens no reservation. |
| After reserve, before `mark_dispatched` | Reservation `reserved` | Lease expiry requeues and releases the reservation. |
| After `mark_dispatched`, process killed before a stored response | `provider_dispatched` 1, reservation still `reserved` | Next `recover` sets `outcome_unknown` / `provider_outcome_unconfirmed` and `uncertain`. No new claim. |
| After the response insert, process killed before assembly | Response row, reservation still `reserved` | Next `recover` sets `outcome_unknown` / `response_not_finalized`. Reconcile finishes from the stored body. |
| Exception inside `complete()` after dispatch | The pipeline commits the reservation before the exception leaves `_call` | An unclassified exception becomes `outcome_unknown`. A `ProviderError` becomes `failed` / `provider_error`. Rows already `committed` are not moved to `uncertain`. |

## Population and amounts

Every scenario starts from an empty serving database, cap `1.00`, safety multiplier `2`, and one fictional PDF. The pipeline reserve is the frozen snapshot price for `~openai/gpt-luna-latest`: estimated input `1672` tokens plus the `4096` output reserve, which is `0.0022152`, times `2`, which is `0.0044304`. The fake provider cost, when a body is returned, is `0.01`. The pre-dispatch manual reservation is estimated `0.01` and reserved `0.02`.

`available` is `1.00` minus `holds()`. `holds()` is committed debits plus `reserved` and `uncertain` amounts. A `released` row debits 0 and is not a hold. No scenario debited the same reservation twice.

## Scenario A — failure before dispatch

Parser failure: the fake parser raises before `complete()`. Status `failed`, error `invalid_pdf`, `provider_dispatched` false, provider calls `0`. Reserved, committed, released, and uncertain are all `0`. Available stays `1.00`. The exception text is not in the log.

Lease expiry after a manual reservation and before `mark_dispatched`:

| | Amount |
| --- | ---: |
| Reserved while the lease is held | 0.02 |
| Available while held | 0.98 |
| Released after `recover` | 0.02 |
| Committed / uncertain | 0 / 0 |
| Available after release | 1.00 |

The job returns to `queued`. One later `run_once` calls the fake provider once, stores one response, and commits `0.01`. The released `0.02` row stays released. Available ends at `0.99`. That retry is the existing pre-dispatch rule. It is not a retry of a dispatched call.

## Scenario B — dispatch recorded, response lost

The child called `complete()`, wrote the call count, and was `SIGKILL`ed. At the kill: status `running`, `provider_dispatched` true, no response row, reservation `reserved` `0.0044304`, committed `0`.

A second process ran `recover` and `claim_next` twice. It did not claim the job and did not call the provider. The call count stayed `1`.

| | Amount |
| --- | ---: |
| Uncertain | 0.0044304 |
| Reserved / committed / released | 0 / 0 / 0 |
| Available | 0.9955696 |

Status `outcome_unknown`, error `provider_outcome_unconfirmed`. A third pass left the same status, the same hold, and the same call count.

## Scenario C — response stored, killed before assembly

`save_provider_response` committed, then the child was `SIGKILL`ed. Status was still `running`, one response row existed, and there was no result row. The reservation was still `reserved` `0.0044304`.

The next process recovered the job, did not claim it, and reconciled the stored body. Provider calls stayed `1`. Response rows stayed `1`.

| | Amount |
| --- | ---: |
| Hold before reconcile | 0.0044304 reserved |
| Committed after reconcile | 0.01 |
| Uncertain / released | 0 / 0 |
| Available after reconcile | 0.99 |

The debit is the stored provider cost, not the reserve added to that cost. The note is `debited the provider usage cost`. Status `completed`. A second reconcile raises `outcome_unknown` and leaves the result body and the debit unchanged.

## Scenario D — no usable response after dispatch

An unclassified `TimeoutError` whose message contained a dummy key, a secret marker, and the page text was raised from the fake `complete()` after dispatch. No response row was stored.

| | Amount |
| --- | ---: |
| Committed | 0.0044304 |
| Uncertain / released / still reserved | 0 / 0 / 0 |
| Available | 0.9955696 |

Status `outcome_unknown`, error `provider_outcome_unconfirmed`. The pipeline had already committed the reserve (`provider omitted cost; debited the reserve`) before the worker marked the job uncertain, so the row stays `committed` rather than moving to `uncertain`. The cap effect is the same hold. A following worker claimed nothing and made no call. Captured logs did not contain the key, the secret marker, or the page text.

This is not the process-kill label. The kill path is the one that leaves state `uncertain`.

## Classified provider errors

These use the production client or a `ProviderError` raised after `mark_dispatched`. They are the paths a real timeout or connection failure take when the process stays alive.

| Case | Transport attempts | Job | Reservation | Another job-layer call |
| --- | ---: | --- | --- | --- |
| `ProviderError("connection")` | 1 | `failed` / `provider_error` | committed `0.0044304` | no |
| `TimeoutError` inside `OpenRouterModel`, `max_retries` 2 | 3 | `failed` / `provider_error` | committed `0.0044304` | no |
| `ProviderError("auth")` | 1 | `failed` / `provider_error` | committed `0` | no |
| Non-JSON body, then a valid repair body | 2 | `completed` | committed `0.01` + `0.02` = `0.03` | the repair is that second call |

The timeout sleeps were `1.0` then `2.0`. Connection failures are not retried inside the client. Timeouts are. Both still produce one ledger debit, because the retries happen inside a single `complete()` after one `reserve`. Logs for the connection, timeout, and auth cases did not contain the dummy key, the secret marker, or the page text.

`auth` after dispatch debits zero. The money is no longer a hold. `mark_dispatched` has already committed, so this release does not establish that the provider did no work. The same debit-zero rule is the existing budget rule for `auth`, `payment`, `bad_request`, and `structured_output_unavailable`.

A received non-JSON body is stored and then repaired. It does not stay `outcome_unknown`. The two response rows are both kept. The first row is not overwritten.

## Idempotency

On one dispatched job with a stored body:

- A second `run_once` from a clock past the lease does not claim it and does not call the provider.
- A second `recover` returns no actions.
- The same `request_id` raises `IntegrityError`. The first body remains.
- A different `request_id` inserts another row. The first body remains. Reconcile uses the newest row.
- A document hash other than the job's document id is rejected at insert.
- A stored hash changed to a different digest is rejected by reconcile. The job stays `outcome_unknown` and the `0.02` manual reservation stays `uncertain`.
- A generation id other than the stored id is rejected the same way.
- After the hash is restored, reconcile commits `0.01` and completes the job.
- A second reconcile and a second `complete_job` both fail. The result JSON and the debit stay as they were.

## What is verified

Crash after dispatch, crash after a stored response, pre-dispatch release, and the unclassified in-process exception were executed against the current store, worker, and ledger. No production semantic change was required for those paths to refuse a second job-layer call.

## What is not verified

- A kill during a live provider `complete()`, or any OpenRouter charge.
- `SIGTERM` during a provider read. The production handler does not abort that read.
- More than one serving process racing the same lease.
- Encryption at rest, or a budget shared by more than one SQLite file.

## Recommendation

Keep the crash rule. A dispatched job with an expired lease stays `outcome_unknown`, the reservation stays on the cap, and recovery does not call the provider. Reconcile only from a stored response whose generation id and document hash match. Do not add an automatic retry or an automatic release of `outcome_unknown`.

Do not change production recovery in this phase. Two measured behaviors are outside that crash rule and would be a separate change:

- The serving worker passes `max_retries` (default `2`) into `OpenRouterModel`. A timeout after `mark_dispatched` can send three HTTP attempts before the job fails. Connection loss is not retried there. Setting the serving worker's retry count to `0` would stop the extra attempts without changing research scripts that build their own client. This phase does not do that.
- A classified connection or timeout becomes `failed`, not `outcome_unknown`, and an `auth` classification debits zero after dispatch. The job is still not claimed again. Relabeling those failures, or refusing the zero debit once `provider_dispatched` is set, would change the shared budget rule. It needs its own review.

## Reproduce

```text
.venv/bin/pytest -o addopts= tests/test_provider_interruption_16_1.py --tb=short -q
.venv/bin/pytest -o addopts= --tb=line -q
```

The full suite for this phase was `273 passed, 1 warning` in 6.92s. The warning is the existing Starlette `TestClient` deprecation. Ten of those tests are the interruption cases above.
