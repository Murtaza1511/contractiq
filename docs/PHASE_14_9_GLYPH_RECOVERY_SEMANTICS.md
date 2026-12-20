# Phase 14.9 glyph recovery semantics

Design only. Recovery is not implemented. `CONTRACTIQ_GLYPH_RECOVERY` is not added. The parser, worker, API, settings, schema, evaluator, and stored results are unchanged. No model was called. The sealed test set was not opened. The 82-contract development split was not parsed.

Three kinds of statement are marked below. **Observed** means the current repository behaves this way. **Decision** means this document chooses it for a future implementation. **Unknown** means it is not settled by inspection or by the synthetic fixtures.

## 1. Current implementation trace

**Observed.** Bounded text is produced in `PdfiumParser.parse` (`src/contractiq/parsing/pypdfium_parser.py`). Each page calls `get_text_bounded()` with no rectangle, so pypdfium2 uses the page box. The strings are joined by `assemble_document` with `PAGE_SEPARATOR` (`\n\f\n`). Offsets on `PageText` index that Python string. They are not PDF coordinates.

**Observed.** `get_text_range` is not called anywhere under `src/`. The study harness calls it. If the one-character rebuild disagrees with `get_text_range`, the harness raises `RuntimeError` and does not return a page.

**Observed.** The worker (`src/contractiq/api/worker.py`) constructs `PdfiumParser()` and passes it to `run_once`. `execute_job` uses that parser or constructs another `PdfiumParser`. `_run` calls `parser.parse(blob)` and then `FullDocumentContext.build(parsed, ...)`. `ExtractionPipeline._window` renders `shown_text` from that context into the user prompt. `reconcile_job` parses the blob again with `PdfiumParser` and runs `assemble_output` against that document. Neither path imports `PdfPlumberParser`.

**Observed.** `src/contractiq/parsing/hybrid.py` can replace a whole page with pdfplumber text only when the pypdfium2 page is under the alphanumeric floor. The worker does not call `build_hybrid`.

**Observed.** `Settings` (`src/contractiq/config.py`) uses `extra="ignore"`. There is no glyph-recovery field. An environment variable of that name is discarded. `.env.example` does not mention it.

**Observed.** `verify_quote` searches the assembled document. `EvidenceSpan` can hold offsets in memory. `executor._field_payload` writes the quote, page number, existence, lexical support, and semantic support. It does not write offsets. `semantic_support` other than `not_evaluated` is rejected by `EvidenceSpan`. Completed `job_results` rows are not rewritten by this phase.

**Observed.** Phase 14.8: `dropped_indices` returns one left-to-right index list. For `aaaa` against `aa` that list is `[2, 3]`, `alignment_count` is greater than 1, and `recover_page` accepts the guess. The quote `aa` is then `ambiguous` under `search_occurrences`, which reports non-overlapping hits. A confirmation string `.eciton` against `notice.` is refused. A line at y=-20 whose boxes are all below the page was inserted in full by the harness. A line at y=-2 dropped only the period. Both readers mapped an ASCII apostrophe in a generated file to U+2019.

## 2. Decisions

### Decision 1 — Alignment

**Decision.** An insertion is accepted only when there is exactly one index set. The same recovered characters at two different offsets are a refusal.

A character alignment is one set of indexes in the pdfium text-page string such that deleting those indexes, and no others, yields the bounded string code point for code point. Repeated characters do not get a special rule. `aaaa` against `aa` has more than one such set, so the page is refused even though every set would splice back to the string `aaaa`. The offset of the original `aa` would move or not depending on which set was chosen. That is a guess. It is not allowed.

Order is part of identity. If the confirmation string is the reverse of the text page, or any other order, it is not the same insertion sequence. The page is refused. The bounded string is kept. This covers the 90-degree fixture whose pdfplumber text was `.eciton` / `detatoR`, and the top-edge fixture that stayed `Rota`.

Unicode normalization, case folding, and curly-quote folding are not applied. The only character removed before the pdfplumber comparison is U+000D, and it is removed from both strings only for that comparison. Alignment indexes are computed on the pdfium strings with carriage returns still present. A U+2019 in the text page and a U+0027 in the confirmation string refuse the whole page, including a period that would otherwise have matched.

Evidence that is sufficient, all of it required:

1. The text-page index rebuilds `get_text_range`.
2. `alignment_count` of the text-page string against the bounded string is 1.
3. Every dropped glyph passes the geometry rule in Decision 2.
4. After removing U+000D only, pdfplumber's extra characters equal that dropped sequence and nothing else.
5. Splicing those characters at the unique bounded indexes reproduces the text-page string.

