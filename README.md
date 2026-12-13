# ContractIQ

ContractIQ extracts a fixed set of fields from commercial-contract PDFs and checks that each quoted passage actually occurs in the parsed document.

A long contract does not become reliable structured data because a model was asked nicely. The wording is spread across pages, the PDF text layer does not match the annotation character for character, and a fluent answer can cite a sentence that never appears. ContractIQ is the engineering around that problem: page-aware parsing, a versioned prompt and schema, deterministic quote checks, a sealed evaluation set, and a serving path that can survive a crash without spending the same budget twice.

It is not a chatbot, and it is not a production system. The notes below are development-set measurements and local staging results.

## Capabilities

Implemented:

- PDF ingestion with content-addressed blobs and idempotent re-upload
- Page-aware text from pypdfium2, with pdfplumber available for the parser benchmark
- Structured extraction through a provider adapter, validated with Pydantic
- Evidence quote verification: missing, unique, or ambiguous
- Versioned prompts and a frozen 13-field schema
- Evaluation that cannot be imported by the extraction or API packages
- Parser benchmark and paired model comparison on a frozen development split
- Durable jobs, tenant API keys, and a SQLite budget ledger shared by the API and the worker
- Crash recovery that refuses to retry an uncertain provider call
- Local backup and restore, tenant quotas, and a loopback Docker stack with TLS

Not implemented:

- OCR as an extraction step. Low-text documents stop at `needs_ocr`
- Semantic entailment. `semantic_support` stays `not_evaluated`
- A selected production model. `~openai/gpt-luna-latest` and `~openai/gpt-terra-latest` are research aliases
- Party prompt v002 and Date prompt v003. Both were measured and rejected
- Multi-host deployment, Kubernetes, Redis, or Celery
- Encryption at rest. The procedure is documented and was not executed
- A public deployment

## Architecture

```mermaid
flowchart LR
  pdf[PDF] --> api[FastAPI]
  api --> blobs[Content-addressed blobs]
  api --> jobs[SQLite job queue]
  jobs --> worker[Worker]
  worker --> parse[pypdfium2]
  parse --> context[Full-document context]
  context --> provider[OpenRouter adapter]
  provider --> schema[Pydantic schema]
  schema --> evidence[Quote verification]
  evidence --> result[Stored result]
  gold[CUAD gold labels] --> scorer[Evaluator v2.1]
  result -. research scores only .-> scorer
```

The API accepts an upload and returns a job id. It does not call the model. The worker claims the job. Gold labels are read only by the research evaluator. Extraction, the API, and `ops` are tested so they do not import `contractiq.gold` or `contractiq.evaluation`.

Diagram sources: [docs/diagrams/](docs/diagrams/).

## Research method

Ground truth is CUAD v1, the Contract Understanding Atticus Dataset: expert annotations on EDGAR commercial contracts. The official split is 408 training contracts and 102 test contracts. ContractIQ ranks the training ids with seed `20261211` and freezes the first 82 as the development set in `data/manifests/dev_split.json`. The official test files stay sealed. They are hashed, not scored.

Thirteen of the 41 CUAD categories are active. The catalog is data in `src/contractiq/catalog/fields.json`. Prompt v001, schema 1.0.0, parser pypdfium2 5.15.2, and evaluator v2.1 are frozen.

Two scores are reported on purpose:

- **v1** is strict. The value must match and every quote must be located once.
- **v2.1** scores the normalized value. Evidence rates sit beside F1. A located quote does not prove the value, and a matching value with a bad quote is still a value match under v2.1.

Official CUAD span F1 is a third metric. It is not what these tables report.

## Development results

These numbers are from the frozen 82-contract development split, prompt v001, all 13 active fields. They are not official test-set scores. Source: [docs/RESEARCH_FINAL_REPORT.md](docs/RESEARCH_FINAL_REPORT.md).

