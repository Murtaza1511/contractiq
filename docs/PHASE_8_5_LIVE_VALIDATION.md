Generation identifiers in this copy are placeholders. The operational identifiers are stored outside this repository.

# Phase 8.5 live serving validation

The preflight gate in `docs/PHASE_8_5_PREFLIGHT.md` passed before the first chat completion. This run used the serving API and `python -m contractiq.api.worker --once`. It did not call the extraction pipeline as a library, and it did not open the sealed CUAD test set.

## Selection

The frozen development split is the 82 entries in `data/manifests/dev_split.json` under `dev`. Each `csv_filename` was matched, case-insensitively, to a PDF in `data/raw/cuad/dev_pdfs`. All 82 files were present. The four smallest by byte size, then by contract id, were used. The split file was not rewritten.

| Contract | Bytes | Serving document id |
| --- | ---: | --- |
| lucidinc 04 15 2011 ex 10 9 distributor agreement | 37875 | `810079a0c81dd298527b7cce01325e460f867d7a7684e2b14c54aafba340c847` |
| netzeeinc 11 14 2002 ex 10 3 maintenance agreement | 41044 | `eaf48d5a5ce3284e47cfe34351dd39a6ed874cc4ada28a859e9413440ea63a0f` |
| womensgolfunlimitedinc 03 29 2000 ex 10 13 endorsement agreement intellectual property rights confidentiality and non use obligations agreement | 42912 | `ba24e5fa635df31e12f60398486926bcf688ce3113b9251990f6829da4585770` |
| canopetroleum inc 12 13 2007 ex 10 1 sponsorship agreement | 44728 | `ec7be398e5efd80f205a3b511a8b269bcc83d552f37822348b590eb09e4d861b` |

The serving database was a new directory, `data/phase85_live`, with `CONTRACTIQ_SERVING_BUDGET_USD=2`. Tenant id for every live job: `phase85`. A second tenant received `404` for the first document and for the first extraction result.

## Jobs

Eight jobs, one provider response each. No schema-repair call occurred. Prompt SHA-1 on every result is `d4383e7256986c65d8e7a6ab9e2406ee1755b113`. Schema is `1.0.0`. Parser on the stored results is pypdfium2 `5.15.2`. Final state of every job is `completed`. `GET /extractions/{id}` and `GET /extractions/{id}/result` returned `200`. Creation returned `202`.

`~openai/gpt-luna-latest` routed to `openai/gpt-6-luna`. `~openai/gpt-terra-latest` routed to `openai/gpt-6.1-terra`. Those are the provider's current targets for the aliases. This run does not select a production model.

| Job | Document | Alias | Routed model | Generation id |
| --- | --- | --- | --- | --- |
| `f029d32cc228448b97f6b7379b7f5d63` | lucidinc distributor | `~openai/gpt-luna-latest` | `openai/gpt-6-luna` | `gen-phase85-01` |
| `0897e19f684f493f8f5704ffb49ab571` | lucidinc distributor | `~openai/gpt-terra-latest` | `openai/gpt-6.1-terra` | `gen-phase85-02` |
| `54772170c0864d26b474daca9422316e` | netzeeinc maintenance | `~openai/gpt-luna-latest` | `openai/gpt-6-luna` | `gen-phase85-03` |
| `930079fa06844f0a878774830330f11f` | netzeeinc maintenance | `~openai/gpt-terra-latest` | `openai/gpt-6.1-terra` | `gen-phase85-04` |
| `6268f67d1a1b494d94b8b5e9018ffb70` | womensgolfunlimitedinc endorsement | `~openai/gpt-luna-latest` | `openai/gpt-6-luna` | `gen-phase85-05` |
| `d21507d356c74edc891d8a66d6f7fb99` | womensgolfunlimitedinc endorsement | `~openai/gpt-terra-latest` | `openai/gpt-6.1-terra` | `gen-phase85-06` |
| `27de66fc5e0747288a87e65db0f4e475` | canopetroleum sponsorship | `~openai/gpt-luna-latest` | `openai/gpt-6-luna` | `gen-phase85-07` |
| `9efd05cacda94835b86863dab5609539` | canopetroleum sponsorship | `~openai/gpt-terra-latest` | `openai/gpt-6.1-terra` | `gen-phase85-08` |