Examples:

| Case | Text page | Bounded | Confirmation | Result |
| --- | --- | --- | --- | --- |
| Accepted | `notice.` | `notice` | `notice.` | Insert the one period at the unique index. |
| Rejected, order | `notice.` | `notice` | `.eciton` | Refusal. Text stays `notice`. |
| Ambiguous | `aaaa` | `aa` | `aaaa` | Refusal. More than one index set. The string `aaaa` is not written. |
| Rejected, punctuation | `party` + U+2019 + `s notice.` | same without the period | `party's notice.` with U+0027 | Refusal. The period is not inserted. |
| Accepted, newline only differs | pdfium `...\r\n...` plus one dropped period | bounded without that period | pdfplumber `...\n...` plus that period | The period may be inserted. Carriage returns in the bounded string stay. |

### Decision 2 — Which glyphs are eligible

**Decision.** Policy C. A dropped glyph may be recovered only when its box is outside the page and, in text-page index order, its dropped run touches a glyph that bounded extraction kept. Fully off-page text with no kept neighbor is not recovered.

Policy A, partial clips only, does not match the fictional page. The two dropped periods sit entirely past x=612. The straddling `e` and `s` were outside by the 0.5-point test and were still present in the bounded string. Restricting recovery to boxes that intersect the page would leave those periods dropped.

Policy B, any outside glyph including a fully off-page line, is what the harness did at y=-20. That restores a line the page box excluded completely. A slug, a bleed mark, or a comment placed off the media box would come back into the document string. The synthetic fixtures do not show how often CUAD files contain that kind of text. They are not evidence that Policy B is safe.

Policy C is the restriction this design chooses:

- Outside means the pdfium box passes the page box by more than 0.5 points on the left, right, top, or bottom. The page box is `get_bbox`. The same test applies to all four edges. There is no per-edge exception.
- The dropped index set must already be unique (Decision 1).
- Every dropped glyph must be outside. A dropped glyph whose box is inside the page refuses the page (`interior_drop`).
- Dropped indexes are grouped into contiguous runs. A run is eligible only when at least one end has a neighbor index that exists and was kept. A kept carriage return or line feed counts as a neighbor.
- If any run has no kept neighbor, the page is refused (`isolated_off_page`). Nothing from that page is inserted.
- An empty bounded string has no kept glyph, so a fully off-page line is refused. The y=-20 probe falls here.

The fictional periods qualify under this rule: each is outside, the alignment is unique, and each sits next to a kept character. The y=-2 period qualifies for the same reason. The Times-Roman suffix `s notice.` qualifies because it continues a kept line. `LEFT` at the left edge qualifies because it touches the kept `-EDGE-WORD`. The y=-20 line does not qualify.

**Unknown.** Index adjacency can still attach an off-page annotation when pdfium's reading order places it beside body text. That risk is accepted for the shadow measurement and is not treated as proof that the policy is right on CUAD. Shadow reports how many runs were isolated and how many were adjacent. It does not tune the rule.

### Decision 3 — Configuration and execution

**Decision.** Not wired in this phase. The future shape is as follows.

The setting is parsed only in `Settings`, with the alias `CONTRACTIQ_GLYPH_RECOVERY`. Allowed values are `off` and `shadow`. The default, and an unset or blank value, is `off`. The token `on` is reserved and is rejected at startup until a later phase implements it. Any other token is rejected at startup. A typo must not fall through to `off`, because today's `extra="ignore"` already hides unknown variables, and a silent disable would make a shadow run look like a normal run.

Invalid values fail startup with `SystemExit` from the worker, the same way a missing serving budget does. They do not disable the feature quietly.

`off` is the path that exists today. `parser.parse` returns bounded text. pdfplumber is not opened. No recovery log line is written.

`shadow` runs only after a successful `parser.parse` in `_run` and in `reconcile_job`, and before `FullDocumentContext.build` or `assemble_output`. It receives the blob path and the `ParsedDocument` already produced. It returns a metric record. The caller logs that record and discards it. The `ParsedDocument` passed into context, the prompt, evidence search, and `_result_row` is the object `parse` returned. Shadow must not assign `parsed.text`, must not replace page strings, and must not change quotes.

