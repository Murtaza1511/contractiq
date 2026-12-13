Generation identifiers in this copy are placeholders. The operational identifiers are stored outside this repository.

# Phase 8.5 recovery drills

Scenarios A through D used local rows and `ServingStore.recover`. No model client was constructed for those rows. Scenario E reused a provider response that the live run had already stored. It did not send another completion.

The live worker was restarted once against the drill database, whose only remaining jobs were `failed` or `outcome_unknown`. That process exited 0, left the provider-response count unchanged, and did not claim a job. Account usage moved during that same window by `0.007463`, which is the last live job's cost posting after the lag described in `docs/PHASE_8_5_LIVE_VALIDATION.md`. The drill database gained no response row.

## A. Crash before reservation

Mock. One job was claimed and the lease expired before `try_reserve`.

| | |
| --- | --- |
| Initial state | `queued`, lease held, `provider_dispatched` false, hold `0` |
| Interruption | Lease expiry |
| Recovery | `recover` cleared the lease and left the job `queued` |
| Reservation | Nothing to release |
| Another provider call | No |

## B. Crash after reservation, before dispatch

Mock. The same job was claimed, then reserved, and the lease expired with `provider_dispatched` false.

| | |
| --- | --- |
| Initial state | `reserved`, reservation `0.02`, hold `0.02` |
| Interruption | Lease expiry before `mark_dispatched` |
| Recovery | Job returned to `queued`. Reservation state `released`. Hold `0` |
| Another provider call | No |

## C. Crash after dispatch, before a stored response

Mock. Dispatch was committed and no `provider_responses` row was written. The lease then expired.

| | |
| --- | --- |
| Initial state | `running`, `provider_dispatched` true, reservation `0.02` |
| Interruption | Lease expiry with no stored response |
| Recovery | `outcome_unknown`, error `provider_outcome_unconfirmed`, reservation `uncertain`, hold stayed `0.02` |
| Restart | `claim_next` returned nothing. A later real worker process also left this row unclaimed |
| Another provider call | No |

## D. Crash after the response is stored, before assembly finishes

Mock. A synthetic response was saved, then the lease expired before `complete_job`.

| | |
| --- | --- |
| Initial state | `running`, response stored, result row absent |
| Interruption | Lease expiry |
| Recovery | `outcome_unknown`, error `response_not_finalized` |
| Another provider call | No |

## E. Reconcile a stored live generation

The live database was copied. A new job on the copy was moved to `outcome_unknown` / `response_not_finalized` with the stored body and generation id from live job `f029d32cc228448b97f6b7379b7f5d63`: `gen-phase85-01`, routed model `openai/gpt-6-luna`, provider cost `0.001256425`.

`reconcile_job` ran with the document parser and the local assembler. It was not given a model client.

| | |
| --- | --- |
| Initial state | `outcome_unknown`, reservation `uncertain`, response present |
| Recovery | Local assemble, then commit |
| Final state | `completed`. Reservation `committed`. Debit `0.001256425`. Prompt SHA-1 and schema unchanged |
| Credits across the reconcile call | Usage stayed `7.52504372` |
| Live database | Still 8 jobs. The source job stayed `completed` |
| Another provider call | No |

## What was live and what was mock

| Behavior | How it was tested |
| --- | --- |
| Health, readiness, upload, tenant `404`, revoked key `401` | Live API process for health and readiness. Key, tenant, and revocation checks on the API stack before any completion |
| Eight completions, routed model ids, generation ids, token counts, provider costs | Live worker against OpenRouter |
| Credits total matching the eight costs | Live, after a short billing lag |
| A–D lease recovery | Mock rows |
| Worker restart refusing to reclaim `outcome_unknown` | Live worker process, drill database, no new completion |
| Reconcile of a real generation id | Local call on a copy of a live response. Credits unchanged during the call |
| Kill of a process inside `complete()` on a paid request | Not done |
