# Phase 7 audit

Audit of the production extraction engine before the reliability changes in this phase. No model was called. Prompt v001, schema 1.0.0, evaluation v2.1, and the historical experiment files were not modified for this audit.

## Architecture

The extraction path is a library pipeline. There is no HTTP API in this repository yet.

| Module | Responsibility |
| --- | --- |
| `ingestion/store.py` `DocumentRepository` | Read original bytes, SHA-256 them, store one blob per digest, insert a document row. |
| `identity.py` | Normalize a filename into a contract id. It does not open gold files. |
| `parsing/pypdfium_parser.py` `PdfiumParser` | Open a PDF with pypdfium2 and return page text. Corrupt files raise `ParserError`. |
| `parsing/quality.py` | Flag a parse that is below the alphanumeric floor. OCR is not run. |
| `extraction/context.py` | Build the full-document window when the token estimate fits. |
| `extraction/prompt.py` | Load `prompts/extraction/{version}.md`. |
| `extraction/openrouter.py` `OpenRouterModel` | Provider adapter. Structured output stays on. Temperature is omitted. |
| `extraction/provider.py` | `LanguageModel` protocol and `Completion`. |
| `extraction/response_schema.py` | JSON schema for the model response. |
| `extraction/assemble.py` | Turn the model JSON into field states. One schema repair call is allowed. |
| `validation/evidence.py` | Locate quotes with the production evidence steps. |
| `extraction/budget.py` `BudgetController` | Reserve a snapshot estimate, then debit the provider cost or a fail-closed substitute. |
| `extraction/pipeline.py` `ExtractionPipeline` | One document: OCR gate, context gate, provider call, repair, persist. |
| `extraction/store.py` `ExperimentStore` | Runs, requests, documents, and field rows. |
| `logging.py` | JSON logs via structlog. The pipeline does not use it yet. |

Evaluation and gold loading live under `contractiq.evaluation` and `contractiq.gold`. `tests/test_boundary.py` forbids those imports from the extraction, ingestion, parsing, schema, and validation packages.

## Execution flow

1. `DocumentRepository.add_pdf` reads the file, requires a `%PDF` prefix, hashes the bytes, and writes `{sha256}.pdf`.
2. A caller parses with `PdfiumParser` and builds a `ContextBundle`.
3. `ExtractionPipeline.extract_document` refuses OCR-short text and a context window that does not fit. Those outcomes are `needs_ocr` and `context_exceeded`, and every field is `extraction_failed`. No model call is made.
4. Otherwise the pipeline reserves budget, calls `LanguageModel.complete`, and on schema failure makes one more structured call.
5. Provider classes in `{auth, payment, structured_output_unavailable, bad_request}` halt the run and debit zero when the provider rejected the request before work. Other sent requests debit the provider cost, or the reserve when cost and usable token counts are absent.
6. The attempt row is inserted, then the document row and one field row per field are inserted, each in its own commit.

Field states that already exist and must stay distinct: `absent`, `present`, `extraction_failed`, `evidence_unsupported`. Evidence support that was not judged stays `not_evaluated` on the evidence model. This phase does not retune those transitions.

## Strengths

- The document id is the SHA-256 of the original bytes, not a generated name.
- A second insert of the same digest returns the existing row.
- The blob filename is the digest, so a hostile filename is not the path that is written.
- Missing prices and the 272,000-token override band refuse the call instead of inventing a dollar amount.
- Auth, payment, and bad-request failures are not retried and are not debited.
- Transport retries already exist for timeout and for HTTP 408, 429, 500, 502, 503, and 504, bounded by `max_retries`.
- Structured output is required. A schema failure gets one repair call that still sets `response_format`. There is no plain-text retry.
- OpenRouter error text redacts `sk-or-` keys.
- Extraction modules do not import gold or evaluation.
- Temperature is omitted because these aliases reject it under `require_parameters`.

## Findings

Confirmed defects are separate from later improvements. Severities are about reliability and safety of the engine, not about benchmark score.

### High

1. **A truncated blob can be kept as the document.** `DocumentRepository.add_pdf` writes the destination with `Path.write_bytes`. If that write is interrupted, the next call sees `blob_path.exists()` and does not replace the bytes, then inserts a row whose digest does not match the file. Evidence: `add_pdf` in `src/contractiq/ingestion/store.py`.

2. **The blob write and the document insert are not one failure domain.** The file is written before `INSERT`, and the insert commits on its own. A failed insert leaves an untracked file. Evidence: the same method.

3. **A connection failure is not a classified provider error.** `urllib_transport` re-raises a non-timeout `URLError`. `OpenRouterModel._send` only turns `TimeoutError` into `ProviderError`. The raw error can escape the pipeline's provider handler, so the reservation is never committed and the attempt is not stored. Evidence: `urllib_transport` and `_send` in `src/contractiq/extraction/openrouter.py`, and the `except ProviderError` branch in `ExtractionPipeline._call`.

4. **Any unexpected exception after `reserve` skips the debit.** The same `_call` method commits on `ProviderError` and on success. Another exception leaves `spent_usd` unchanged, so later calls proceed as if the attempt were free. Evidence: `ExtractionPipeline._call`.

5. **Two overlapping `reserve` calls can both pass the cap.** `BudgetController.reserve` compares `spent_usd + reserved` with the cap and does not hold the reservation until `commit`. Sequential runs commit before the next reserve, so the experiments did not hit this. A second caller in the same process can. Evidence: `reserve` and `commit` in `src/contractiq/extraction/budget.py`.