| Model | View | Micro-F1 | Macro-F1 | Precision | Recall |
| --- | --- | ---: | ---: | ---: | ---: |
| Luna | v1 | 0.40156250000000004 | 0.4311766330156225 | 0.42131147540983604 | 0.3835820895522388 |
| Luna | v2.1 | 0.696875 | 0.7244957983524827 | 0.7311475409836066 | 0.6656716417910448 |
| Terra | v1 | 0.4163330664531626 | 0.4327014986497932 | 0.44905008635578586 | 0.3880597014925373 |
| Terra | v2.1 | 0.6965572457966372 | 0.7173751617017798 | 0.7512953367875648 | 0.6492537313432836 |

The v2.1 micro-F1 values are close. That gap does not choose a model. On this run Terra cost `$2.04856225` and Luna cost `$0.215911725`. Mean request latency was about 15476 ms for Terra and 8494 ms for Luna. All 164 requests were schema-valid on the first response.

The 10-contract pilot is a different sample. Its v2.1 micro-F1 was higher (Luna `0.8654970760233919`, Terra `0.8771929824561404`). That result does not transfer to the 82-contract set.

Parser benchmark, same 10 pilot contracts, 174 gold spans, no model call: after the punctuation profile, pypdfium2 and pdfplumber both locate 172/174 spans. pypdfium2 took 0.345 seconds and pdfplumber took 10.573 seconds. pypdfium2 stayed the production parser. Details: [docs/PARSER_BENCHMARK.md](docs/PARSER_BENCHMARK.md).

On the 82-contract baseline, all-field unique quote grounding was `0.8350125944584383` for Luna and `0.8776595744680851` for Terra. Unique grounding means the quote string occurs once. It does not mean the extracted value is correct. `semantic_support` was not evaluated.

## Experiments that were rejected

Party v002 and Date v003 were scored against the stored v001 predictions on the same 82 contracts. Neither was installed.

Party v002 was scored on Parties only. Unique party-quote grounding rose and Parties v2.1 F1 fell, from `0.4268292682926829` to `0.11320754716981132` for Luna and from `0.43902439024390244` to `0.09032258064516129` for Terra. Complete party sets fell from 50 to 14 for Luna and from 51 to 8 for Terra. A one-field F1 is not an overall prompt score.

Date v003 was scored on Agreement Date and Effective Date. Inferred dates fell to zero. Explicit-date successes did not rise for every model and field, so the pre-registered retain rule failed. Luna's Agreement Date explicit successes moved from 29 to 28.

Negative results stay in the tree so a later change cannot quietly reintroduce a prompt that already lost on the development set. The narrative is [docs/RESEARCH_CASE_STUDY.md](docs/RESEARCH_CASE_STUDY.md).

## Technology

Used in the running system:

- Python 3.12, Pydantic 2.14, FastAPI 0.168, Uvicorn 0.56
- pypdfium2 5.15.2 for extraction; pdfplumber 0.11.11 for the benchmark
- SQLite through the standard library
- OpenRouter's OpenAI-compatible API
- structlog, httpx, pytest
- Docker, Compose, and Caddy 2.10.2 for loopback staging

Considered and not used: a vector database, Redis, Celery, Kubernetes, SQLCipher, and an OCR engine inside extraction. Tesseract was run only inside the parser benchmark.

Pins are in `requirements.lock`. The design notes in `docs/TECH_STACK.md` are from Phase 1 and are not the current dependency list.

## Quick start

Research environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

`pytest` does not call a model. Dataset files under `data/raw/` are gitignored. `scripts/download_cuad.py` checks annotation checksums. Do not regenerate `data/manifests/dev_split.json`.

The scored research commands are `scripts/run_pilot.py`, `scripts/run_dev_eval.py`, `scripts/benchmark_parsers.py`, `scripts/run_experiment_6a.py`, and `scripts/run_experiment_6b.py`. They spend provider budget when they send completions. The published artifacts already contain the runs listed above. Do not point them at the official test set.

Local API and worker, from this repository:

```bash
python -m contractiq.api.admin create-key --tenant local --label dev
export CONTRACTIQ_SERVING_BUDGET_USD=1
export OPENROUTER_API_KEY=replace-me
uvicorn contractiq.api.main:create_app --factory
python -m contractiq.api.worker
```

