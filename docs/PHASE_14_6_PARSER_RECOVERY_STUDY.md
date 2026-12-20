# Phase 14.6 parser recovery study

Isolated experiment. The production parser is still pypdfium2, and it still calls `get_text_bounded`. No model call was made. The sealed CUAD test set was not opened. The 82-contract scores were not recomputed. The earlier 10-contract parser benchmark was not re-run.

The corpus is the fictional demo PDF plus synthetic fixtures written by `scripts/study_parser_recovery_14_6.py`. Comparison tests are in `tests/test_parser_recovery_14_6.py` (11 passed).

## Decision

Keep pypdfium2.

pdfplumber can see the glyphs that the production call drops, but only when it reads them in the same order. On 90-degree text it reverses the line. Replacing a page with that text would be worse than the clip. The experimental hybrid refuses that page. The glyphs it does accept are already in the pdfium text page; the production call is what hides them, because `get_text_bounded` stops at the media box.

That is not a reason to change the parser. The fictional page loses two periods. The stored quotes do not include those periods, and they already match. One invented page does not outweigh the existing 10-contract result, where both parsers located 172/174 spans and pypdfium2 was the one that stayed.

## Baseline

| Item | Value |
| --- | --- |
| PDF SHA-256 | `b62a242c932109ffe47a368baa357b3d227a0992d224b60f510058b31d9a694f` |
| pypdfium2 | 5.15.2 |
| pdfplumber | 0.11.11 |
| Production call | `get_text_bounded`, which defaults to the page box |
| Page size | 612 by 792 points |

The PDF file was not edited. The stored extraction was not edited. Its evidence rows contain the quote and page number. They do not contain character offsets, so this study recomputed offsets from the parsers. It did not invent stored offsets.

Bounded pypdfium2 text SHA-256: `e089e016ce994d94c04479c284823562c88601273b968629b0c46e3cb2e96db8` (1017 characters).

pdfplumber text SHA-256: `08c5556dec7355e295d3df5c3861634459259d78054789ddbe6662e81e717573` (1005 characters).

The two text layers agree once carriage returns are ignored, except that pdfplumber still has two periods the bounded call dropped:

- `...thirty days notice`
- `...thirty days notice.`
- `...one hundred fictional dollars`
- `...one hundred fictional dollars.`

Spaces in `renews for` and `Audit Rights: Either` are in both outputs.

## What is outside the page

Eight pdfium glyph boxes extend past x=612. Bounded extraction drops two of them: the two periods. The other six boxes are the final `e` of `notice`, the final `s` of `dollars`, and the carriage return and line feed after each. Those six characters are still in the bounded string. A box past the edge is not the same thing as a missing character.

The pdfium text page (`get_text_range`) contains both periods. So the text layer was not missing them. The bounded rectangle was.

One timed pass on this page, in the same process as the imports: pypdfium2 0.076 seconds, pdfplumber 0.013 seconds, and the splice itself 0.005 seconds. That is one page. It is not the 10-contract timing (0.345 seconds and 10.573 seconds), which was not repeated here.

The banner line `FICTIONAL DEMONSTRATION DATA. NOT A REAL CONTRACT.` occurs twice because the PDF draws it twice. Neither parser added a third copy.

## Experimental hybrid

pypdfium2 remains the page text. pdfplumber is allowed to contribute only a glyph that all three of these describe:

- the pdfium text page contains it
- bounded extraction dropped it
- its box is outside the page
- pdfplumber inserts that same character, in that same order, and nothing else, after carriage returns are ignored

The bounded string is kept when any of those fail. The two outputs are not concatenated. A period that is absent from the text page is not added. Each accepted character is tagged `pdfplumber`. Everything else stays `pypdfium2`.

On the fictional page the splice is the two periods. Hybrid length is 1019. Word order matches. The twelve stored quotes remain exact, on page 1, and none become ambiguous. Quotes that end before the first period keep their recomputed offsets. The renewal quote does not gain a period, and its offset stays `[500, 613]` because the period is inserted at that exclusive end. The termination, liability, and audit quotes shift by one or two characters. The map matches the hybrid search for every quote. The stored database still has no offsets to update.

The production hybrid in `src/contractiq/parsing/hybrid.py` was not used and was not changed. It replaces a page only when the pypdfium2 text is below the alphanumeric floor. This page is not.

## Synthetic fixtures

These files were generated for this study. They are not CUAD contracts.

| Fixture | Bounded loss | Hybrid |
| --- | --- | --- |
| Normal margins | none | pypdfium2 only |
| Short text near the right edge | none | pypdfium2 only |
| Short text near the left edge | none | pypdfium2 only |
| Same sentence drawn twice | none | still two copies; the quote stays ambiguous and has no offset |
| Line past the right edge | `ives thirty days notice.` (24 glyphs outside) | those characters, already in both text layers |
| `LEFT-EDGE-WORD` starting at x=-30 | `LEFT` | that prefix |
| 8 pt, 14 pt, and 12 pt lines | `notice.` from the 14 pt line | that ending; the other two lines keep their offsets or shift by exactly `len("notice.")` |
| Two pages, only the second clipped | `notice.` on page 2 | page 1 stays pypdfium2; page 2 gets that ending |
| `Rotated notice.` at 90 degrees, inside the page | none | stays `Rotated notice.`; pdfplumber returns `.eciton` / `detatoR` |
| `Rotated past the top edge of the page.` at 90 degrees | bounded text is `Rota`; the text page still has the rest | refused; pdfplumber returns the line reversed and split |

The refusal is the important synthetic result. pdfplumber recovered the characters and destroyed the order. The hybrid left the page as `Rota` rather than write the reversed string. A fallback that concatenated or replaced the page would have accepted that reversal.

An extra period supplied only in a pdfplumber string, with no matching text-page glyph, is not inserted.

## What this does not justify

Switching the production parser to pdfplumber would pick up the two fictional periods and would also reverse rotated lines and change `\r\n` to `\n`. The newline change moves offsets even when the words match.

A conditional pdfplumber fallback is the splice above. It behaved correctly on these fixtures, including the refusal. It is still not a production change. The characters it restores are already in the pdfium text page, the stored quotes do not need them, and the only page where pdfplumber knew something the text page lacked was the rotated page, where pdfplumber was wrong.

Another parser is not indicated. Both libraries are reading the same text layer. The clip is the bounded rectangle.

The 10-contract benchmark remains the parser evidence for the development set: both libraries, 172/174 spans after punctuation, pypdfium2 kept because it matched that coverage and was faster. This study does not replace that table.
