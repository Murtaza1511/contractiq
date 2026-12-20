# Phase 14.2 demo execution

Date: 13 December 2026. No provider call was made. Nothing was committed or pushed. Project `.env`, prompts, schema, evaluator, and historical experiments were not changed.

The demo directory is outside the repository:

`<external-demo-directory>`

`CONTRACTIQ_DATA_DIR` for this run is that directory. The project `data/` tree was not used. `data/serving` is still absent.

## Fictional PDF

`demo-agreement.pdf` in that directory. 1,710 bytes, one page, a real text layer. pypdfium2 read 822 alphanumeric characters. The page says it is fictional demonstration data. The parties are Northwind Lantern Cooperative and Harbor and Pine Supplies LLC. Dates, governing law, renewal, termination, liability, and audit rights on the page are invented. It is not a CUAD file.

## What was tested

The API is running at `http://127.0.0.1:8000` with `CONTRACTIQ_SERVING_BUDGET_USD=1` and `OPENROUTER_API_KEY=replace-me`. That placeholder is only in the API process. The API does not call the provider.

Serving directory mode `0700`. Blob directory mode `0700`. `serving.sqlite` and `documents.sqlite` mode `0600`. Both are owned by this user. The API and the empty-queue worker used this same directory.

| Check | Result |
| --- | --- |
| `GET /health` | 200 `{"status":"ok"}` |
| `GET /ready` | 200 `{"status":"ready"}` |
| Upload with no key | 401 `unauthorized` |
| Upload with an unknown key | 401 `unauthorized` |
| Upload of `notes.txt` | 400 `invalid_pdf` |
| First PDF upload | 201 `duplicate: false`, 1,710 bytes |
| Same bytes again | 200 `duplicate: true`, same document id |
| Other tenant reads the document | 404 `not_found` |
| Owner reads the document | 200, response has no blob path |
| `python -m contractiq.api.worker --once` before any job | Exit 0, log contains `serving_budget_usd=1`, no live key |
| `POST /extractions` with `~openai/gpt-luna-latest` | 202 `queued` |
| `GET /extractions/{id}` | 200 `queued` |
| `GET /extractions/{id}/result` | 409 `result_not_ready` |

Document id: `b62a242c932109ffe47a368baa357b3d227a0992d224b60f510058b31d9a694f`

Extraction id: `2554a8eb8dc348b197eb6074ba329456`

Demo keys are in mode `0600` files in the demo directory (`.demo-a.key` and `.demo-b.key`). They are not copied here.

`python -m contractiq.ops.permissions prepare` was run before the API and again after the API created the databases. The second run is what makes the sqlite files private enough for the worker.

## What was not tested

The worker is not running. The job is still `queued`. These items do not exist yet, and this note does not invent them:

- A completed extraction
- Structured field values
- Evidence spans
- A budget reservation row
- A provider cost or a ledger debit

Encryption at rest was not enabled. `docs/ENCRYPTION_AT_REST.md` still records FileVault as off. Directory modes on the demo tree are not disk encryption.

## Live extraction command

This spends provider money. One queued job will be claimed. The local estimate, using `ceil(characters / 3)`, prompt v001, the fictional page, and a 4,096-token output reserve, is `$0.0022452`. The worker reserves twice that, `$0.0044904`, before the call, then debits the provider's reported cost. If the provider omits a cost, it debits the reserve. One schema repair would be a second call. The process cap is `$1`. A crash after dispatch leaves the job `outcome_unknown` and keeps the reservation. Do not submit the document again in that case.

Start the worker in a shell that already has the real `OPENROUTER_API_KEY`. Do not set that variable to `replace-me`. Do not print the key.

```bash
cd <repo>
export CONTRACTIQ_DATA_DIR=<external-demo-directory>
export CONTRACTIQ_SERVING_BUDGET_USD=1
export CONTRACTIQ_DEMO_KEY="$(cat <external-demo-directory>/.demo-a.key)"
python -m contractiq.api.worker
```

Poll without echoing the key:

```bash
curl -sS -H "X-API-Key: $CONTRACTIQ_DEMO_KEY" \
  http://127.0.0.1:8000/api/v1/extractions/2554a8eb8dc348b197eb6074ba329456
```

Open the result only after `status` is `completed`:

```bash
curl -sS -H "X-API-Key: $CONTRACTIQ_DEMO_KEY" \
  http://127.0.0.1:8000/api/v1/extractions/2554a8eb8dc348b197eb6074ba329456/result
```

## Capture checklist

Record only what those responses and the worker log actually show.

- Upload: the 201 body with `duplicate: false`, key cropped.
- Job: the poll body while it moves, and the final `completed` or `failed` or `outcome_unknown`.
- Result: one field `state` and `value` from the result route. Skip this frame if the job did not complete.
- Evidence: that field's quote existence and `semantic_support`. It should stay `not_evaluated`.
- Budget: the worker line `serving_budget_usd=1`, then the result's estimated cost, provider cost, and debited cost after completion. Those three numbers are absent until the worker finishes.

The API process on port 8000 is still running for this queued job. Stop it when the demo is over.
