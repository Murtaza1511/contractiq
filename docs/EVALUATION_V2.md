# Evaluation v2

Scored from the stored batch `20261212T143617Z-ef8fdf9e`. The model responses were not regenerated. The v1 files in `experiments/model_comparison/` were not replaced. Recounting those stored rows with the v1 scorer reproduces Luna 39/44/49 and Terra 41/42/47.

The rules are in [EVALUATION_METHODOLOGY.md](EVALUATION_METHODOLOGY.md). Value F1 and evidence rates are separate. This sample does not rank the models.

## Scores

Denominator for recall and for the match rates: 88 gold-positive fields. Precision denominators are 83 (v1, both models) and, in v2, 83 again (Luna 74+9, Terra 75+8).

| | Luna v1 | Terra v1 | Luna v2 | Terra v2 |
| --- | ---: | ---: | ---: | ---: |
| TP / FP / FN | 39 / 44 / 49 | 41 / 42 / 47 | 74 / 9 / 14 | 75 / 8 / 13 |
| Precision | 0.46987951807228917 | 0.4939759036144578 | 0.891566265060241 | 0.9036144578313253 |
| Recall | 0.4431818181818182 | 0.4659090909090909 | 0.8409090909090909 | 0.8522727272727273 |
| Micro-F1 | 0.456140350877193 | 0.47953216374269003 | 0.8654970760233919 | 0.8771929824561404 |
| Macro-F1 | 0.43186813186813183 | 0.45750915750915755 | 0.8553975436328377 | 0.8630898513251454 |

| | Luna | Terra | Denominator |
| --- | ---: | ---: | --- |
| Exact value matches | 52 (0.5909090909090909) | 53 (0.6022727272727273) | 88 |
| Normalized value matches | 74 (0.8409090909090909) | 75 (0.8522727272727273) | 88 |
| Uncertain equivalences | 3 | 2 | gold-positive fields with a prediction that could not be separated |

Exact matches are v1 string agreements. They include values v1 refused to score as true positives because the quote was ambiguous or unsupported. Normalized matches add the calendar, legal-name, and duration rules.

## Classifications that changed

69 field labels changed. Every change is `fp_fn` to `tp`. Luna accounts for 35 and Terra for 34. No true positive was removed.

| Field | Luna v1 → v2 (TP/FP/FN) | Terra v1 → v2 (TP/FP/FN) | What changed |
| --- | --- | --- | --- |
| Document Name | 3/7/7 → 9/1/1 | 3/7/7 → 9/1/1 | Case-folded title, evidence left ambiguous |
| Parties | 0/10/10 → 8/2/2 | 0/10/10 → 9/1/1 | Legal name, defined term kept separate |
| Agreement Date | 0/8/9 → 6/2/3 | 0/8/9 → 6/2/3 | Unambiguous month/day/year |
| Effective Date | 0/7/8 → 5/2/3 | 0/7/8 → 5/2/3 | Same date rule |
| Expiration Date | 0/1/4 → 1/0/3 | 0/1/4 → 1/0/3 | `7/31/19` = `2019-07-31` |
| Renewal Term | 0/4/4 → 4/0/0 | 0/4/4 → 4/0/0 | Case fold, plus 1 year |
| Notice Period | 0/3/3 → 3/0/0 | 0/3/3 → 3/0/0 | `30 calendar days` = `30 days` |
| Anti-Assignment | 6/2/1 → 7/1/0 | unchanged 7/1/0 | Luna `yes` already matched `Yes`; the quote was not unique |
| License Grant | 4/1/1 → 5/0/0 | unchanged 5/0/0 | Same evidence separation |
| Governing Law, Cap On Liability, Termination For Convenience, Audit Rights | unchanged | unchanged | |

## Evidence, unchanged

| | Luna | Terra |
| --- | ---: | ---: |
| Quotes | 105 | 100 |
| Occurrence | 0.9809523809523809 (103/105) | 1.0 (100/100) |
| Unique grounding | 0.9047619047619048 (95/105) | 0.89 (89/100) |
| Ambiguous | 0.0761904761904762 (8/105) | 0.11 (11/100) |
| Not found | 2 | 0 |
| Unsupported value | 0.11842105263157894 (9/76) | 0.13157894736842105 (10/76) |

Unique grounding did not increase. A title that occurs twice is still ambiguous.

## Corrected comparisons

- Gold `3/18/10`, prediction `2010-03-18`. Both are 18 March 2010. The day 18 cannot be a month.
- Gold `AURA SYSTEMS INC. ("Aura"); ZANOTTI EAST INC. ("Zanotti") (collectively the "Parties")`, prediction `AURA SYSTEMS INC.; ZANOTTI EAST INC.`. The legal names match. `Aura` and `Zanotti` stay on the span as defined terms. The collective tag is not a third party.
- Gold `SERVICES AGREEMENT`, prediction `Services Agreement`, quote found twice. Value credit is granted. The evidence record stays `ambiguous_match` with no offset.
- Gold `successive 1 year`, Luna `Successive one (1) calendar year`, Terra `Successive 1-year periods`. Both are 1 year. `calendar` is not a unit conversion.
- Gold `30 days`, prediction `30 calendar days`.

## Rejected or left uncertain

- `11/12/18` against `2018-11-12` is uncertain for both models, on Agreement Date and Effective Date. November 12 and December 11 are both valid. No order was chosen. Four of the five uncertain rows are this pair.
- Luna `[*] (Distributor)` against gold `[*] ("Distributor")` is uncertain because the prediction's parentheses are not a quoted defined term. Terra predicted `[*]` and that legal name matched.
- `08/[]/2019` does not match `August __, 2019` or `08/__/2019`. Neither side has a day.
- `Transfer and Servicing Agreement` does not match `TRANSFER AND SERVICING AGREEMENT, d`.
- `VERIZON OWNER TRUST` does not match `VERIZON OWNER TRUST 2020-A`. The extra token stays a different legal name.
- `yes` does not match gold `No` on Anti-Assignment.
- `6 months` would not match `180 days`, and `30 business days` would not match `30 days`. Those pairs were not in this sample; the tests hold the rejection.

## Limits

The two-digit window is a fixed policy, not a fact recovered from the contract. A 1970 date written as `4/14/70` is kept in 1970. A date whose two numbers are both at most 12 stays unresolved even when CUAD almost certainly meant month/day.

Version 2 value credit does not mean the quote was verified. Unsupported values and ambiguous quotes are still in the evidence table. The 82-contract evaluation was not run.

Every changed row is in `experiments/model_comparison/v2/classification_changes.csv`. Uncertain rows are in `uncertain.csv`.

## Tests

94 tests passed, including the date, party, title, duration, and false-equivalence cases in `tests/test_evaluation_normalization.py`.
