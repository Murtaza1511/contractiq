# Execution recovery

The provider call is not exactly-once. The worker records dispatch before `complete()` returns. A crash after that record and before the result row commits cannot be told apart from a provider accept.

## States

| State | Meaning |
| --- | --- |
| `queued` | Stored. No reservation yet, or a pre-dispatch reservation was released |
| `reserved` | A budget row is `reserved`. The provider has not been marked dispatched |
| `running` | Dispatch has been recorded. A call may be in progress |
| `completed` | The result row is committed |
| `failed` | The outcome is known and unsuccessful. Examples: `invalid_pdf`, `needs_ocr`, `budget_exhausted`, `provider_error` |
| `outcome_unknown` | Dispatch was recorded and the result row was not committed |

A lease (`lease_owner`, `lease_expires_at`) stops a second worker from claiming the same queued job. The lease is extended when dispatch is recorded.

## What recovery does

`python -m contractiq.api.admin recover` and the start of each worker pass run the same function.

| Row when the lease is expired | Action |
| --- | --- |
| `provider_dispatched = 0` | Release `reserved` rows and set the job back to `queued` |
| `provider_dispatched = 1` and no result | Set `outcome_unknown`. Move leftover `reserved` rows to `uncertain`. Do not queue the job |

`uncertain` amounts still count against the cap. They do not become free budget. A negative provider cost never reduces a committed debit. The debit rules are `settle_reservation` in the extraction budget module.

The worker claims only `queued` jobs with `provider_dispatched = 0`. It does not claim `outcome_unknown` or `failed`.

## Operator reconcile

When a provider response was stored and the result was not:

```bash
python -m contractiq.api.admin reconcile --job-id JOB_ID
```

Reconcile loads that response, runs the local assembler, commits any `reserved` or `uncertain` rows from the stored token counts and provider cost, and moves the job to `completed`. It does not call a model. It refuses when the job is not `outcome_unknown` or when no response was stored.

If the error code is `provider_outcome_unconfirmed`, no response row exists. Leave the job uncertain. Inspect `generation_id` only when a response row is present. Do not submit the document again unless you accept a second provider call and a second reservation. The API will not do that for you.

## Known crash windows

| Window | Recorded state |
| --- | --- |
| Crash before claim | `queued`, no lease |
| Crash after claim, before reserve | `queued` with an expired lease, then requeued |
| Crash after reserve, before dispatch | Reservation released, job requeued |
| Crash after the dispatch commit | `outcome_unknown`, hold becomes `uncertain` if it was still `reserved` |
| Response stored, result insert did not commit | `outcome_unknown` with `response_not_finalized`. Reconcile can finish it |
| Result insert committed | `completed`. Recovery does nothing |

SQLite WAL and `BEGIN IMMEDIATE` serialize writers on one computer. Several worker processes may share that file. Multiple hosts, or a network filesystem, are outside this design. A busy lock that lasts longer than 5 seconds fails the attempt instead of skipping the budget check.
