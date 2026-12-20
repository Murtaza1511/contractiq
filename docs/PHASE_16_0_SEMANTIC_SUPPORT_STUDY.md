# Phase 16.0 semantic support study

Offline classification of stored predictions. Production verification, evaluation v1, v2, and v2.1, prompts, and schemas were not changed. No model was called. Gold labels were not an input. The classifier does not write the experiment database.

`docs/PHASE_5_5_FAILURE_ANALYSIS.md` is not in this repository. The population is the frozen 82-contract baseline named by `docs/EXPERIMENT_REGISTRY.md` and `scripts/run_experiment_6a.py`.

## Population

One database, read only:

`data/processed/dev82/20261212T153129Z-63e81c63/experiments.sqlite`

It contains two finished runs from the same experiment, not two batches merged after the fact.

| | Luna | Terra |
| --- | --- | --- |
| Run id | `20261212T153129Z-63e81c63-luna` | `20261212T153129Z-63e81c63-terra` |
| Requested model | `~openai/gpt-luna-latest` | `~openai/gpt-terra-latest` |
| Actual model | `openai/gpt-6-luna` | `openai/gpt-6.1-terra` |
| Documents | 82 completed | 82 completed |
| Requests | 82, all schema-valid | 82, all schema-valid |
| Stored `spent_usd` | `0.215911725` | `2.264473975` |

Both runs record prompt v001, schema 1.0.0, parser pypdfium2 5.15.2, context strategy `full`, and status `finished`. The 82 `(contract_id, document_id)` pairs are the same set on both runs. None of those contract ids is null.

The `runs` table has no `prompt_sha1` column. The study hashed `prompts/extraction/v001.md` and got `d4383e7256986c65d8e7a6ab9e2406ee1755b113`, the frozen prompt hash. Evaluation version `v2.1` is recorded on `experiments/model_comparison/82_contracts/experiment_manifest.json` for experiment id `20261212T153129Z-63e81c63`. It is not a column on the run row.

The Terra row's `spent_usd` equals the published combined provider spend, not the published Terra-only figure `$2.04856225`. Luna's stored spend matches the published Luna figure. Classification does not use spend. The two runs were still kept as one batch because the ids, documents, prompt, schema, and parser match.

Each model has 82 × 13 = 1,066 field rows.

| State | Luna | Terra | In this study |
| --- | ---: | ---: | --- |
| `present` | 489 | 496 | classified, 985 |
| `absent` | 450 | 483 | excluded, 933 |
| `evidence_unsupported` | 97 | 70 | excluded, 167 |
| `extraction_failed` | 30 | 17 | excluded, 47 |

The denominator for every support rate below is the 985 `present` fields. Absent, failed, and evidence-unsupported rows are a different claim and are not folded in.

On those 985 fields the stored evidence has 1,157 spans. Every span has `semantic_support` `not_evaluated` and a page number. Stored quote existence is `exact` 331, `whitespace_normalized` 819, and `normalized` 7. All 1,157 spans have `match_count` 1. That is quote occurrence and unique grounding. It is not value support.

Stored lexical support on those spans is `supported` 644, `not_supported` 130, and `not_applicable` 383. Those flags are the production span labels. The counts below are a separate field-level judgment.

## Rules

Rule version `16.0`. Outcomes are mutually exclusive. The first matching group wins: exact, then normalized, then semantic, then unsupported or indeterminate.

A field with several values, such as a party list, is unsupported if any item is unsupported, indeterminate if any remaining item is indeterminate, semantic if any remaining item needed a semantic rule, normalized if any remaining item needed normalization, and exact only when every item is literal.

**Exact.** The stored value is a case-sensitive substring of a cited quote (`literal_value`). For a clause field whose value is `yes` or `no`, the token must appear as a whole word (`literal_token`).

**Normalized.** Production helpers, unchanged:

- Whitespace collapse and case-fold (`whitespace_casefold`), the same containment `extraction.support` uses.
- `PRODUCTION_EVIDENCE_STEPS`: zero-width characters, Greek question mark, NFC, curly quotes, dashes, then whitespace (`production_transforms`). This rule matched no field beyond the whitespace rule.
- Calendar day (`calendar_day`): `parse_complete_date` and `quote_supports_date`. An ISO value and "January 15, 2020" can match here. A quote that contains more than one distinct calendar day does not (`multiple_dates`, indeterminate). A quote that looks like a signature block and does not name the date's role does not (`signature_date_unscoped`, indeterminate). Role language is "dated as of" and the agreement-date phrases, "effective date" and the effective-date phrases, and expiration or termination language for Expiration Date.

