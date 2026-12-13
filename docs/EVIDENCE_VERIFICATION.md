# Evidence verification

Production quote search uses pypdfium2 text and a fixed normalization profile. It does not call a model, does not run OCR, and does not fuzzy-match. The stored quote is the string the caller passed. Offsets index the original parser text.

## Normalization strategy

Each step is a separate function in `contractiq.parsing.textnorm`. The production profile, in order, is:

| Step | Enabled | What it changes |
| --- | --- | --- |
| `zero_width` | yes | Deletes U+200B, U+200C, U+200D, U+FEFF, and U+2060 |
| `greek_question_mark` | yes | Maps U+037E to `;` |
| `nfc` | yes | Unicode NFC, including a base character plus combining marks |
| `curly_quotes` | yes | Maps curly single and double quotes to `'` and `"` |
| `dashes` | yes | Maps en dash, em dash, hyphen-minus variants, and U+2212 to `-` |
| `whitespace` | yes | Collapses whitespace the same way the evidence checker always has. A no-break space is whitespace |

These steps are not in the production profile:

| Step | Why it stays off |
| --- | --- |
| `nfkc` | Ligature expansion added no gold spans beyond NFC on the pilot sample |
| `hyphenation` | Joining a line-break hyphen added no gold spans, and an in-word hyphen such as `well-known` must stay |
| `casefold` | Added no gold spans, and it can attach a short quote to the wrong clause |

Nothing in the profile deletes ordinary punctuation. A period, comma, or in-word hyphen stays.

`verify_quote` tries exact, then whitespace, then the full profile. The recorded `transformations` are the steps that changed a character while the quote and the source still differed. A step that does not close a gap is not listed.

## Offset mapping

Every normalization step returns the new string and, for each output character, the original start and end. A match's document offsets are the original start of the first kept character and the original end of the last. The slice `document[start:end]` is parser text, which may still contain the curly quote or the zero-width character the search folded away.

A located evidence span stores:

- `quote`: the original quote, not the normalized string
- `page_number`, `page_char_start`, `page_char_end`
- `document_char_start`, `document_char_end`
- `transformations`
- `match_method`

A match that begins on one page and ends on the next sets `crosses_page_boundary`. The page break stays inside the original slice.

## Matching methods

| `match_method` | `existence` | When |
| --- | --- | --- |
| `exact_match` | `exact` | One exact occurrence |
| `whitespace_match` | `whitespace_normalized` | One occurrence after whitespace collapse |
| `normalized_match` | `normalized` | One occurrence after the production profile |
| `not_found` | `missing` | No occurrence |
| `ambiguous_match` | `ambiguous` | More than one occurrence at the first successful step |

An ambiguous match stores `match_count` and no offsets. The first hit is not selected. A later, more aggressive step is not allowed to pick one of those hits.

## Quote verification and value support

Quote verification answers only: does this string occur once in the parsed document?

Value support is a separate check, and it is not semantic entailment. `semantic_support` remains `not_evaluated`.

| Field | Deterministic rule | Otherwise |
| --- | --- | --- |
| Agreement Date, Effective Date, Expiration Date | The quote contains the same calendar day, including `14th day of April, 2015` | `not_evaluated` when the value is not a complete date |
| Parties | Each party name occurs in at least one located quote after the production profile and case-folding | `not_supported` |
| Governing Law | The value occurs in a located quote after the same profile and case-folding | `not_supported` |
| Every other field | No field-specific rule. A textual containment check may still set lexical support | `assess_value_support` returns `not_evaluated` |

Case-folding is used only for that value check. It is not used to locate the quote.

## Pilot regression

Same 10 contracts and 174 training spans as the parser benchmark. Parser: pypdfium2. A unique match counts as covered. An ambiguous match does not.

| Level | Unique | Ambiguous | Unresolved | Unique coverage |
| --- | ---: | ---: | ---: | ---: |
| Exact | 27 | 37 | 110 | 0.155 |
| Whitespace | 81 | 45 | 48 | 0.466 |
| NFC | 86 | 45 | 43 | 0.494 |
| Punctuation profile | 127 | 45 | 2 | 0.730 |

The punctuation profile finds 172 of 174 spans at least once (127 unique + 45 ambiguous). That is the benchmark's 172/174 occurrence rate. The 45 ambiguous spans are repeated strings, mostly short party names and titles (`Shipper` occurs hundreds of times). A quote that includes the surrounding sentence is usually unique. The verifier will not guess which `Shipper` was meant.

Per-field and per-document counts are in `experiments/evidence_verification/field_coverage.csv` and `document_coverage.csv`.

## Unresolved spans

Two gold spans remain unresolved. Both are the string `14t h day of April, 2015` on the Range Resources transportation agreement, once as Agreement Date and once as Effective Date.

The PDF text layer says `14th day of April, 2015`. The gold annotation inserts a space inside the ordinal. The gold file was not edited. The search does not rewrite `14t h` into `14th`. The date rule does recognize a real ordinal (`14th day of April, 2015` supports `2015-04-14`) and does not recognize `14t h`.

The record, including the source excerpt, is `experiments/evidence_verification/unresolved_spans.json`.

## Reproduce

```bash
.venv/bin/python scripts/evaluate_evidence.py
.venv/bin/pytest
```

The evaluation script does not call OpenRouter and does not open the official test labels.
