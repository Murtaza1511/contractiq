# Phase 15.1 glyph recovery shadow study

Measurement only. The frozen 82-contract development split was parsed with `PdfiumParser` and passed through `_maybe_shadow`. No glyph was accepted. No recovered character was written into a document, a context window, or `job_results`. `on` was not enabled. No model was called. Gold labels were not loaded. `test.json` and `CUADv1.json` were not opened.

## Dataset and checksums

The split is `data/manifests/dev_split.json`, seed `20261211`, `dev_size` 82. The `dev` list has 82 entries and 82 distinct contract ids. The checksum file `data/manifests/dev82_pdf_checksums.json` has the same 82 filenames. `data/raw/cuad/dev_pdfs` contains 82 PDFs, and each manifest filename resolves to one of them.

SHA-256 and byte size matched the checksum file for all 82 files. Checksum mismatches: 0. Failed documents: 0. Processed documents: 82 of 82.

Parser source still calls `get_text_bounded`. It does not call `get_text_range`.

## Environment

The study process set `CONTRACTIQ_GLYPH_RECOVERY=shadow` and constructed `Settings` without reading `.env`. The loaded value was `shadow`. `.env` was not edited.

`Settings(glyph_recovery="on")` raises a validation error whose message says `on` is not supported. `load_settings()` then raises `SystemExit` with that same message. `on` is not implemented.

Library versions, read from the installed packages and required before parsing:

| Package | Version |
| --- | --- |
| pypdfium2 | 5.15.2 |
| pdfplumber | 0.11.11 |

`contractiq.extraction.openrouter` was not imported. The script does not construct a provider client.

Command:

```text
.venv/bin/python scripts/study_glyph_shadow_15_1.py
```

The script sets the shadow environment itself. It calls `PdfiumParser.parse`, then `_maybe_shadow`, which calls `inspect_document`. Extraction, scoring, and `reconcile_job` were not called.

## Execution

For each PDF the harness hashed `ParsedDocument.text` and the `FullDocumentContext` shown text, called `_maybe_shadow`, and hashed both again. The shadow report was taken from the object `log_shadow` received. That is the same report the worker would log. The report was not kept on the document.

A second pass called `_inspect_pdfium_page` and `classify_alignment` again to explain the two refusal statuses. Its page-status totals matched the first pass: 1558 `not_needed`, 100 `alignment_failed`, 7 `interior_drop`. The second pass did not change any acceptance count.

## Coverage

| Measure | Count | Denominator |
| --- | ---: | --- |
| Expected documents | 82 | frozen `dev` list |
| Processed documents | 82 | expected documents |
| Failed documents | 0 | expected documents |
| Checksum mismatches | 0 | 82 checksum entries |
| Pages inspected | 1665 | pages returned by the bounded parse |

Every document has at least one `not_needed` page. 35 of 82 documents also have a page in some other status. 47 of 82 documents are `not_needed` on every page.

## Candidate detection

An eligible candidate is a glyph in a unique dropped set that is outside the page and touches a kept character. Only those pages open pdfplumber. The production report stores glyph counts for those pages.

| Measure | Count | Denominator |
| --- | ---: | --- |
| Documents with an eligible page | 0 | 82 documents |
| Pages with eligible glyphs | 0 | 1665 pages |
| Eligible candidate glyphs | 0 | glyphs on pages that opened pdfplumber |
| Eligible candidate runs | 0 | contiguous dropped runs on those pages |
| Glyphs accepted | 0 | eligible candidate glyphs |
| Pages accepted (`recovered`) | 0 | 1665 pages |

pdfplumber was opened 0 times and `extract_text` was called 0 times.

Pages by status, across 1665 pages:

| Status | Pages | Documents with at least one such page |
| --- | ---: | ---: |
| `not_needed` | 1558 | 82 |
| `alignment_failed` | 100 | 34 |
| `interior_drop` | 7 | 5 |
| `ambiguous_position` | 0 | 0 |
| `index_unsafe` | 0 | 0 |
| `isolated_off_page` | 0 | 0 |
| `confirmation_unavailable` | 0 | 0 |
| `confirmation_mismatch` | 0 | 0 |
| `recovered` | 0 | 0 |

Four documents contain both an `alignment_failed` page and an `interior_drop` page, so the union is 35 documents rather than 39.

