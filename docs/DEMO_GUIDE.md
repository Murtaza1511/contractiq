# Demo guide

Six minutes, local machine, no public URL. Use a one-page PDF you wrote yourself. Do not upload a CUAD file, a client contract, or any PDF you would not put on a slide. Do not show `.env`, an API key, or a provider generation id. If a result pane shows one, cover it.

A stub file that is only `%PDF` fails parsing. The demo PDF needs a real text layer: a title, two party names, one date, and one governing-law sentence is enough. That toy file is not the 82-contract benchmark. Say so out loud.

Budget: set `CONTRACTIQ_SERVING_BUDGET_USD` to a small positive number such as `1` before starting the worker. A missing budget is a failed start, not a demo surprise.

## 0:00 — Problem

Contracts hide a few facts in a long PDF. A model can return fluent JSON that cites a sentence the file does not contain. ContractIQ checks the quote against the parsed text and scores that behavior on a frozen development split. It does not score the official CUAD test set.

## 0:40 — Architecture

Open `docs/diagrams/serving_architecture.mmd` and `docs/diagrams/extraction_pipeline.mmd`.

Say three sentences:

- The API stores the PDF and a job. It does not call the model.
- The worker parses with pypdfium2, calls the provider, validates the schema, and runs `verify_quote`.
- Gold labels are not imported by that path. Evaluation is a separate program.

## 1:40 — Submit

With the API and worker running as in the README:

```bash
curl -sS -H "X-API-Key: $CONTRACTIQ_DEMO_KEY" \
  -F "file=@./demo-agreement.pdf" \
  http://127.0.0.1:8000/api/v1/documents
```

Use the loopback HTTPS URL from `docs/TLS_AND_REVERSE_PROXY.md` if the Docker stack is up instead of a process on port 8000. Port 8000 is not published by Compose.

Point at `201`, the document id, and `duplicate: false`. Upload the same file again and point at `200` and `duplicate: true`.

## 2:20 — Worker

```bash
curl -sS -H "X-API-Key: $CONTRACTIQ_DEMO_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"~openai/gpt-luna-latest"}' \
  http://127.0.0.1:8000/api/v1/documents/DOCUMENT_ID/extractions
```

The response is `202` and `queued`. Switch to the worker log. A healthy line has a job id and a stage. It should not contain the key or the PDF bytes.

Poll `GET /api/v1/extractions/EXTRACTION_ID` until `status` is `completed` or `failed`. If it is `outcome_unknown`, stop. Do not submit the document again. Explain that the reservation stays.

## 3:20 — Result and evidence

Open the result route only if the status is `completed`. Show one field's `state` and whether the quote was found once. Say that a unique quote is not proof the value is correct. `semantic_support` stays `not_evaluated`.

If the demo key has no credit, skip the live call. Show the 82-contract table in the README instead. Do not pretend the toy PDF produced those F1 numbers.

## 4:10 — Budget

Show the configured serving budget in the worker log, not a secret. Say the job reserved an estimate before the call and debited the provider cost after. Missing provider cost debits the reserve. The research `$15` cap is a different budget.

## 4:40 — Job lifecycle

Open `docs/diagrams/durable_job_lifecycle.mmd`. Walk `queued`, `reserved`, `running`, `completed`. Then point at `outcome_unknown` and say it is not retried.

## 5:20 — Research numbers

Read the 82-contract v2.1 row: Luna micro-F1 `0.696875`, Terra `0.6965572457966372`. Say they are development-set scores, close, and not a winner. Mention Party v002: grounding went up, Parties F1 collapsed, prompt rejected. One sentence on the 10-contract pilot: different sample, higher F1, not the baseline.

## 6:00 — Limits

Not production-ready. Single-host SQLite. Encryption at rest unverified. OCR not implemented. Official test set sealed. Source code is under the MIT License in the root `LICENSE` file. CUAD and third-party dependencies keep their own licenses.

## Screenshots to capture

Take these yourself. Do not invent them.

1. README architecture diagram.
2. `POST /documents` response with `duplicate: false`, keys cropped.
3. The same upload with `duplicate: true`.
4. `202` extraction response showing `queued`.
5. Worker log with job id and stage, no key and no generation id.
6. Status payload at `completed` or, if you stage it, `outcome_unknown`.
7. One result field showing quote existence, not a real customer's contract.
8. The 82-contract score table.
9. `docs/PRODUCTION_READINESS.md` opened at "Not implemented."

Crop the terminal prompt if it shows a home directory you do not want public.
