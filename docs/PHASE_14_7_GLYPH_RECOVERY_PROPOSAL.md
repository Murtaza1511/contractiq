# Phase 14.7 glyph recovery proposal

This is a proposal. No parser, schema, prompt, or evaluator code was changed. No model call was made. Historical experiment files were not edited.

Phase 14.6 is the evidence this proposal is allowed to use. That study kept pypdfium2. On the fictional demo, eight glyph boxes crossed the 612-point edge and bounded extraction dropped two periods. Both periods were still in the pdfium text page, and pdfplumber had them too. pdfplumber reversed a 90-degree line. The conservative splice refused that page, left a repeated sentence ambiguous, and did not invent a character the text layer lacked. Eleven experimental tests passed. Those tests are not a production suite, and one fictional page is not a reason to turn recovery on.

The production parser stays `PdfiumParser.parse`, which calls `get_text_bounded`. The thin-page selector in `src/contractiq/parsing/hybrid.py` is a different mechanism. It replaces a whole page when the text is below the alphanumeric floor. This proposal does not change that selector and does not send clipped pages to OCR.

## 1. Architecture

### Primary parser

pypdfium2 5.15.2 remains the only parser whose string becomes the document. `get_text_bounded` remains the primary read. `get_text_range` is a diagnostic read of the same text page, used to see which glyphs the rectangle dropped. It is not a second document.

`get_text_range` is UCS-2. Before any splice, the implementation rebuilds the text page by reading one character at a time and compares that string to `get_text_range`. If they differ, the page is not recovered.

pdfplumber 0.11.11 is a confirmation reader. It never becomes the page text. Its line endings, word order, and boxes are not copied in.

### Boundary detection

For each glyph, compare its pdfium box to the page box with a tolerance of 0.5 points, the tolerance used in Phase 14.6. A glyph is outside when its right edge passes the page's right, its left edge is before the page's left, or its top or bottom passes the corresponding edge.

An outside box is not a missing character. On the fictional page, six of the eight outside boxes were still present in the bounded string: the final `e`, the final `s`, and the carriage return and line feed after each clipped line. Only the two periods were absent.

### Candidate characters

Align the text-page string to the bounded string. A candidate is an index that must be skipped for the bounded string to be a subsequence of the text page. If the bounded string is not a subsequence, there are no candidates and the page stays bounded.

Every candidate must also be outside the page. A dropped glyph whose box is inside the page is not an edge clip. The page stays bounded.

The alignment must be unique. If more than one set of indexes can explain the bounded string, the page stays bounded. Phase 14.6 used a single left-to-right pass. That pass is not sufficient for production when two alignments exist. The regression suite includes that case. The implementation does not choose one.

### pdfplumber confirmation

pdfplumber is opened only for a page that has at least one candidate. Pages with no candidates do not pay for a second parse.

Confirmation compares code points. The only character ignored in that comparison is U+000D, because pdfium writes `\r\n` and pdfplumber writes `\n`. There is no case folding, no Unicode normalization, and no curly-quote folding. The fictional page's U+2019 apostrophes matched without folding. A page where the two readers disagree on an apostrophe, a dash, or any other character is not recovered, even if the clipped period would have matched on its own.

pdfplumber must insert exactly the candidate characters, in the same order, and no others. Equality of the whole insertion is required. A prefix match is not enough.

### Exact-character recovery

Accepted characters are inserted into a copy of the bounded string at the unique aligned index. The bounded string is retained. The recovered string is the bounded string plus those insertions. The two strings are not concatenated. pdfplumber's full page is never appended.

A character that is absent from the pdfium text page is not inserted, including punctuation pdfplumber alone suggests.

On refusal, the recovered string is the bounded string and the candidate list is kept as a refusal record.

### Position and provenance

Each accepted character records the pdfium box that justified the drop: left, bottom, right, top, and which edges it crossed. pdfplumber's box is not the geometry record. On the fictional page those boxes were not the same numbers.

Provenance for an accepted character is `pdfplumber_confirmed`. Provenance for every other character is `pypdfium2`. Page numbers do not change. A recovery on page 2 does not alter page 1, which is what the two-page fixture showed.

### Ambiguity

Quote search is unchanged. A quote that occurs twice still returns `ambiguous` and still stores no offset. Recovery must not add a second copy of a sentence. The repeated-sentence fixture stayed at two copies.

If the glyph alignment itself is ambiguous, nothing is inserted. That is a parser decision, separate from quote ambiguity.

### Failure and fallback

Any failure leaves `ParsedDocument.text` equal to today's bounded text.

| Condition | Status |
| --- | --- |
| No dropped glyphs | `not_needed` |
| Text-page index does not rebuild `get_text_range` | `index_unsafe` |
| Bounded text is not a subsequence | `alignment_failed` |
| More than one alignment | `ambiguous_position` |
| A dropped glyph is inside the page | `interior_drop` |
| pdfplumber cannot be read, or the page counts differ | `confirmation_unavailable` |
| pdfplumber does not insert exactly those characters | `confirmation_mismatch` |
| Inserted, and the checks above passed | `recovered` |