Times are UTC. Cost figures are USD. Estimated cost is the local price snapshot. Reserved cost is that estimate times the safety multiplier `2`. Provider cost is the `usage.cost` value on the completion. The ledger debited that amount. It was not recomputed from token prices.

| Job | Started | Finished | Input tokens | Output tokens | Estimated | Reserved | Provider cost | Debited |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `f029d32cc228448b97f6b7379b7f5d63` | 2026-12-13T04:09:32.498825+00:00 | 2026-12-13T04:09:40.417488+00:00 | 4276 | 1444 | 0.0027199 | 0.0054398 | 0.001256425 | 0.001256425 |
| `0897e19f684f493f8f5704ffb49ab571` | 2026-12-13T04:10:27.327953+00:00 | 2026-12-13T04:10:37.355271+00:00 | 4276 | 779 | 0.027199 | 0.054398 | 0.00923925 | 0.00923925 |
| `54772170c0864d26b474daca9422316e` | 2026-12-13T04:10:37.565100+00:00 | 2026-12-13T04:10:45.686822+00:00 | 2454 | 1487 | 0.0023355 | 0.0046710 | 0.001050175 | 0.001050175 |
| `930079fa06844f0a878774830330f11f` | 2026-12-13T04:10:45.951720+00:00 | 2026-12-13T04:10:58.090332+00:00 | 2454 | 856 | 0.023355 | 0.046710 | 0.00734675 | 0.00734675 |
| `6268f67d1a1b494d94b8b5e9018ffb70` | 2026-12-13T04:10:58.439437+00:00 | 2026-12-13T04:11:03.496509+00:00 | 3637 | 869 | 0.0024546 | 0.0049092 | 0.00088905 | 0.00088905 |
| `d21507d356c74edc891d8a66d6f7fb99` | 2026-12-13T04:11:03.791220+00:00 | 2026-12-13T04:11:14.336783+00:00 | 3637 | 835 | 0.024546 | 0.049092 | 0.0087205 | 0.0087205 |
| `27de66fc5e0747288a87e65db0f4e475` | 2026-12-13T04:11:14.699009+00:00 | 2026-12-13T04:11:20.384917+00:00 | 3123 | 1048 | 0.0025081 | 0.0050162 | 0.0009143 | 0.0009143 |
| `9efd05cacda94835b86863dab5609539` | 2026-12-13T04:11:20.613170+00:00 | 2026-12-13T04:11:29.754863+00:00 | 3123 | 712 | 0.025081 | 0.050162 | 0.007463 | 0.007463 |

## Budget

| Quantity | USD |
| --- | ---: |
| Cap | 2.00 |
| Sum of reservations | 0.2203982 |
| Sum of provider costs and debits | 0.036879450 |
| Ledger holds after the eight commits | 0.036879450 |

Every reservation ended `committed`. Debit equals the completion's provider cost on every row. An idle `worker --once` after the eight jobs added no provider response.

Account credits before any completion: usage `7.49562727`, remaining `15.50437273`. After the provider's billing records had caught up: usage `7.53250672`. The difference is `0.03687945`, the same total as the ledger.

The aggregate was behind the completions for a short interval. One read showed usage `7.51540892` (the first five jobs). The next stable read showed `7.52504372` (the first seven). `GET /generation` for `gen-phase85-08` returned HTTP 404 during that interval. A later read of the same generation returned `total_cost` `0.007463`, matching the completion, and the credits total matched all eight jobs. The other seven generation records matched their completion costs on the first lookup. No cost was invented from token counts, and the missing generation was not retried as a new completion.

## Isolation and logs

Worker logs for the eight jobs did not contain `sk-or-`, `ciq_`, `Bearer`, or a distinctive token taken from the first parsed contract. A second tenant could not read the uploaded document or the first result.

Historical prompt, schema, evaluator, and prediction artifacts were not modified. The hash check after the run still matched all 41 recorded digests.
