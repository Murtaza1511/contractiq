# Targeted extraction experiment

Preparation only, for development experiment `20261212T153129Z-63e81c63`. No model was called. Prompt v001, the stored predictions, the parser, the context strategy, the evidence verifier, and evaluation v2.1 are unchanged.

The working files are under `experiments/prompt_improvement/phase_6/`.

## Failure patterns

On the 82-contract run, v2.1 micro-F1 is 0.696875 for Luna and 0.6965572457966372 for Terra. Parties, Agreement Date, and Effective Date are the extraction gaps this phase targets. The published v2.1 field scores put Parties near 0.43 and 0.44, and the two date fields near 0.38 to 0.49. The evidence study found the gold text in the shown context for every party miss and for most agreement-date and effective-date misses.

The curated file has 60 rows drawn from the 93 party misses and the date-diagnostic table. Thirty-nine are suitable for a later prompt comparison, 19 are not, and 2 are abstention controls. Fifty of the 60 also fail on the other model. Selection rules and the category counts are in `example_selection_report.md`.

Representative patterns:

- Parties. Luna's Aura Systems prediction drops the second legal name's boundary (`Zanotti USA` against ZANOTTI EAST INC.) on a page-1 clause that also contains quoted aliases and a documented collective label. Other located misses omit an additional entity, cut a legal name at the wrong boundary, or return an alias where the legal name is required. Three curated rows are unresolved parentheticals with no separated missing entity. Four rows have a legal name at more than one matcher hit.
- Agreement Date. Both models abstain on explicit dates, including written-month dates and dates in introductory paragraphs. Two curated rows sit beside signature wording. Ambiguous numeric gold dates and incomplete gold annotations are in the file and are not prompt targets.
- Effective Date. Both models on one contract quote an effective-date sentence and mark the date inferred. Other rows have the date in the parser text and an absent prediction. Two rows infer a date from a commencement-term sentence whose gold answer is empty. Two controls already abstain with an empty gold answer.

## Prompt design rationale

Variant A is prompt v001, copied byte-for-byte to `prompt_v001_baseline.md`. Its SHA-1 is `d4383e7256986c65d8e7a6ab9e2406ee1755b113`.

Variant B adds party rules to that text: every contracting legal entity is its own list entry, the legal name is not replaced by a defined alias, a substantive parenthetical stays on that entity, a collective label is not a new entity, a repeated name is still one party, and an unsupported party set is absent. It does not add a rule that picks one of several occurrences.

Variant C adds date rules: Agreement Date and Effective Date are independent, the quote keeps the contract's date words, a numeric date that can be read both ways is absent, a signature date is the Effective Date only when the contract says it is effective on signing, and a duration is not turned into a date. Date fields are absent rather than inferred. The draft also says Expiration Date is returned only when the contract states that date. It does not give a way to calculate an expiration.

The drafts live only under `experiments/prompt_improvement/phase_6/`. `prompts/extraction/` still contains v001 and its lexicon. `PROMPT_VERSION` remains `v001`.

The drafts contain no gold value, no document id, and no evaluation label. The failure file was used to decide which instructions are worth testing. It was not used as few-shot text.

## Experimental controls

The protocol is `experiment_design.md`. The scored comparison, when it is run, uses all 82 development contracts, both model aliases, the same full-document context, schema 1.0.0, and evaluation v2.1. Each variant has its own prompt version. Cost and latency are stored. New predictions go to a new experiment id.

A versus B is the parties comparison. A versus C is the date comparison. The first run does not stack the two instruction sets.

Primary metrics are v2.1 micro-F1 on the target fields, plus micro-F1 on all 13 fields. Secondary readings, using functions that already exist, are the inferred-date count and the party legal-name set difference. A descriptive gap is not a statistical winner.

## Leakage prevention

Gold loading and scoring stay in `contractiq.gold` and `contractiq.evaluation`. Production extraction, catalog, parsing, schema, and validation code do not import those packages. `tests/test_boundary.py` parses those modules and fails if such an import appears. `tests/test_phase6_preparation.py` additionally checks that:

- the installed prompt is still v001 and matches the phase 6 baseline copy
- the drafts are outside `prompts/extraction/`
- the system, user, and field sections of the drafts do not contain document ids, contract ids, or gold or predicted strings from the failure file
- the drafts do not teach an expiration formula

The failure CSV is an analysis artifact. A future runner may read gold only in the scorer, after extraction, which is the boundary the current pipeline already uses.

## Evaluation methodology

