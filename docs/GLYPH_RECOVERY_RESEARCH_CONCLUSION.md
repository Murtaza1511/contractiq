# Glyph recovery research conclusion

Closed on 13 December 2026. The optional edge-glyph recovery track is not adopted. `get_text_bounded` remains the production source. This note does not rescore CUAD, does not change a prompt, and does not claim that the parser is perfect.

## Research question

When `get_text_bounded` drops glyphs that sit outside the page box, can a second parser confirm a unique insertion of those glyphs without changing quotes, offsets, or stored results, often enough on the frozen 82-contract development split to justify a production change?

## What Phase 14.6 observed

The corpus was one fictional demo PDF and synthetic fixtures. No model was called. The 10-contract parser benchmark was not re-run. Its result stays 172/174 spans for both pypdfium2 5.15.2 and pdfplumber 0.11.11 after the punctuation profile, in 0.345 seconds and 10.573 seconds.

On the fictional page, bounded extraction dropped two periods that pdfplumber still returned. The stored quotes already matched without those periods. On 90-degree text, pdfplumber reversed the line. Replacing the page would have been worse than the clip. The decision in that study was to keep pypdfium2. One invented page was not a reason to change the parser. Source: `docs/PHASE_14_6_PARSER_RECOVERY_STUDY.md`.

## Proposal and regression gate

Phase 14.7 proposed a flag, `CONTRACTIQ_GLYPH_RECOVERY`, with `off`, `shadow`, and `on`, default `off`. It did not implement the flag. Source: `docs/PHASE_14_7_GLYPH_RECOVERY_PROPOSAL.md`.

Phase 14.8 added four harness cases: a bottom edge, a second font, an ambiguous alignment, and an apostrophe disagreement. It compared the proposal with the code and decided the design was **not ready** for a shadow implementation. The flag was not wired. Source: `docs/PHASE_14_8_GLYPH_RECOVERY_REGRESSION_GATE.md`.

## Phase 14.9 decisions

Phase 14.9 resolved the gate without implementing recovery. The rules that later code follows are:

- An insertion is accepted only when one index set embeds the bounded string in the text page. The leftmost embedding and the rightmost embedding must be the same indexes. `aaaa` against `aa` is a refusal. The left-to-right guess is not used.
- Policy C. Every dropped glyph must lie outside the page box, and its dropped run must touch a character the bounded extract kept. A fully off-page line with no kept neighbor is refused.
- pdfplumber may confirm only that exact insertion. U+000D is the only character ignored in the comparison. Disagreement, including reversed text, refuses the page.
- `off` and `shadow` are the allowed settings. `on` is rejected at startup.
- In shadow, recovered offsets are transient. They are not written to `job_results` or into the extraction context.

Source: `docs/PHASE_14_9_GLYPH_RECOVERY_SEMANTICS.md`.

## Phase 15.0 implementation

Shadow measurement was added behind the flag. The default is `off`. `PdfiumParser.parse` still calls `get_text_bounded`. After a successful parse, and before `FullDocumentContext` or reconciliation assembly, `shadow` may measure and must return the same document. pdfplumber opens only for a page that already has an eligible dropped set. Exceptions in that measurement do not fail the job. `on` fails startup. The 82-contract study had not been run yet. Source: `docs/PHASE_15_0_SHADOW_IMPLEMENTATION.md`.

## Phase 15.1 result

The study is `docs/PHASE_15_1_GLYPH_RECOVERY_SHADOW_STUDY.md`. The runner is `scripts/study_glyph_shadow_15_1.py`. It parsed with `PdfiumParser` and called `_maybe_shadow`. It did not extract, score, or open the sealed test set.

| Fact | Count | Denominator |
| --- | ---: | --- |
| Checksums verified | 82 | 82 frozen development PDFs |
| Documents processed | 82 | 82 |
| Failed documents | 0 | 82 |
| Pages inspected | 1,665 | pages from the bounded parse |
| Eligible pages | 0 | 1,665 pages |
| Glyphs accepted | 0 | eligible glyphs |
| `alignment_failed` pages | 100 | 1,665 pages |
| `interior_drop` pages | 7 | 1,665 pages |
| Interior glyphs in the replay | 56 | glyphs in the unique dropped sets of those 7 pages |
| Interior runs in the replay | 31 | contiguous runs on those 7 pages |
| Interior glyphs outside the page box | 0 | those 56 glyphs |
| pdfplumber opens | 0 | eligible pages |
| Model calls | 0 | this study |
| Bounded-text hashes changed | 0 | 82 documents |
| `job_results` hashes changed | 0 | the serving databases opened read-only |

