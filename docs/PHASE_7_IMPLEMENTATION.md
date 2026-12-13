# Phase 7 implementation

This phase hardens the extraction engine. It does not change prompt v001, schema 1.0.0, evaluation v2.1, prices, or historical experiment files. No model API was called.

The audit is [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).

## What changed

### Ingestion

`DocumentRepository.add_pdf` now rejects an empty file, a file over 64 MiB, and bytes that do not start with `%PDF-`. The size check uses `stat` before the read. The SHA-256 is still the hash of those original bytes. The blob is written to a sibling partial file and moved into place with `os.replace`. If the insert fails and no document row exists, the blob from this call is removed. If the row already exists, the call returns that row and restores the blob when the file is missing or does not match the hashed bytes. `safe_pdf_filename` rejects an empty name, `.`, `..`, a slash, a backslash, and a NUL. The stored blob name remains `{sha256}.pdf`.

SQLite connections for the document index use a 5 second busy timeout and autocommit mode, with `BEGIN IMMEDIATE` around the insert.

### Experiment store

New databases created by `ExperimentStore` include `runs.prompt_sha1` with default `''`. `create_run` inserts that value only when the column exists and the caller supplied it. Opening an older database does not add the column and does not rewrite its schema.

`save_document_result` inserts the document row and every field row in one transaction. A failure rolls both back. Request rows stay one attempt at a time so a later failure does not erase the record of a call that already happened. `document_status` is the lookup the pipeline uses before a second extraction.

### Pipeline

If the run already has a row for the document, `extract_document` raises `DuplicateExtraction` before it reserves budget or calls the model.

After a reservation is opened, `_call` commits it on `ProviderError`, on success, and on any other exception. The unexpected path debits the reserve, stores error class `unexpected` and the exception type name, and re-raises. The stored detail and the log do not include the exception message.

A provider failure returns halt for that document. The document status is `provider_error`, and the schema-repair prompt is not sent. The one schema-repair call remains for a completion that arrived and failed schema validation. Batch scripts still stop the run only when the error class is in `HALT_CLASSIFICATIONS`.

Logs use the existing structured logger with document id, run id, stage, and error class. They do not include the prompt, the document text, or extracted values.

### Provider adapter

`urllib_transport` turns a timeout into `TimeoutError` and any other `URLError` or `OSError` into `ConnectionFailed`. `_send` maps `ConnectionFailed` to `ProviderError` classification `connection` with `retryable=False` and does not loop. Timeouts and HTTP 408, 429, 500, 502, 503, and 504 still retry up to `max_retries`. `redact_secrets` removes `sk-or-` key material and `Bearer` tokens from those error strings.

### Budget

`reserve` holds a lock, adds the reservation to an in-flight total, and the next reserve in the same process sees it. A reservation that does not fit because another reservation is in flight raises `BudgetExhausted` without permanently closing the budget. A reservation that does not fit the committed spend still sets `exhausted`. `commit` rejects a second commit of the same reservation. A negative provider cost is stored on the reconciliation and the debit is the reserve, so `spent_usd` does not decrease.

### Prompt identity

`load_prompt` sets `content_sha1` from the raw file bytes. `PromptTemplate.content_sha1` defaults to `''`, so the phase 6 draft constructors keep working. `run_dev_eval`, `run_pilot`, `run_experiment_6a`, and `run_experiment_6b` pass the hash into `create_run` when they build a new run. Those scripts were not executed.

## Files changed

- `src/contractiq/ingestion/store.py`
- `src/contractiq/extraction/store.py`
- `src/contractiq/extraction/pipeline.py`
- `src/contractiq/extraction/budget.py`
- `src/contractiq/extraction/openrouter.py`
- `src/contractiq/extraction/errors.py`
- `src/contractiq/extraction/prompt.py`
- `scripts/run_dev_eval.py`
- `scripts/run_pilot.py`
- `scripts/run_experiment_6a.py`
- `scripts/run_experiment_6b.py`
- `tests/test_phase7_reliability.py`
- `docs/PHASE_7_AUDIT.md` (added the provider-status defect confirmed during the failure-path test)
- `docs/PHASE_7_IMPLEMENTATION.md`
- `docs/PRODUCTION_READINESS.md`

## Left unchanged

Prompt v001, the lexicon, schema states, the price table, evaluation v2.1, gold loaders, historical predictions, experiment outputs, and the official test set. README has no new command.

## Tests

`tests/test_phase7_reliability.py` covers empty, non-PDF, and oversized input, a header-only corrupt file that stores and then fails in the parser, duplicate ingestion and blob repair, unsafe names, a failed insert, document-and-field rollback, a legacy database without `prompt_sha1`, a repeated extraction, connection failure without a retry, malformed JSON, the HTTP retry ceiling, timeout and connection classification in the transport, in-flight reservation, a second commit, negative cost, an unexpected exception, provider-failure status, and secret redaction. The suite uses fakes and does not open a network socket to a model API.
