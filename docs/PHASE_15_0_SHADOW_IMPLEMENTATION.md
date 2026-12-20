# Phase 15.0 shadow implementation

Shadow measurement is implemented. `PdfiumParser.parse` still calls `get_text_bounded`. Recovered characters are not written into the document, the prompt, evidence quotes, or `job_results`. `on` is not implemented. The 82-contract shadow study was not run. No model was called.

## Files

- `src/contractiq/config.py` adds `CONTRACTIQ_GLYPH_RECOVERY`.
- `src/contractiq/parsing/glyph_shadow.py` is the measurement. It is not called when the setting is `off`.
- `src/contractiq/api/executor.py` calls it from `_run` and from `reconcile_job`.
- `src/contractiq/api/worker.py` turns an illegal value into `SystemExit` at startup.
- `tests/test_glyph_shadow_15_0.py` covers the new path.
- `tests/test_parser_recovery_14_8.py` now expects the setting to exist. It previously asserted the name was absent.

`.env.example` was not given this variable. The default remains `off`.

## Configuration

The setting is `glyph_recovery`, alias `CONTRACTIQ_GLYPH_RECOVERY`.

A missing value, `None`, or a blank string is `off`. Other values are stripped and compared in lowercase. `off` and `shadow` are accepted. `on` raises `CONTRACTIQ_GLYPH_RECOVERY=on is not supported`. Any other token raises `CONTRACTIQ_GLYPH_RECOVERY must be off or shadow`.

The worker loads settings through `load_settings`. If the only validation error is this setting, the process exits with `SystemExit` and that message. The API constructs `Settings` directly, so the same illegal value fails API startup as a validation error.

`off` does not open pdfplumber and does not write a shadow log line.

## Execution

`_run` parses the blob, then calls `_maybe_shadow`, then builds `FullDocumentContext` from the same `ParsedDocument`. `reconcile_job` does the same call after its parse and before `assemble_output`. Both paths share `_maybe_shadow`. There is not a second recovery policy.

`_maybe_shadow` returns the parsed object unchanged. On an unexpected exception it logs `glyph_shadow_failed` with `error_type` set to the exception class name, and still returns the original document. The exception text is not logged. The extraction job continues on the bounded parse.

`ParsedDocument` does not carry glyph boxes. Shadow re-opens the PDF with pypdfium2 to read `get_text_range` and the character boxes. If that bounded string differs from the page text already on the parsed document, the page is `alignment_failed` and pdfplumber is not opened.

## Rules

Applied in order, per page. The first match stops the page.

1. The one-character text-page rebuild must equal `get_text_range`, with one Python character per pdfium index. Otherwise `index_unsafe`.
2. The bounded string must be a subsequence of the text page. Otherwise `alignment_failed`.
3. The leftmost and rightmost embeddings of that subsequence must be the same indexes. Otherwise `ambiguous_position`. `aaaa` against `aa` is this case. The left-to-right guess from the Phase 14.6 harness is not used.
4. No dropped indexes means `not_needed`. pdfplumber stays closed.
5. A dropped glyph whose box is inside the page box by more than 0.5 points is `interior_drop`.
6. A contiguous dropped run must touch a kept index, including a kept carriage return or line feed. A fully off-page line, whose bounded string is empty, is `isolated_off_page`. pdfplumber stays closed.
7. Only then is pdfplumber opened, and only for that page. An exception or a different page count is `confirmation_unavailable`.
8. U+000D is removed from both strings for the comparison and for nothing else. The extra pdfplumber characters must be exactly the dropped characters, and splicing them back must reproduce the text-page string. Otherwise `confirmation_mismatch`.
9. Otherwise the page is `recovered` in the count. The splice is not stored and is not assigned to the document.

A 90-degree line whose bounded prefix can be aligned in more than one way stops at `ambiguous_position`. It does not reach the reversed pdfplumber text. Reversed confirmation is still refused when the alignment is unique: a mocked pdfplumber string `.eciton` against `notice.` is `confirmation_mismatch`.

## Logging

One `glyph_shadow` line per document. Fields are `job_id`, `document_id`, `pages_inspected`, `pages_with_candidates`, `candidate_glyphs`, `accepted_glyphs`, `rejected_pages` (reason code to a page count), `ambiguous_pages`, `disagreement_pages`, `duration_ms`, `pdfium_ms`, `pdfplumber_ms`, and the two library versions.

The line does not include page text, glyph characters, quotes, field values, filenames, or exception messages. `rejected_pages` keys are the status codes above. A failure before a report exists logs `glyph_shadow_failed` with `error_type` only.

This is one aggregate line, not one line per page. Per-page status is counted into `rejected_pages` and then discarded with the report.

## Tests

```text
.venv/bin/pytest -o addopts= --tb=line -q
251 passed, 1 warning in 5.07s
```

The warning is the existing Starlette `TestClient` deprecation.

Covered here: default and explicit `off`, explicit `shadow` through the reconcile comparison, invalid values, `on` rejected at worker startup, no pdfplumber call when there is no candidate, a unique bottom-edge period counted as recovered while the context text stays the bounded string, ambiguous alignment, reversed confirmation, a fully off-page line, the Times-Roman clip, an apostrophe code-point mismatch, a pdfplumber exception that does not change the bounded string or appear in the log, field payloads without offsets, and a completed reconcile that is not rewritten and matches the `off` result.

## Known limitations

`get_text_range` is still UCS-2. A page whose index does not rebuild is `index_unsafe`, not a guess.

The 0.5-point edge test is the one from the fictional page. It was not refit.

Index adjacency can still sit next to an off-page mark when pdfium orders that mark beside body text. Shadow counts those pages. It does not change the rule.

`on` is unsupported. Setting it stops the worker.

## Future 82-contract study

Not run in this phase, and no runner was added. When it is run, the process environment is:

```text
CONTRACTIQ_GLYPH_RECOVERY=shadow
```

Inputs are the 82 `dev` entries in `data/manifests/dev_split.json` (seed `20261211`), the PDFs in `data/raw/cuad/dev_pdfs`, and `data/manifests/dev82_pdf_checksums.json`. Parser versions are whatever `pypdfium2` and `pdfplumber` report at runtime. The study calls `inspect_document` on a `PdfiumParser` result and checks that `document.text` is unchanged. It does not call a model, does not open `test.json` or `CUADv1.json`, and does not write `job_results`. The protocol for hashes, quote checks, and stopping is `docs/PHASE_14_9_GLYPH_RECOVERY_SEMANTICS.md`.

## Deviations from Phase 14.9

The setting is matched after strip and lowercase. Phase 14.9 named the tokens but did not say `Shadow` was distinct from `shadow`.

The log is one aggregate record per document. Phase 14.9 also allowed a page number on a per-page line. Page numbers are not logged. Reason codes are counts instead.

Uniqueness is the leftmost embedding compared with the rightmost. That is the same condition as one index set, and it is what refuses `aaaa` against `aa`. It is not the quadratic counter in the study harness.

The Phase 14.8 test that asserted the setting was absent now asserts that `shadow` loads and `on` does not.
