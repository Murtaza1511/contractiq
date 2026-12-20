<p align="center">
  <img src="docs/assets/contractiq-banner.png" alt="ContractIQ — Evidence-Grounded Contract Intelligence" width="100%">
</p>

# ContractIQ — Evidence-Grounded Contract Intelligence

[![CI](https://github.com/Murtaza1511/contractiq/actions/workflows/ci.yml/badge.svg)](https://github.com/Murtaza1511/contractiq/actions/workflows/ci.yml)

A local document-intelligence pipeline that extracts a frozen set of **13 contract fields** from a PDF and checks every quoted passage against the parsed document.

The model proposes values and quotes. Deterministic code validates schema 1.0.0, normalizes values, and decides whether each quote actually occurs in the text. A fluent JSON answer is not evidence.

This repository is a production-oriented portfolio system. It is a local application with a measured research record. It is not a hosted product, and it is not legal advice.

Architecture: [docs/ARCHITECTURE_OVERVIEW.md](docs/ARCHITECTURE_OVERVIEW.md). Documentation index: [docs/README.md](docs/README.md).

## Product walkthrough

<img src="docs/assets/contractiq-video-poster.png" alt="ContractIQ product walkthrough poster, 1 minute 42 seconds, offline demonstration" width="100%">

A 1:42 recruiter walkthrough has been rendered. **It will be hosted soon.** There is no public video URL yet, so this poster is a still, not a link.

The local master is `video/output/contractiq-recruiter-master-v2.mp4` (about 6 MB, 1920×1080, original music bed, no narration). It stays gitignored so clones stay small. After it is published to an unlisted YouTube video or a GitHub Release, this section will link to that URL. Do not commit the binary, the silent master, or the scene recordings.

The take is the **offline** showcase and the fictional Lumen Harbor sample. It is simulated demonstration output, not live model inference.

## Workspace

Captured from the real offline workspace at 1440×900. No address bar, no capture cursor, no live keys.

| Empty workspace | Sample listed |
| --- | --- |
| <img src="docs/assets/screenshots/01-empty-workspace.png" alt="Empty ContractIQ workspace"> | <img src="docs/assets/screenshots/02-workspace-dashboard.png" alt="Workspace listing lumen_harbor_services_agreement.pdf"> |

| Add contract | Results |
| --- | --- |
| <img src="docs/assets/screenshots/03-upload.png" alt="Add contract page with Use sample agreement"> | <img src="docs/assets/screenshots/04-results-overview.png" alt="Review page with extracted fields and Needs a closer look"> |

| Notice Period — quote found, value not in quote | License Grant — not found |
| --- | --- |
| <img src="docs/assets/screenshots/05-notice-period.png" alt="Notice Period sixty (60) days with lexical warning and semantic support not evaluated"> | <img src="docs/assets/screenshots/06-license-grant.png" alt="License Grant not found, no supporting clause returned"> |

<img src="docs/assets/screenshots/07-run-details.png" alt="Run details showing Demo run, offline-demo, contractiq-offline-demo, pypdfium2 5.15.2, schema 1.0.0">

Run details on the sample: **Demo run**, provider `offline-demo`, actual model `contractiq-offline-demo`. The requested-model field can still show `~openai/gpt-luna-latest`. That is fixture metadata, not a live OpenRouter call.

## What ContractIQ does

ContractIQ reads a commercial-contract PDF, extracts thirteen CUAD categories, and records four separate facts for each field: the normalized value, whether the quote exists in the parsed text, whether the value is lexically supported by that quote, and semantic support. Production leaves `semantic_support` as `not_evaluated`.

The wording of a contract is spread across pages. The PDF text layer does not match an annotation character for character. A citation can name a sentence the file does not contain. ContractIQ is the engineering around that problem: page-aware parsing, a versioned prompt and schema, quote verification that stays separate from model fluency, a sealed evaluation protocol, and a serving path that can survive a crash without spending the same budget twice.

On the fictional sample:

- **Renewal Term** is stored as `successive 12 month periods`. The quote `renews automatically for successive twelve` is in the PDF. The extracted value is not written in that passage.
- **Notice Period To Terminate Renewal** is stored as `60 days`. The quote is `sixty (60) days`. Same split: quote found, value not in quote.
- **License Grant** is **Not found**. The system reports the absence instead of inventing a grant.

A located quote is not treated as proof that the stored value is correct.

## Quick start

Python 3.12 and the project virtualenv are enough. Docker is not required.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
.venv/bin/python -m contractiq.showcase start --detach
```

Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/). Choose **Try a sample agreement**, wait for the job, and review the extracted terms with their evidence quotes.

```bash
.venv/bin/python -m contractiq.showcase stop
```

The default showcase uses the offline demonstration provider. It needs no API key. The browser never receives the local API key.

Optional live extraction:

```bash
export OPENROUTER_API_KEY
.venv/bin/python -m contractiq.showcase start --live --detach
```

The key stays in the environment. It is not written into the repository. Live mode spends provider budget.

Setup: [docs/SHOWCASE_LOCAL_SETUP.md](docs/SHOWCASE_LOCAL_SETUP.md). Walkthrough: [docs/SHOWCASE_DEMO_WALKTHROUGH.md](docs/SHOWCASE_DEMO_WALKTHROUGH.md). Sample PDF: [docs/SHOWCASE_SAMPLE_CONTRACT.md](docs/SHOWCASE_SAMPLE_CONTRACT.md).

## Stack

Used by the running system:

- Python 3.12, FastAPI 0.168.0, Uvicorn 0.56.0, Pydantic 2.14.4
- pypdfium2 5.15.2 for page text (`get_text_bounded`)
- SQLite and local content-addressed blobs for the default serving path
- OpenRouter's OpenAI-compatible API behind a provider port
- A static HTML/CSS/JS workspace served by the same local API process
- structlog, httpx, pytest

Pins for the container image are in `requirements.lock`. pdfplumber 0.11.11 is used for the parser benchmark and for an optional shadow diagnostic. It is not the production parser.

## Key engineering capabilities

**Provider-neutral model integration.** Extraction calls a `LanguageModel` port. The implemented live adapter is OpenRouter. Tests use a fake transport. The showcase offline provider implements the same port and returns canned JSON only for the fictional sample contract.

**Structured extraction with Pydantic.** Schema 1.0.0 is the contract between the model and the rest of the system. Schema-valid JSON can still contain a wrong date. Validation is necessary and not sufficient.

**Page-aware PDF parsing.** Production text comes from pypdfium2 `get_text_bounded`. Page numbers stay on evidence spans. Low-text documents stop at `needs_ocr`. Extraction does not run an OCR engine.

**Evidence quote verification.** `verify_quote` searches parser text with a fixed normalization profile. A quote can be exact, whitespace-normalized, otherwise normalized, missing, or ambiguous. An ambiguous match stores a count and no character offsets.

**Deterministic normalization.** Date, party, title, and duration equivalence live in the evaluator and in post-extraction checks. The model is not asked to grade its own output.

**Durable job processing.** Upload and job creation stay in the API. The worker claims the job, parses, calls the provider, and stores the result. Job states include `queued`, `reserved`, `running`, `completed`, `failed`, and `outcome_unknown`. An uncertain provider outcome is not retried.

**Tenant-scoped access.** Requests send `X-API-Key`. Keys are stored as hashes. A document owned by another tenant returns 404.

**Budget reservation and provider error handling.** The serving worker requires `CONTRACTIQ_SERVING_BUDGET_USD`. Each job reserves an estimate before the call. Serving completions use `max_retries=0`. A crash after dispatch can leave `outcome_unknown` with the reservation held.

**Repeatable evaluation experiments.** Research scoring is a separate program. Extraction, the API, and `ops` are tested so they do not import `contractiq.gold` or `contractiq.evaluation`. Published development scores are stored artifacts. They are not recomputed by opening the README.

## Architecture

The local workspace follows the same serving path as the API:

1. **Upload a contract.** The API stores the PDF bytes. A second upload of the same bytes by the same tenant returns the existing document with `duplicate: true`.
2. **Ingest and identify the document.** The blob name is the SHA-256 of the file. The original filename is metadata, not the storage key.
3. **Parse PDF pages.** The worker, not the API, runs pypdfium2 and keeps page boundaries.
4. **Build extraction context.** Full-document text is assembled within the configured token budget. Gold labels are not an input.
5. **Call a configured model provider.** The default serving adapter is OpenRouter. The showcase can substitute a deterministic offline provider.
6. **Validate structured output.** The completion must match schema 1.0.0. One repair call is allowed. A second schema failure is stored as a failed extraction.
7. **Normalize values.** Dates, parties, titles, and durations are normalized in code after the model returns.
8. **Verify evidence.** Each quote is searched in the parsed text. Existence, lexical support, and semantic support are recorded as separate facts.
9. **Store and review results.** The workspace shows the 13 fields, the quotes, and any issues.

```mermaid
flowchart LR
  upload[Upload PDF] --> api[FastAPI]
  api --> blobs[Content-addressed blobs]
  api --> jobs[Job queue]
  jobs --> worker[Worker]
  worker --> parse[pypdfium2 pages]
  parse --> context[Extraction context]
  context --> provider[Model provider]
  provider --> schema[Pydantic schema]
  schema --> evidence[Quote verification]
  evidence --> review[Stored result]
```

```mermaid
flowchart TB
  subgraph local [Implemented local path]
    browser[Browser workspace]
    gateway[Loopback showcase gateway]
    client[API client]
    api[FastAPI]
    sqlite[(SQLite jobs and budget)]
    blobs[Local blobs]
    worker[Worker process]
    parser[pypdfium2]
    pipeline[Extraction pipeline]
    provider[OpenRouter or offline provider]
    browser --> gateway
    gateway --> api
    client --> api
    api --> sqlite
    api --> blobs
    sqlite --> worker
    worker --> parser
    parser --> pipeline
    pipeline --> provider
  end
  subgraph research [Research path, not on the serving request]
    gold[CUAD development labels]
    scorer[Evaluator v2.1]
    gold --> scorer
    pipeline -. stored predictions .-> scorer
  end
```

**API.** Accepts uploads, creates extraction jobs, and returns status or a completed result. It does not call the model. `GET /health` and `GET /ready` are unauthenticated and return only `status`.

**Worker.** Parses the PDF, builds context, reserves budget, calls the provider, validates, verifies quotes, and writes the result.

**Storage.** Default serving uses SQLite plus files under the configured data directory. The showcase runtime uses `data/showcase-demo`, not `data/serving`.

**Provider boundary.** The API process does not need the provider key. The worker does, except in showcase offline mode.

**Extraction pipeline.** Prompt v001, schema 1.0.0, parser pypdfium2 5.15.2. Temperature is not sent.

**Evaluation pipeline.** Reads stored predictions and development labels. It does not run inside a serving request. The official 102-contract CUAD test split stays sealed.

PostgreSQL, S3-compatible object storage, tenant export, and loopback Docker/TLS exist as implemented or tested serving options. They are not the default local demo, and they are not a claimed cloud deployment. AWS infrastructure was designed and left undeployed. Details: [docs/ARCHITECTURE_OVERVIEW.md](docs/ARCHITECTURE_OVERVIEW.md).

## Evaluation

Ground truth is CUAD v1. The official split is 408 training contracts and 102 test contracts. ContractIQ ranks the training ids with seed `20261211` and freezes the first 82 as the development set in `data/manifests/dev_split.json`. The official test files are hashed and not scored. They were not used for tuning or model selection.

Thirteen of the 41 CUAD categories are active. Prompt v001, schema 1.0.0, parser pypdfium2 5.15.2, and evaluator v2.1 are frozen.

Two scores are reported on purpose:

- **v1** is strict. The value must match and every quote must be located once.
- **v2.1** scores the normalized value. Evidence rates sit beside F1. A located quote does not prove the value.

v2.1 micro-F1 is the harmonic mean of micro-precision and micro-recall over the 13 active fields on the frozen 82-contract development split. It is a product-specific value score. It is not official CUAD span F1.

### Frozen 82-contract development results

Evaluator v2.1. Experiment `20261212T153129Z-63e81c63`. Prompt v001. These figures are development-set measurements. They are not test-set scores.

| Model route | Micro-F1 |
| --- | ---: |
| Luna (`~openai/gpt-luna-latest`) | 0.6969 |
| Terra (`~openai/gpt-terra-latest`) | 0.6966 |

The stored values are `0.696875` and `0.6965572457966372`. Full precision lives in [docs/EVALUATION_METHODOLOGY.md](docs/EVALUATION_METHODOLOGY.md). The gap is `0.0003177542033628` in [docs/RESEARCH_FINAL_REPORT.md](docs/RESEARCH_FINAL_REPORT.md). That gap is descriptive. It is not a significance test, and it does not choose a model. Macro-F1, precision, and recall also trade places: Terra has higher precision, Luna has higher recall. Strict v1 leans the other way by a small margin. On this run Terra cost `$2.04856225` and Luna cost `$0.215911725`. A cost difference is not a quality win.

The 10-contract pilot is a different sample. Its v2.1 micro-F1 was higher (Luna `0.8654970760233919`, Terra `0.8771929824561404`). That result does not transfer to the 82-contract set. Do not mix v1, v2.1, pilot, and 82-contract figures into one ranking.

Field-level errors and evidence failures were analysed on the stored 82-contract predictions. Parties remain weak for both aliases. Date fields lose strict v1 credit even when a normalized date matches. Unique quote grounding was `0.8350125944584383` for Luna and `0.8776595744680851` for Terra. Unique grounding means the quote string occurs once. It does not mean the extracted value is correct.

Sources: [docs/EVALUATION_METHODOLOGY.md](docs/EVALUATION_METHODOLOGY.md), [docs/82_CONTRACT_EXPERIMENT.md](docs/82_CONTRACT_EXPERIMENT.md), [docs/RESEARCH_FINAL_REPORT.md](docs/RESEARCH_FINAL_REPORT.md), [docs/EVIDENCE_FAILURE_ANALYSIS.md](docs/EVIDENCE_FAILURE_ANALYSIS.md).

## Evidence verification

ContractIQ records four different facts:

| Fact | Question it answers |
| --- | --- |
| Extracted value | What normalized value did the system store for the field? |
| Evidence quote existence | Does the quoted string occur in the parsed PDF text? |
| Lexical evidence support | Does the extracted value appear in that quote under a deterministic rule? |
| Semantic support | Does the quote entail the value? |

Production currently verifies existence and lexical support. `semantic_support` stays `not_evaluated`.

Details: [docs/EVIDENCE_VERIFICATION.md](docs/EVIDENCE_VERIFICATION.md).

## Engineering decisions

**pypdfium2 remains the primary parser.** On the 10-contract parser benchmark, pypdfium2 and pdfplumber both located 172/174 gold spans after the punctuation profile. pypdfium2 took 0.345 seconds and pdfplumber took 10.573 seconds. A later shadow study inspected 1,665 development pages and accepted 0 recovered glyphs. The production call is still `get_text_bounded`. See [docs/PARSER_BENCHMARK.md](docs/PARSER_BENCHMARK.md), [docs/ADR/0003-pdf-parser-interface.md](docs/ADR/0003-pdf-parser-interface.md), and [docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md](docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md).

**OCR is not on the extraction path.** Low-text documents stop at `needs_ocr`. Tesseract ran only inside the parser benchmark. Always-on OCR was rejected before the OCR rate was known. See [docs/ADR/0003-pdf-parser-interface.md](docs/ADR/0003-pdf-parser-interface.md).

**The extraction provider is abstracted.** Models are called through one port so a host change does not rewrite the pipeline. Code, not the model, validates the payload. See [docs/ADR/0004-llm-provider-port.md](docs/ADR/0004-llm-provider-port.md).

**Deterministic verification follows model extraction.** Quote search, normalization, and lexical checks run after the completion. Provider confidence is not treated as proof. See [docs/ADR/0002-score-spans-and-values-separately.md](docs/ADR/0002-score-spans-and-values-separately.md).

**Prompt v001 was retained.** It remains the production candidate. Prompt SHA-1 is `d4383e7256986c65d8e7a6ab9e2406ee1755b113`.

**Party v002 and Date v003 were rejected.** Party v002 raised unique party-quote grounding and collapsed Parties F1. Complete party sets fell from 50 to 14 for Luna and from 51 to 8 for Terra. Date v003 drove inferred dates to zero, but Luna's Agreement Date explicit successes moved from 29 to 28, so the retain rule failed. Negative results stay in the tree. See [docs/RESEARCH_FINAL_REPORT.md](docs/RESEARCH_FINAL_REPORT.md) and [docs/RESEARCH_CASE_STUDY.md](docs/RESEARCH_CASE_STUDY.md).

**The official test split remains sealed.** The 102-contract test set was not used for tuning or model selection. See [docs/ADR/0001-seal-the-official-cuad-split.md](docs/ADR/0001-seal-the-official-cuad-split.md).

**Semantic support is not claimed as implemented.** A later offline study classified stored quotes. Production `semantic_support` remains `not_evaluated`. See [docs/PHASE_16_0_SEMANTIC_SUPPORT_STUDY.md](docs/PHASE_16_0_SEMANTIC_SUPPORT_STUDY.md).

The longer narrative is [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md). Decision records are in [docs/ADR/](docs/ADR/README.md).

## Limits and later work

Implemented now:

- Local PDF upload, page-aware parsing, schema-validated extraction, and quote verification
- SQLite serving with a separate worker, tenant keys, and budget reservation
- Offline showcase workspace and optional live OpenRouter extraction
- Frozen 82-contract development evaluation

Experimental or limited:

- PostgreSQL and S3-compatible storage backends exist in code and were tested in limited environments. They are not the default demo path.
- Loopback Docker with local TLS was run as staging. It is not a public deployment.
- Glyph recovery was measured in shadow mode and not adopted.

Not implemented:

- OCR as an extraction step
- Semantic entailment verification
- A selected production model
- Multi-host deployment
- Encryption at rest as a verified control
- A public cloud deployment

The offline provider is deterministic demonstration behaviour. It does not measure Luna or Terra quality.

Hosted CI on `main` (workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml), run [50596561867](https://github.com/Murtaza1511/contractiq/actions/runs/50596561867)) reported **485 passed, 9 skipped, 7 deselected, 1 warning**. That is the default hosted suite from a clean checkout: no provider key, no raw CUAD files, no `experiments/` directory.

- The **7 deselected** tests need the local CUAD corpus. Hosted CI does not download CUAD, and the official test split stays sealed.
- The **9 skipped** tests include Docker-dependent PostgreSQL or S3-compatible checks and historical research checks that read gitignored `experiments/` artefacts. Those artefacts can contain generation ids and are intentionally unpublished.
- **485 is not the entire historical research suite.** Local machines that hold CUAD and stored experiment files run additional tests. Passing hosted CI does not make the system production-ready.

Current showcase status: [docs/SHOWCASE_ROADMAP.md](docs/SHOWCASE_ROADMAP.md). Readiness limits: [docs/PRODUCTION_READINESS.md](docs/PRODUCTION_READINESS.md). CI install notes: [docs/CI.md](docs/CI.md).

## Other ways to run

Research tests do not call a model:

```bash
.venv/bin/pytest -o addopts= --tb=line -q
```

Hosted CI installs the hashed locks and the local project, then runs `scripts/ci/run_tests.sh`.

Local API and worker, without the showcase UI:

```bash
python -m contractiq.api.admin create-key --tenant local --label dev
export CONTRACTIQ_SERVING_BUDGET_USD=1
export OPENROUTER_API_KEY=replace-me
uvicorn contractiq.api.main:create_app --factory
python -m contractiq.api.worker
```

`replace-me` is a placeholder, not a credential. The worker exits if the serving budget is missing.

HTTP contract: [docs/API_REFERENCE.md](docs/API_REFERENCE.md).

## Layout

```text
src/contractiq/
  ingestion/     PDF bytes, blob paths, filename checks
  parsing/       pypdfium2, pdfplumber, quote normalization
  extraction/    prompt, provider, schema, budget, pipeline
  validation/    quote existence
  evaluation/    v1, v2, v2.1 scorers — not imported by extraction
  gold/          CUAD loaders — not imported by extraction
  api/           FastAPI, worker, job store
  showcase/      local runtime, gateway, and workspace UI
  ops/           backups, health, blob cleanup, permissions
prompts/extraction/v001.md
demo/fixtures/   fictional sample agreement
docs/            architecture, evaluation, research, operations
docs/assets/     README banner, video poster, workspace screenshots
docs/archive/    index of historical phase diaries
video/           capture and assembly source; generated masters are gitignored
tests/
```

## Documentation

Start at [docs/README.md](docs/README.md).

| Read this | For |
| --- | --- |
| [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md) | The engineering story in one place |
| [docs/ARCHITECTURE_OVERVIEW.md](docs/ARCHITECTURE_OVERVIEW.md) | Components, data flow, and what is not deployed |
| [docs/EVALUATION_METHODOLOGY.md](docs/EVALUATION_METHODOLOGY.md) | Scoring rules and frozen development results |
| [docs/EVIDENCE_VERIFICATION.md](docs/EVIDENCE_VERIFICATION.md) | Quote search, lexical support, and limits |
| [docs/SHOWCASE_LOCAL_SETUP.md](docs/SHOWCASE_LOCAL_SETUP.md) | Local workspace setup |
| [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) | Current local demonstration |
| [docs/ENGINEERING_CASE_STUDY.md](docs/ENGINEERING_CASE_STUDY.md) | Serving, budget, recovery |
| [docs/RESEARCH_CASE_STUDY.md](docs/RESEARCH_CASE_STUDY.md) | Measurements, including rejected prompts |
| [docs/GITHUB_PORTFOLIO_READINESS.md](docs/GITHUB_PORTFOLIO_READINESS.md) | GitHub first-screen audit and S11.2 notes |
| [docs/archive/README.md](docs/archive/README.md) | Historical phase diaries and older demo notes |

Phase 1 files (`docs/PRD.md`, `docs/SYSTEM_ARCHITECTURE.md`, `docs/TECH_STACK.md`, `docs/EXPERIMENT_PLAN.md`) are the original design. Where they disagree with the research report or this README, the later document wins. Repository inventory: [docs/REPOSITORY_CLEANUP_AUDIT.md](docs/REPOSITORY_CLEANUP_AUDIT.md).

## License

ContractIQ source code is licensed under the MIT License. The license text is in [LICENSE](LICENSE).

CUAD is CC BY 4.0. That license covers the dataset, not this code. ContractIQ output is not legal advice.

The walkthrough music bed *Evidence Line* is original synthesis. The record is [video/audio/LICENSE.md](video/audio/LICENSE.md).

## Frozen configuration

| Item | Value |
| --- | --- |
| Prompt | `prompts/extraction/v001.md` |
| Prompt SHA-1 | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | 1.0.0 |
| Parser | pypdfium2 5.15.2 |
| Evaluator | v2.1 |
| Aliases | `~openai/gpt-luna-latest`, `~openai/gpt-terra-latest` |
