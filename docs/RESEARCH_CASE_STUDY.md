# Research case study

This note is the measurement story. Scores are copied from [RESEARCH_FINAL_REPORT.md](RESEARCH_FINAL_REPORT.md) and the reports it cites. A 10-contract number, an 82-contract number, a one-field number, and a two-field number are different experiments.

No production model is selected. Prompt v001 is the frozen extraction prompt. Party v002 and Date v003 were rejected.

## 1. Problem

CUAD asks whether a system can pull a known set of provisions and facts out of a commercial contract. A chat completion can sound right and still invent a date, cite a sentence that is not in the file, or return JSON the rest of the system cannot store.

ContractIQ treats that as an engineering problem: parse the PDF into pages, constrain the model with a schema, check quotes in the parsed text, and score the output on a split the prompt was not tuned against in secret.

## 2. Dataset

CUAD v1 is expert-annotated EDGAR contracts from The Atticus Project. The official files split 408 training contracts and 102 test contracts. The annotation license is CC BY 4.0. The datasheet says the dataset is not a substitute for legal advice. ContractIQ output is not legal advice either.

Thirteen categories are active: document name, parties, agreement date, effective date, expiration date, renewal term, notice period to terminate renewal, governing law, anti-assignment, cap on liability, termination for convenience, license grant, and audit rights. The other 28 stay in the catalog and are not extracted.

## 3. Train, development, and test

The official test set is sealed. `docs/ADR/0001-seal-the-official-cuad-split.md` records that choice. Sealed files are checked by SHA-256. They are not opened for scoring.

The development set is the first 82 training ids after a SHA-256 rank of `{seed}:{contract_id}` with seed `20261211`. The manifest is `data/manifests/dev_split.json`. It is not regenerated to chase a score.

Gold loaders live in `contractiq.gold`. The evaluator lives in `contractiq.evaluation`. The extraction package, the API, and `ops` are not allowed to import either one. A test enforces that boundary. Research scoring and serving extraction are different programs that share a prompt file.

## 4. Parser benchmark

Measured on the first 10 development contracts, 174 non-empty gold spans, 265 pages. No model was called. Source: [PARSER_BENCHMARK.md](PARSER_BENCHMARK.md).

| Parser | Punctuation coverage | Time |
| --- | ---: | ---: |
| pypdfium2 5.15.2 | 172/174 | 0.345 s |
| pdfplumber 0.11.11 | 172/174 | 10.573 s |
| hybrid | 172/174 | 11.129 s |

Whitespace-only coverage is 126/174 for both text parsers. The older headline `0.7385772122614228` is the unweighted mean of ten per-document whitespace recalls. The pooled whitespace rate is 126/174. Those are not the punctuation result, and neither is an extraction F1.

Two spans stay missing. The gold text has `14t h` where the PDF text layer has `14th`. Joining that character was rejected as a fuzzy edit.

Tesseract 5.5.5 ran on four pages in the benchmark and recovered none of those two spans. It is not part of extraction. Documents that fail the text-layer check stop at `needs_ocr`.

pypdfium2 stayed the parser because it matched pdfplumber after punctuation, extracted more characters, and was much faster on this sample. The hybrid never replaced a page, so it only added pdfplumber's runtime.

## 5. Evidence verification

`verify_quote` asks one question: does this quote occur once in the parsed text?

The production profile is `zero_width`, `greek_question_mark`, `nfc`, `curly_quotes`, `dashes`, then `whitespace`. Exact match is tried first, then whitespace, then the full profile. More than one hit is `ambiguous_match`. Ambiguous quotes store a count and no offsets. The first hit is not chosen.

On the same 174 spans, unique coverage after the punctuation profile is 127/174. Forty-five spans are ambiguous. Two stay unresolved. Unique coverage is lower than parser coverage because a span that occurs twice does not count as grounded.

That is still not semantic support. A quote can occur once and support a wrong value. A value can match gold while the quote is ambiguous. v2.1 keeps those facts in separate rates. `semantic_support` is `not_evaluated` on every field.

## 6. Ten-contract pilot

Run `20261212T143617Z-ef8fdf9e`. Both aliases completed all 10 contracts. Schema repair was not required. Temperature was not sent. Luna routed to `openai/gpt-6-luna`. Terra routed to `openai/gpt-6.1-terra`. Those routed ids are observations from that period, not a promise about the next call.

