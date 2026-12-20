# Phase 14.4 first extraction audit

One fictional demonstration PDF. This is not a statistically meaningful evaluation. No second extraction was submitted. No provider call was made for this audit. Production code, prompts, schema, and the evaluator were not changed.

Document `b62a242c932109ffe47a368baa357b3d227a0992d224b60f510058b31d9a694f`. Extraction `2554a8eb8dc348b197eb6074ba329456`. Source file `demo-agreement.pdf` in the isolated demo directory. Its SHA-256 is that document id.

The page is labeled fictional. The parties, dates, and clauses were invented for the demo.

## Field audit

Parser text is pypdfium2 5.15.2. "Quote in parser" means the stored quote is an exact substring of that text. Every present field below is exact. `semantic_support` is `not_evaluated` on every field.

| Field | Extracted value | On the page | Value | Quote in parser | Quote vs rendered page | Lexical support | Should be |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Document Name | Lantern Supply Agreement | That title | Correct | Yes | Matches | supported | Present |
| Parties | Northwind Lantern Cooperative; Harbor and Pine Supplies LLC | Both names, each called a fictional entity | Correct | Yes, one quote each | Matches | supported | Present |
| Agreement Date | 2026-01-15 | January 15, 2026, on the agreement-date line | Correct | Yes | Matches | supported | Present |
| Effective Date | 2026-02-01 | February 1, 2026, on the effective-date line | Correct | Yes | Matches | supported | Present |
| Expiration Date | 2027-01-31 | January 31, 2027 | Correct | Yes | Matches | supported | Present |
| Renewal Term | Successive one-year terms | "renews for successive terms of one year" | Same duration, different wording | Yes | Matches the visible words | not_supported | Present |
| Notice Period To Terminate Renewal | 30 days | "thirty days notice" in that same renewal sentence | Same period, digits instead of the word | Yes | Matches the visible words | not_supported | Present |
| Governing Law | Fictional State of Example | "the fictional State of Example" | Correct | Yes | Matches | supported | Present |
| Anti-Assignment | absent | No assignment sentence | Correct absence | No quote |  |  | Absent |
| Cap On Liability | yes | Liability limited to one hundred fictional dollars | Correct for a yes/no field | Yes | Matches the visible words. The final period is past the right margin | not_applicable | Present |
| Termination For Convenience | yes | "terminate this agreement for convenience" on thirty days written notice | Correct | Yes | Matches | not_applicable | Present |
| License Grant | absent | No license grant | Correct absence | No quote |  |  | Absent |
| Audit Rights | yes | Either party may audit the other's records once a year on ten days notice | Correct | Yes | Matches, including the space after the colon | not_applicable | Present |

Agreement Date and Effective Date were not swapped. Anti-Assignment and License Grant stayed absent because those sentences are not on the page. Cap On Liability, Termination For Convenience, and Audit Rights are yes/no fields. Their quotes support "yes". The dollar amount and the day counts are not the stored values, because the catalog asks for presence.

## Spacing strings

`renewsfor` and `Audit Rights:Either` are not in the PDF content stream, the pypdfium2 text, the character stream, the provider payload, or the stored quotes.

What is present, in all of those places, is `renews for` and `Audit Rights: Either`. A render of the page shows those spaces. The unspaced forms were not produced by this extraction.

Three long lines run off the right edge of the page. The content stream still contains the final period on the renewal sentence and on the liability sentence. The parser text and the stored quotes stop before that period. The picture clips the same line ends. The model quoted the parser text. That is a page-layout clip, not a missing space between words.

The content stream uses an ASCII apostrophe in `party's`. The parser text and the stored quotes use U+2019. Existence is exact against the parser text, so the quote matches what pypdfium2 returned. It is not a second, wrong sentence.

## Why two fields are `value_not_in_evidence`

Both issues are stored. Both quotes were found. The checker then asks whether the value text occurs in the quote. It does not treat a paraphrase as support. `semantic_support` stays `not_evaluated`.

**Renewal Term.** The value is `Successive one-year terms`. The quote says `successive terms of one year`. Those strings are not the same, so the substring check fails. The catalog answer shape is a successive number of years, and the model followed that shape. Cause that is proven: the extracted wording is not in the quote, and this field has no paraphrase rule. The duration meaning matches the sentence. The wording does not.

**Notice Period To Terminate Renewal.** The value is `30 days`. The quote says `thirty days notice`. `30 days` is not a substring. Date support only accepts a full calendar day, and `30 days` is not one, so that rule returns false. Cause that is proven: digits versus the word "thirty", and this field has no word-to-number rule. The quote is the renewal sentence, which is the notice that stops renewal, not the separate termination-for-convenience sentence.

The quote matcher did not drop a space. The model did not return the unspaced strings. The failure is the value check after a quote that was found.

## Cost and execution

The provider generation id is in the serving database and is omitted here.

| Item | Stored value |
| --- | --- |
| Requested alias | `~openai/gpt-luna-latest` |
| Routed model | `openai/gpt-6-luna` |
| Prompt SHA-1 | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | 1.0.0 |
| Parser | pypdfium2 5.15.2 |
| Input tokens | 1394 |
| Output tokens | 891 |
| Estimated cost | $0.0022455 |
| Reserved | $0.0044910 |
| Provider-reported cost | $0.000619675 |
| Debited | $0.000619675 |
| Reservation state | committed, note `debited the provider usage cost` |

Lifecycle. Created `2026-12-13T07:28:53Z` as `queued`. Started `2026-12-13T07:34:26Z`. Finished `2026-12-13T07:34:30Z` as `completed`. `provider_dispatched` is 1. `error_code` is empty. One provider response row. No second job.

## Verdict

| Area | Result | Why |
| --- | --- | --- |
| Extraction correctness | PARTIAL | Eleven fields match the page, including the two correct absences and the three dates kept distinct. Renewal Term and the notice period match in meaning and not in wording. |
| Evidence correctness | PARTIAL | Every present-field quote is an exact hit in the parser text and matches the visible line. Two lexical flags are `not_supported` for the wording mismatches above. The clipped periods are outside the extracted text. |
| Schema correctness | PASS | All 13 active fields are stored. States, yes/no clause values, and `semantic_support: not_evaluated` match the schema. |
| Cost accounting | PASS | The debit equals the provider cost. The reserve was larger than the debit and was committed, not left open. |
| Serving reliability | PASS | One queued job completed, with a stored result and a committed reservation. |

This is one invented page. It does not change the 82-contract measurements, and it does not select a production model.