Score stored outputs with v2.1 on the 13 active fields. Keep value correctness and evidence state separate. Semantic support stays `not_evaluated`. An inferred date remains a refused quotation even if the value matches. v2.1 can still count that value as a true positive, which is why variant C reports the inferred-date count beside F1.

Do not open the official test split. Do not retune v2.1 to make parentheticals match.

## What a prompt can change

These categories are suitable for the drafts:

- Missing parties, wrong legal-name boundaries, and aliases, when the matcher locates the gold name. That includes the Aura Systems / Zanotti East row and the located multi-party collapses.
- Agreement dates and effective dates whose gold surface is in the parser text, including written-month dates, introductory dates, and the effective-date sentence both models marked inferred.
- Inferred dates whose quote states a term and not the date. The intended behavior is abstention.
- Empty-gold effective dates on which the model already abstains. Those are controls.

## What stays deterministic

Page-marker splits are already located by the production matcher. `<omitted>` joins with intervening words stay separate spans. Running headers and footers on document titles stay an evidence-uniqueness problem. A party name with several matcher hits is not assigned an offset by variant B. None of that requires a model call, and none of it is implemented in this phase.

## What stays ambiguous

Unrecognized parentheticals remain uncertain under v2.1. Incomplete gold dates such as `[]/[]/2000` stay unresolved. Numeric dates that are valid both ways stay unresolved; variant C abstains instead of guessing. Legal names the matcher does not find are not treated as prompt successes. Empty gold answers do not confirm an inferred date.

## Risks

Variant B can return a more complete party string and still lose the v2.1 point because the parenthetical is outside the nine collective forms. Variant C can lower date F1 by abstaining on inferred values that v2.1 currently scores as correct. Longer prompts add a few input tokens. Three variants across 82 contracts and two models are about three times the stored $2.264473975 spend if context length is similar, and the $15 cap has to be checked before any call.

## What should be tested first

Run variant B against variant A on Parties first. The suitable party rows are missing text that the parser already locates, and the instruction does not fight the scorer on the legal-name set itself. Read the parenthetical rows as a qualitative check.

Run variant C second, with F1 and the inferred-date count both pre-registered. Date F1 alone will misread an abstention on a derived date.

Do not start either run from this preparation.

## Experiment 6A results

# Experiment 6A: party prompt comparison

Experiment `20261212T173357Z-1dc3e2a6`. Variant A reuses `20261212T153129Z-63e81c63`. Variant B is prompt v002 on the same 82 documents.

Only Parties is scored. The schema still asks for every active field, and the non-party instructions are the v001 instructions. This result is not an overall prompt improvement.

Variant A was reused because the stored run used prompt v001, schema 1.0.0, pypdfium2 5.15.2, full-document context, the same aliases, no temperature, and completed all 82 documents for both models. The document ids match a fresh parse.

Additional provider cost for variant B: $2.314140475. The stored baseline cost was not spent again.

No statistical significance is claimed.

## luna

| Metric | A v001 | B v002 |
| --- | --- | --- |
| TP / FP / FN | 35 / 47 / 47 | 9 / 68 / 73 |
| Precision | 0.4268292682926829 | 0.11688311688311688 |
| Recall | 0.4268292682926829 | 0.10975609756097561 |
| Micro-F1 | 0.4268292682926829 | 0.11320754716981132 |
| Macro-F1 | 0.4268292682926829 | 0.11320754716981132 |
| Exact party-set matches | 42 | 12 |
| Partial party-set matches | 28 | 11 |
| Complete party-set recall | 0.6097560975609756 | 0.17073170731707318 |
| Missing legal entities | 30 | 116 |
| Extra legal entities | 68 | 52 |
| Alias confusions | 1 | 0 |
| Substantive parentheticals | 3 | 93 |
| Abstentions | 0 | 5 |
| Evidence occurrence | 1.0 | 0.9901477832512315 |
| Unique grounding | 0.697560975609756 | 0.8522167487684729 |
| Ambiguous evidence rate | 0.3024390243902439 | 0.13793103448275862 |
| Unsupported values | 30 | 12 |
| Missing evidence quotes | 0 | 2 |

Documents improved 5, deteriorated 26, unchanged 51. Complete party sets gained 0 and lost 36. Documents with fewer missing entities: 0; more missing entities: 50. Documents with fewer extra entities: 27; more extra entities: 12. False-positive labels increased 26 and decreased 5. Grounding improved 25, deteriorated 8, mixed 3, unchanged 46.

## terra

