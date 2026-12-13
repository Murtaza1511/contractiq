# Research final report

Prompt v001 remains the production candidate. Party v002 is rejected. Date v003 is rejected as a global production replacement. No combined prompt was created. Luna and Terra both remain research candidates. No production model winner is declared.

This report reads stored artifacts only. No model was called. No prompt, prediction, scorer, or historical result file was changed. The official CUAD test set was not opened.

## Configuration freeze

| Item | Frozen value |
| --- | --- |
| Production candidate prompt | v001 |
| Prompt SHA-1 | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | 1.0.0 |
| Parser | pypdfium2 5.15.2 |
| Evidence verification | `zero_width`, `greek_question_mark`, `nfc`, `curly_quotes`, `dashes`, `whitespace` |
| Evaluation | v2.1 |
| Context | Full document, token budget 180000 |
| Temperature | Not sent |
| Luna alias | `~openai/gpt-luna-latest` |
| Terra alias | `~openai/gpt-terra-latest` |
| Routed Luna, observed | `openai/gpt-6-luna` via OpenAI |
| Routed Terra, observed | `openai/gpt-6.1-terra` via OpenAI |
| Development cap | $15 |
| Safety reserve | 2 times the pre-call snapshot |
| Semantic support | `not_evaluated` |

The routed model IDs are what OpenRouter returned on the pilot, the 82-contract run, Experiment 6A, and Experiment 6B. They are observations, not a guarantee of future routing.

## What can be compared

Strict v1 and normalized v2.1 can be compared inside one contract set. v1 accepts a value only when the field is present, the value is inside its quotes, and every quote is located. v2.1 scores the normalized value and does not treat a located quote as proof of the value. A v1 F1 and a v2.1 F1 are different measurements of the same predictions.

The 10-contract pilot and the 82-contract baseline both score all 13 active fields, so their micro-F1 and macro-F1 are the same kind of score. They are not the same sample. A higher pilot F1 does not transfer to the 82-contract set.

Experiment 6A scores Parties only. Its micro-F1 equals its macro-F1 because one field is scored. That number is not an overall prompt score and is not comparable to the 13-field micro-F1. Variant A of 6A is the stored 82-contract v001 predictions. Its Parties TP, FP, and FN match the published v2.1 Parties row: Luna 35/47/47 and Terra 36/46/46.

Complete party-set recall is a descriptive name-set reading. It was computed for Experiment 6A. It was not computed for the pilot. It is not the v2.1 Parties F1.

Experiment 6B scores Agreement Date and Effective Date only. Variant A and variant C use the same judge, so they can be compared with each other. Explicit-date success requires a normalized match, state `present`, and a value that was not marked inferred. A matching inferred date stays a v2.1 true positive and is reported separately. These explicit-success counts were not computed for the pilot.

The published v2.1 date table and the 6B table share TP and FN. FP is one higher in 6B for Luna Agreement Date, Luna Effective Date, and Terra Effective Date. The published scorer excludes a gold row whose answer string is empty while a gold span is present. The 6B judge counts a prediction on that row as a false positive. The three rows are Lucid's Agreement Date for Luna, and Allison Transmission's Effective Date for both models. Terra Agreement Date FP matches the published count. Inside 6B, the A-versus-C comparison uses one rule for both prompts.

Unique grounding on the pilot and the 82-contract baseline covers every active field. Unique grounding in 6A covers party quotes. Unique grounding in 6B covers the quotes for that date field. Those rates answer different questions.

Unsupported values have the same split. The pilot and baseline counts are all-field unsupported fields. The 6A and 6B counts are unsupported values for the scored field.

Schema validity is comparable as a request outcome. Every completed request in these four runs was schema-valid on the first response.

## Overall scores

### 10-contract pilot

