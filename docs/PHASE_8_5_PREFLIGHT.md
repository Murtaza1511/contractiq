# Phase 8.5 preflight

Checked on 2026-12-13 before any chat-completion call. The account credits endpoint was queried so the remaining balance could be verified. That request is not a model completion. Usage did not change during startup checks.

## Gate

| Check | Result |
| --- | --- |
| Prompt SHA-1 | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | `1.0.0` |
| Parser | pypdfium2 `5.15.2` |
| Aliases | `~openai/gpt-luna-latest`, `~openai/gpt-terra-latest` |
| Serving cap for this validation | `CONTRACTIQ_SERVING_BUDGET_USD=2` resolves to cap `2` |
| Account credits | total `23`, usage `7.49562727`, remaining `15.50437273` |
| Remaining credits cover the $2 cap | Yes |
| Hidden completion during startup | No. Usage was still `7.49562727` after health, readiness, and an empty worker pass |

If the credits response had failed, or remaining credit had been below the cap, the live run would have stopped here.

## Process checks

The API was started with uvicorn on `127.0.0.1:8765` and `CONTRACTIQ_DATA_DIR=data/phase85_process`. The worker was a separate process.

- `GET /health` returned `200` `{"status":"ok"}`.
- `GET /ready` returned `200` `{"status":"ready"}`. The serving database answered and the blob directory existed.
- `python -m contractiq.api.worker --once` on an empty queue exited 0 and wrote no log lines. It did not call `/chat/completions`.
- The same command with `OPENROUTER_API_KEY` empty exited 1 with `OPENROUTER_API_KEY is required to run the worker`, before a provider client was used.
- Worker and API logs from these checks did not contain `sk-or-`, `ciq_`, or `Bearer`.

## API key and tenant

On an isolated serving database, a key was created, a PDF was uploaded, a second tenant received `404` for that document, and the key was revoked. A later request with the revoked key returned `401` `revoked`. The plaintext key was not written to the database and is not recorded in this document.

## Ledger

The isolated ledger started at hold `0`.

- A Luna reservation for 100 input tokens and 10 reserved output tokens was `0.0000150` estimated and `0.0000300` reserved, which is the estimate times the safety multiplier `2`.
- Commit of provider cost `0.000001` debited `0.000001`. Estimated and provider cost stayed distinct.
- A negative provider cost of `-1` debited the reserve. The reported provider cost stayed negative. The hold did not decrease by 1.
- A reservation of `3` against cap `2` raised `BudgetExhausted` and inserted no row.

## Recovery, before any paid call

These drills used local rows and no model client. Each scenario had its own job.

| Case | Interruption | After `recover` | Another claim |
| --- | --- | --- | --- |
| A. Before reservation | Lease expired while `queued` | `queued`, lease cleared, nothing held | Eligible again |
| B. Reserved, not dispatched | Lease expired in `reserved` | `queued`, reservation `released`, hold `0` | Eligible again |
| C. Dispatched, no response stored | Lease expired in `running` | `outcome_unknown` / `provider_outcome_unconfirmed`, reservation `uncertain`, hold `0.02` | Not claimed |
| D. Response stored, result not written | Lease expired after a stored response | `outcome_unknown` / `response_not_finalized` | Not claimed |

## Budget for the planned live subset

Four smallest development PDFs, both aliases, safety multiplier 2, output reserve 4096. Local token estimates, not provider calls:

| Contract | Bytes | Luna reserve | Terra reserve |
| --- | ---: | ---: | ---: |
| `lucidinc 04 15 2011 ex 10 9 distributor agreement` | 37875 | 0.0054398 | 0.054398 |
| `netzeeinc 11 14 2002 ex 10 3 maintenance agreement` | 41044 | 0.0046710 | 0.046710 |
| `womensgolfunlimitedinc 03 29 2000 ex 10 13 endorsement agreement intellectual property rights confidentiality and non use obligations agreement` | 42912 | 0.0049092 | 0.049092 |
| `canopetroleum inc 12 13 2007 ex 10 1 sponsorship agreement` | 44728 | 0.0050162 | 0.050162 |

Sum of the eight reserves: `0.2203982`, under the `2` cap and under remaining credit `15.50437273`.

Preflight passed. Live completions were not started by this document. The run that followed is in `docs/PHASE_8_5_LIVE_VALIDATION.md`.
