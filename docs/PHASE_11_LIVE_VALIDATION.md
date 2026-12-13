Generation identifiers in this copy are placeholders. The operational identifiers are stored outside this repository.

# Phase 11 live container validation

Date: 13 December 2026. Two completions were submitted through the Compose API and worker. This is not a production model selection. `~openai/gpt-luna-latest` was the only alias sent. Terra was not called.

## Preflight, before any completion

| Check | Result |
| --- | --- |
| `CONTRACTIQ_SERVING_BUDGET_USD` inside the API | `1` |
| `CONTRACTIQ_TENANT_MAX_DAILY_JOBS` | `200` |
| Prompt SHA-1 inside the API | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Requested alias | `~openai/gpt-luna-latest` |
| API volume | `contractiq_contractiq-data` at `/var/lib/contractiq` |
| Worker volume | the same volume |
| OpenRouter credits | total `23`, usage `7.53250672`, remaining `15.46749328` |
| Spend cap | the configured serving budget, USD 1.00 |

Both files are in `data/manifests/dev_split.json` under `dev`. They are the unsealed development PDFs already used in Phase 8.5.

| Development contract | Bytes | SHA-256 |
| --- | --- | --- |
| `lucidinc 04 15 2011 ex 10 9 distributor agreement` | 37875 | `810079a0c81dd298527b7cce01325e460f867d7a7684e2b14c54aafba340c847` |
| `netzeeinc 11 14 2002 ex 10 3 maintenance agreement` | 41044 | `eaf48d5a5ce3284e47cfe34351dd39a6ed874cc4ada28a859e9413440ea63a0f` |

The worker was recreated with the provider key only in gitignored `docker/staging.worker.env`. A second credits read, after that recreate and before either upload, was still `7.53250672`. Worker logs contained no `sk-or-` and no `%PDF`.

Uploads and job creation used `https://contractiq.localhost:8443` and the local Caddy CA. The pipeline module was not called. Status polls used `GET /api/v1/extractions/{id}`. The result route was not called.

## Jobs

Both returned `201` on upload and `202` with status `queued`. Both finished `completed`.

| | Lucid | Netzee |
| --- | --- | --- |
| Job id | `93a390837bd04dfaa6cb9507ba643aea` | `173d7f52452746929f1058e11b35c3dc` |
| Document id | `810079a0c81dd298527b7cce01325e460f867d7a7684e2b14c54aafba340c847` | `eaf48d5a5ce3284e47cfe34351dd39a6ed874cc4ada28a859e9413440ea63a0f` |
| Requested alias | `~openai/gpt-luna-latest` | `~openai/gpt-luna-latest` |
| Routed model | `openai/gpt-6-luna` | `openai/gpt-6-luna` |
| Generation id | `gen-phase11-01` | `gen-phase11-02` |
| Input tokens | 4276 | 2454 |
| Output tokens | 1576 | 1303 |
| Estimated USD | 0.0027199 | 0.0023355 |
| Reserved USD | 0.0054398 | 0.0046710 |
| Provider USD | 0.001322425 | 0.000958175 |
| Debited USD | 0.001322425 | 0.000958175 |
| Reservation state | `committed` | `committed` |
| Prompt SHA-1 | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | `1.0.0` | `1.0.0` |
| Final status | `completed` | `completed` |

Total provider cost and total debit: USD `0.0022806`. Combined reservations were USD `0.0101108`, under the USD 1.00 cap.

## Credit reconciliation

After both jobs, OpenRouter usage was `7.53478732`. The delta from `7.53250672` is `0.00228060`, which matches the sum of `debited_usd`. The first read immediately after completion was still the old usage; the matching total appeared on the next read. No further completion was sent while waiting.

The routed name `openai/gpt-6-luna` is the provider's alias target for this call. It is not a production model choice. Terra was not compared.

## Cleanup

`docker/staging.worker.env` was set back to `OPENROUTER_API_KEY=replace-me` and the worker was recreated. The temporary tenant key file was removed. The API and worker were stopped before the backup restore in `docs/PHASE_11_BACKUP_VALIDATION.md`.
