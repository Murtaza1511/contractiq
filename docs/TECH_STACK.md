# Technology choices

Status: Phase 1 design note. Parser measurements are in `docs/PARSER_BENCHMARK.md`. The production parser decision after the glyph-recovery study is `docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md`: `get_text_bounded` stays, and recovery was not adopted. The installed pins are `requirements.lock`. Production OCR is detection only. Tesseract was used in the benchmark, not in the extraction path. The current stack list is the repository README.

Target machine: Apple Silicon Mac, 16 GB RAM, no NVIDIA GPU. Development should run offline except for explicit dataset downloads and explicit model API calls.

## 1. Language and packaging

| Option | Why it is in the running | Why it loses or wins |
| --- | --- | --- |
| Python 3.12 | The parsers, Pydantic, FastAPI, and the CUAD tools are Python. Type hints are required by the project brief. | Selected. |
| A second service in another language | Would isolate OCR or the API. | Adds a boundary before there is a profile showing Python is the bottleneck. |

Package management: `pyproject.toml` with a single src layout. A lockfile is committed once dependencies exist. Phase 2 pins versions after a real install, not in this document.

Tooling next to the runtime:

- `pytest` for unit and integration tests
- `ruff` for format and lint
- `mypy` or `pyright` in gradual mode on the domain packages

Ruff and a type checker are cheap and match the "type hints, no monolith" requirement. They are not part of the extraction quality story.

## 2. API

| Option | Strength | Cost |
| --- | --- | --- |
| FastAPI | Pydantic-native, OpenAPI, async where the provider client is async | Selected for the HTTP surface |
| Flask | Smaller, familiar | The schema layer would be a second stack next to Pydantic |
| Django | Admin and ORM included | The MVP has no UI and no need for that ORM |
| CLI only | Fastest path to evaluation | The brief asks for an API. The CLI still exists for evaluation, beside FastAPI. |

Handlers stay thin. Long extraction runs should not hold a worker hostage once batch sizes grow. For the MVP, a request may run extraction inline with a timeout, because the caller is local and the alternative is a queue. If a development-split run shows timeouts under a chosen model, the follow-up is a background job table in SQLite, still in-process. A Redis queue is a later decision.

## 3. Schemas and configuration

Pydantic v2 models are the extraction contract, the API contract, and the experiment-run record. One library for those three avoids a parallel JSON Schema that drifts.

Pydantic Settings reads the environment. `.env` is gitignored. `.env.example` lists keys with empty values when the application exists.

Field definitions that come from CUAD (descriptions, answer formats) live in `catalog/fields.yml`, generated from the upstream CSV. They are data, not a 41-branch conditional in the extractor.

## 4. PDF parsing

The pipeline needs, per page: text, a page index, and coordinates when the library can provide them. It also needs a permissive license for a portfolio repo that others may run.

| Library | License as published when this document was written | What it is good for | Constraint on this project |
| --- | --- | --- | --- |
| pypdfium2 5.15.2 | Apache-2.0 or BSD-3-Clause, plus PDFium's BSD-style license and its dependency notices | Fast text extraction, page rendering, Apple Silicon wheels | Selected as the default parser. Rendering matters later for the page-image path. |
| pdfplumber (pdfminer.six) | MIT for both projects; re-check the wheel metadata when pinning | Text with character boxes, table heuristics, pure Python | Selected as the second parser for Experiment 1. Slower, useful when layout differs. |
| PyMuPDF 2.2 | Dual: GNU AGPL-3.0 or an Artifex commercial license | Strong text and box extraction, widely used | Optional adapter only. AGPL obligations are real if the project is distributed. It is not the default. |
| pypdf | BSD | Lightweight, pure Python | Text extraction is a weak fit for layout-heavy EDGAR conversions. Kept off the MVP path. |
| unstructured | Apache, with a large dependency tree | Convenient high-level partitioner | Hides the parser choice the experiments are supposed to expose. |