`confirmation_mismatch` is the rotated-page result. Bounded text there was `Rota`. The text page still held the rest of the sentence. pdfplumber returned the sentence reversed. The page stayed `Rota`.

pdfplumber exceptions are caught at the page boundary. They do not fail the extraction job.

## 2. Data model

Evidence offsets index one Python string: the assembled parser text. Today that string is the bounded text. A recovery that rewrites it moves later offsets. Phase 14.6 measured that. The renewal quote stayed at `[500, 613]` because the period was inserted at the exclusive end. The liability quote moved by one, and the audit quote moved by two. The quote strings did not change.

Stored demo rows have a quote and a page number. They do not have character offsets. This proposal does not backfill them and does not rewrite `job_results`.

New extractions, when recovery is off or shadow, keep today's coordinate system. Evidence offsets mean what they mean now.

When recovery is on, a new extraction stores both coordinate systems. Existing rows stay valid because every new field is optional and old JSON omits them.

`EvidenceSpan.quote` remains the model's quote. Recovery does not append a period to a quote to make it match. `semantic_support` stays `not_evaluated`. Recovery is not a semantic judgment and is not written into that field.

Proposed records, attached to the parse rather than folded into the quote:

| Field | Meaning |
| --- | --- |
| `bounded_text` | Original `get_text_bounded` page string. Always stored when a page was considered. |
| `recovered_text` | Bounded text plus accepted insertions, or the same string when nothing was accepted. |
| `bounded_document_char_start`, `bounded_document_char_end` | Offsets in the original string. |
| `recovered_document_char_start`, `recovered_document_char_end` | Offsets in the recovered string. Null when the quote is ambiguous or missing. |
| `page_number` | Unchanged page number. |
| `glyphs` | One entry per candidate: text-page index, the character, the pdfium box, the edges crossed, and whether it was inserted. |
| `method` | `edge_glyph_splice`. No other method is in this proposal. |
| `confirmed_by` | `pdfplumber` and the library version, or null when confirmation did not run. |
| `status` | One of the statuses in the table above. |

The offset map is the one measured in Phase 14.6. An insertion before old index `k` shifts a start offset when `k <= start`, and shifts an exclusive end when `k < end`. The implementation checks that the recovered slice equals the quote. If it does not, the page is refused and the evidence offsets stay on the bounded string.

`parser_name` stays `pypdfium2`. A new optional `recovery_status` on the result says whether the document string is bounded or recovered. Readers that ignore unknown fields still see a pypdfium2 parse.

Schema version stays `1.0.0` until an implementation phase adds these optional fields. That phase has not started.

## 3. Regression suite

These tests are specified here and are not implemented in this phase. The Phase 14.6 tests remain experimental. A future implementation adds the cases below against the flagged parser, with the flag off asserting byte-for-byte equality to today's `PdfiumParser`.

Fixtures are generated PDFs, plus the fictional demo file when it is present. They are not drawn from the sealed test set. The 82-contract development split is a shadow measurement, not a place to tune the splice.

| Test | Fixture | Required result |
| --- | --- | --- |
| Flag off | Any fixture | Document text equals `get_text_bounded`. pdfplumber is not called. |
| Normal margins | 12 pt Helvetica at x=72 | Status `not_needed`. No insertion. |
| Near the right edge | Short string whose boxes stay inside 612 | Status `not_needed`. |
| Near the left edge | Short string at x=4 | Status `not_needed`. |
| Right-edge clip | Line placed so the ending crosses x=612 | Insert only the dropped glyphs. Recovered text equals the text page. Bounded text is unchanged beside it. |
| Left-edge clip | `LEFT-EDGE-WORD` at x=-30 | Insert `LEFT` only. |
| Top edge | 90-degree line that crosses the top, as in Phase 14.6 | Status `confirmation_mismatch`. Text stays the bounded prefix `Rota`. The reversed pdfplumber string is not written. |
| Bottom edge | Horizontal line whose boxes cross y=0 | This case was not measured in Phase 14.6. The test records whether bounded extraction drops those glyphs. Recovery is allowed only when the same confirmation rules pass. A mismatch refuses the page. |
| Rotated, inside the page | `Rotated notice.` at 90 degrees | Text stays `Rotated notice.` pdfplumber's `.eciton` / `detatoR` is ignored. |
| Repeated quotation | The same sentence drawn twice | Two copies. `verify_quote` is `ambiguous` and has no offset, before and after. |
| Missing from the text layer | Bounded and text page are `no`; the confirmation string is `no.` | Status `not_needed` or `confirmation_mismatch`. The period is absent from the result. |
| Several sizes | 8 pt, 14 pt, and 12 pt on one page, as in Phase 14.6 | Only `notice.` from the 14 pt line is inserted. The early quote keeps its offset. The later quote shifts by `len("notice.")`. |
| Second font | Helvetica and Times-Roman on one page, one line clipped | Not measured in Phase 14.6. Same confirmation rules. A font change is not itself a reason to splice. |
| Two pages | Page 1 inside the margins, page 2 clipped | Page 1 has no pdfplumber read. Page 2 may recover. Page numbers stay 1 and 2. |
| Duplicate output | Clipped page | Recovered length equals bounded length plus accepted glyphs. The pdfplumber page is not a suffix of the result. |
| Unicode punctuation | A line that contains U+2019 and a clipped ASCII period, matching the fictional liability line | The apostrophe is not rewritten. Only the period may be inserted, and only if both readers already contain that same U+2019. |
| Apostrophe disagreement | Text page has U+2019 and pdfplumber has U+0027, plus a real clipped period | Status `confirmation_mismatch`. The period is not inserted. |
| Ambiguous position | A text page and a bounded string with two legal alignments | Status `ambiguous_position`. No insertion. |
| Fictional demo | The Phase 14.2 PDF | Eight outside boxes, two recovered periods, twelve quotes still exact, renewal offset unchanged, later quotes shifted by the measured map. |