| Model | View | Micro-F1 | Macro-F1 |
| --- | --- | ---: | ---: |
| Luna | v1 | 0.456140350877193 | 0.43186813186813183 |
| Luna | v2.1 | 0.8654970760233919 | 0.8553975436328377 |
| Terra | v1 | 0.47953216374269003 | 0.45750915750915755 |
| Terra | v2.1 | 0.8771929824561404 | 0.8630898513251454 |

Provider cost was `$0.00950435` for Luna and `$0.21166965` for Terra. An earlier attempt had failed with HTTP 402 before any completion. The scored pilot is the later run, after credit was available. The 402 is not the result.

Strict v1 F1 on Parties and on both date fields is 0 for both models on these 10 contracts. v2.1 gives those fields credit after normalization. The jump from v1 to v2.1 is a change of ruler, not a change of predictions.

## 7. Evaluation calibration

v1 requires a value match and a located quote. Dates match only as complete four-digit-year strings. `4/14/15` fails v1.

v2.1 parses numeric, written, and ordinal dates when the calendar day is unambiguous. `01/02/15` stays uncertain because both month-day orders are possible. Parties match on the legal name, not on a defined term in quotes. An unrecognized parenthetical stays uncertain. Durations match `thirty (30) days` with `30 days` and do not match `30 business days` with `30 days`.

v2.1 does not fold evidence into F1. A normalized value match is a true positive even when the quote is ambiguous. The evidence rates still show that quote problem.

v2, the intermediate scorer, was wider on some collective party labels. Finding B1 in [EVALUATION_AUDIT.md](EVALUATION_AUDIT.md) records that. v2 result files were not rewritten. v2.1 is the deciding scorer for the 82-contract run. On the 10-contract published field file, v2 rows and v2.1 rows happen to be equal. That equality is specific to those 10 contracts.

## 8. Eighty-two-contract baseline

Run `20261212T153129Z-63e81c63`. Both models finished all 82 development contracts. Prompt v001, schema 1.0.0, pypdfium2 5.15.2, full-document context, budget 180000, evaluator v2.1. Schema repair 0. Retry count 0. Combined provider spend `$2.264473975` against a `$15` development cap.

| Model | View | TP / FP / FN | Micro-F1 | Macro-F1 |
| --- | --- | ---: | ---: | ---: |
| Luna | v1 | 257 / 353 / 413 | 0.40156250000000004 | 0.4311766330156225 |
| Luna | v2.1 | 446 / 164 / 224 | 0.696875 | 0.7244957983524827 |
| Terra | v1 | 260 / 319 / 410 | 0.4163330664531626 | 0.4327014986497932 |
| Terra | v2.1 | 435 / 144 / 235 | 0.6965572457966372 | 0.7173751617017798 |

Precision favors Terra. Recall favors Luna. Strict v1 still favors Terra by a small margin. The two rulers do not name a winner, and the v2.1 micro-F1 values sit close together. No significance test is claimed.

| Model | Provider USD | Mean latency ms |
| --- | ---: | ---: |
| Luna | 0.215911725 | 8494.268292682927 |
| Terra | 2.04856225 | 15475.975609756097 |

Luna's cost on this set is about one tenth of Terra's, at similar v2.1 micro-F1. That is a cost observation. It is not a declaration that Luna is the production model. Routing can change, and the official test set has no score.

All-field unique grounding: Luna `0.8350125944584383`, Terra `0.8776595744680851`. Unsupported fields: 89 of 540 for Luna, 68 of 527 for Terra.

The pilot's higher F1 does not carry over. Parties looked stronger on 10 contracts (v2.1 F1 `0.8000000000000002` Luna, `0.9` Terra) and weaker on 82 (Luna `0.4268292682926829`, Terra `0.43902439024390244`).

## 9. Failure analysis

The evidence study read the stored baseline. It did not call a model. The gold text for party misses was present in the shown context. Most agreement-date and effective-date misses were also present in context. The failure was not "the page was dropped." It was the model's selection and normalization of a value that the document already contained.

Strict v1 F1 is 0 for Agreement Date, Effective Date, and Expiration Date for both models on this set, because v1 does not accept the normalized date forms. v2.1 gives partial credit and still leaves those fields well below the overall micro-F1. Expiration date favors Luna because Terra abstains more often. Renewal term and governing law favor Terra.

## 10. Party prompt experiment