The production glyph counter stays at 0 for a page that is refused before confirmation. A replay of the same alignment and box checks, whose statuses matched the table above, describes the 7 `interior_drop` pages:

| Replay measure | Count | Denominator |
| --- | ---: | --- |
| Dropped glyphs | 56 | glyphs in the unique dropped sets of these 7 pages |
| Glyphs inside the page box | 56 | those 56 glyphs |
| Glyphs outside the page box | 0 | those 56 glyphs |
| Contiguous dropped runs | 31 | runs on these 7 pages |
| Pages whose dropped glyphs are all inside | 7 | these 7 pages |
| Pages with a mix of inside and outside glyphs | 0 | these 7 pages |

Those 56 glyphs were refused. They are not eligible candidates and they were not sent to pdfplumber.

The 100 `alignment_failed` pages are not insertion sets. A re-read of `get_text_bounded` matched the parsed page on every page, so none of the 100 is a parse that changed between the baseline and the shadow re-open. The text-page index rebuilt `get_text_range` on every page (`index_unsafe` is 0). The bounded string is not a subsequence of the text page:

| Length relationship | Pages | Denominator |
| --- | ---: | --- |
| Text page shorter than the bounded string | 0 | 100 `alignment_failed` pages |
| Same length, strings differ | 97 | 100 `alignment_failed` pages |
| Text page longer, bounded string still not a subsequence | 3 | 100 `alignment_failed` pages |

Same length means the difference is not an inserted edge glyph. The 3 longer pages also fail the subsequence rule, so they have no unique dropped set to confirm.

## Confirmation and ambiguity

| Measure | Count | Denominator |
| --- | ---: | --- |
| Unique embeddings confirmed by pdfplumber | 0 | 1665 pages |
| Ambiguous alignments | 0 | 1665 pages |
| pdfplumber disagreements | 0 | 1665 pages |
| Reversed reading-order refusals | 0 | pages that reached confirmation |
| Interior-drop refusals | 7 | 1665 pages |
| Fully off-page refusals | 0 | 1665 pages |
| Document-level shadow exceptions | 0 | 82 documents |
| Pages with `confirmation_unavailable` | 0 | 1665 pages |

Reversed confirmation is not its own status. It is a `confirmation_mismatch` when pdfplumber text does not reproduce the dropped characters. pdfplumber was not called, and `confirmation_mismatch` is 0, so no reversed string was accepted or compared.

## Performance

Bounded parsing and shadow inspection were timed separately. Shadow wall time wraps `_maybe_shadow`. The production counters are the integers `inspect_document` stores.

| Clock | Total | Mean per document | Median per document | Denominator |
| --- | ---: | ---: | ---: | --- |
| Bounded parse | 2556.669 ms | 31.179 ms | 13.186 ms | 82 documents |
| Shadow wall time | 15254.826 ms | 186.034 ms | 124.333 ms | 82 documents |
| Production `duration_ms` | 15127 ms | | | 82 documents |
| Production `pdfium_ms` | 14303 ms | | | 82 documents |
| Production `pdfplumber_ms` | 0 ms | | | 82 documents |

Mean shadow time per inspected page is 9.162 ms (15254.826 / 1665). A median of individual page durations was not measured. `inspect_document` records one integer per document, not one timer per page.

pdfplumber invocations: 0 pages, 0 documents.

Documents with zero shadow overhead: 0 of 82. Shadow ran on every document, and every production `duration_ms` was at least 1. Documents with no pdfplumber work: 82 of 82. That is zero confirmation cost, after a pdfium re-read on every page.

The production total is 128 ms under the wall total because each document duration is truncated to an integer millisecond. `pdfium_ms` is lower again because it sums per-page truncations. `pdfplumber_ms` includes the confirmation re-read of pdfium when a page is confirmed. No page was confirmed, so that inclusion did not add time on this run.

## Non-interference

Checked on all 82 documents:

| Check | Result |
| --- | --- |
| SHA-256 of bounded `text` before and after `_maybe_shadow` | identical on 82 of 82 |
| Page strings before and after | identical on 82 of 82 |
| Object returned by `_maybe_shadow` | the same `ParsedDocument` on 82 of 82 |
| SHA-256 of `FullDocumentContext` shown text, including the fit flag | identical on 82 of 82 |
| Eligible glyphs copied into the context | 0 glyphs, because none were accepted |