Production has no duration-word rule. `30` versus `thirty` is not normalized support.

**Semantic.** Two closed pairs, and only when the surfaces differ by word versus digit:

- `30 days` and `thirty days`, with no business, calendar, or banking modifier (`duration_word_digit`).
- `1 year` and `one year`, same restriction.
- Renewal Term only: `successive one-year terms` and `successive terms of one year`, treating a hyphen as a space (`successive_one_year`).

A hedge in front of the amount or the duration (`up to`, `not to exceed`, `less than`, `at most`, and the same family) blocks support (`hedged_amount`, `hedged_duration`). `not` or `no` in the 24 characters before the phrase blocks support (`negated_duration`, `negated_phrase`). Different modifiers, numbers, or units are a conflict (`duration_conflict`), not a match. `12 months` is not `1 year`. `30 calendar days` is not `30 business days`. `may renew` is not `shall renew`.

**Unsupported.** A rule ran and the quote does not establish the value: the date is absent (`calendar_day_absent`), an authorized duration is absent (`duration_absent`), durations conflict, the renewal phrase is absent, or a name, document title, or governing-law string is not in the quote (`value_not_in_quote`).

**Indeterminate.** No rule applies (`no_applicable_rule`), or a guard refused a match. Clause presence stays here (`clause_presence_no_entailment`). A quoted clause that discusses a right is not read as granting it. `yes` does not become support because the quote is long.

## Results

Present fields: 985.

| Outcome | Count | Rate |
| --- | ---: | --- |
| Exact | 210 | 210/985 |
| Normalized | 298 | 298/985 |
| Semantic | 7 | 7/985 |
| Unsupported | 76 | 76/985 |
| Indeterminate | 394 | 394/985 |

394/985 is 0.4. The other rates are those fractions, not a new F1.

### By model

| Outcome | Luna | Terra |
| --- | ---: | ---: |
| Exact | 126/489 | 84/496 |
| Normalized | 127/489 | 171/496 |
| Semantic | 2/489 | 5/496 |
| Unsupported | 43/489 | 33/496 |
| Indeterminate | 191/489 | 203/496 |

Terra has fewer literal hits and more whitespace or case hits, mostly on Document Name and Parties. The semantic gap is 2 fields against 5. Neither gap is an extraction-score change. v2.1 was not recomputed.

### By field

Denominators are present fields for that model.

| Field | Luna exact / normalized / semantic / unsupported / indeterminate | Terra exact / normalized / semantic / unsupported / indeterminate |
| --- | --- | --- |
| Document Name | 10 / 33 / 0 / 2 / 0 of 45 | 3 / 41 / 0 / 1 / 0 of 45 |
| Parties | 44 / 5 / 0 / 3 / 0 of 52 | 26 / 29 / 0 / 2 / 0 of 57 |
| Agreement Date | 3 / 39 / 0 / 9 / 2 of 53 | 0 / 44 / 0 / 8 / 1 of 53 |
| Effective Date | 1 / 34 / 0 / 9 / 1 of 45 | 0 / 33 / 0 / 6 / 2 of 41 |
| Expiration Date | 0 / 7 / 0 / 5 / 2 of 14 | 0 / 8 / 0 / 3 / 3 of 14 |
| Renewal Term | 5 / 3 / 2 / 7 / 14 of 31 | 2 / 3 / 4 / 6 / 13 of 28 |
| Notice Period To Terminate Renewal | 6 / 0 / 0 / 4 / 7 of 17 | 2 / 0 / 1 / 4 / 8 of 15 |
| Governing Law | 57 / 6 / 0 / 4 / 0 of 67 | 51 / 13 / 0 / 3 / 0 of 67 |
| Anti-Assignment | 0 / 0 / 0 / 0 / 48 of 48 | 0 / 0 / 0 / 0 / 49 of 49 |
| Cap On Liability | 0 / 0 / 0 / 0 / 24 of 24 | 0 / 0 / 0 / 0 / 28 of 28 |
| Termination For Convenience | 0 / 0 / 0 / 0 / 20 of 20 | 0 / 0 / 0 / 0 / 21 of 21 |
| License Grant | 0 / 0 / 0 / 0 / 36 of 36 | 0 / 0 / 0 / 0 / 44 of 44 |
| Audit Rights | 0 / 0 / 0 / 0 / 37 of 37 | 0 / 0 / 0 / 0 / 34 of 34 |

