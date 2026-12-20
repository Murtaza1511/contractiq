# Phase 14.5 evidence verification study

Isolated experiment. Production verification was not changed. No model call was made. The sealed CUAD test set was not used. Historical experiment files were not edited.

The corpus is the fictional demo extraction plus 12 synthetic cases in `scripts/study_evidence_verification_14_5.py`. That script is not imported by the API, the worker, or the evaluator. Running it reproduced the stored lexical flags for every demo field. One fictional page is not a statistically meaningful evaluation.

## Baseline, left unchanged

| Item | Value |
| --- | --- |
| Prompt SHA-1 | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | 1.0.0 |
| Parser on the stored job | pypdfium2 5.15.2 |
| Quote search | Exact, then whitespace, then the production profile `zero_width`, `greek_question_mark`, `nfc`, `curly_quotes`, `dashes`, `whitespace` |
| Value check | Case-folded containment after that profile. Dates also accept the same calendar day. Clause fields do not receive a lexical judgment. |
| Semantic support | `not_evaluated` |
| Stored result | Extraction `2554a8eb8dc348b197eb6074ba329456`, document `b62a242c932109ffe47a368baa357b3d227a0992d224b60f510058b31d9a694f` |

The stored quotes were not rewritten. Page numbers, match method, transformations, and ambiguity stay on the production span. The experimental labels are extra.

## Strategies

**A. Exact.** The value is a case-sensitive substring of the original quote. For a party list, the quote must contain one of the names exactly.

**B. Production.** The current `judge_field` and `apply_field_support` path. This is the system that flagged Renewal Term and Notice Period.

**C. Duration atoms, study only.** Two pairs: `30 days` with `thirty days`, and `1 year` with `one year` or `one-year`. A business-day count is a different atom. `12 months` is not `1 year`. The quote string is not edited.

**D. Semantic, study only.** Distinct from A, B, and from quotation matching. S1 copies a C equivalence into a semantic flag. S2 says the renewal phrase matches when both sides contain `successive`, `one`, `year`, and `term` or `terms`, after hyphens are split and `of` is dropped. Neither rule marks the quote as an exact match. Negation is not read.

## Demo page

Twelve stored quotes. All twelve are `exact_match` in the pypdfium2 text. None are ambiguous. Whitespace normalization was not required for any of them.

On the nine normalized-value quotes (document name, two party quotes, three dates, renewal, notice, governing law):

| Strategy | Rate | What passed |
| --- | --- | --- |
| A. Exact value | 3/9 | Document name and each party name |
| B. Production lexical | 7/9 | Those three, plus three dates and governing law |
| C. Duration equivalence | 2/9 | Renewal Term and Notice Period only |
| D. Semantic equivalence | 2/9 | The same two fields |

Dates fail A because `2026-01-15` is not the characters `January 15, 2026`. B accepts them through the existing calendar-day rule. Governing law fails A because the value capitalizes `Fictional` and the quote does not. B case-folds it. C and D do not flip those seven. They add support only for the two fields B rejected.

The two production failures remain the ones from the demo audit. `Successive one-year terms` is not the substring `successive terms of one year`, and `30 days` is not the substring `thirty days`. C and D accept both without changing the quote or the extracted value.

Unsupported values on this page: the two lexical failures above. Ambiguous quotes: 0.

## Synthetic cases

All 12 cases passed the expectations in the script.

| Case | A / B / C | What it protects |
| --- | --- | --- |
| Exact name in an exact quote | Pass / supported / not applicable | A literal value still passes |
| `thirty   days` in the document, `thirty days` in the quote | Value exact / supported / equivalent | Quote location uses whitespace. The stored quote is not collapsed |
| `30 days` against `thirty days` | Fail / not supported / equivalent | The demo notice miss |
| `one year` against `1 year` | Fail / not supported / equivalent | The allowed year pair |
| `2026-01-15` against `January 15, 2026` | Fail / supported / not applicable | Existing date rule, not a duration rule |
| Quote ends with a period the document lacks | Quote not found | A missing period is not inserted |
| Quote adds a period the clipped line lacks | Quote not found | The same refusal |
| The same sentence twice | Ambiguous, no offset | A repeated quote is not given a location |
| Value `99 years` on a one-year sentence | Fail / not supported / not equivalent | A wrong duration does not pass |
| `30 business days` against `30 days` | Fail / not supported / not equivalent | Business days stay distinct |
| `12 months` against `1 year` | not equivalent | No month-to-year conversion |
| `Successive one-year terms` against `successive terms of one year` | Fail / not supported / equivalent | The demo renewal miss. Semantic S2 agrees. The match method stays `exact_match` for the quote, not for the value |

## False-positive risks

C and D can accept a duration that appears in the quote for a different reason, because they do not read the rest of the sentence. A quote that says thirty days and also says thirty business days can still confuse the two if the patterns overlap. The business-day refusal covers the case where only one side says `business`.

S2 does not notice `does not renew`. A negative renewal sentence with the same words would be marked semantically equivalent.

D must not be stored as `existence: exact` or as lexical support. On the demo, the quotes were already exact. The new information is only the value flag.

These rules were fit to this page and the twelve cases. They are not a replacement for the 82-contract lexical rates.

## Why the line ends are clipped

The page is 612 by 792 points. Eight extracted character boxes sit past the right edge. Their text is the final `e.` of `notice.` and the final `s.` of `dollars.`, plus the line breaks. The content stream contains those characters. The rendered page cuts the lines off at the margin.

pypdfium2's text for the renewal line stops at `notice`, with no period. pdfplumber's text for the same line includes `notice.` Both keep `renews for` and `Audit Rights: Either`. Neither produces `renewsfor` or `Audit Rights:Either`.

The cause is page geometry: the text is drawn past the media box. It is not a reordered text layer, and it is not a space being deleted between words. pypdfium2 omits the glyphs outside the box. pdfplumber still returns the period. This study does not switch the production parser and does not add OCR. Inventing the missing period inside a quote would hide that difference. The synthetic cases refuse a quote that exists only after a period is added.

## What this study does not do

It does not change `verify_quote`, `apply_field_support`, the prompt, the schema, or the evaluator. It does not rescore CUAD. Semantic support in the serving database is still `not_evaluated`.