pdfplumber is opened only for a page that already has a unique dropped set whose glyphs are outside. Pages with no such set do not open it. A pdfplumber exception, or a page-count mismatch, sets that page to `confirmation_unavailable` and continues with the bounded string. It does not fail the extraction job.

`on` is specified so it is not ambiguous, and it is not authorized. A future phase that implements it would build a second document from accepted splices, store both coordinate systems on new rows only, and still leave completed rows untouched. Until that phase, startup rejects `on`.

Shadow log fields are counts, durations, a page number, a status code from the list below, and the two library versions. No page text, quote, glyph, code point, filename, or prompt. `document_id` may appear only because existing job logs already bind a job to its document hash. The recovery record itself does not repeat extracted field values.

Status codes, one per page: `not_needed`, `index_unsafe`, `alignment_failed`, `ambiguous_position`, `interior_drop`, `isolated_off_page`, `confirmation_unavailable`, `confirmation_mismatch`, `recovered`. `recovered` in shadow means the splice would have been accepted. It does not mean the document changed.

### Decision 4 — Offsets and persistence

**Decision.** For the initial implementation, which is shadow only, recovered offsets are transient. They are not written to `job_results`, `fields_json`, or the API response.

**Observed.** Stored results already omit character offsets. Existing completed rows stay immutable because shadow does not call `complete_job` and does not update `fields_json`.

The bounded string remains the only coordinate system for evidence. Quotes are never rewritten to include a recovered character. A period that was not in the model's quote is not added to the quote.

Transient diagnostics may compute the offset map in memory: an insertion before old index `k` shifts a start when `k <= start` and shifts an exclusive end when `k < end`. That map is used to count, in the shadow report, whether a quote that is exact on the bounded string would stay exact on the recovered string. The count is a number. The quote is not stored in the report.

**Decision, deferred.** Persisting a second coordinate system is option B and belongs only to a future `on` phase. That phase would add optional fields, keep schema reads of old rows valid, and would not backfill old jobs. Offsets would be recorded both page-local and document-global, for the bounded string and the recovered string, and would be meaningful only together with `parser_name`, `parser_version`, and the recovery status. This phase does not add those fields.

The trade-off of staying transient: a shadow run can be repeated from the same PDFs and the same code, but a single extraction result cannot later show the recovered offsets. That is acceptable because shadow is not allowed to change the result. The loss of durability is the point of not touching stored rows.

### Decision 5 — Shadow study protocol

**Decision.** This protocol is not executed here.

Inputs. The 82 entries under `dev` in `data/manifests/dev_split.json`. Seed `20261211`, `dev_size` 82. PDFs are the files in `data/raw/cuad/dev_pdfs` chosen the way `scripts/run_dev_eval.py` chooses them: `csv_filename`, otherwise the one file whose normalized name equals `contract_id`. Before parsing, each file's SHA-256 must match `data/manifests/dev82_pdf_checksums.json`. The manifest and the checksum file are read and not rewritten. `test.json` and `CUADv1.json` are not opened. `dev_train` is not included.

Parser versions recorded on the run: pypdfium2 5.15.2 and pdfplumber 0.11.11, read from the installed packages at runtime. If either version differs, the run stops before parsing.

Baseline. For each PDF, `PdfiumParser().parse` is the baseline. Its `text` is hashed with SHA-256. Shadow then runs on a copy of the inputs and must leave that parse object unchanged. After shadow, the hash is computed again. A mismatch stops the run.

A candidate is a glyph in the unique dropped set that Decision 2 marks eligible. Pages that fail uniqueness, interior drop, isolation, index safety, or confirmation are rejections, not candidates that were accepted.

Metrics, per page and summed, with no document text:

- pages parsed
- pages with an outside box
- pages with a unique dropped set
- glyphs dropped
- glyphs accepted
- pages by status code
- pages opened in pdfplumber
- pdfium milliseconds, pdfplumber milliseconds, splice milliseconds

Quote proof, without gold labels. On the baseline document, collect every span that `verify_quote` would call exact if searched, by re-searching the baseline string for each stored quote only when a prior extraction result is already on disk. Do not create new extractions. If no stored quote exists for a development PDF, the proof for that file is the text hash alone. For files that do have a prior result, every quote with existence `exact` must still be `exact` on the baseline string after shadow, at the same offsets, and must not become `ambiguous`. This check reads the bounded string. It does not decide which glyphs to insert.

Extraction input. Hash `shown_text` from `FullDocumentContext` built on the baseline document before and after shadow. The hashes must match. The model is not called, so no prompt is sent.

