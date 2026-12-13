# 82-contract development evaluation

Evaluator version: `v2.1`. Experiment `20261212T153129Z-63e81c63`.

Luna and Terra saw the same frozen 82-contract development list, full-document context when the existing token budget allowed it, prompt v001, and schema 1.0.0. Temperature was not sent. The official test file was not opened. Value scores and evidence scores are separate. Semantic support remains `not_evaluated`.

Paired completed documents: 82.

## Preflight

- pass: dev count. 82 development contracts
- pass: unique ids. 82 unique
- pass: dev_train count. 326 dev_train contracts
- pass: no dev_train overlap. 0 shared ids
- pass: no official test overlap. csv 510; train pool 408; filename remainder 102; dev overlap 0. test.json was not opened
- pass: prompt v001. v001
- pass: prompt file. v001
- pass: schema 1.0.0. 1.0.0
- pass: parser pypdfium2. pypdfium2 5.15.2
- pass: evidence profile. zero_width, greek_question_mark, nfc, curly_quotes, dashes, whitespace
- pass: evaluation v2.1. v2.1
- pass: context full. full
- pass: model aliases. ~openai/gpt-luna-latest | ~openai/gpt-terra-latest
- pass: development cap configured. development cap $15; pilot cap $5 is not the binding cap
- pass: no overlapping process. checked process list
- pass: pdf sha256. 82 digests verified
- pass: snapshot within development cap. snapshot $3.5765521; 2x reserve $7.1531042; cap $15

## Scores on paired completed documents

| Model | Version | TP | FP | FN | Precision | Recall | Micro-F1 | Macro-F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| luna | v1 | 257 | 353 | 413 | 0.42131147540983604 | 0.3835820895522388 | 0.40156250000000004 | 0.4311766330156225 |
| luna | v2_1 | 446 | 164 | 224 | 0.7311475409836066 | 0.6656716417910448 | 0.696875 | 0.7244957983524827 |
| terra | v1 | 260 | 319 | 410 | 0.44905008635578586 | 0.3880597014925373 | 0.4163330664531626 | 0.4327014986497932 |
| terra | v2_1 | 435 | 144 | 235 | 0.7512953367875648 | 0.6492537313432836 | 0.6965572457966372 | 0.7173751617017798 |

Pilot v2.1 on the stored 10-contract run, for direction only:

| Model | Pilot v2.1 TP | FP | FN | Micro-F1 |
| --- | --- | --- | --- | --- |
| luna | 74 | 9 | 14 | 0.8654970760233919 |
| terra | 75 | 8 | 13 | 0.8771929824561404 |

## Fields

Gold-positive counts are the paired completed set. A field with fewer than 5 gold positives is too thin for a model ranking.

| Field | Gold positive | Luna v2.1 F1 | Terra v2.1 F1 |
| --- | --- | --- | --- |
| Document Name | 82 | 0.7926829268292683 | 0.7804878048780488 |
| Parties | 82 | 0.4268292682926829 | 0.43902439024390244 |
| Agreement Date | 71 | 0.49253731343283585 | 0.49230769230769234 |
| Effective Date | 58 | 0.37837837837837834 | 0.38461538461538464 |
| Expiration Date | 52 | 0.5476190476190477 | 0.3880597014925373 |
| Renewal Term | 34 | 0.6567164179104478 | 0.7761194029850745 |
| Notice Period To Terminate Renewal | 18 | 0.8648648648648649 | 0.8823529411764706 |
| Governing Law | 68 | 0.874074074074074 | 0.9185185185185185 |
| Anti-Assignment | 55 | 0.9532710280373831 | 0.923076923076923 |
| Cap On Liability | 46 | 0.7397260273972603 | 0.7200000000000001 |
| Termination For Convenience | 24 | 0.7555555555555556 | 0.7391304347826088 |
| License Grant | 42 | 0.9761904761904762 | 0.9655172413793104 |
| Audit Rights | 38 | 0.9599999999999999 | 0.9166666666666667 |

## Evidence, cost, and latency

Evidence rates use quotes. They do not change because a normalized value matched.

