# System architecture

Status: Phase 1 design note. The implemented serving split, job states, and gold-label boundary are in `docs/diagrams/` and `docs/ENGINEERING_CASE_STUDY.md`. Where this file disagrees with those, the later documents win. OCR in section 3.4 is a design. Extraction stops at `needs_ocr` and does not run an OCR engine. Glyph recovery was measured and not adopted: `docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md`.

The pipeline is a sequence of narrow stages. Each stage has a typed input, a typed output, and tests that do not need the next stage to exist. Stages share a document id and a run id. They do not share a god object that "handles the PDF."

## 1. Design rules

1. **Gold labels stay outside the extraction path.** The evaluator reads labels. The prompt builder cannot import the evaluator's label store.
2. **The model proposes; code disposes.** Normalization, schema checks, and evidence checks are deterministic Python.
3. **Versions are data.** Parser, OCR engine, prompt template, schema, model id, and split manifest id are columns on the extraction row.
4. **Abstain is a result.** An empty field with empty evidence is valid. A provider timeout is an error and is stored differently.
5. **One document at a time in the MVP.** CUAD has 510 contracts. The laptop has 16 GB. Batch jobs iterate. They do not load the corpus into memory.
6. **No component is added for a problem this corpus has not yet shown.** A vector database, a workflow engine, and a microservice split are absent on purpose.

## 2. Context

```mermaid
flowchart TB
  caller[API caller or CLI]
  api[FastAPI]
  pipe[Extraction pipeline]
  provider[LLM provider]
  disk[Filesystem]
  db[SQLite]
  gold[CUAD gold files read only]

  caller --> api
  api --> pipe
  pipe --> provider
  pipe --> disk
  pipe --> db
  gold --> eval[Evaluation CLI]
  db --> eval
  disk --> eval
```

The external provider is the only required network dependency at extraction time. Dataset download is a separate, explicit command.

## 3. Components

| # | Component | Responsibility | Depends on |
| --- | --- | --- | --- |
| 1 | API | HTTP, request ids, OpenAPI | Ingestion, extraction service |
| 2 | Ingestion | Store bytes, hash, metadata, reject non-PDFs | Filesystem, SQLite |
| 3 | Parsing | PDF to pages of text and boxes | Ingestion's stored file |
| 4 | OCR / page image | Recover text when the text layer is missing | Parsing quality gate |
| 5 | Context | Fit evidence-bearing text into a budget | Parsed pages |
| 6 | Extraction | Call the model with a versioned prompt and schema | Context, provider port |
| 7 | Structured output | Parse the provider payload into a candidate model | Provider response |
| 8 | Validation | Schema, normalization, grounding | Candidate plus parsed pages |
| 9 | Evaluation | Metrics against frozen gold | Accepted and audit payloads |
| 10 | Experiment log | Append run factors and metrics | SQLite and a JSONL copy |
| 11 | Observability | Structured logs and stage timings | Every stage |
| 12 | Storage | Blobs and relational metadata | Filesystem, SQLite |

### 3.1 API

FastAPI exposes the endpoints in the PRD. Route handlers validate the upload, create ids, and call one application service. They do not contain prompt text or metric math.

The extraction request names a **configuration id**: parser, field set, prompt version, model, and context budget. The handler does not accept raw prompt overrides from the client in the MVP. Ad-hoc prompts would make runs impossible to reproduce. New prompts are files in the repository, reviewed like code.

### 3.2 Ingestion

```text
bytes -> sha256 -> data/raw/documents/{sha256}.pdf
                 -> documents row (id, sha256, filename, bytes, page_count, status)
```

The document id is a UUID. When the normalized filename matches the CUAD manifest, the row also stores `cuad_document_key`. That key is how evaluation joins predictions to gold. A user PDF that is not in CUAD still extracts; it simply has no score.

Empty and unreadable are different statuses:

| Status | Meaning |
| --- | --- |
| `stored` | Bytes saved, not yet parsed |
| `parsed` | At least one page yielded text above the threshold |
| `needs_ocr` | Parser ran, text is below the threshold |
| `unreadable` | Parser raised, or OCR also failed |
| `rejected` | Not a PDF, or zero bytes |

### 3.3 Parsing

A `PageParser` protocol:

```text
parse(path) -> ParsedDocument
ParsedDocument.pages: list[Page]
Page.number: int
Page.text: str
Page.blocks: list[Block]   # text plus bbox, when the backend has them
Page.char_count: int
```