| Model | View | TP / FP / FN | Precision | Recall | Micro-F1 | Macro-F1 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Luna | v1 | 39 / 44 / 49 | 0.46987951807228917 | 0.4431818181818182 | 0.456140350877193 | 0.43186813186813183 |
| Luna | v2.1 | 74 / 9 / 14 | 0.891566265060241 | 0.8409090909090909 | 0.8654970760233919 | 0.8553975436328377 |
| Terra | v1 | 41 / 42 / 47 | 0.4939759036144578 | 0.4659090909090909 | 0.47953216374269003 | 0.45750915750915755 |
| Terra | v2.1 | 75 / 8 / 13 | 0.9036144578313253 | 0.8522727272727273 | 0.8771929824561404 | 0.8630898513251454 |

Strict v1 Parties and both date fields are 0 F1 for both models on these 10 contracts. v2.1 Parties F1 is 0.8000000000000002 for Luna and 0.9 for Terra. All-field unique grounding is 0.9047619047619048 for Luna and 0.89 for Terra. Unsupported fields are 9 of 76 for Luna and 10 of 76 for Terra.

### 82-contract baseline

| Model | View | TP / FP / FN | Precision | Recall | Micro-F1 | Macro-F1 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Luna | v1 | 257 / 353 / 413 | 0.42131147540983604 | 0.3835820895522388 | 0.40156250000000004 | 0.4311766330156225 |
| Luna | v2.1 | 446 / 164 / 224 | 0.7311475409836066 | 0.6656716417910448 | 0.696875 | 0.7244957983524827 |
| Terra | v1 | 260 / 319 / 410 | 0.44905008635578586 | 0.3880597014925373 | 0.4163330664531626 | 0.4327014986497932 |
| Terra | v2.1 | 435 / 144 / 235 | 0.7512953367875648 | 0.6492537313432836 | 0.6965572457966372 | 0.7173751617017798 |

The v2.1 micro-F1 gap is 0.0003177542033628. That gap is descriptive. It does not choose a model.

On this set, strict v1 F1 is 0 for Agreement Date, Effective Date, and Expiration Date for both models. v2.1 Parties F1 is 0.4268292682926829 for Luna and 0.43902439024390244 for Terra, below the 10-contract v2.1 Parties scores. All-field unique grounding is 0.8350125944584383 for Luna and 0.8776595744680851 for Terra. Unsupported fields are 89 of 540 for Luna and 68 of 527 for Terra. Ambiguous-evidence rates are 0.1397984886649874 and 0.11835106382978723.

Per-field precision, recall, and F1 for both contract sets are in `experiments/research_consolidation/field_comparison.csv`.

## Experiment 6A, Parties

Variant A is the baseline above. Variant B is Party v002.

| Model | Prompt | TP / FP / FN | Micro-F1 | Complete sets | Complete-set recall | Exact sets | Partial sets |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Luna | v001 | 35 / 47 / 47 | 0.4268292682926829 | 50 | 0.6097560975609756 | 42 | 28 |
| Luna | v002 | 9 / 68 / 73 | 0.11320754716981132 | 14 | 0.17073170731707318 | 12 | 11 |
| Terra | v001 | 36 / 46 / 46 | 0.43902439024390244 | 51 | 0.6219512195121951 | 42 | 28 |
| Terra | v002 | 7 / 66 / 75 | 0.09032258064516129 | 8 | 0.0975609756097561 | 8 | 5 |

| Model | Prompt | Missing entities | Extra entities | Abstentions | Unique grounding | Ambiguous evidence | Unsupported values |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Luna | v001 | 30 | 68 | 0 | 0.697560975609756 | 0.3024390243902439 | 30 |
| Luna | v002 | 116 | 52 | 5 | 0.8522167487684729 | 0.13793103448275862 | 12 |
| Terra | v001 | 29 | 66 | 0 | 0.7684729064039408 | 0.2315270935960591 | 25 |
| Terra | v002 | 142 | 40 | 9 | 0.8682634730538922 | 0.1317365269461078 | 11 |

No document gained a complete party set. Luna lost 36 complete sets and Terra lost 43. Missing entities increased on 50 Luna documents and 60 Terra documents, and decreased on none. Five Luna documents and six Terra documents improved on the v2.1 label. Twenty-six and 29 deteriorated.

