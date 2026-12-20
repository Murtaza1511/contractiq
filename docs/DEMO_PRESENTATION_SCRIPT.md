# Demo presentation script

Status: historical. This script follows the earlier API demo on port 8000 and the external file `demo-agreement.pdf`. The current demonstration is [DEMO_GUIDE.md](DEMO_GUIDE.md) and [SHOWCASE_DEMO_WALKTHROUGH.md](SHOWCASE_DEMO_WALKTHROUGH.md). The current sample is `demo/fixtures/lumen_harbor_services_agreement.pdf`.

About six minutes. Local machine. No public URL.

Source of truth: `docs/DEMO_GUIDE.md`. This script turns that guide into presenter actions. It does not add a feature.

Use a one-page PDF you wrote yourself: a title, two party names, one date, and one governing-law sentence. A file that is only `%PDF` fails parsing. Do not upload a CUAD file, a client contract, or any PDF you would not put on a slide. Do not show `.env`, an API key, or a provider generation id. If a pane shows one, cover it.

The toy PDF is not the 82-contract benchmark. Say that out loud when the result appears.

Before the clock starts:

```bash
export CONTRACTIQ_SERVING_BUDGET_USD=1
umask 077
python -m contractiq.ops.permissions prepare
python -m contractiq.api.admin create-key --tenant local --label demo
```

Crop the printed key. Put it in `CONTRACTIQ_DEMO_KEY` off camera. `replace-me` is not a provider credential. A real `OPENROUTER_API_KEY` stays in the environment and off the screen.

`data/serving` does not exist until the first local run. The worker refuses a serving database that other users can read. Create the tree with `umask 077`, start the API, then run `python -m contractiq.ops.permissions prepare` again if the worker says a sqlite file is accessible to other users.

Start two processes:

```bash
uvicorn contractiq.api.main:create_app --factory --host 127.0.0.1 --port 8000
python -m contractiq.api.worker
```

The worker log should contain `serving_budget_configured` and `serving_budget_usd=1`. If the budget variable is unset, the worker exits. That is a failed start, not a demo surprise. The research caps do not fill this variable.

If the Docker stack is up instead, use the loopback HTTPS URL in `docs/TLS_AND_REVERSE_PROXY.md`. Port 8000 is not published by Compose.

If the provider account has no credit, skip the live extraction. Show the 82-contract table in the README. Do not pretend the toy PDF produced those F1 numbers.

## 1. Introduction and project problem — 0:00

**Do.** Leave the terminal on the README title, or speak over a blank slide. Do not open `.env`.

**On screen.** The first paragraph of `README.md`: extraction plus a quote check. The line that says this is not a production system.

**Point.** A fluent JSON answer can cite a sentence the file does not contain. ContractIQ checks the quote against the parsed text.

**Say.** Contracts hide a few facts in a long PDF. ContractIQ extracts a fixed field list and checks that each quoted passage occurs in the parsed document. It is not a chatbot, and it is not a production system. The official CUAD test set is sealed and has no score here.

## 2. PDF ingestion and validation — 1:40

**Do.** Submit the synthetic PDF, then submit the same file again.

```bash
curl -sS -H "X-API-Key: $CONTRACTIQ_DEMO_KEY" \
  -F "file=@./demo-agreement.pdf" \
  http://127.0.0.1:8000/api/v1/documents
```

**On screen.** First response: `201`, a document id, `duplicate: false`. Second response: `200`, the same document id, `duplicate: true`. Crop the key and the shell prompt if it shows a home directory.

**Point.** The API stores bytes by SHA-256. It does not call the model. A second upload by the same tenant is the same document.

**Say.** This is demonstrated behavior. The blob name is the hash of the file. I am not showing a CUAD contract.

This section is the live product path. The Phase 1 storage sketch in `docs/SYSTEM_ARCHITECTURE.md` is a design note. Where it disagrees with the README, the README wins.

## 3. Document extraction — 2:20

**Do.** Create an extraction for the document id. Then switch to the worker log.

```bash
curl -sS -H "X-API-Key: $CONTRACTIQ_DEMO_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"~openai/gpt-luna-latest"}' \
  http://127.0.0.1:8000/api/v1/documents/DOCUMENT_ID/extractions
```

**On screen.** `202` and `queued`. The worker log shows a job id and a stage. It should not show the provider key, the PDF bytes, or a generation id.

**Point.** The API records a job and returns. The worker is a separate process. It parses with pypdfium2 and calls the provider.

**Say.** The alias is `~openai/gpt-luna-latest`. That is a research alias, not a selected production model. The route can change. Poll `GET /api/v1/extractions/EXTRACTION_ID` until `status` is `completed` or `failed`.

If the status is `outcome_unknown`, stop. Do not submit the document again.