### Medium

6. **Document and field rows commit one statement at a time.** `save_document` and each `save_field` call `commit`. A failure on a later field leaves a document row without the full field set. Evidence: `ExperimentStore` and `ExtractionPipeline._finish`.

7. **A second extraction of a stored document calls the model again.** The duplicate `INSERT` into `run_documents` then raises `IntegrityError`. The scripts skip contract ids already marked completed, but the pipeline itself does not. Evidence: `extract_document` has no lookup; `save_document` is a plain insert.

8. **New runs do not store the prompt SHA-1.** `runs` records `prompt_version` only. The production hash is known outside the database. Evidence: `_SCHEMA` and `create_run` in `src/contractiq/extraction/store.py`.

9. **A negative provider cost would reduce `spent_usd`.** `commit` adds `provider_usd` whenever it is not `None`. Evidence: `BudgetController.commit`.

10. **There is no upper bound on the PDF read.** `add_pdf` reads the whole file after the header check. An empty file fails the header check only after it has been read, and the error says "is not a PDF" rather than that it is empty.

11. **SQLite uses the default busy timeout of 0.** A locked database raises immediately.

### Low

12. **Stage failures are not structured logs.** `configure_logging` exists. The pipeline does not emit a document id, run id, and stage. It also does not log the contract text, which should stay that way.

13. **Filename text is stored as `Path.name`.** The blob path is still the digest. A name containing a slash or NUL is not rejected before it is stored.

14. **Secret redaction covers the `sk-or-` shape only.** A `Bearer` token in an error body would be stored in `error_detail`.

### Not defects

- Evaluation v2.1 is not written on the extraction row. Putting it there from the extractor would import `contractiq.evaluation`, which the boundary test forbids. Scoring scripts own that version.
- Historical experiment databases do not have a prompt-hash column. They must not be migrated or rewritten.
- The one schema repair and the existing transport retry policy are intentional. This phase does not add retries for connection failures.
- Party v002 and Date v003 are drafts under `experiments/`. They are not production prompts.

## Proposed changes

- Validate empty files, the `%PDF-` header, file size, and the filename before reading a huge body or writing a blob.
- Write the blob to a partial file in the same directory and replace it into place. If the insert fails and no row exists, remove the blob this call wrote.
- When a row already exists, return it. If its blob is missing or does not match the bytes just hashed, restore those bytes.
- Insert a document and its fields in one transaction.
- If a run already has that document row, raise `DuplicateExtraction` before reserving budget or calling the model.
- Classify connection failures as `ProviderError` with classification `connection`, redact them, and do not retry them.
- Also redact `Bearer` tokens.
- After a successful `reserve`, commit exactly once on success, on `ProviderError`, and on any other exception. An unexpected failure debits the reserve and is re-raised.
- Hold each reservation in an in-flight total under a lock until commit, so a second reserve sees it.
- Treat a negative provider cost as unusable for the debit and debit the reserve instead. Keep the reported figure on the reconciliation record.
- On a newly created experiment database, store `prompt_sha1`. Opening an older database must not alter its schema; a missing column is left absent and the extra value is not inserted.
- Log stage, document id, run id, and error class. Do not log prompt text, document text, or extracted values.

## Files that stay untouched

- `prompts/extraction/v001.md` and `prompts/extraction/v001_lexicon.json`
- `src/contractiq/evaluation/`
- `src/contractiq/gold/`
- `src/contractiq/schema/states.py` and the field schema models' state machine
- `src/contractiq/cost.py` price table
- Historical files under `experiments/`, `data/processed/dev82/`, and `data/processed/experiment_6a/`
- Official CUAD labels and `test.json`

## Regression tests

New tests belong in `tests/test_phase7_reliability.py` and use fakes. They cover invalid, empty, and corrupt PDFs, duplicate ingestion, unsafe filenames, a failed insert after the blob write, transaction rollback, a repeated extraction, timeout and HTTP failure, connection failure without an extra retry, malformed JSON, the existing retry ceiling, in-flight budget reservation, negative cost, prompt hash on a new database, secret redaction, and a failed provider call that does not log the contract text.

The existing suite must still pass, including the import boundary and the v001 hash checks.

## Deferred

- FastAPI, authentication, Docker, and deployment.
- A new parser, OCR engine, vector store, or model provider.
- Prompt edits, including installing v002 or v003.
- Changing v2.1 or recomputing historical scores.
- Migrating or backfilling historical SQLite files.
- Recording evaluation version inside the extractor.
- Retrying connection errors. The current policy retries timeouts and the listed HTTP statuses only.

## Confirmed while testing the provider-failure path

A provider error that is not in `HALT_CLASSIFICATIONS` returned `schema_ok=False` and `halt=False` from `ExtractionPipeline._call`. `_window` then sent the schema-repair prompt, and `extract_document` stored status `completed` when that repair also failed. Evidence: the return at the end of the `except ProviderError` branch, and the `if not base.halt: status = "completed"` branch. This is a reliability defect. The schema-repair call is only for a schema-invalid completion. A provider failure now returns `halt=True` so the document status is `provider_error` and the model is not called again for that document. Batch scripts still stop only when the classification is also in `HALT_CLASSIFICATIONS`.