| Metric | A v001 | B v002 |
| --- | --- | --- |
| TP / FP / FN | 36 / 46 / 46 | 7 / 66 / 75 |
| Precision | 0.43902439024390244 | 0.0958904109589041 |
| Recall | 0.43902439024390244 | 0.08536585365853659 |
| Micro-F1 | 0.43902439024390244 | 0.09032258064516129 |
| Macro-F1 | 0.43902439024390244 | 0.09032258064516129 |
| Exact party-set matches | 42 | 8 |
| Partial party-set matches | 28 | 5 |
| Complete party-set recall | 0.6219512195121951 | 0.0975609756097561 |
| Missing legal entities | 29 | 142 |
| Extra legal entities | 66 | 40 |
| Alias confusions | 0 | 0 |
| Substantive parentheticals | 1 | 103 |
| Abstentions | 0 | 9 |
| Evidence occurrence | 1.0 | 1.0 |
| Unique grounding | 0.7684729064039408 | 0.8682634730538922 |
| Ambiguous evidence rate | 0.2315270935960591 | 0.1317365269461078 |
| Unsupported values | 25 | 11 |
| Missing evidence quotes | 0 | 0 |

Documents improved 6, deteriorated 29, unchanged 47. Complete party sets gained 0 and lost 43. Documents with fewer missing entities: 0; more missing entities: 60. Documents with fewer extra entities: 26; more extra entities: 13. False-positive labels increased 26 and decreased 6. Grounding improved 15, deteriorated 11, mixed 4, unchanged 52.

## Cost

Luna B: $0.230278225 (1255455 input tokens, 146705 output tokens, mean latency 11098.768292682927 ms).

Terra B: $2.08386225 (1255455 input tokens, 102921 output tokens, mean latency 16630.670731707316 ms).

Snapshot before the calls: $3.6122713. Two-times reserve: $7.2245426. Cap $15.

Schema-valid first responses: Luna 82 of 82, Terra 82 of 82. Schema repairs: Luna 0, Terra 0. Retry counts: Luna 0, Terra 0. Generation ids present: Luna 82, Terra 82.

Routed models: Luna `openai/gpt-6-luna` and Terra `openai/gpt-6.1-terra`, both through OpenAI. Those are the same routed models as the stored variant A run. Macro-F1 equals micro-F1 because Parties is the only scored field.

## Decision

Party v002 does not improve complete party-set extraction. Luna's complete sets went from 50 of 82 to 14 of 82. Terra's went from 51 of 82 to 8 of 82. No document gained a complete set. Luna lost 36 complete sets and Terra lost 43.

Party v002 does not reduce missing legal entities. Luna's missing-entity count went from 30 to 116, across 50 documents, and no document lost a missing entity. Terra's count went from 29 to 142, across 60 documents, and no document lost a missing entity. Of the 148 non-true-positive variant B rows, 53 Luna rows and 52 Terra rows stop at `unresolved_parenthetical`. On those rows the annotator records no legal name, so the gold name is counted missing even when the prediction string still contains it with an incorporation clause and a defined-term parenthetical attached. Fifteen Luna rows and 14 Terra rows are `legal_entity_name` mismatches, where the comparison key keeps the Delaware clause inside the name. Luna abstained on 5 documents and Terra on 9.

Party v002 does not add unsupported extra entities in aggregate. Extra legal entities fell from 68 to 52 for Luna and from 66 to 40 for Terra. Unsupported values fell from 30 to 12 for Luna and from 25 to 11 for Terra. Twelve Luna documents and 13 Terra documents did gain an extra entity. Alias confusions went from 1 to 0 for Luna and stayed 0 for Terra.

Unique grounding improved. Luna's unique-grounding rate went from 0.697560975609756 to 0.8522167487684729, and Terra's from 0.7684729064039408 to 0.8682634730538922. Ambiguous-evidence rates fell. Evidence occurrence stayed 1.0 for Terra and 0.9901477832512315 for Luna, which has 2 quotes the matcher did not find. A located quote does not establish that the party set is correct. Semantic support was not evaluated.

Luna and Terra move in the same direction. Terra loses more complete sets, misses more legal-name keys, and abstains more often. Luna v2.1 micro-F1 went from 0.4268292682926829 to 0.11320754716981132. Terra v2.1 micro-F1 went from 0.43902439024390244 to 0.09032258064516129.

The additional provider cost is $2.314140475, under the $3.6122713 snapshot, the $7.2245426 reserve, and the $15 cap. That spend accompanies lower complete-set recall and lower v2.1 F1. It does not justify installing Party v002.

Party v002 stays out of `prompts/extraction/`. Experiment 6B was not started. These differences are descriptive. No statistical significance is claimed.

The 164 variant B requests were stored before scoring. The first scoring pass raised `TypeError` while counting gold-positive documents, after every request had already succeeded. Scoring was then completed from that sqlite. No further model request was sent.