## 4. Structured output and schema validation — 3:20, first half

**Do.** Open the result route only if the status is `completed`. Show the JSON for one field, including `state`.

**On screen.** One field object: `state`, `value`, and the schema-shaped evidence list. No customer contract.

**Point.** The worker validates the provider payload with Pydantic schema 1.0.0. One schema repair is allowed, then the job fails. Temperature is not sent.

**Say.** Schema-valid JSON can still be the wrong date. On the published 82-contract run, schema repair was 0. That number is from the research report, not from this toy PDF.

## 5. Evidence grounding and quote verification — 3:20, second half

**Do.** Stay on the same field. Point at quote existence: found once, missing, or ambiguous.

**On screen.** The evidence object for that field. `semantic_support` is `not_evaluated`.

**Point.** `verify_quote` searches the parsed text. A quote that appears twice is ambiguous, and the code does not pick the first hit. A unique quote is not proof the value is correct.

**Say.** This check is demonstrated on the toy file if the job completed. The grounding rates in the research write-up are a different measurement, on 82 development contracts. Do not mix them.

## 6. Job lifecycle and API architecture — 0:40 and 4:40

**Do.** Before the upload, open `docs/diagrams/serving_architecture.mmd` and `docs/diagrams/extraction_pipeline.mmd`. After the budget section, open `docs/diagrams/durable_job_lifecycle.mmd`.

**On screen.** The diagram source. Say that the picture is documentation. The curl session is the running API.

**Point.** The API stores the PDF and the job. Gold labels are not imported by that path. Evaluation is a separate program.

**Say.** Walk `queued`, `reserved`, `running`, then `completed`. Then point at `outcome_unknown`. That state is not retried. The reservation stays. The result route does not return a body for that job. `GET /health` and `GET /ready` stay unauthenticated and return only `status`.

## 7. Budget controls and failure recovery — 4:10

**Do.** Scroll the worker log to `serving_budget_usd=1`. Do not open the provider dashboard if it would show an account key.

**On screen.** The configured serving budget. If you already have a completed job, the local ledger debit is the demonstrated number. Do not invent one.

**Point.** The job reserves an estimate before the call and debits the provider cost after. A missing provider cost debits the reserve. Uncertain reservations are not released.

**Say.** This serving cap is `1` for the demo. The research development cap is `$15`. They are different budgets. A crash after the provider has the request becomes `outcome_unknown` instead of a silent retry.

## 8. Research findings and evaluation caveats — 5:20

**Do.** Open the 82-contract table in the README. Do not re-score anything.

**On screen.** Luna v2.1 micro-F1 `0.696875`. Terra v2.1 micro-F1 `0.6965572457966372`. The v1 row stays visible.

**Point.** These are development-set scores for prompt v001 and 13 fields. They are not official CUAD test scores. v2.1 scores the normalized value. v1 also requires a located quote. Close v2.1 numbers do not choose a model.

**Say.** Party v002 raised unique party-quote grounding and Parties F1 collapsed, from `0.4268292682926829` to `0.11320754716981132` for Luna and from `0.43902439024390244` to `0.09032258064516129` for Terra. That prompt was rejected. The 10-contract pilot is a different sample with higher F1. It is not the baseline. No gap here is a significance test.

This section is research evidence. It is not the output of the toy PDF.

## 9. Known limitations — 6:00

**Do.** Open `docs/PRODUCTION_READINESS.md` at the limits, or stay on the README security list.

**On screen.** The limitation list. The MIT line in the README can be one clause, not a slide of its own.

**Point.** The system is not production-ready. Passing tests does not change that.

**Say.**

- SQLite is one machine. A second computer would not share the budget.
- No production model winner has been selected.
- OCR is detection only. Jobs stop at `needs_ocr`. OCR is not an extraction step.
- Semantic support verification is not implemented. `semantic_support` stays `not_evaluated`.
- There is no public production deployment. The staging stack was loopback.
- Encryption at rest is unverified. The operating-system backup schedule is documented and is not installed by the application.

Source code is MIT. The text is the root `LICENSE` file. CUAD is CC BY 4.0. Dependencies keep their own licenses.

## 10. Closing — engineering decisions

**Do.** One sentence each, from `docs/ENGINEERING_CASE_STUDY.md`. Do not open the Phase 1 architecture file as if it were the implementation. Its own status line says the later documents win. Its OCR flowchart is not the running path.

**On screen.** Optional: the serving diagram again.

**Say.** The model proposes and the code checks. Gold labels stay out of the extractor. The worker is separate from the API so a request does not hold the provider call. An uncertain call is not retried. The rejected prompts stay in the research record so a later change can be compared with a result that already lost.

Stop. Do not deploy, and do not open the sealed test set.