Stored results. Record the SHA-256 of `job_results.fields_json` for any local serving database the operator points at, before and after. The shadow script must not open that database for writing. A change stops the run and is a failure of the script, not a recovery result.

Log inspection. The script writes a metrics file of integers, status codes, versions, and the contract id from the manifest. A separate scan rejects the file if any string contains whitespace, is longer than 32 characters, or equals a substring of the parsed page longer than one character. Serving-style log lines from a future worker use the same rule. The scan is automatic and is part of the run, not a manual sample.

Gold labels. Not an input to recovery. A later offline note may compare accepted glyphs with gold text. That note is not part of the shadow decision and is not run in the implementation phase that only produces the metrics.

Stopping and rollback. Stop on a checksum mismatch, a parser-version mismatch, a baseline text hash change, a `shown_text` hash change, a `fields_json` hash change, a log-scan failure, or an uncaught exception. Rollback of a future worker is: set the setting to `off`, restart the worker, leave completed jobs as stored. The research script has nothing to roll back in the database if it never writes one. Partial metrics files are kept and marked `stopped`.

## 3. Acceptance and rejection rules

Apply these in order. The first match decides the page. Later rules do not run.

1. If the text-page index does not rebuild `get_text_range`, status `index_unsafe`. Bounded text stays.
2. If the bounded string is not a subsequence of the text page, status `alignment_failed`.
3. If more than one index set produces the bounded string, status `ambiguous_position`. Do not pick the left-to-right set.
4. If there are no dropped indexes, status `not_needed`. Do not open pdfplumber.
5. If any dropped glyph is inside the page box, status `interior_drop`.
6. If any contiguous dropped run lacks a kept neighbor index, status `isolated_off_page`.
7. Open pdfplumber for this page only. On exception or page-count mismatch, status `confirmation_unavailable`.
8. Remove U+000D from both the bounded string and the pdfplumber string. If the extra pdfplumber characters are not exactly the dropped characters, status `confirmation_mismatch`.
9. Otherwise status `recovered`. The in-memory splice is the diagnostic string. In shadow it is not assigned back to the document.

## 4. Configuration and execution

Section 2, Decision 3 is the architecture. The first implementation that follows this document may add the setting and the shadow call. It may not implement `on`. It may not change `PdfiumParser.parse`.

## 5. Offset and persistence contract

Section 2, Decision 4 is the contract. Shadow persists nothing about glyphs. Existing rows stay as written.

## 6. Shadow-study protocol

Section 2, Decision 5 is the protocol. It is designed and not run.

## 7. Security and privacy

**Decision.** Shadow logs and the metrics file carry counts, durations, status codes, library versions, and the contract id already present in `dev_split.json`. They do not carry page text, quotes, glyph characters, code points, or filenames beyond that manifest id.

The serving worker already logs `document_id` and `job_id` on `job_finished`. A future shadow line may include those two identifiers and the metric fields. It must not include `shown_text`, the model response, or evidence quotes. Log level does not relax this. Debug is not an exception.

pdfplumber and pypdfium2 run locally on the PDF. No provider request is added. Shadow must not call `render_user` a second time with a different string, and must not call the model.

Checksum verification reads local files. It does not upload them.

## 8. Remaining unknowns

**Unknown.** How many of the 82 development PDFs have glyph boxes outside the page box. Not measured.

**Unknown.** Whether `get_text_range` fails its UCS-2 rebuild on any of those files.

**Unknown.** Whether pdfium reading order places intentional off-page marks next to body text often enough that Policy C still recovers them.

**Unknown.** Whether 0.5 points is the right tolerance on those files. It is the tolerance used on the fictional page and the synthetic fixtures. It is not re-fit here.

**Unknown.** Whether a future `on` mode would change extraction quality. This document does not authorize that mode, and one fictional page is not that evidence.

## 9. Go / no-go

The specification is internally consistent. Alignment no longer depends on which function is asked. A unique index set is required, so `aaaa` against `aa` is a refusal. Fully off-page lines with no kept neighbor are a refusal. The fictional periods remain eligible because they touch kept characters. Shadow cannot change the bounded document, the prompt, or stored rows. `on` is specified and rejected at startup until a later phase.

**Decision.** A future shadow-only implementation of this specification is authorized. Implementing it is not part of this phase.

**Decision.** `on`, a schema change, and any rewrite of `job_results` are not authorized.

This document does not claim that shadow will be clean on the 82-contract split. That is what the protocol is for, after it is implemented and then run.