## Experiment 6B results

# Experiment 6B: explicit date prompt comparison

Experiment `20261212T183141Z-5ccab3fc`. Variant A reuses `20261212T153129Z-63e81c63`. Variant C is prompt v003 on the same 82 documents.

Agreement Date and Effective Date are scored separately. Expiration Date is not scored. Party v002 is not part of this prompt. A matching inferred date remains a v2.1 true positive and is not counted as an explicit-date success.

Per-field macro-F1 equals micro-F1 because each table is one field. The two-field macro-F1 is the unweighted mean of the two field scores.

Additional provider cost for variant C: $2.245175725. The stored baseline cost was not spent again.

No statistical significance is claimed.

## luna

### Agreement Date

| Metric | A v001 | C v003 |
| --- | --- | --- |
| TP / FP / FN | 33 / 31 / 38 | 31 / 20 / 40 |
| Precision | 0.515625 | 0.6078431372549019 |
| Recall | 0.4647887323943662 | 0.43661971830985913 |
| Micro-F1 | 0.4888888888888889 | 0.5081967213114753 |
| Macro-F1 | 0.4888888888888889 | 0.5081967213114753 |
| Exact matches | 0 | 0 |
| Normalized matches | 33 | 31 |
| Explicit successes | 29 | 28 |
| Explicit-date accuracy | 0.4084507042253521 | 0.39436619718309857 |
| Matching inferred dates | 1 | 0 |
| Inferred dates | 2 | 0 |
| Abstentions | 18 | 31 |
| Explicit dates missed | 8 | 9 |
| Evidence occurrence | 0.9855072463768116 | 0.9803921568627451 |
| Unique grounding | 0.855072463768116 | 0.9215686274509803 |
| Ambiguous evidence rate | 0.13043478260869565 | 0.058823529411764705 |
| Unsupported values | 9 | 4 |

Documents improved 11, deteriorated 2, unchanged 69. Explicit successes gained 1 and lost 2. Inferred values removed 2. Abstentions added 13. Incorrect dates introduced 0. Grounding improved 3, deteriorated 13, mixed 2, unchanged 64.

### Effective Date

| Metric | A v001 | C v003 |
| --- | --- | --- |
| TP / FP / FN | 21 / 33 / 37 | 19 / 23 / 39 |
| Precision | 0.3888888888888889 | 0.4523809523809524 |
| Recall | 0.3620689655172414 | 0.3275862068965517 |
| Micro-F1 | 0.375 | 0.37999999999999995 |
| Macro-F1 | 0.375 | 0.37999999999999995 |
| Exact matches | 0 | 0 |
| Normalized matches | 21 | 19 |
| Explicit successes | 19 | 19 |
| Explicit-date accuracy | 0.3275862068965517 | 0.3275862068965517 |
| Matching inferred dates | 1 | 0 |
| Inferred dates | 8 | 0 |
| Abstentions | 28 | 40 |
| Explicit dates missed | 6 | 6 |
| Evidence occurrence | 1.0 | 0.9565217391304348 |
| Unique grounding | 0.9852941176470589 | 0.9565217391304348 |
| Ambiguous evidence rate | 0.014705882352941176 | 0.0 |
| Unsupported values | 1 | 1 |

Documents improved 10, deteriorated 2, unchanged 70. Explicit successes gained 2 and lost 2. Inferred values removed 8. Abstentions added 12. Incorrect dates introduced 0. Grounding improved 1, deteriorated 15, mixed 0, unchanged 66.

Agreement and effective dates were distinct in the gold on 28 documents. Variant A distinguished 23, collapsed 5, and swapped 0. Variant C distinguished 27, collapsed 1, and swapped 0.

Two-field micro-F1 A 0.4372469635627531, C 0.45045045045045046. Two-field macro-F1 A 0.43194444444444446, C 0.4440983606557376. Explicit successes A 48, C 47. Inferred dates A 10, C 0. Abstentions A 46, C 71.

## terra

### Agreement Date

| Metric | A v001 | C v003 |
| --- | --- | --- |
| TP / FP / FN | 32 / 27 / 39 | 32 / 22 / 39 |
| Precision | 0.5423728813559322 | 0.5925925925925926 |
| Recall | 0.4507042253521127 | 0.4507042253521127 |
| Micro-F1 | 0.49230769230769234 | 0.512 |
| Macro-F1 | 0.49230769230769234 | 0.512 |
| Exact matches | 0 | 0 |
| Normalized matches | 32 | 32 |
| Explicit successes | 30 | 32 |
| Explicit-date accuracy | 0.4225352112676056 | 0.4507042253521127 |
| Matching inferred dates | 1 | 0 |
| Inferred dates | 2 | 0 |
| Abstentions | 23 | 28 |
| Explicit dates missed | 7 | 5 |
| Evidence occurrence | 1.0 | 1.0 |
| Unique grounding | 0.9365079365079365 | 0.9824561403508771 |
| Ambiguous evidence rate | 0.06349206349206349 | 0.017543859649122806 |
| Unsupported values | 4 | 1 |