PyMuPDF 2.2 and pypdfium2 5.15.2 are the versions listed on PyPI when this document was written. They were not installed here. Licenses should be read again from the pinned wheels in Phase 2.

The sample CUAD PDF that was opened uses Flate-compressed streams and UTF-16 show-text strings inside subset fonts, and it was produced by EvoPdf. That is one file. It is enough to require a real PDF library rather than a regex over the byte stream. It is not a leaderboard of libraries. Experiment 1 measures them on the development split by asking how often gold spans can be found in each parser's text, before any LLM is involved.

Poppler's `pdftotext` was not installed on the machine during Phase 1. It remains a reasonable third backend if both Python libraries fail on a class of files. Adding it pulls a system package into Docker, so it waits for evidence.

## 5. OCR and page images

| Option | When it fits | Constraint |
| --- | --- | --- |
| Tesseract via `ocrmypdf` or the Tesseract API | CPU, scriptable, works inside Docker | Selected as the fallback implementation. Quality on legal scans has to be measured, not assumed. |
| Apple Vision framework | Strong on this Mac | Locks the pipeline to macOS and breaks the Docker path. Allowed as a local-only adapter behind the same interface if Tesseract is inadequate on the development sample. |
| A multimodal LLM on page images | No separate OCR model, handles odd layouts | Cost and latency are the point of Experiment 2. Not the default. |
| GPU OCR stacks (Surya, Marker, and similar) | High-quality layout models | They expect a GPU this machine does not have. Out of scope unless a later host exists. |

The default path does not OCR a page that already has a text layer. Double-processing would dominate runtime on 510 born-digital filings if most of them resemble the sample.

## 6. Model providers

The provider is OpenRouter. `contractiq.extraction.openrouter` is an OpenAI-compatible adapter pointed at `https://openrouter.ai/api/v1`. Unit tests inject a transport and do not call the network.

Verified model ids, from `GET https://openrouter.ai/api/v1/models` on 11 December 2026:

| Role | OpenRouter id | Index base price per token (prompt / completion) | Structured output |
| --- | --- | --- | --- |
| Primary | `~openai/gpt-luna-latest` | `0.0000001` / `0.0000005` | `response_format` and `structured_outputs` are listed |
| Comparison | `~openai/gpt-terra-latest` | `0.000001` / `0.000005` | same parameters listed |

Both records describe an alias that redirects to the latest model in the family. The index also publishes a higher rate once a prompt reaches 272,000 tokens. This repository does not guess how that override is applied. `contractiq.cost.estimate_cost` returns a base-tier estimate below that band and returns null inside it. A real response's usage cost replaces the estimate. The pilot ceiling is $5. The development-evaluation ceiling is $15.

The model page for Luna also says the alias has no fixed price of its own and is billed at the model that serves the request. Both statements are recorded. The index price is a budget estimate. It is not a guarantee.

Temperature is not sent. The index does not list it for these aliases, and a request that included `temperature: 0` with `require_parameters: true` was rejected before routing (ADR 0008). Seed is sent. Runs record the concrete model id when the provider returns one. The 10-contract pilot reached the provider and was rejected with HTTP 402, insufficient credits, before any completion. No actual model id was returned. Spend recorded for that request is $0.

No winner is declared. Experiment 7 has not been run. Fine-tuning a DeBERTa extractive model is still out of scope.

## 7. Context handling

No library decision is required to chunk text. The context builder is local code, because the chunk is a list of page-aware snippets, not a generic string splitter.

Token counting uses the tokenizer that matches the target model when one is available offline (`tiktoken` for OpenAI models). For other providers, the MVP counts characters and records a budget in characters, then stores the provider's reported token usage after the call. Estimated tokens are not presented as measured tokens.

A vector database (Chroma, pgvector, a hosted index) is rejected for the MVP in [ADR 0006](ADR/0006-no-vector-database-in-mvp.md). Lexical selection is inspectable. Embedding search would add an index, a model, and a new leakage path if gold text were embedded with the corpus.

