# Parser benchmark

Measured on the same 10 development contracts as the phase 3 pilot. No OpenRouter call was made. The frozen development manifest, the CUAD files, and prompt v001 were not modified.

Phase 3.6 later adopted the punctuation profile in `verify_quote`. This document is the benchmark. The production rule, including ambiguous matches, is in [EVIDENCE_VERIFICATION.md](EVIDENCE_VERIFICATION.md).

## Methodology

The contract list is the first 10 ids in `data/manifests/dev_split.json`, read through `data/manifests/pilot_10.json`. The script refuses to run if that manifest hash changes. Gold spans are the non-empty answer strings in `train_separate_questions.json` for the 13 active fields. There are 174 spans. Official test labels were not opened.

A span counts as covered when it occurs in the parser text after the named normalization and every weaker step. A span shorter than 24 characters must sit on a letter boundary, so a short token cannot match inside a longer word. Match offsets index the original parser string. Page text is not rewritten, and the PDFs are not rewritten.

The phase 3 figure of 0.7385772122614228 is the unweighted mean of the ten per-document whitespace recalls. The pooled rate on the same spans is 126/174. Both numbers are reported. They describe whitespace matching. Production quote search now continues through the punctuation profile described below, and it refuses a quote that occurs more than once.

Parsers:

- pypdfium2 5.15.2, the current default. Text comes from `get_text_bounded`.
- pdfplumber 0.11.11, `extract_text`.
- Hybrid. One source per page. pdfplumber replaces a page only when pypdfium2 has fewer than 40 alphanumeric characters and pdfplumber does not. The two texts are never concatenated.
- Tesseract 5.5.5, fallback only. OCR runs on pages where both text layers are under that floor, plus one representative page that shares tokens with a still-missing span. OCR text replaces a page only when it clears the same floor.

Normalization, from least change to most:

| Step | What it changes |
| --- | --- |
| exact | Nothing |
| whitespace | The same collapse the evidence checker uses. A no-break space is whitespace. |
| unicode_format | Drops U+200B, U+200C, U+200D, U+FEFF, and U+2060 |
| unicode_nfc | NFC. In this Unicode data, NFC maps U+037E GREEK QUESTION MARK to `;` |
| unicode_nfkc | NFKC, including ligatures such as U+FB01 |
| punctuation | Curly quotes to straight quotes, and en dash, em dash, and minus to `-` |
| hyphenation | A hyphen that sits immediately before a line break, and a soft hyphen |
| case | Casefold |

Each coverage number includes the weaker steps. The recorded strategy for a span is the weakest step that located it.

## Parser results

All three text parsers read 10/10 documents and 265 pages. None failed. Two pages have no alphanumeric characters (2/265).

| Parser | Exact | Whitespace | NFC | Punctuation | Case | Characters | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pypdfium2 5.15.2 | 64/174 (0.368) | 126/174 (0.724) | 131/174 (0.753) | 172/174 (0.989) | 172/174 (0.989) | 674,221 | 0.345 |
| pdfplumber 0.11.11 | 74/174 (0.425) | 126/174 (0.724) | 131/174 (0.753) | 172/174 (0.989) | 172/174 (0.989) | 666,699 | 10.573 |
| hybrid | 64/174 (0.368) | 126/174 (0.724) | 131/174 (0.753) | 172/174 (0.989) | 172/174 (0.989) | 674,221 | 11.129 |

The unweighted mean of pypdfium2's per-document whitespace recalls is 0.7385772122614228. That is the phase 3 number. The pooled whitespace rate is 0.7241379310344828 (126/174).

pdfplumber wins 10 spans at the exact layer. After whitespace collapse the two parsers tie. After punctuation they tie again, at 172/174. Hybrid selected pypdfium2 on every page, so its text and its coverage are the pypdfium2 result. The extra time is the cost of also running pdfplumber. Seventy-nine pages differ after whitespace collapse, and the page counts match on all 10 files. Those differences did not change gold-span coverage once punctuation was applied.

Hyphenation added no spans beyond punctuation. Casefold added none either.

## Normalization

Of the 48 spans that whitespace misses on pypdfium2:

- 5 are recovered by NFC. The examined case is U+037E in the PDF, `Parties hereto; provided`, where the gold span has an ASCII semicolon.
- 41 are recovered by the punctuation map. A typical span is `each as a "Party" and collectively as the "Parties."` The PDF has U+201C and U+201D. Several of these spans also contain a zero-width space in the gold text. Removing that character alone was not enough, because the quotes still differed, so the recorded strategy is punctuation.
- 2 remain unmatched. Both are the gold string `14t h day of April, 2015` on the Range Resources transportation agreement, once as Agreement Date and once as Effective Date. The PDF text layer contains `14th day of April, 2015`, with no-break spaces between the words. Joining `14t h` to `14th` would be a fuzzy edit. It was not applied. The category is `unknown`.

Unicode format alone added 0 spans beyond whitespace. NFKC added 0 spans beyond NFC. No ligature recovery showed up in these 174 spans.

## Per-field coverage

pypdfium2. pdfplumber and the hybrid reach the same punctuation counts on every field.