Documents improved 5, deteriorated 0, unchanged 77. Explicit successes gained 2 and lost 0. Inferred values removed 2. Abstentions added 5. Incorrect dates introduced 0. Grounding improved 2, deteriorated 4, mixed 2, unchanged 74.

### Effective Date

| Metric | A v001 | C v003 |
| --- | --- | --- |
| TP / FP / FN | 20 / 27 / 38 | 20 / 24 / 38 |
| Precision | 0.425531914893617 | 0.45454545454545453 |
| Recall | 0.3448275862068966 | 0.3448275862068966 |
| Micro-F1 | 0.380952380952381 | 0.39215686274509803 |
| Macro-F1 | 0.380952380952381 | 0.39215686274509803 |
| Exact matches | 0 | 0 |
| Normalized matches | 20 | 20 |
| Explicit successes | 19 | 20 |
| Explicit-date accuracy | 0.3275862068965517 | 0.3448275862068966 |
| Matching inferred dates | 1 | 0 |
| Inferred dates | 6 | 0 |
| Abstentions | 35 | 38 |
| Explicit dates missed | 6 | 5 |
| Evidence occurrence | 1.0 | 1.0 |
| Unique grounding | 1.0 | 1.0 |
| Ambiguous evidence rate | 0.0 | 0.0 |
| Unsupported values | 0 | 0 |

Documents improved 4, deteriorated 1, unchanged 77. Explicit successes gained 1 and lost 0. Inferred values removed 6. Abstentions added 4. Incorrect dates introduced 1. Grounding improved 1, deteriorated 6, mixed 0, unchanged 75.

Agreement and effective dates were distinct in the gold on 28 documents. Variant A distinguished 24, collapsed 4, and swapped 0. Variant C distinguished 27, collapsed 1, and swapped 0.

Two-field micro-F1 A 0.44255319148936173, C 0.4581497797356829. Two-field macro-F1 A 0.43663003663003663, C 0.452078431372549. Explicit successes A 49, C 52. Inferred dates A 8, C 0. Abstentions A 58, C 66.

## Cost

Luna C: $0.216360975 (1259145 input tokens, 117948 output tokens, mean latency 10114.707317073171 ms).

Terra C: $2.02881475 (1259145 input tokens, 90989 output tokens, mean latency 14274.80487804878 ms).

Snapshot before the calls: $3.6184049. Two-times reserve: $7.2368098. Cap $15.

Schema-valid first responses: Luna 82 of 82, Terra 82 of 82. Schema repairs: Luna 0, Terra 0. Retry counts: Luna 0, Terra 0. Generation ids present: Luna 82, Terra 82.

## Decision

luna Agreement Date: explicit successes 29 to 28, v2.1 micro-F1 0.4888888888888889 to 0.5081967213114753, inferred 2 to 0, abstentions 18 to 31, unsupported values 9 to 4, unique grounding 0.855072463768116 to 0.9215686274509803.
luna Effective Date: explicit successes 19 to 19, v2.1 micro-F1 0.375 to 0.37999999999999995, inferred 8 to 0, abstentions 28 to 40, unsupported values 1 to 1, unique grounding 0.9852941176470589 to 0.9565217391304348.
terra Agreement Date: explicit successes 30 to 32, v2.1 micro-F1 0.49230769230769234 to 0.512, inferred 2 to 0, abstentions 23 to 28, unsupported values 4 to 1, unique grounding 0.9365079365079365 to 0.9824561403508771.
terra Effective Date: explicit successes 19 to 20, v2.1 micro-F1 0.380952380952381 to 0.39215686274509803, inferred 6 to 0, abstentions 35 to 38, unsupported values 0 to 0, unique grounding 1.0 to 1.0.

Date v003 is retained for further validation only when every model keeps or raises explicit successes on both date fields, inferred dates do not rise, and incorrect-date false positives do not rise.

That retain rule is not met.

The additional provider cost is $2.245175725. The cost does not justify installing the prompt or another validation round on this result.

Date v003 stays out of `prompts/extraction/`. No combined party-and-date prompt was run. These differences are descriptive.