Backends are adapters. The rest of the pipeline sees `ParsedDocument` only. The MVP default and the second backend are chosen in [TECH_STACK.md](TECH_STACK.md) and [ADR 0003](ADR/0003-pdf-parser-interface.md).

The quality gate is numeric and boring: if the median page has fewer than a configured number of alphanumeric characters, the document is `needs_ocr`. The threshold is a constant in configuration, recorded on the run, and tuned on the development split only. It is not tuned on the official test set.

### 3.4 OCR and multimodal path

```mermaid
flowchart TD
  parsed[Parsed pages] --> gate{Alphanumeric text above threshold?}
  gate -->|yes| textpath[Text context builder]
  gate -->|no| ocr[CPU OCR on those pages]
  ocr --> ocrgate{OCR text above threshold?}
  ocrgate -->|yes| textpath
  ocrgate -->|no| image[Optional page-image extractor]
  image --> textpath
```

The page-image extractor is a provider call that receives page images and the same field schema. It is behind the same candidate model as the text extractor. Experiment 2 turns it on. The MVP implements the interface and the CPU OCR fallback, and leaves the image call as a configuration that fails clearly if selected before it is implemented.

OCR output is stored as its own parse revision. It does not overwrite the text-layer parse.

### 3.5 Context

The context builder is the piece that decides what the model is allowed to see.

Inputs: parsed pages, the requested fields, a character or token budget, and a strategy name.

Strategies planned, each a function with the same output type (`ContextPackage`: ordered snippets with page numbers and character offsets):

| Strategy id | Behavior |
| --- | --- |
| `full_document` | Concatenate pages with explicit page headers. Used only when the document fits the budget. |
| `sliding_window` | Overlapping windows across the document. One model call per window, merged afterward. |
| `lexical` | For each field, select windows that contain high-value query terms taken from the category description and a small synonym list checked into the repo. |

Lexical queries are handwritten and versioned. They are not fitted on test labels. If a query list is edited after seeing development errors, the edit is a new prompt/context version and the previous result row remains.

Merge rule when several windows return a value for one field:

- Union evidence spans that grounding accepts.
- If normalized values disagree, keep all candidates in the audit payload and set the accepted value to empty with status `conflict`, unless a field-specific rule says otherwise. Silent majority vote would hide the disagreement that evaluation should count.

Date fields in CUAD Group 1 can depend on each other (expiration defined as a term after the effective date). The MVP does not compute that date in code. The gold answer sometimes requires arithmetic the datasheet describes. The model may return the normalized date, and the evidence must include the wording it used. A wrong arithmetic result with real evidence is a false value, not an unsupported value. Those two failure modes are counted separately.

### 3.6 Extraction and providers

```text
class LanguageModel(Protocol):
    def complete(self, request: ModelRequest) -> ModelResponse: ...
```

`ModelRequest` carries the prompt, the JSON schema, the model id, a timeout, and a seed when the provider supports one. `ModelResponse` carries the raw text, parsed JSON if the provider already parsed it, token counts, latency, and a provider request id.

Adapters in the MVP:

- `openai_compatible` for any HTTPS endpoint that speaks that API, including a local server
- a second adapter only if the first provider cannot be reached that way

Prompt templates are Jinja or Python format files under version control. The template receives field descriptions and the context package. It does not receive gold answers.

### 3.7 Structured output

Preferred order:

1. Provider-side JSON schema or tool calling, when that provider offers it.
2. A local parse of a JSON object from the response.
3. One repair call that receives the schema error and the invalid payload. A second failure stops. The extraction is `invalid_schema`, not a guessed field.

Repair is capped at one extra call so a broken model cannot loop. The repair call is visible in cost and latency totals.

### 3.8 Validation

```mermaid
flowchart LR
  raw[Model JSON] --> schema[Pydantic schema]
  schema -->|fail| invalid[Status invalid_schema]
  schema -->|ok| norm[Deterministic normalizers]
  norm --> ground[Quote search on parsed pages]
  ground -->|all quotes found| accepted[Accepted field]
  ground -->|quote missing| unsupported[Status unsupported]
```

Grounding procedure:

1. Exact substring search of the quote in the parsed document.
2. If that fails, search a whitespace-collapsed copy and map the match back to the original characters.
3. If that fails, search the production profile: zero-width characters removed, U+037E mapped to a semicolon, NFC, curly quotes and Unicode dashes mapped to ASCII, then whitespace collapse. The stored quote stays the original string. The recorded transformations are the steps that closed the gap.
4. If the winning step finds more than one location, the result is `ambiguous_match`. No offset is chosen.
5. If that fails, status is `unsupported`.