- luna: occurrence 0.9748110831234257, unique grounding 0.8350125944584383, ambiguous 0.1397984886649874, unsupported 0.1648148148148148 (89/540). Provider cost $0.215911725 (0.002633069817073170731707317073 per completed document). Mean request latency 8494.268292682927 ms. Actual models: openai/gpt-6-luna.
- terra: occurrence 0.9960106382978723, unique grounding 0.8776595744680851, ambiguous 0.11835106382978723, unsupported 0.12903225806451613 (68/527). Provider cost $2.04856225 (0.02498246646341463414634146341 per completed document). Mean request latency 15475.975609756097 ms. Actual models: openai/gpt-6.1-terra.

## Incomplete documents

Every development contract was completed by both models.

## Reading the comparison

These are descriptive scores on one frozen development split. They are not a significance test, and they do not name a statistical winner.

The 10-contract pilot is a subset of this list. A higher development F1 than the pilot, or a lower one, is a change of sample and of a new extraction. It is not a claim that the pilot measurement was wrong.

v1 remains the strict product score: a value counts only when the evidence gate accepts it. v2.1 is the normalized value score. A v2.1 true positive does not mean the quote was uniquely grounded.

## Recommendation

Every development contract was sent and completed. Prompt v001 and the full-document strategy stay as they were for this run. The decision section below is the recommendation for the next experiment. It does not retune the prompt on these scores, and it does not open the official test set.

Binding budget cap: $15. Controller spend recorded in the cost file is $2.264473975, the sum of the two provider totals. Historical artifact hashes unchanged: `True`.

## Analysis

Scores below are the published counts in `model_metrics.json`, `field_metrics.csv`, `document_metrics.csv`, `evidence_metrics.json`, `cost_and_latency.json`, `failure_analysis.csv`, and `requests.csv`. Field states are counted from `field_results` in `data/processed/dev82/20261212T153129Z-63e81c63/experiments.sqlite`. Each model has 82 × 13 = 1066 field slots.

### Whether the pilot generalizes

The 10-contract pilot is the first 10 ids of this same frozen list, scored with v2.1 on a separate extraction. This run is a new extraction of all 82. Both normalized and strict scores are lower on the 82 than on the pilot.

| Model | Pilot v2.1 micro-F1 | 82-contract v2.1 micro-F1 | Pilot v1 micro-F1 | 82-contract v1 micro-F1 |
| --- | --- | --- | --- | --- |
| Luna | 0.8654970760233919 | 0.696875 | 0.456140350877193 | 0.40156250000000004 |
| Terra | 0.8771929824561404 | 0.6965572457966372 | 0.47953216374269003 | 0.4163330664531626 |

Gold-positive field instances on the 82-contract paired set: 670 (true positives plus false negatives). The pilot denominator was 88.

The drop is concentrated in fields that were perfect or near-perfect on three to ten positives. Parties, dates, and renewal term account for most of it. Clause fields that were already strong on the pilot (license grant, audit rights, anti-assignment, governing law) stay strong.

### Fields that move relative to the pilot

Pilot v2.1 F1 is from `experiments/model_comparison/v2_1/field_metrics.csv`. The 82-contract F1 is the table above. A positive delta means the 82-contract F1 is higher.

