# Architecture overview

This page describes the implemented system. Phase 1 design notes remain in [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md). Where they disagree with this page, this page wins.

Diagram sources: [diagrams/](diagrams/).

## Serving path

```mermaid
flowchart TB
  browser[Browser workspace]
  gateway[Showcase gateway]
  client[API client]
  api[FastAPI]
  sqlite[(SQLite)]
  blobs[Local blobs]
  worker[Worker]
  parser[pypdfium2]
  context[Context builder]
  provider[Provider port]
  openrouter[OpenRouter]
  offline[Offline demo provider]
  schema[Schema 1.0.0]
  evidence[verify_quote]
  result[Stored result]

  browser --> gateway
  gateway --> api
  client --> api
  api --> sqlite
  api --> blobs
  sqlite --> worker
  worker --> parser
  parser --> context
  context --> provider
  provider --> openrouter
  provider --> offline
  provider --> schema
  schema --> evidence
  evidence --> result
  result --> sqlite
```

The browser workspace is optional. Direct API clients send `X-API-Key`. The showcase gateway injects the local key on the server. The browser never receives it.

## API responsibilities

The API:

- authenticates tenant keys
- accepts PDF uploads and stores content-addressed blobs
- creates extraction jobs
- returns job status and completed results
- serves `/health` and `/ready`

The API does not parse the PDF for extraction and does not call the model. Creating a job returns before the worker runs.

Public routes are documented in [API_REFERENCE.md](API_REFERENCE.md). The public API has no document-list endpoint. The workspace list is assembled by the local showcase gateway from the showcase SQLite store.

## Worker responsibilities

The worker:

- claims a queued job
- reads the stored PDF
- parses pages with pypdfium2 `get_text_bounded`
- stops at `needs_ocr` when the text layer is too thin
- builds full-document context within the token budget
- reserves serving budget
- calls the configured provider with `max_retries=0`
- validates schema 1.0.0, with one repair attempt
- normalizes values and verifies quotes
- stores the result and settles the reservation

If the provider outcome is uncertain after dispatch, the job becomes `outcome_unknown`. That state is not retried. The result route does not answer while a job is `outcome_unknown`.

## Storage

Default serving uses:

- SQLite for jobs, tenants, budget, and results
- a local blob directory named by SHA-256
- `CONTRACTIQ_DATA_DIR/serving/` for the ordinary API path

The showcase runtime uses `data/showcase-demo`. It refuses `data/serving` and the authoritative historical demo directory.

PostgreSQL and S3-compatible object storage are implemented as optional backends. They are not required for the local demo. They are not evidence of a cloud deployment.

## Provider boundary

Extraction depends on a `LanguageModel` port.

| Mode | When it is used | What it proves |
| --- | --- | --- |
| OpenRouter | Default application provider; showcase `--live` | A live completion, still not a production claim |
| Offline demo | Showcase default | The local path can parse, validate, and check quotes |
| Fake transport | Tests | Serving behaviour without a network call |

The API process does not need `OPENROUTER_API_KEY`. The live worker does. Offline mode is refused when TLS is required.

## Extraction pipeline

```mermaid
flowchart TD
  job[Claimed job] --> pdf[Read stored PDF]
  pdf --> text{Enough text?}
  text -->|no| ocr[needs_ocr and stop]
  text -->|yes| pages[pypdfium2 page text]
  pages --> context[Full-document context]
  context --> reserve[Budget reservation]
  reserve --> call[Provider complete]
  call --> schema[Pydantic schema 1.0.0]
  schema --> repair{Valid?}
  repair -->|no, once| call
  repair -->|yes| quotes[verify_quote]
  quotes --> lexical[Lexical support]
  lexical --> save[Store result]
```

Frozen extraction configuration:

- prompt `prompts/extraction/v001.md`, SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113`
- schema 1.0.0
- parser pypdfium2 5.15.2
- temperature not sent
- semantic support `not_evaluated`

Gold labels are not loaded on this path.

## Evaluation pipeline

```mermaid
flowchart LR
  predictions[Stored predictions] --> v1[v1 strict]
  predictions --> v21[v2.1 normalized]
  predictions --> evidence[Evidence rates]
  labels[Development labels] --> v1
  labels --> v21
  labels --> evidence
  sealed[Official test files] --> hash[SHA-256 check only]
```

Evaluation is a research program. It reads stored predictions and development labels. It is not imported by extraction or the API. The official test split is hashed, not scored.

Published 82-contract figures: [EVALUATION_METHODOLOGY.md](EVALUATION_METHODOLOGY.md).

## Implemented, optional, and not deployed

| Area | Status |
| --- | --- |
| Local SQLite API and worker | Implemented; default demo path |
| Showcase workspace and offline provider | Implemented for local demonstration |
| OpenRouter extraction | Implemented; optional for the showcase |
| Loopback Docker and local TLS | Implemented staging path; not required for the demo |
| PostgreSQL backend | Implemented and tested in limited environments |
| S3-compatible object storage | Implemented and tested in limited environments |
| OCR extraction | Not implemented |
| Semantic entailment | Not implemented |
| AWS deployment | Designed in later notes; not deployed |
| Multi-host serving | Not implemented |

See [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md) for the operational limits that follow from this split.
