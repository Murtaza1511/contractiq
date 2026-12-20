# Showcase project audit

Status: historical S1 audit. Later showcase phases added the local workspace and current documentation. Current cleanup findings are in [REPOSITORY_CLEANUP_AUDIT.md](REPOSITORY_CLEANUP_AUDIT.md).

Phase S1. 20 December 2026. This audit inspects the repository as it exists now. It does not change application code, prompts, schema, evaluation results, live databases, or the authoritative demo directory. No provider call was made. AWS deployment is paused.

ContractIQ is a substantial production-oriented AI engineering project. It is a portfolio demonstration candidate. It is not production-ready.

## Verdict of the current product

The extraction, evidence, evaluation, and serving machinery is real. The public demonstration experience is not. A reviewer who clones the repository today gets a research-and-API system operated from the terminal. There is no frontend. OpenAPI docs stay off unless `CONTRACTIQ_EXPOSE_API_DOCS` is set. The worker refuses to start without `OPENROUTER_API_KEY`. A zero-cost mocked serving demo is not a product path.

The simplest working local path is SQLite plus two processes: the FastAPI app and the worker.

## Repository shape

| Area | What is actually there |
| --- | --- |
| Application | `src/contractiq/` Python package, 115 modules |
| Entry points | `contractiq.api.main:create_app`, `python -m contractiq.api.worker`, `python -m contractiq.api.admin` |
| Frontend | None. No HTML, CSS, or JavaScript application files |
| Default serving | SQLite under `CONTRACTIQ_DATA_DIR/serving/` |
| Optional serving | PostgreSQL when `CONTRACTIQ_DATABASE_BACKEND=postgres` |
| Object storage | Local blobs by default. S3-compatible storage is opt-in and requires PostgreSQL |
| Research | CUAD loaders, evaluator v1/v2/v2.1, frozen prompt v001, schema 1.0.0 |
| Tests | 47 test modules. Pytest collected 478 tests in this audit |
| Containers | `Dockerfile`, `compose.yaml`, Caddy loopback TLS |
| Cloud IaC | `infrastructure/terraform/` from the paused AWS track |
| CI | `.github/workflows/ci.yml`, currently untracked |
| Docs | 133 Markdown files under `docs/` |
| Git | One commit on `main`: `b707f6a`. Remote is private. 42 modified files and 111 untracked paths |

Uncommitted work from Phases 14 through 17, including unfinished Phase 17.12 credential and Terraform edits, is present and must be preserved.

## Actual execution path

### Local SQLite serving

1. Settings load from the environment and optional `.env`. Defaults keep `CONTRACTIQ_DATABASE_BACKEND=sqlite`, `CONTRACTIQ_OBJECT_STORAGE_BACKEND=local`, and `CONTRACTIQ_REQUIRE_TLS=false`.
2. `python -m contractiq.api.admin create-key --tenant local --label dev` opens `ServingStore` and prints a key once.
3. `uvicorn contractiq.api.main:create_app --factory` builds the FastAPI app. Importing the module does not call a model.
4. `create_app` runs `require_cloud_runtime`. With TLS not required, local defaults pass.
5. The app opens SQLite `serving.sqlite`, `DocumentRepository` on `documents.sqlite`, and local blobs. `open_object_store` returns `None` for SQLite, so the demo keeps filesystem blobs.
6. `POST /api/v1/documents` stores PDF bytes. Upload checks a PDF prefix and a safe filename. It does not parse the contract.
7. `POST /api/v1/documents/{id}/extractions` writes a queued job. The API still does not call the model.
8. `python -m contractiq.api.worker` requires a non-empty `OPENROUTER_API_KEY` and a positive `CONTRACTIQ_SERVING_BUDGET_USD`. It claims a job, parses with pypdfium2, calls OpenRouter with retries disabled, validates schema 1.0.0, and runs deterministic quote checks.
9. `GET /api/v1/extractions/{id}` returns job status. `GET .../result` returns fields, evidence quotes, and issues only when status is `completed`. `outcome_unknown` returns 409 and is not retried.

Health routes: `GET /health` and `GET /ready`. Authentication for other routes is `X-API-Key`. Cross-tenant reads return 404.

### PostgreSQL path

PostgreSQL serving exists in `PostgresServingStore`, with schema under `db/postgres/`, tenant budgets, lease fencing, deletion, and export. It is exercised by disposable Docker tests. It is not the simplest demo path. Compose still runs the SQLite container stack.

### Evaluation path

Gold labels and the evaluator are separate packages. Extraction, the API, and `ops` are tested so they do not import them. Research commands such as `scripts/run_dev_eval.py` spend provider budget. Published development-set numbers already exist in the README and research docs. The official CUAD test files are present locally under gitignored `data/raw/` and must stay sealed.