| Field | Pilot gold-positive (TP+FN) | Luna pilot F1 | Luna 82 F1 | Terra pilot F1 | Terra 82 F1 |
| --- | --- | --- | --- | --- | --- |
| Document Name | 10 | 0.9 | 0.7926829268292683 | 0.9 | 0.7804878048780488 |
| Parties | 10 | 0.8000000000000002 | 0.4268292682926829 | 0.9 | 0.43902439024390244 |
| Agreement Date | 9 | 0.7058823529411765 | 0.49253731343283585 | 0.7058823529411765 | 0.49230769230769234 |
| Effective Date | 8 | 0.6666666666666666 | 0.37837837837837834 | 0.6666666666666666 | 0.38461538461538464 |
| Expiration Date | 4 | 0.4 | 0.5476190476190477 | 0.4 | 0.3880597014925373 |
| Renewal Term | 4 | 1.0 | 0.6567164179104478 | 1.0 | 0.7761194029850745 |
| Notice Period To Terminate Renewal | 3 | 1.0 | 0.8648648648648649 | 1.0 | 0.8823529411764706 |
| Governing Law | 10 | 1.0 | 0.874074074074074 | 1.0 | 0.9185185185185185 |
| Anti-Assignment | 7 | 0.9333333333333333 | 0.9532710280373831 | 0.9333333333333333 | 0.923076923076923 |
| Cap On Liability | 8 | 0.8571428571428571 | 0.7397260273972603 | 0.8571428571428571 | 0.7200000000000001 |
| Termination For Convenience | 3 | 0.8571428571428571 | 0.7555555555555556 | 0.8571428571428571 | 0.7391304347826088 |
| License Grant | 5 | 1.0 | 0.9761904761904762 | 1.0 | 0.9655172413793104 |
| Audit Rights | 7 | 1.0 | 0.9599999999999999 | 1.0 | 0.9166666666666667 |

Luna expiration date and Luna anti-assignment are the two field scores that rise. Every other published field F1 falls for both models. The largest falls are parties (Luna 0.80 to 0.43, Terra 0.90 to 0.44), renewal term (1.0 to 0.66 and 0.78), and effective date (0.67 to 0.38).

Parties had zero abstentions: Luna 52 present and 30 evidence-unsupported; Terra 57 present and 25 evidence-unsupported. v2.1 still scores those values. Luna's 35 true positives and Terra's 36 true positives out of 82 gold positives are value mismatches after v2.1 normalization. The strict v1 party true-positive counts are 3 and 2, so the evidence gate rejects nearly every party value that normalization accepts.

All three date fields have v1 F1 of 0.0 for both models, the same strict-match pattern as the pilot. v2.1 recovers a minority: agreement-date F1 about 0.49 for both, effective-date F1 about 0.38 for both, expiration-date F1 0.5476190476190477 for Luna and 0.3880597014925373 for Terra.

### Positive-example counts

The scorer flags a field with fewer than 5 gold positives as too thin to rank models. On this run every field is above that line. The smallest sets are Notice Period To Terminate Renewal (18) and Termination For Convenience (24). Expiration date had 4 gold positives on the pilot, renewal term 4, and notice 3, which is why those pilot F1 values of 1.0 and 0.4 were thin. On 82 contracts those fields have 52, 34, and 18 positives.

### Whether model differences are consistent

v2.1 micro-F1 differs by 0.0003177542033627745 (Luna 0.696875, Terra 0.6965572457966372). Macro-F1 is 0.7244957983524827 versus 0.7173751617017798. Precision favors Terra (0.7512953367875648 versus 0.7311475409836066). Recall favors Luna (0.6656716417910448 versus 0.6492537313432836).

Per document, Luna has the higher v2.1 true-positive count on 20 contracts, Terra on 12, and the counts are equal on 50. The median per-document gap is 0. The mean gap is 0.13414634146341464 true positives in Luna's direction.

The field ordering is mixed. The two gaps larger than 0.10 F1 point in opposite directions:

| Field | Gold positive | Luna v2.1 F1 | Terra v2.1 F1 | Direction |
| --- | --- | --- | --- | --- |
| Expiration Date | 52 | 0.5476190476190477 | 0.3880597014925373 | Luna |
| Renewal Term | 34 | 0.6567164179104478 | 0.7761194029850745 | Terra |
| Audit Rights | 38 | 0.9599999999999999 | 0.9166666666666667 | Luna |
| Governing Law | 68 | 0.874074074074074 | 0.9185185185185185 | Terra |

Terra's expiration-date recall is 0.25 (13/52) against Luna's 0.4423076923076923 (23/52). Terra marked Expiration Date absent on 66 of 82 documents. Luna marked it absent on 49 and extraction-failed on 18. The recall gap is an abstention gap.

Agreement date and effective date F1 differ by less than 0.01. Document name, parties, notice, cap, termination, license, and anti-assignment differ by less than 0.05. A single direction does not hold across fields.

### Cost and latency per document

Both models received the same 1,235,283 input tokens. Luna returned 123,015 output tokens. Terra returned 100,904.

