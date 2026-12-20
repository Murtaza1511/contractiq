# Showcase demo plan

Status: historical S1 plan. The local workspace now exists. Current instructions are [DEMO_GUIDE.md](DEMO_GUIDE.md) and [SHOWCASE_DEMO_WALKTHROUGH.md](SHOWCASE_DEMO_WALKTHROUGH.md).

Phase S1. 20 December 2026. This plan describes one 3–5 minute demonstration. It does not implement it.

The current product can already perform the extraction path through HTTP. It cannot yet present that path as a polished visual demo. There is no frontend. Parsing happens in the worker, after upload. A live extraction needs OpenRouter. An offline mocked serving demo does not exist.

## Recommended demonstration

**Title:** From a fictional contract PDF to checked evidence.

**Length:** 4 minutes.

**Setting:** Local machine, loopback only, fictional contract, no customer files, no CUAD PDFs, no API keys on screen.

**Narrative:** A model can return fluent contract fields. ContractIQ stores the PDF, runs a durable job, and shows whether each quote actually occurs in the parsed text. A located quote is still not proof the value is correct. Development-set scores stay in the research record, not in the toy PDF.

### Shot list

| Time | Shot | What the viewer should see | Exists today? |
| --- | --- | --- | --- |
| 0:00 | Open ContractIQ | Product name, one-sentence purpose, local status | No UI. `/health` exists |
| 0:20 | Upload | Fictional PDF chosen and accepted | API upload exists. No upload screen |
| 0:40 | Ingestion | Filename, byte size, duplicate-safe document id | API returns this JSON |
| 0:55 | Parse | Page count or text-layer confirmation | Parser runs in the worker, not as its own screen |
| 1:10 | Start job | Extraction requested, status `queued` | API exists |
| 1:25 | Worker | Status moves `queued` → `running` → `completed` | Worker exists. Logs are terminal-only |
| 1:50 | Fields | The 13 structured fields with `present` or `absent` | Result JSON exists |
| 2:20 | Evidence | Quote text, page, existence, lexical support | Result JSON exists |
| 2:50 | Uncertainty | One `absent` field, one lexical `not_supported` or `value_not_in_evidence` issue, and `semantic_support: not_evaluated` | These states exist in the schema and in the earlier fictional run |
| 3:20 | Evaluation | Frozen 82-contract v2.1 numbers, sealed test set, rejected prompts | Docs and README exist. App does not show them |
| 3:45 | Takeaway | Quote checks, durable jobs, measured prompts, not a production claim | Narrative exists in current docs |

If a live provider call is too slow or unavailable, the recording should use a previously completed fictional extraction rather than invent a result. The Phase 17.0 script already used that pattern. A later showcase phase should make that replay a first-class local demo mode.

## Current demo path

The working path is the README process pair plus curl:

```bash
export CONTRACTIQ_SERVING_BUDGET_USD=1
export OPENROUTER_API_KEY=replace-me
.venv/bin/python -m contractiq.api.admin create-key --tenant local --label demo
.venv/bin/uvicorn contractiq.api.main:create_app --factory --host 127.0.0.1 --port 8000
.venv/bin/python -m contractiq.api.worker
```

Then upload, create an extraction, poll status, and read the result. `docs/DEMO_GUIDE.md` is the current walkthrough. It is a terminal demo.

The earlier fictional file `demo-agreement.pdf` lives in the authoritative demo directory outside this repository. This phase did not open or modify that directory. A showcase sample PDF should be a new fictional file created in a later phase, stored so a public clone can use it without redistributing CUAD.

## What already works

- Authenticated PDF upload and duplicate detection
- Separate extraction job creation
- Worker parse, provider call, schema validation, quote verification
- Result payload with field state, values, quotes, existence, lexical support, and issues
- Tenant isolation: another key receives 404
- Health and readiness
- Documented development-set evaluation numbers
- Explicit non-production limits

The earlier fictional run recorded 13 fields, exact quotes, two `value_not_in_evidence` issues, and `semantic_support` left `not_evaluated`. That is the right uncertainty beat for the video. Those numbers belong to that stored job, not to a new run.

## What is missing

1. A browser UI for upload, job status, fields, and evidence.
2. A one-command local start that does not require the reviewer to assemble three terminals from memory.
3. An in-repo fictional sample contract that is not a CUAD file.
4. A zero-cost offline or mocked worker mode. Tests already use `FakeModel`. The product worker does not.
5. A parse preview. Upload currently stores bytes. The demo should not claim the API parses on upload.
6. A screen that explains evaluation without implying the toy PDF produced the 82-contract F1.
7. Safe defaults for recordings: hide keys, hide `generation_id`, hide home-directory paths.
8. Docker was unavailable during this audit, so the Compose demo path was not re-verified today.

## Minimum changes for a smooth repeatable demo

These are later-phase changes. Phase S1 does not make them.

1. Add a small local UI served by the existing FastAPI app. Keep the API contract.
2. Add a showcase data directory separate from `data/serving` and from the authoritative demo tree.
3. Add a fictional sample PDF with a real text layer: parties, dates, governing law, and at least one absent field.
4. Add an offline demo mode that uses a recorded or stubbed completion and still runs parse, schema, and quote checks. Label it as a stub. Do not present stub output as a live model score.
5. Keep optional live extraction behind an environment key that never reaches the browser.
6. Add a short evaluation panel that quotes the frozen development-set table and states the limits.
7. Add a start script for macOS Apple Silicon: API, worker, UI, sample file.
8. Re-run the serving path on a fresh local directory before recording.

Do not change prompt v001, schema 1.0.0, the parser, or historical scores to make the demo look better.

## Two demo modes

### Zero-cost offline demo

Purpose: a reviewer can run the product with no API key and no provider spend.

Required later work: a clearly labeled stub or replay worker. The current worker exits with `OPENROUTER_API_KEY is required to run the worker`.

The offline demo may show ingestion, job state, stored fields, and quote checks. It must not claim a new model evaluation.

### Optional live extraction

Purpose: show that the same path can call OpenRouter.

Requirements: key only in the environment, serving budget set, fictional PDF, generation id hidden in the UI and recording. One short contract is enough. Do not run the 82-contract evaluation as part of the product demo.

## Recording rules

- Use only a fictional contract.
- Do not upload CUAD PDFs or client documents.
- Do not show `.env`, keys, or `generation_id`.
- Do not claim production readiness, legal advice, or regulatory compliance.
- If a job enters `outcome_unknown`, stop and explain that the call is not retried.
- Say that the one-page demo file is not the 82-contract benchmark.

## Why this demo

A hiring manager can see the actual problem: structured extraction plus evidence checking. The UI makes that visible. The research numbers show the system was measured. The rejected prompts show experimental discipline. The job and budget machinery show backend depth without turning the video into an AWS lecture.