`FullDocumentContext.build` was called from the harness. `_run` was not called, so no job was created and no prompt was sent.

`job_results` was opened read-only, hashed on `job_id` plus `fields_json`, and hashed again after the run. No connection was writable. `complete_job` was not called.

| Database | `job_results` rows | Hash after the run |
| --- | ---: | --- |
| `data/phase85_drills/serving/serving.sqlite` | 0 | unchanged |
| `data/phase85_live/serving/serving.sqlite` | 8 | unchanged |
| `data/phase85_preflight/serving/serving.sqlite` | 0 | unchanged |
| `data/phase85_preflight3/serving/serving.sqlite` | 0 | unchanged |
| `data/phase85_preflight_run/serving/serving.sqlite` | 0 | unchanged |
| `data/phase85_process/serving/serving.sqlite` | 0 | unchanged |
| `data/phase85_reconcile/serving/serving.sqlite` | 9 | unchanged |
| external demo serving database | 1 | unchanged |

`reconcile_job` returns before parsing unless the job status is `outcome_unknown`. `completed` has no legal transition, and `complete_job` inserts a row only after that transition check. This study did not call `reconcile_job`. The hashes above are the check that existing rows stayed as stored. Quotes and page numbers live inside `fields_json`; an unchanged hash means they were not rewritten.

## Privacy

The run wrote 82 JSON log lines, one `glyph_shadow` line per document. The line carries counts, status codes, durations, the two library versions, `job_id` `phase151`, and a 32-character document hash. It does not carry page text, glyph characters, quotes, field values, PDF filenames, PDF paths, or exception messages.

The scan of those lines found no unexpected string, no `.pdf`, no `dev_pdfs`, and no `sk-` marker. No 32-character document hash occurred inside a bounded document. The only vocabulary token that also occurs inside some bounded document is the log level `info`. The log value is the level name.

No shadow exception was logged, so no exception class name or exception message was recorded. The stdout of the study is the aggregate JSON. This document keeps those aggregates and does not list filenames.

## Implementation audit

Leftmost-versus-rightmost comparison. For a subsequence embedding, one index set exists when the greedy leftmost embedding and the greedy rightmost embedding are the same indexes. The study compared `classify_alignment` with a dynamic-programming count of embeddings, capped at 3, on 509 strings: the empty strings, the `aaaa`/`aa` case, the short fixture cases, and 500 random strings from seed `20261211`. Status and count agreed on all 509. The 82 contracts were not re-counted with that dynamic program. On those contracts the function returned `ambiguous_position` for 0 pages. The 100 `alignment_failed` pages have no embedding, so they are outside the uniqueness question.

Exception class names. `_maybe_shadow` logs `type(exc).__name__` and does not log the message. `inspect_document` raises `RuntimeError` with a fixed sentence if the frozen document text changes. No exception class in this path is built from page text. This run raised no shadow exception. `ParsedDocument` is frozen, and the text hash did not change.

Reconciliation. See the stored-result section. Shadow does not update a completed row. The study did not reconcile any job.

pdfplumber scope. Opens and `extract_text` calls were both 0, matching the 0 pages whose report says pdfplumber was opened.

Timing. The parse timer stops before `_maybe_shadow`. The production report then splits its own integer duration into `pdfium_ms` and `pdfplumber_ms`.

No safety check failed, and production code was not changed.

## Failures and limitations

No document failed preflight or parsing.

`PageShadow` does not store dropped runs or glyph counts for a page refused before confirmation. The 56 interior glyphs and 31 runs come from the replay, not from the logged counter. The logged candidate glyph count is 0.

The per-page median is not available from the production timer.

`get_text_range` and `get_text_bounded` disagree on 100 pages without yielding an eligible insertion. This study did not record the characters that differ.

The 0.5-point edge rule was not refit. It had no outside glyph to accept on this split.

Gold text was not compared with these refusals.

## Recommendation

No-go for enabling glyph recovery, and no-go for implementing `on`.

Across 1665 pages, the shadow rules found 0 eligible glyphs and accepted 0. The 7 interior pages drop 56 glyphs that sit inside the page box. The 100 alignment failures are not unique insertions. Useful recovery was not demonstrated.

The off-by-default shadow path left bounded text, extraction context, and stored `job_results` unchanged on this split. That is a safety result for the diagnostic. It is not evidence for a parser change.