| Field | Spans | Whitespace | NFC | Punctuation |
| --- | ---: | ---: | ---: | ---: |
| Document Name | 10 | 10 | 10 | 10 |
| Parties | 49 | 42 | 42 | 49 |
| Agreement Date | 10 | 9 | 9 | 9 |
| Effective Date | 8 | 7 | 7 | 7 |
| Expiration Date | 10 | 5 | 6 | 10 |
| Renewal Term | 5 | 2 | 2 | 5 |
| Notice Period To Terminate Renewal | 3 | 0 | 0 | 3 |
| Governing Law | 11 | 11 | 11 | 11 |
| Anti-Assignment | 9 | 4 | 6 | 9 |
| Cap On Liability | 17 | 10 | 11 | 17 |
| Termination For Convenience | 4 | 4 | 4 | 4 |
| License Grant | 12 | 7 | 7 | 12 |
| Audit Rights | 26 | 15 | 16 | 26 |

Notice Period To Terminate Renewal, Renewal Term, Parties, License Grant, and Audit Rights are the fields where quote normalization moves coverage. Agreement Date and Effective Date stay short of complete because of the two `14t h` spans.

## Per-document whitespace

Pooled misses are concentrated in two files. Range Resources is 7/15 at whitespace and 13/15 after punctuation. Xpresspa is 9/21 at whitespace and 21/21 after punctuation. Federated is 8/8 at whitespace. The other seven files are between 10/12 and 18/20 at whitespace and complete after punctuation. Empty pages: Biofrontera page 25, and Aura Systems page 19.

## OCR

Tesseract 5.5.5 was installed with `brew install tesseract`. The formula ships English and OSD data. Four pages were OCR'd in 0.981 seconds. No page was inserted into the hybrid document, because every OCR result was either empty or below the 40-character floor, or the page was a measurement sample whose text layer was already readable.

| Page | Parser alphanumeric characters | OCR result |
| --- | ---: | --- |
| Biofrontera page 25 | 0 | empty |
| Aura Systems page 19 | 0 | empty |
| Remark Holdings page 13 | 34 | `Source: REMARK HOLDINGS, INC., 10-Q, 11/14/2008` (34 alphanumeric characters) |
| Range Resources page 1 | 2,149 | 2,147 alphanumeric characters. A readable text page, sampled because it shares tokens with a missing span. |

OCR recovered 0 of the 2 still-missing spans checked against that sample. The blank pages are blank in both text parsers and in OCR. The Remark page is an EDGAR source line, and it is not one of the missing gold spans.

On macOS, if `tesseract` is missing: `brew install tesseract`. The benchmark still runs the text parsers and records that the binary was absent.

## Failure categories

The 48 whitespace misses on pypdfium2, after the ladder above:

| Category | Spans | What the text shows |
| --- | ---: | --- |
| punctuation | 41 | Curly quotes or dashes in the PDF, straight ASCII in the gold span. Some gold spans also contain U+200B. |
| unicode_mismatch | 5 | U+037E where the gold span has `;`. Recovered by NFC. |
| unknown | 2 | Gold text `14t h day of April, 2015`. PDF text `14th day of April, 2015`. |

No span was labeled missing text layer, encoding problem, hyphenation, line-break issue, column ordering, header/footer interference, multi-span annotation, PDF content unavailable, or parser limitation. Header/footer was not guessed. The two unknown spans were left unknown because a one-character join would be a guess.

## Recommended architecture

Keep pypdfium2 as the production parser. It matches pdfplumber on whitespace coverage and on punctuation coverage, it extracts more characters (674,221 against 666,699), and it parsed these 10 files in 0.345 seconds against 10.573.

A later shadow study on the frozen 82-contract split inspected 1,665 pages and accepted 0 glyphs. That study did not replace this table and did not change the parser. See [GLYPH_RECOVERY_RESEARCH_CONCLUSION.md](GLYPH_RECOVERY_RESEARCH_CONCLUSION.md).

Leave the hybrid out of the extraction path. On this sample it never found a page where pdfplumber could fill a hole in pypdfium2, so it spent pdfplumber's time and returned pypdfium2's text.

Leave Tesseract out of the default path. Use it only when both text layers on a page are under the alphanumeric floor. On this sample that rule selected three pages, and OCR did not recover a gold span.

Phase 3.6 put that punctuation profile into `verify_quote`. Casefold stays out of quote search. A quote that occurs more than once is `ambiguous_match` and does not receive an offset. The two `14t h` spans stay unresolved. See [EVIDENCE_VERIFICATION.md](EVIDENCE_VERIFICATION.md).

## Limitations

- The sample is 10 contracts and 174 spans from 13 fields. It is the pilot set, not the 82-contract development set.
- The unweighted mean and the pooled rate answer different questions. A contract with 8 spans weighs the same as a contract with 26 spans in the mean.
- OCR covered 4 pages. It did not cover the other 261.
- Seventy-nine pages where the parsers disagree were not read one by one. Their gold-span coverage matches after punctuation.
- The 0.989 figure counts a span when the string occurs at least once. Production also requires a single location. On this sample, 45 of the 172 occurring spans are ambiguous.
- Parser offsets are Python string indexes, not PDF glyph positions.

## Reproduce

```bash
export PATH="/opt/homebrew/bin:$PATH"   # so tesseract is visible
.venv/bin/python scripts/benchmark_parsers.py
.venv/bin/pytest
```

The benchmark reads the pilot PDFs and the training gold for those 10 contracts. It does not call OpenRouter. Outputs:

- `experiments/parser_benchmark/results.json`
- `experiments/parser_benchmark/field_coverage.csv`
- `experiments/parser_benchmark/document_coverage.csv`
- `experiments/parser_benchmark/failure_analysis.csv`