The worker exits if the serving budget is missing, empty, or not a positive finite decimal. The research caps (`$5` pilot, `$15` development) do not fill that variable. `replace-me` is not a credential. A real key belongs in the environment, not in the repo.

Loopback containers:

```bash
cp docker/staging.env.example docker/staging.env
cp docker/staging.worker.env.example docker/staging.worker.env
docker compose build
docker compose up -d
docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt /tmp/contractiq-caddy-root.crt
curl -fsS --cacert /tmp/contractiq-caddy-root.crt https://contractiq.localhost:8443/health
```

Those container commands were run on this machine on 13 December 2026. Published ports are `127.0.0.1:8080` and `127.0.0.1:8443`. The API port is not published. Walkthrough: [docs/DOCKER_SETUP.md](docs/DOCKER_SETUP.md) and [docs/STAGING_DEPLOYMENT.md](docs/STAGING_DEPLOYMENT.md).

## API

Authentication is `X-API-Key`. `GET /health` and `GET /ready` stay unauthenticated and return only `status`. Uploading a PDF and creating an extraction are separate from reading the result. The result route does not answer while a job is `outcome_unknown`.

Full routes, status codes, and quota errors: [docs/API_REFERENCE.md](docs/API_REFERENCE.md).

## Security and limits

ContractIQ is not production-ready. Tests passing does not change that.

- One host, one SQLite ledger. A second computer would not share the budget correctly.
- FileVault was off on the machine used for staging. Encryption at rest is unverified.
- The TLS certificate is a local Caddy CA. The proxy process runs as root with no Linux capabilities.
- OCR is not an extraction capability.
- Semantic support was not evaluated.
- No production model has been selected.
- Host root can read the data volume while the machine is unlocked.

The checklist is [docs/PRODUCTION_READINESS.md](docs/PRODUCTION_READINESS.md). The engineering narrative is [docs/ENGINEERING_CASE_STUDY.md](docs/ENGINEERING_CASE_STUDY.md).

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
  ops/           backups, health, blob cleanup, permissions
prompts/extraction/v001.md
docs/            research reports, runbooks, portfolio notes
experiments/     stored predictions and score files
tests/
docker/          Caddyfile and env examples
```

## Documentation map

| Read this | For |
| --- | --- |
| [docs/RESEARCH_CASE_STUDY.md](docs/RESEARCH_CASE_STUDY.md) | How the measurements were made, including rejected prompts |
| [docs/ENGINEERING_CASE_STUDY.md](docs/ENGINEERING_CASE_STUDY.md) | Serving, budget, recovery, containers |
| [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) | A short local walkthrough |
| [docs/PRODUCTION_READINESS.md](docs/PRODUCTION_READINESS.md) | What is verified and what is not |
| [docs/API_REFERENCE.md](docs/API_REFERENCE.md) | HTTP contract |
| [docs/diagrams/](docs/diagrams/) | Architecture sources |

Phase 1 files (`docs/PRD.md`, `docs/SYSTEM_ARCHITECTURE.md`, `docs/TECH_STACK.md`, `docs/EXPERIMENT_PLAN.md`) are the original design. Where they disagree with the research report or this README, the later document wins.

## License

ContractIQ source code is licensed under the MIT License. The license text is in the root [LICENSE](LICENSE) file.

Third-party dependencies and datasets retain their own licenses. CUAD dataset licensing is separate from ContractIQ source licensing. Users must independently comply with third-party license terms.

CUAD is CC BY 4.0. That license covers the dataset, not this code. ContractIQ output is not legal advice.

## Frozen configuration

| Item | Value |
| --- | --- |
| Prompt | `prompts/extraction/v001.md` |
| Prompt SHA-1 | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | 1.0.0 |
| Parser | pypdfium2 5.15.2 |
| Evaluator | v2.1 |
| Aliases | `~openai/gpt-luna-latest`, `~openai/gpt-terra-latest` |