## What already works for a demonstration

These capabilities exist in code and were previously exercised on a fictional PDF in the external demo directory. This audit did not reopen that directory or its databases.

| Demo step | Status | Evidence |
| --- | --- | --- |
| Start API and worker locally | Works, with env setup | README, `docs/DEMO_GUIDE.md` |
| Upload a fictional PDF | Works through the API | Phase 14.2 recorded 201 then duplicate 200 |
| Ingestion | Works as content-addressed storage | Upload stores bytes and SHA-256 |
| Parsing | Works in the worker, not at upload | pypdfium2 in `execute_job` |
| Start extraction job | Works, returns 202 `queued` | Extraction routes |
| Worker processing | Works when a real key and budget are set | Worker main |
| Structured fields | Works in the result payload | 13 active fields |
| Evidence quotations | Works | Result `evidence[].quote`, existence, lexical support |
| Unsupported or uncertain results | Partially visible | `evidence_unsupported`, `value_not_in_evidence`, `absent`, `outcome_unknown` |
| Evaluation reliability | Documented, not in the app | README tables, research reports |
| Browser UI | Missing | No frontend |
| Offline mocked serving demo | Missing | Worker exits without a provider key |
| Repeatable in-repo sample PDF | Missing | `*.pdf` is gitignored. The known fictional PDF lives outside the repo |

Active fields: Document Name, Parties, Agreement Date, Effective Date, Expiration Date, Renewal Term, Notice Period To Terminate Renewal, Governing Law, Termination For Convenience, Anti-Assignment, License Grant, Audit Rights, Cap On Liability.

## Local startup commands

Python in this workspace is `.venv/bin/python` 3.12.14.

Research environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

The image and CI install hashed `requirements.lock`. The README editable install is the simpler developer path and is not the lockfile path.

Simplest local API and worker, from the repository root, using a fresh data directory rather than the authoritative demo tree:

```bash
export CONTRACTIQ_DATA_DIR="$PWD/data"
export CONTRACTIQ_SERVING_BUDGET_USD=1
export OPENROUTER_API_KEY=replace-me
.venv/bin/python -m contractiq.api.admin create-key --tenant local --label dev
.venv/bin/uvicorn contractiq.api.main:create_app --factory --host 127.0.0.1 --port 8000
.venv/bin/python -m contractiq.api.worker
```

A real extraction needs a real key in the environment. `replace-me` is not a credential. The API can start with a placeholder because it does not call the provider. The worker cannot.

Loopback Docker remains available when Docker is running:

```bash
cp docker/staging.env.example docker/staging.env
cp docker/staging.worker.env.example docker/staging.worker.env
docker compose build
docker compose up -d
```

Published ports are `127.0.0.1:8080` and `127.0.0.1:8443`. This audit found Docker unavailable and 121 MiB free on the data volume, so Compose was not started.

## Test status

This audit collected 478 tests. It did not run the full suite. Disk space was 121 MiB and Docker was down, so a full run would not have been a reliable baseline.

The last reported full run, from the paused AWS track, was 467 passed, 1 failed, 1 skipped. The failure was `test_s3_private_bucket_and_prefixed_keys` during disposable Scality bucket creation. Later isolated repeats of that test passed after Docker recovered, and Phase 17.12 began hardening the fixture. Those 17.12 edits are uncommitted. The current tree has not been proven green.

Known constraints:

- Corpus tests need gitignored CUAD files.
- PostgreSQL and Scality tests need Docker.
- `pytest` itself does not call a model.

## Frozen research configuration

These remain unchanged:

- Prompt v001, SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113`
- Schema 1.0.0
- Parser pypdfium2 5.15.2 `get_text_bounded`
- Evaluator v2.1
- Aliases `~openai/gpt-luna-latest` and `~openai/gpt-terra-latest`
- `semantic_support` stays `not_evaluated`
- OCR is detection only
- Official 102-contract test set stays sealed
- Historical scores stay as recorded

## Portfolio reading of the engineering

The strongest story is not "we called an LLM." It is that ContractIQ treats extraction as a measured system: sealed evaluation, rejected prompt revisions, quote location separated from value accuracy, durable jobs, budget reservation, and an uncertain-provider state that is not retried.

The weakest public surface is the demonstration itself. Recruiters will not watch a curl session for five minutes. The next showcase phases need a local UI, a fictional sample contract in a safe location, a repeatable start path, and an honest offline mode.

## What this audit did not do

- It did not start cleanup, UI work, or README rewriting.
- It did not run the full test suite.
- It did not open live demo SQLite files.
- It did not print secret values.
- It did not make the repository public.
- It did not continue AWS work. Phase 17.12 documents were not completed; those code edits remain uncommitted.