Experiment 6A compared stored v001 predictions with a new Party v002 draft on Parties only. Additional provider spend `$2.314140475`. The draft was not installed.

| Model | Prompt | Parties micro-F1 | Complete sets | Unique grounding | Unsupported values |
| --- | --- | ---: | ---: | ---: | ---: |
| Luna | v001 | 0.4268292682926829 | 50 | 0.697560975609756 | 30 |
| Luna | v002 | 0.11320754716981132 | 14 | 0.8522167487684729 | 12 |
| Terra | v001 | 0.43902439024390244 | 51 | 0.7684729064039408 | 25 |
| Terra | v002 | 0.09032258064516129 | 8 | 0.8682634730538922 | 11 |

Grounding improved. The party sets got worse. No document gained a complete set. Missing legal-entity counts rose, and no document had fewer missing entities. Many non-matching rows stop at `unresolved_parenthetical`: the prediction keeps an incorporation clause and a defined-term parenthetical, and the scorer will not delete a parenthetical it does not recognize.

The one-field micro-F1 equals the one-field macro-F1 because only Parties is scored. It must not be read as a 13-field score.

## 11. Date prompt experiment

Experiment 6B scored Agreement Date and Effective Date. Date v003 told the model not to infer. Expiration Date was not derived and was not scored. Additional spend `$2.245175725`.

Inferred dates fell from 10 to 0 for Luna and from 8 to 0 for Terra. Micro-F1 rose on each model-field slice because false positives fell. Explicit successes did not rise together:

| Model | Field | Explicit successes, v001 to v003 |
| --- | --- | --- |
| Luna | Agreement Date | 29 to 28 |
| Luna | Effective Date | 19 to 19 |
| Terra | Agreement Date | 30 to 32 |
| Terra | Effective Date | 19 to 20 |

The retain rule required every model to keep or raise explicit successes on both fields. Luna's Agreement Date fell by one, so the rule failed. Abstentions rose on every slice. A small F1 increase from fewer wrong dates is not the same thing as extracting more of the right dates.

The 6B false-positive column is one higher than the published v2.1 column on three rows where the gold answer string is empty and a gold span is present. The 6A/6B comparison uses one rule for both prompts. Those FP columns must not be subtracted from the published baseline as if they were the same ruler.

## 12. Frozen configuration

| Item | Value |
| --- | --- |
| Prompt | v001, SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | 1.0.0 |
| Parser | pypdfium2 5.15.2 |
| Evaluator | v2.1 |
| Context | Full document, budget 180000 |
| Temperature | Not sent |
| Aliases | `~openai/gpt-luna-latest`, `~openai/gpt-terra-latest` |
| Semantic support | `not_evaluated` |

v001 is the only prompt scored on all 13 fields. The production prompt directory contains `v001.md` and `v001_lexicon.json`.

## 13. Limitations

The development set is 82 contracts drawn from the training split. There is no official test score, so nothing here is a leaderboard result.

A matching quotation does not prove the value. Unique grounding, ambiguous grounding, and unsupported values answer different questions from F1.

No gap in this study is claimed to be statistically significant. Routed model ids can change under the same alias. OCR is not implemented. A combined party-and-date prompt was not run, because each draft already failed its own retain rule. Edge-glyph recovery was measured later and was not adopted. Section 14 records that result. It does not change the F1 tables above.

Keeping the rejected prompts in `experiments/` is the point. A future edit can be compared with a result that already lost, instead of with a memory of a promising demo.

## 14. Glyph recovery was not adopted

The question was whether glyphs that `get_text_bounded` drops outside the page box could be restored when one index set and pdfplumber agree. The rules are in `docs/PHASE_14_9_GLYPH_RECOVERY_SEMANTICS.md`. The run is `docs/PHASE_15_1_GLYPH_RECOVERY_SHADOW_STUDY.md`.

On the frozen 82-contract development split, 82 of 82 PDF checksums matched. 1,665 pages were inspected. 0 pages were eligible. 0 glyphs were accepted. 100 pages failed alignment. 7 pages were interior drops. A replay of those 7 pages found 56 glyphs in 31 runs, and all 56 were inside the page box. pdfplumber was not opened. No model was called. Bounded text and stored results were unchanged.

That is a reason to keep pypdfium2 and the default `CONTRACTIQ_GLYPH_RECOVERY=off`. It is not a reason to call the parser complete. The 10-contract benchmark's two unresolved spans are still unresolved. The conclusion is `docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md`.
