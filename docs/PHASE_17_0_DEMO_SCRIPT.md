# Phase 17.0 — Six-minute demo script

Status: historical. This script uses the earlier external demo directory, `demo-agreement.pdf`, and port 8000. The current local demo is [DEMO_GUIDE.md](DEMO_GUIDE.md).

Local only. API on `127.0.0.1:8000`. Data directory `contractiq-demo-14-2`. Use `.demo-a.key` as `CONTRACTIQ_DEMO_KEY`. Do not print the key, the generation id, or field values. Cover the generation id if the result JSON is on screen.

This recording uses the extraction that is already `completed`. It does not submit another one.

```bash
export CONTRACTIQ_DEMO_KEY="$(cat <external-demo-directory>/.demo-a.key)"
DOC=b62a242c932109ffe47a368baa357b3d227a0992d224b60f510058b31d9a694f
JOB=2554a8eb8dc348b197eb6074ba329456
```

## 0:00 — Problem

Contracts bury a few facts in a long PDF. A model can return fluent JSON whose quote is not in the file. ContractIQ stores the PDF, asks for a schema-shaped result, and checks each quote against the parsed text.

Say that the one-page file in this demo is not the 82-contract benchmark.

## 0:40 — Architecture

Open `docs/diagrams/serving_architecture.mmd` and `docs/diagrams/extraction_pipeline.mmd`.

- The API stores the PDF and the job. Creating a job does not call the model.
- The worker parses with pypdfium2, calls the provider, validates the schema, and checks quotes.
- Gold labels are not on that path. Evaluation is a separate program over a frozen development split.

## 1:20 — What is already stored

Show the file and the read that proves it is the stored document. This was verified: 1710 bytes, name `demo-agreement.pdf`.

```bash
curl -sS -D - -o /tmp/ciq-doc.json \
  -H "X-API-Key: $CONTRACTIQ_DEMO_KEY" \
  "http://127.0.0.1:8000/api/v1/documents/$DOC"
```

Point at `200`, the filename, and the byte size. Do not open the PDF text on screen if the recording will be public. The file is a local demo agreement, not a client contract.

## 2:00 — Job status

```bash
curl -sS -H "X-API-Key: $CONTRACTIQ_DEMO_KEY" \
  "http://127.0.0.1:8000/api/v1/extractions/$JOB"
```

Verified: `200`, `status` `completed`, requested model `~openai/gpt-luna-latest`, no error code.

Say the request that created this job is `POST /api/v1/documents/{document_id}/extractions` and returns `202` while the job is `queued`. Do not send that POST. The worker would call the provider.

## 2:40 — Result and evidence

```bash
curl -sS -H "X-API-Key: $CONTRACTIQ_DEMO_KEY" \
  "http://127.0.0.1:8000/api/v1/extractions/$JOB/result"
```

Crop `generation_id` before the window is recorded. Then show only the labels:

- 13 fields: 11 `present`, 2 `absent`.
- 12 evidence rows, every `existence` value `exact`.
- Lexical support: 7 `supported`, 2 `not_supported`, 3 `not_applicable`.
- Every `semantic_support` value is `not_evaluated`.
- 2 issues, both `value_not_in_evidence`.

Say that an exact quote match is not proof the value is correct. The two issues are the implementation saying the value was not found in the evidence.

Prompt SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113`, schema `1.0.0`, parser `pypdfium2` `5.15.2`. This job's `actual_model` is `openai/gpt-6-luna`. That is the route observed for the alias on this call, not a model choice.

## 3:40 — Tenant boundary

Run the same status URL with `.demo-b.key`. Verified: `404`. The second key is a different tenant. Do not show either key.

## 4:10 — Operational safeguards

Show `GET /health` and `GET /ready`. Both returned 200 in the preflight.

If a terminal is available, show the latest local health JSON: database `ok`, worker `responsive`, and the published backup `ok`. Do not show `cutover.env`.

One sentence on budget: the worker reserved before the call and the result row stores the debit. The serving cap is not the research cap. Do not read the cap or the debit aloud if the window is shared.

One sentence on `outcome_unknown`: a dispatched call that does not finish stays held and is not retried by submitting the document again.

## 5:10 — Evaluation

Open the development table in `README.md`. Read the v2.1 micro-F1 row: Luna `0.696875`, Terra `0.6965572457966372`. They are close. The gap does not choose a model. They are 82-contract development scores, not this PDF, and not the sealed official test set.

Unique quote grounding on that split was `0.8350125944584383` for Luna and `0.8776595744680851` for Terra. Unique means the quote string occurs once. It does not mean the value is correct.

## 5:40 — Limits

Not a production system. One host, SQLite, no OCR, glyph recovery off, `semantic_support` not evaluated. Party v002 and Date v003 were rejected. The LaunchAgent for health is not loaded.

Stop at 6:00. Do not upload a CUAD file and do not start a second extraction to fill time.