The five clause fields are 341 of the 394 indeterminate fields. Every one of those present clause values stayed indeterminate.

### By rule

| Rule | Fields |
| --- | ---: |
| `exact:literal_value` | 210 |
| `normalized:calendar_day` | 165 |
| `normalized:whitespace_casefold` | 133 |
| `normalized:production_transforms` | 0 |
| `semantic:duration_word_digit` | 7 |
| `semantic:successive_one_year` | 0 |
| `indeterminate:clause_presence_no_entailment` | 341 |
| `indeterminate:no_applicable_rule` | 42 |
| `indeterminate:multiple_dates` | 9 |
| `indeterminate:signature_date_unscoped` | 2 |
| `unsupported:value_not_in_quote` | 28 |
| `unsupported:calendar_day_absent` | 27 |
| `unsupported:duration_absent` | 19 |
| `unsupported:duration_conflict` | 1 |
| `unsupported:renewal_phrase_absent` | 1 |

The successive-term rule did not support any stored field. It rejected one Renewal Term value whose wording matched the phrase and whose quote did not.

## What these numbers are not

Quote occurrence (1,157/1,157 spans located) answers whether the quote string is in the parse. Unique grounding (1,157/1,157 spans with one match) answers whether that location is unique. Stored lexical support (644/1,157 spans) answers the production span flag. This study's exact, normalized, and semantic counts answer whether the extracted value is established by the cited quote under the rules above. An increase from lexical containment to a duration-word match is not an increase in v2.1 F1. v2.1 was not run.

## Adversarial checks

`tests/test_semantic_support_16_0.py`, 12 tests, all passed.

| Case | Outcome |
| --- | --- |
| `30 days` versus `thirty days` | semantic |
| `30 calendar days` versus `30 business days` | unsupported |
| `30 days` versus `thirty business days` | unsupported |
| `one year` versus `one month` | unsupported |
| `12 months` versus `one year` | unsupported |
| `may renew` versus `shall renew` | indeterminate |
| `either party` versus `one party` | unsupported |
| `up to $1 million` versus the value `$1 million` | indeterminate |
| A quote that discusses granting a license, value `yes` | indeterminate |
| A signature-block date with no effective-date wording | indeterminate |
| `dated as of January 15, 2020` for an ISO agreement date | normalized |
| A negated successive-term sentence | indeterminate |

The script source does not import `contractiq.gold`, `contractiq.evaluation`, or the OpenRouter client.

## Limitations

The judgment uses the stored quote text only. It does not re-parse the PDF and does not see text outside the quote, except for the signature and hedge guards written into these rules.

Clause presence cannot be decided from `yes` or `no` without a definition of what would count as granting the right. This study does not add that definition.

`successive one-year terms` did not occur as a confirmed pair in this batch. The seven semantic hits are only the word-versus-digit duration pair.

Nine date fields were indeterminate because the quote contained two calendar days, and two because the date sat in an unscoped signature block. Those guards can hide a date that a reader would still accept. They are there to avoid a false support label.

Non-date strings such as a perpetual expiration are judged by containment only. A paraphrase that this rule list does not name stays indeterminate or unsupported. It is not promoted.

## Recommendation

Do not add production `semantic_support` from this study.

Normalized support here is mostly the calendar-day check and case or whitespace containment that production already has. The new semantic rules change 7 of 985 present fields. Clause fields, 341 of 985, stay indeterminate on purpose. That is not a reason to mark `semantic_support` as evaluated, and it is not a reason to rescore the 82-contract experiment.

A later change, if any, would be a separate lexical rule for `30`/`thirty` days and `1`/`one` year, with the hedge, negation, and unit guards kept. It would still leave `semantic_support` at `not_evaluated`, and it would not be described as an F1 gain. This phase does not make that change.

## Reproduce

```text
.venv/bin/python scripts/study_semantic_support_16_0.py
.venv/bin/pytest -o addopts= --tb=line -q
```

The suite run for this phase was `263 passed, 1 warning` in 6.39s. The warning is the existing Starlette `TestClient` deprecation. The script prints aggregate counts. It does not write quotes back to the sqlite file.