The flag-off test is the rollback check. It belongs in the suite that guards `src/contractiq/parsing/pypdfium_parser.py`.

## 4. Rollout and rollback

### Flag

`CONTRACTIQ_GLYPH_RECOVERY` has three values: `off`, `shadow`, and `on`. The default is `off`, including `.env.example` and Compose. An empty or unknown value is `off`.

`off` is today's parser. `shadow` computes the recovery record and the metrics, and the document string passed to evidence search stays bounded. `on` uses the recovered string for new extractions only, and stores both offset systems.

### Shadow comparison

Shadow runs on the frozen 82-contract development manifest. It does not run on the sealed test set. For each page it records the status and the counts below. It does not write a new score file over the 82-contract results, and it does not change prompt SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113` or schema `1.0.0`.

For every development contract, shadow checks quote existence against the bounded string and against the recovered string. A quote that is exact on the bounded string must remain exact on the recovered string, or the only difference must be an accepted glyph outside that quote's span. A quote must not become ambiguous. A quote must not disappear.

### Metrics

Counts and durations only:

- pages parsed
- pages with an outside box
- pages with a candidate
- candidates dropped
- glyphs inserted
- pages by refusal status
- pdfium milliseconds, pdfplumber milliseconds, splice milliseconds
- pages on which pdfplumber was opened

The log line does not include page text, quotes, filenames, glyph characters, or code points. It includes the status, the counts, the page number, and the two library versions. That matches the current logging rule that document text is not logged at info level. The same exclusion applies at every level in serving.

CPU time is the cost. This path does not call a model and does not reserve budget. The 10-contract benchmark is the reason pdfplumber stays off the common path: 10.573 seconds against 0.345 seconds for pypdfium2, with the same 172/174 span coverage. Those numbers were not re-measured here. Shadow must show that pdfplumber stays closed on pages with no candidates, and it must publish the added time on the 82-contract development split. This proposal does not invent a millisecond quota. Enabling `on` requires that published number to be accepted in a later phase.

The single fictional timing, about 0.076 seconds for pdfium and 0.013 seconds for pdfplumber on one page, is not that measurement.

### Rollback

Set the flag to `off` and restart the worker. Completed jobs are left as stored. They are not reparsed and their evidence offsets are not rewritten. Jobs still queued parse with the bounded string. No schema migration runs in reverse because old rows were never updated.

Rollback is complete when the flag-off test passes and a new extraction on the fictional PDF has 1017 characters, the current bounded length, rather than 1019.

## 5. Adoption criteria

Recovery stays off until every item below is true. The fictional demo passing is one fixture. It is not this list.

1. The regression suite in this document is implemented and passing, including the bottom edge, the second font, the ambiguous alignment, and the apostrophe disagreement. Those four were not measured in Phase 14.6.
2. Shadow mode has been run on the frozen 82-contract development split. The quote checks in the shadow section hold for every located quote. The sealed test set was not used.
3. The shadow report states how many pages opened pdfplumber, how many glyphs were inserted, how many pages were refused, and the added parse time. Those figures are published before the flag default changes.
4. No development quote that is exact today becomes ambiguous, missing, or relocated into a different sentence.
5. `parser_name` remains `pypdfium2`. The 82-contract micro-F1 figures are not republished as evidence that recovery improved extraction. This change does not retune the prompt or the evaluator.
6. Historical `job_results` rows are unchanged. New optional fields do not make old evidence JSON invalid. Offsets already stored, where any exist, are not rewritten.
7. The default in settings, `.env.example`, and Compose is still `off` until a later phase changes that default on purpose.
8. The rotated refusal is still a refusal. A future change that accepts pdfplumber's order is a different proposal.

Until those are met, the production behavior is the behavior Phase 14.6 left in place.