## Experiment 6B, dates

Variant A is the same baseline. Variant C is Date v003. Exact string matches are 0 in every cell because the accepted matches are normalized dates.

| Model | Field | Prompt | TP / FP / FN | Micro-F1 | Explicit successes | Explicit accuracy | Inferred | Matching inferred | Abstentions | Unsupported | Unique grounding |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Luna | Agreement Date | v001 | 33 / 31 / 38 | 0.4888888888888889 | 29 | 0.4084507042253521 | 2 | 1 | 18 | 9 | 0.855072463768116 |
| Luna | Agreement Date | v003 | 31 / 20 / 40 | 0.5081967213114753 | 28 | 0.39436619718309857 | 0 | 0 | 31 | 4 | 0.9215686274509803 |
| Luna | Effective Date | v001 | 21 / 33 / 37 | 0.375 | 19 | 0.3275862068965517 | 8 | 1 | 28 | 1 | 0.9852941176470589 |
| Luna | Effective Date | v003 | 19 / 23 / 39 | 0.37999999999999995 | 19 | 0.3275862068965517 | 0 | 0 | 40 | 1 | 0.9565217391304348 |
| Terra | Agreement Date | v001 | 32 / 27 / 39 | 0.49230769230769234 | 30 | 0.4225352112676056 | 2 | 1 | 23 | 4 | 0.9365079365079365 |
| Terra | Agreement Date | v003 | 32 / 22 / 39 | 0.512 | 32 | 0.4507042253521127 | 0 | 0 | 28 | 1 | 0.9824561403508771 |
| Terra | Effective Date | v001 | 20 / 27 / 38 | 0.380952380952381 | 19 | 0.3275862068965517 | 6 | 1 | 35 | 0 | 1.0 |
| Terra | Effective Date | v003 | 20 / 24 / 38 | 0.39215686274509803 | 20 | 0.3448275862068966 | 0 | 0 | 38 | 0 | 1.0 |

Two-field explicit successes moved from 48 to 47 for Luna and from 49 to 52 for Terra. Inferred dates moved from 10 to 0 for Luna and from 8 to 0 for Terra. Abstentions moved from 46 to 71 for Luna and from 58 to 66 for Terra.

Where the gold Agreement Date and Effective Date differ, 28 documents, Luna distinguished 23 under v001 and 27 under v003. Terra distinguished 24 and then 27. Neither prompt swapped the two dates.

## Cost and schema validity

| Experiment | Model | Prompt | Provider USD | Input tokens | Output tokens | Mean latency ms | Schema-valid first |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| Pilot | Luna | v001 | 0.00950435 | 183315 | 15337 | 8079.2 | 10 of 10 |
| Pilot | Terra | v001 | 0.21166965 | 183315 | 12201 | 14924.9 | 10 of 10 |
| Baseline | Luna | v001 | 0.215911725 | 1235283 | 123015 | 8494.268292682927 | 82 of 82 |
| Baseline | Terra | v001 | 2.04856225 | 1235283 | 100904 | 15475.975609756097 | 82 of 82 |
| 6A additional | Luna | v002 | 0.230278225 | 1255455 | 146705 | 11098.768292682927 | 82 of 82 |
| 6A additional | Terra | v002 | 2.08386225 | 1255455 | 102921 | 16630.670731707316 | 82 of 82 |
| 6B additional | Luna | v003 | 0.216360975 | 1259145 | 117948 | 10114.707317073171 | 82 of 82 |
| 6B additional | Terra | v003 | 2.02881475 | 1259145 | 90989 | 14274.80487804878 | 82 of 82 |

Retry count was 0 on every row. The 6A and 6B amounts are additional spend. The baseline was not purchased again. Schema repair was 0 on the baseline and on both prompt experiments.

## Why the prompt changes lost

### Party v002