Quote search does not case-fold. Case-folding remains available only when a deterministic value check asks whether a name or a governing-law string sits inside an already located quote. Semantic support stays `not_evaluated`. The details are in [EVIDENCE_VERIFICATION.md](EVIDENCE_VERIFICATION.md).

The search corpus is the parsed document. Searching the official CUAD TXT to "help" a quote match would hide parser differences and can leak the annotator's deletions. Gold text is used only in the evaluator.

Bounding boxes are attached when the matched span sits inside a block that has one. A page number without a box is still useful and is what the MVP guarantees. Boxes are best-effort.

### 3.9 Evaluation

The evaluation CLI:

1. Loads the split manifest.
2. Refuses to run if the requested split is `test` unless `--acknowledge-sealed-test` is passed. That flag is for the final report, not for daily iteration.
3. Joins predictions to gold on `cuad_document_key`.
4. Computes field metrics and span metrics.
5. Writes `reports/{run_id}.json` and a short Markdown summary.

Metric definitions live in [EXPERIMENT_PLAN.md](EXPERIMENT_PLAN.md) so the architecture and the experiments cannot drift.

### 3.10 Experiment log

Each run inserts one `experiment_runs` row and one `extraction` row per document. A JSONL file mirrors the same records so a report can be diffed in git without opening SQLite. The JSONL is an artifact under `data/`, gitignored, and can be copied into `reports/` when a result is intentionally published.

What is recorded:

- run id, started time, git commit if available
- split id and document keys
- parser name and version, OCR on or off
- prompt version, context strategy, budget
- provider, model id, temperature, seed
- per-document latency, input tokens, output tokens, estimated USD if the price table has an entry for that model
- metric blob

A missing price-table entry stores tokens and a null cost. It does not invent a price.

### 3.11 Observability

`structlog` JSON to stdout. Every log line from a request includes `document_id` and, once it exists, `extraction_id`. Stages log start, end, and byte or token counts. Page text and prompt bodies are logged at debug, and debug is off by default.

There is no metrics backend in the MVP. Stage timings in the SQLite row are enough to answer the latency half of the experiments.

### 3.12 Storage

```text
data/
  raw/documents/{sha256}.pdf
  parses/{document_id}/{parser_version}.json
  extractions/{extraction_id}.json
  reports/{run_id}.json
  contractiq.sqlite
```

SQLite tables (logical model):

| Table | Purpose |
| --- | --- |
| `documents` | Identity, hash, path, CUAD key, status |
| `parses` | Parser revision per document |
| `extractions` | One model run on one document |
| `field_results` | Accepted value, evidence, grounding status |
| `experiment_runs` | Factors and summary metrics |
| `gold_documents` | Keys and split membership only |
| `gold_fields` | Loaded labels, isolated from prompt code by package boundary |

`gold_fields` is a convenience cache built by the dataset loader. The prompt package is not allowed to import the gold package. A unit test imports the prompt module's dependency graph and fails if the gold module appears. That test is the leakage control that does not depend on discipline.

PostgreSQL is a later swap of the repository class if concurrent writers appear. The MVP has one writer.

## 4. End-to-end data flow

```mermaid
sequenceDiagram
  participant C as Caller
  participant A as API
  participant I as Ingestion
  participant P as Parser
  participant X as Context
  participant M as LLM
  participant V as Validator
  participant S as Store

  C->>A: POST /documents PDF
  A->>I: save bytes
  I->>S: document row + file
  A->>P: parse
  P->>S: pages JSON
  C->>A: POST /extractions
  A->>X: build context for field set
  X->>M: schema + snippets
  M-->>V: candidate JSON
  V->>S: accepted fields + audit
  A-->>C: extraction id + accepted JSON
```

Evaluation is a later command, not a step in this sequence:

```mermaid
sequenceDiagram
  participant CLI as Eval CLI
  participant G as Gold store
  participant S as Predictions
  participant R as Report

  CLI->>G: load split
  CLI->>S: load extractions for that config
  CLI->>R: precision recall F1 and span Jaccard
```

## 5. Package layout

The packages below are the Phase 3 tree. Extraction does not import gold or evaluation.

```text
src/contractiq/
  catalog/fields.json
  extraction/            # prompt render, OpenRouter, context, budget, runs
  evaluation/            # metrics and development-gold loading
  gold/
  ingestion/
  parsing/
  schema/
  validation/
prompts/extraction/v001.md
scripts/
  download_cuad.py
  download_pilot_pdfs.py
  run_pilot.py
tests/
```