## 8. Validation

Pydantic validates types and enums. Custom validators call the normalizers:

- yes/no folded to `yes` or `no`
- dates parsed to ISO `YYYY-MM-DD` where the gold format `mm/dd/yyyy` is complete, with redacted components preserved (`[]` stays unknown, not filled in)
- party lists split on semicolons only after the model has returned a list; the gold CSV joins parties with semicolons, and the scorer compares sets
- jurisdiction strings stripped and case-folded; `New York` and `new york` match; abbreviations are a small hand-maintained map, extended only when a development error shows a systematic miss

`jsonschema` as a second validator would duplicate Pydantic. It is not added.

## 9. Evaluation and experiment tracking

| Option | Decision |
| --- | --- |
| Local metric code in `evaluation/` | Selected. The Jaccard rule is specific to CUAD and belongs in tested code, not in a generic framework. |
| SQLite run table plus JSONL | Selected. Enough to reproduce a report. |
| MLflow or Weights & Biases | Deferred. Useful once there are dozens of comparable runs and a desire to share dashboards. They are not required to compute F1. |
| Hugging Face `evaluate` / the authors' `evaluate.py` | The authors' script is the specification for the span metric. ContractIQ reimplements that rule and tests it against fixtures derived from the script's behavior, so the pipeline does not shell out to research code that expects `nbest_predictions_.json`. |

## 10. Storage

| Option | Decision |
| --- | --- |
| Filesystem for PDFs, parse JSON, and reports | Selected. Artifacts stay readable. |
| SQLite for metadata and metrics | Selected. One file, transactional enough for a single writer, trivial on this machine. |
| PostgreSQL | Justified when a second writer or a remote deployment needs it. The repository interface is the seam. |
| Object storage (S3 and similar) | Not on the laptop path. |

ORM: SQLAlchemy Core or the stdlib `sqlite3` module with a thin repository. A full ORM is optional. The MVP tables are few. If SQLAlchemy is included, it is for explicit SQL, not for implicit magic. This can be settled in the first implementation commit without changing the architecture.

## 11. Logging

`structlog` rendering JSON. The standard library `logging` module is the fallback if a dependency needs to stay smaller. Either way, the format is structured and the fields are the ones in the architecture doc. A logging SaaS is out of scope.

## 12. Tests and fixtures

`pytest`.

- Unit tests never call the network.
- The integration fixture is a one-page PDF generated in-repo, not a CUAD file, so CI can run without the corpus.
- A marked optional test runs when `data/raw` contains CUAD and `RUN_CUAD=1`.

## 13. Containers

Docker is appropriate once the API and the Tesseract system package need a reproducible userland. The first implementation milestone does not block on a Dockerfile. The image, when added, is a single service. Compose with Postgres is not part of that image.

## 14. What would change a decision

| Decision | Revisit when |
| --- | --- |
| pypdfium2 as default parser | Experiment 1 shows another parser recovers substantially more gold spans on the development set. The 10-contract benchmark did not. Phase 15.1 also left this default in place. |
| PyMuPDF left optional | You accept AGPL or a commercial license, and Experiment 1 shows a real gap |
| Tesseract as the only OCR | The development sample of low-text pages is large and Tesseract's text fails the span-recovery check |
| OpenAI-compatible adapter only | A chosen provider's schema mode cannot be represented by that API |
| SQLite | More than one process must commit job updates |
| No vector index | Lexical context selection is the measured cause of missed fields, and an index beats it on the development split at acceptable cost |
| Inline HTTP extraction | Timeouts are common at the chosen batch size |
| No fine-tune | A hosted GPU becomes available and the error analysis says the model cannot represent the task even with the right context |

## 15. Dependency principles

- Prefer libraries that extract or validate, not frameworks that own the application.
- Pin licenses in the lockfile review. AGPL does not enter the default install.
- System packages (Tesseract) are documented in the README when they are added, and imported behind an adapter so unit tests run without them.