| Model | Provider cost | Per completed document | Mean request latency | p50 | p90 | Max |
| --- | --- | --- | --- | --- | --- | --- |
| Luna | $0.215911725 | $0.002633069817073170731707317073 | 8494.268292682927 ms | 8247 ms | 11139 ms | 15094 ms |
| Terra | $2.04856225 | $0.02498246646341463414634146341 | 15475.975609756097 ms | 15475 ms | 21382 ms | 24260 ms |

Terra's per-document provider cost is 9.49 times Luna's. Terra's mean request latency is 1.82 times Luna's. Pilot means were 8079.2 ms and 14924.9 ms, so latency is in the same band as the pilot. Pilot per-document cost was $0.000950435 for Luna and $0.021166965 for Terra. The 82-contract documents cost more per call because they are longer. Input tokens match across models, which is the full-document window sent once per document.

Preflight snapshot for both models was $3.5765521. The 2× reserve was $7.1531042. The pilot provider cost scaled by 82/10 was $1.8136268. Recorded spend is $2.264473975, between the scaled pilot figure and the snapshot, and under the $15 cap. Preflight account balance was total credits $5, usage $0.671837095, remaining $4.328162905. The cap was not raised.

### Evidence grounding and unsupported values

Semantic support is `not_evaluated` on every span. These rates are quote location and value-in-quote checks. They are separate from value F1.

| Model | Quotes | Unique | Ambiguous | Not found | Occurrence | Unique grounding | Ambiguous rate | Unsupported values |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Luna | 794 | 663 | 111 | 20 | 0.9748110831234257 | 0.8350125944584383 | 0.1397984886649874 | 89/540 (0.1648148148148148) |
| Terra | 752 | 660 | 89 | 3 | 0.9960106382978723 | 0.8776595744680851 | 0.11835106382978723 | 68/527 (0.12903225806451613) |

Pilot unique-grounding rates were 0.9047619047619048 for Luna and 0.89 for Terra. On 82 contracts Luna's unique-grounding rate is lower and Terra's is close to the pilot. Terra locates a larger share of its quotes uniquely and leaves 3 quotes not found against Luna's 20.

Document Name is evidence-unsupported on 37 of 82 documents for each model. That is the main reason v1 document-name F1 stays near 0.40 while v2.1 document-name F1 is near 0.79: the normalized title matches, and the quote is often ambiguous so v1 withholds credit.

### Schema validity and missing fields

All 164 first responses were schema-valid (`schema_valid_first` true on 164/164 document rows). `schema_repair` is 0 on every request. `retry_count` is 0 on every request. Request status is success on 164/164. Failure category on the request log is empty. Every request has a generation id and a provider-reported cost. Actual models are `openai/gpt-6-luna` and `openai/gpt-6.1-terra`, provider OpenAI, prompt v001, schema 1.0.0.

Missing fields, using the v1 definition (absent, extraction failed, or not evaluated):

| Model | Absent | Extraction failed | Not evaluated | Missing | Missing rate |
| --- | --- | --- | --- | --- | --- |
| Luna | 450 | 30 | 0 | 480 | 480/1066 |
| Terra | 483 | 17 | 0 | 500 | 500/1066 |

Evidence-unsupported is a rejected value, so it is outside the missing count: 97 Luna, 70 Terra. Those slots still carry a value.

### Failure patterns

There were no provider failures, no transport retries, no schema repairs, no budget stops, and no documents skipped for OCR or context length. All 82 documents fit the 180,000-token full-document budget.

`failure_analysis.csv` has 47 field rows, all `extraction_failed` with detail "model marked the value as inferred rather than directly quoted". Luna 30, Terra 17. Luna's rows are concentrated on Expiration Date (18) and Effective Date (8), plus Agreement Date (2), Renewal Term (1), and Notice Period (1). Terra's rows are spread across Effective Date (6), Renewal Term (3), Expiration Date (2), Agreement Date (2), and one each of Notice Period, License Grant, Governing Law, and Termination For Convenience. Every one of those 47 fields still has a stored value. The pipeline refused to treat an inferred value as a quotation.