`not_needed` was 1,558 of 1,665 pages. Ambiguous alignments, fully off-page refusals, confirmation mismatches, and shadow exceptions were 0. Of the 100 alignment failures, 97 have a text page and a bounded string of the same length, and 3 have a longer text page that still does not contain the bounded string as a subsequence. A re-read of `get_text_bounded` matched the original parse on every page.

Library versions were pypdfium2 5.15.2 and pdfplumber 0.11.11. `CONTRACTIQ_GLYPH_RECOVERY=shadow` for the process. `on` was rejected.

## What zero eligible pages does not prove

Zero eligible pages means this rule, on these 1,665 pages, found no dropped glyph that was outside the page, adjacent to a kept character, and uniquely aligned. It does not mean every PDF parser is complete.

The same run still has 100 pages where the bounded string is not a subsequence of `get_text_range`, and 7 pages where a unique dropped set sits inside the page. Those disagreements were refused rather than repaired. The 10-contract benchmark still has 2 of 174 gold spans unresolved (`14t h` against `14th`). OCR was not run. Page images were not compared with the text layer. pdfplumber was not asked to replace a page, because no page qualified. A different corpus, a different pdfium version, or a different page box could produce eligible glyphs. This split did not.

## Why those refusals are not recovery candidates

The approved rule accepts an insertion only after a unique subsequence embedding. An `alignment_failed` page has no such embedding. Ninety-seven of the 100 failures are the same length in both strings, so the difference is not an inserted edge glyph. The other three are longer and still not a subsequence, so there is no unique set of characters to put back. Confirming them with pdfplumber would break the rule that ran before any second parser was opened.

An `interior_drop` page does have a unique dropped set, and the rule still refuses it when any dropped glyph is inside the page box. The replay of those 7 pages found 56 glyphs, all 56 inside, in 31 runs, and 0 outside. Policy C does not recover an interior drop. Treating those 56 glyphs as recovered text would ship a change the acceptance rule forbids.

## Why recovery stays off

No eligible glyph was confirmed. No extraction input changed, so there is no measured gain in quotes or field values. `on` was specified as unsupported until a later phase, and this result does not supply that phase. Enabling recovery would add pdfplumber, a second coordinate system, and a new class of quote drift in exchange for a count of zero on the frozen development split.

The 82-contract v2.1 scores are unchanged by this work. They are not evidence that parsing improved.

## Production decision

- `PdfiumParser.parse` calls `get_text_bounded`. That string is the extraction source.
- `CONTRACTIQ_GLYPH_RECOVERY` defaults to `off`. A missing or blank value is `off`.
- `shadow` remains an optional diagnostic. It logs counts and discards them. It does not insert text into `FullDocumentContext`, the prompt, evidence quotes, or `job_results`.
- `on` is unsupported. Startup fails if it is set.
- Existing stored results stay as written. The shadow study opened serving databases read-only and their `fields_json` hashes matched.

The implementation and the phase reports stay in the tree so the negative result can be reproduced. They are not deleted.

## What would justify reopening

Reopen only with all of the following:

- A checksum-verified corpus, named before the run, with parser versions recorded. A new pdfium or pdfplumber version is a new study, not a silent continuation of this one.
- Eligible pages under the same rules: one index set, every dropped glyph outside the page, the dropped run touching a kept character, and pdfplumber confirming that insertion exactly.
- A separate measurement, after shadow, of whether those insertions would change quote location or field text on a frozen split. Gold labels must not decide which glyph is accepted.
- No claim of an F1 change unless that second measurement is actually scored, and the official test set stays sealed unless a later phase opens it on purpose.

The 100 alignment failures and the 56 interior glyphs do not meet that bar. Another fictional page does not meet it either.