`gold` and `evaluation` stay import-banned from the extraction side. The pilot script is the place that sees both a prediction and a development label. It does not open the official test file.

## 6. Failure handling

Field state and failure category are different axes. A field has one state. A validation result can list several categories at once. Null is not used as a stand-in for these.

| Field state | Meaning |
| --- | --- |
| `absent` | No value and no quote. The field was considered and nothing was proposed. |
| `present` | A value and quotes that were found in the parsed text. |
| `extraction_failed` | The stage that should have produced a value failed. `failure_detail` says how. |
| `evidence_unsupported` | A quote or a value was proposed and the quote is not in the parsed document. |
| `not_evaluated` | The field is in the catalog of 41 and outside the active 13. |

| Failure category | When it is recorded |
| --- | --- |
| `parser_error` | The parser raised. This is not an absent field. |
| `needs_ocr` | Alphanumeric text is below the configured floor. OCR is not run. |
| `unreadable` | The file is not a usable document after the parser and the floor check. |
| `extraction_failed` | Provider or orchestration failure. |
| `schema_invalid` | The payload did not match the Pydantic model. |
| `evidence_missing` | The quote string was not found. |
| `value_not_in_evidence` | The quote was found and no deterministic check supports the value. |
| `inferred` | The model marked the value as inferred. That field is not a successful extraction. |
| `not_evaluated` | Field left inactive. |

`value_not_in_evidence` does not flip the field to `evidence_unsupported`. The quote exists. The value is not lexically inside it. Semantic entailment is a third flag, `semantic_support`, and it is `not_evaluated` until a later phase. An LLM is not used to decide whether a quote occurs in the text.

## 7. How multiple spans and conflicting answers are represented

```json
{
  "field_id": "Parties",
  "state": "present",
  "value": ["Example Buyer LLC", "Example Seller Inc."],
  "evidence": [
    {
      "quote": "Example Buyer LLC (\"Buyer\")",
      "page_number": 1,
      "page_char_start": 120,
      "page_char_end": 148,
      "document_char_start": 120,
      "document_char_end": 148,
      "existence": "exact",
      "lexical_support": "supported",
      "semantic_support": "not_evaluated"
    }
  ]
}
```

Offsets index the parser's Python strings. Page text is kept as the parser returned it. Pages are joined with the separator `\n\f\n`, which is not part of any page. A located quote stores the original quote, the original offsets, the match method (`exact_match`, `whitespace_match`, or `normalized_match`), and the transformations that were required. Normalized text is not stored as the quote. A match that starts on one page and ends on another sets `crosses_page_boundary`. An ambiguous match stores `match_count` and no offsets.

Presence fields still use `yes` or `no` as the value when the state is `present`. Gold `No` means the annotators stored an empty span list.

If two windows produce different governing laws, status is `conflict`, `value` is null, and both candidates stay in `audit.candidates`. Evaluation counts `conflict` as a wrong value when gold has a single answer, and as a false positive when gold is empty.

## 8. Context recall, cost, and experiment manifests

Context recall is the fraction of non-empty gold spans whose whitespace-collapsed text occurs in the text that was shown to the model. It is computed in `contractiq.evaluation` and is not field F1. The context builder has three strategies behind one return type: full document, overlapping page windows, and lexical page selection. The pilot holds the strategy at `full`. A document that does not fit the token budget is a failure for that document. The strategy is not swapped per file.

Token counts and cost live on `ExperimentMetadata.usage`. The estimate uses the OpenRouter index snapshot documented in the tech stack. `provider_usd` is reserved for the usage cost on a real response. Nothing in this phase fills it, because nothing calls the API. The pilot cap is $5 and the development cap is $15. `check_budget` compares a spent total with a cap.

An experiment manifest names the dataset hashes, the split file hash, the contract ids, the model id, the prompt version, the schema version, and the parser name and version. Prompt version is `none` until a prompt file exists. Schema version is `1.0.0`. The development split file is `data/manifests/dev_split.json`.

## 9. Deployment view for this phase

One process on the laptop. Configuration is environment variables loaded by Pydantic Settings. The API server is not built yet. Docker, a dashboard, and a vector database are out of this phase. OCR is a boolean from the text floor, not a second program.

## 10. Explicitly not in this architecture

- Chat memory and a vector store
- A workflow orchestrator
- Microservices per stage
- Fine-tuning infrastructure
- Automatic prompt rewriting by an LLM
- Using the official test set as a validation set

Each of those can be added later if a measured bottleneck requires it. None of them is required to extract a field and score it.