### Whether the pilot ordering holds

On the pilot, Terra led v2.1 by one true positive (75 versus 74) and by micro-F1 0.8771929824561404 versus 0.8654970760233919. On these 82 contracts the normalized micro-F1 ordering reverses, and the gap shrinks to 0.0003177542033627745, with Luna at 446 true positives and Terra at 435. The strict v1 ordering stays with Terra: 260 versus 257 true positives, micro-F1 0.4163330664531626 versus 0.40156250000000004. The two scores name different models, and both gaps are small relative to 670 gold-positive fields. This comparison does not support a statistical-significance claim and does not name a winner.

### Context coverage of gold spans

`context_recall` in `document_metrics.csv` is the share of gold spans whose whitespace-collapsed text occurs in the text shown to the model. It is identical for Luna and Terra on all 82 contracts, because both received the same full-document parse. Mean recall is 0.8359721314466992. The minimum is 0.4222222222222222. 23 documents recall every gold span. 59 miss at least one. 29 are below 0.8. The parser and the context strategy were left unchanged. A gold span absent from the parse cannot be quoted.

## Decision

### Model comparison

On identical completed documents, normalized micro-F1 is 0.696875 for Luna and 0.6965572457966372 for Terra. Strict micro-F1 is 0.40156250000000004 and 0.4163330664531626. The models trade field-level advantages. Expiration date favors Luna because Terra abstains more often. Renewal term and governing law favor Terra. Parties are weak for both (v2.1 F1 0.4268292682926829 and 0.43902439024390244) after looking solved on the 10-contract pilot.

### Evaluation reliability

Evaluation v2.1 was applied as approved, with the published caveats. v1 and v2.1 are both reported. Value credit and evidence credit stay separate. Semantic support was not evaluated. Historical v1, v2, and v2.1 artifact SHA-1s are unchanged. The party-rule caveat still applies: a collective parenthetical outside the nine closed forms is scored as a miss. Party F1 near 0.43 on 82 contracts is consistent with real value misses (zero party abstentions, 35 and 36 true positives) and with that under-count. This run does not separate those two causes.

### Cost efficiency

Luna's provider cost is $0.215911725 for 82 documents. Terra's is $2.04856225. Combined controller spend is $2.264473975 against a $15 cap and a $3.5765521 snapshot estimate. Luna produces the same normalized micro-F1 band at about one tenth of Terra's provider cost and at 8494 ms mean request latency against 15476 ms.

### Evidence quality

Terra's quotes are more often uniquely located (0.8776595744680851 versus 0.8350125944584383), more often found at all (occurrence 0.9960106382978723 versus 0.9748110831234257), and less often unsupported (0.12903225806451613 versus 0.1648148148148148). Luna emits more quotes (794 versus 752) and more quotes that are ambiguous or not found. Document Name accounts for 37 evidence-unsupported fields on each model.

### Remaining technical risks

- Gold-span coverage of the pypdfium2 full-document text averages 0.8359721314466992, and 59 of 82 documents miss at least one span. That ceiling is shared by both models.
- Date v1 F1 is 0.0 because strict matching and the evidence gate still reject normalized dates. v2.1 agreement and effective date F1 remain below 0.50.
- Parties v2.1 recall is 0.4268292682926829 and 0.43902439024390244. The closed collective-label set under-counts unseen wording, and many party strings still miss after that rule.
- 47 inferred values were stored and then marked extraction-failed, mostly Luna expiration and effective dates. They do not become true positives under the quotation rule.
- Ambiguous quotes still have no offsets. Unique grounding is 0.84–0.88, so a large minority of quotes cannot be pointed at a single location.
- The development budget remaining after this spend was not re-queried. The preflight remainder was $4.328162905 and the recorded spend is $2.264473975.

### Next experiment

Keep these predictions, prompt v001, the parser, the evidence profile, the schema, and the full-document strategy. Do not open the official test set. The useful next measurement is an evidence study on the stored outputs: ambiguous document-name quotes, party strings that miss under v2.1, and date fields marked inferred or absent. That study can be done without another model call. A new prompt or a different context strategy would be a different experiment and is out of scope for this one.