Observed. On the same 82 documents, Party v002 raised unique party-quote grounding and lowered the ambiguous-evidence rate for both models. It also lowered unsupported party values and extra legal-entity counts. Those readings moved together with a collapse in complete party-set recall, v2.1 Parties F1, and exact party-set matches. Missing legal-entity counts rose, and no document had fewer missing entities.

The failure file shows the form of that loss. Of the variant B rows that are not true positives, 53 Luna rows and 52 Terra rows stop at `unresolved_parenthetical`. On an unresolved parenthetical the annotator records no legal name, so the gold name is counted missing even when the prediction string still contains it. The inspected predictions attach an incorporation clause and a defined-term parenthetical. Fifteen Luna rows and 14 Terra rows keep a Delaware clause inside the comparison key, so the key does not equal the gold legal name.

Hypothesis, not a further measurement. The v002 system text tells the model to keep a substantive parenthetical on the entity. The paired predictions changed in that direction. This study did not remove that sentence and rerun, so it does not isolate one bullet as the cause. A narrower party instruction was not tested. The observed retain decision does not depend on that isolation: the complete-set and v2.1 losses are large for both models, and the additional $2.314140475 does not buy a better party set.

### Date v003

Observed. Inferred dates fell to zero for both models and both fields. Matching inferred dates, which v2.1 still counts as true positives, also fell to zero. Unsupported values fell or stayed flat. Micro-F1 rose on all four model-field slices because false positives fell. Explicit successes did not rise together: Terra Agreement Date 30 to 32, Terra Effective Date 19 to 20, Luna Effective Date stayed 19, and Luna Agreement Date fell 29 to 28. Abstentions rose on every slice. Luna's Effective Date unique grounding fell from 0.9852941176470589 to 0.9565217391304348. Agreement Date unique grounding rose for both models. Terra Effective Date grounding stayed at 1.0.

The pre-registered retain rule required every model to keep or raise explicit successes on both fields. Luna's Agreement Date explicit successes fell by one, so the rule is not met. The additional $2.245175725 does not justify installing the prompt.

Hypothesis, not a further measurement. Some of the new abstentions are the behavior the draft requested for inferred dates and for numeric dates that can be read both ways. This consolidation does not relabel those abstentions as mistakes or as successes beyond the explicit-success count already stored. A prompt that removes inferred dates with fewer new abstentions was not tested.

### Why v001 stays

v001 is the only prompt that was scored on all 13 fields. v002 made Parties worse on the name-set and v2.1 readings that the experiment used to decide. v003 removed inferred dates and did not improve explicit-date extraction for every model and field. Neither draft is installed. The production directory still contains `v001.md` and `v001_lexicon.json`.

## Known limitations

The development set is 82 contracts from the frozen train split. The official test set is sealed and has no score here.

Semantic support was not evaluated. A unique quote location is not a correct value. Ambiguous quotes store a match count and no offsets.

v2.1 leaves an unrecognized parenthetical uncertain. It does not equate ambiguous numeric dates. It does not derive an expiration date from a duration. The historical v2 collective-label check still has its recorded substring behavior. That v2 behavior was not changed, and v2 is not the deciding score.

The 6B date FP column is one higher than the published v2.1 column on the three empty-answer rows named above. The two tables must not be subtracted as if they used one rule.

Pilot v2 field rows equal pilot v2.1 field rows in the published file. That equality is specific to those 10 contracts. It is not a claim that v2 and v2.1 are the same algorithm.

No statistical significance is claimed for any gap in this report.

## Integrity check

The 41 historical hashes recorded by Experiment 6B still match. The set covers prompt v001, the v003 draft, the v1, v2, and v2.1 pilot artifacts, the evidence-study files, and the stored prediction trees for the 82-contract baseline and Experiment 6A. The full test suite passed, 167 tests. Production `prompts/extraction/` still contains only `v001.md` and `v001_lexicon.json`.

## Artifacts

- `experiments/research_consolidation/summary.json`
- `experiments/research_consolidation/field_comparison.csv`
- `experiments/research_consolidation/cost_comparison.csv`
- `docs/EXPERIMENT_REGISTRY.md`
