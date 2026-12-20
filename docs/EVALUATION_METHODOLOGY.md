# Evaluation methodology

ContractIQ keeps two value scores. Version 1 is the strict score from the first model comparison. Version 2 reads the same stored predictions and applies the comparisons in `contractiq.evaluation.normalization`. Version 2.1 is the current published scorer. It uses the same normalized-value idea as v2, with a narrower party-parenthetical rule. Scoring does not call a model, and it does not rewrite a stored answer.

## Published development results

The frozen quality figures are v2.1 micro-F1 on the 82-contract development split, experiment `20261212T153129Z-63e81c63`, prompt v001, schema 1.0.0, parser pypdfium2 5.15.2.

| Model route | Micro-F1 |
| --- | ---: |
| Luna (`~openai/gpt-luna-latest`) | 0.696875 |
| Terra (`~openai/gpt-terra-latest`) | 0.6965572457966372 |

v2.1 micro-F1 is the harmonic mean of micro-precision and micro-recall over the 13 active fields. It scores whether the normalized extracted value matches gold. It does not require a unique quote. Evidence rates are reported beside F1.

These two results are a near tie. The gap printed in [RESEARCH_FINAL_REPORT.md](RESEARCH_FINAL_REPORT.md) is `0.0003177542033628`. That gap is descriptive. It is not a significance test. Precision favors Terra. Recall favors Luna. Strict v1 leans the other way by a small margin. The figures do not name a model winner.

The official CUAD test split of 102 contracts remains sealed and unscored. It was not used for tuning or model selection. These development numbers are not test-set performance.

Do not combine v1, v2.1, the 10-contract pilot, Experiment 6A, or Experiment 6B into one ranking. The pilot v2.1 micro-F1 values, Luna `0.8654970760233919` and Terra `0.8771929824561404`, come from a different sample.

Field-level scores are in [82_CONTRACT_EXPERIMENT.md](82_CONTRACT_EXPERIMENT.md). Parties are weak for both aliases. Date fields can match after normalization and still fail strict v1. Evidence failures were classified in [EVIDENCE_FAILURE_ANALYSIS.md](EVIDENCE_FAILURE_ANALYSIS.md) and [DETERMINISTIC_EVIDENCE_DIAGNOSTICS.md](DETERMINISTIC_EVIDENCE_DIAGNOSTICS.md). Unique grounding is not semantic support.

The published reports restate stored artifacts. `experiments/` is gitignored on a public clone because those files can contain generation ids. Do not rescore the sealed test set to refresh this page.

## Scorer versions

Evidence location is not an input to either value comparison. A quote can occur, occur once, or be ambiguous whether or not the value matches.

## Version 1

A field is a true positive only when the value passes `values_match` and the evidence gate accepts it. The gate requires state `present`, no `value_not_in_evidence` issue, and one original offset for every quote. An ambiguous title is not a true positive, even when the title string matches.

Dates match only when both strings parse as a complete date with a four-digit year. `4/14/15` does not parse. Parties match as a set of the full annotation spans, including `("Company")`. Durations match after case and whitespace folding only.

Those rules produced the scores in [MODEL_COMPARISON.md](MODEL_COMPARISON.md). That file is the preserved v1 result.

## Version 2

Version 2 asks whether the values refer to the same thing. It then reports evidence on its own lines.

A normalized match is a true positive when gold is positive and the model emitted a value, including when the quote is ambiguous or the value text is not inside the quote. Those evidence facts stay in the evidence rates and the unsupported-value rate. They do not flip the value label.

Equivalence has four results:

| Result | Meaning |
| --- | --- |
| `exact` | The v1 string rule already matched |
| `normalized` | A v2 rule matched and the v1 string rule did not |
| `uncertain` | A reliable separation could not be made. This is not a match |
| `not_equivalent` | The values disagree |

### Dates

Numeric dates are month/day/year. `4/14/15` and `2015-04-14` both resolve to 14 April 2015 because 14 cannot be a month. Written forms (`April 14, 2015`, `14 April 2015`) and ordinals (`14th day of April, 2015`) resolve the same way.

If both orders are possible calendar dates, as in `01/02/15` or `11/12/18`, the reading is `ambiguous` and the pair is uncertain. A month greater than 12, as in `14/04/2015`, is invalid. It is not reread as day/month/year.

Two-digit years use one window on each value by itself: 00–69 become 2000–2069, and 70–99 become 1970–1999. `15` is 2015. `70` is 1970. The other value is not used to pick the century.

A blank component (`08/[]/2019`, `August __, 2019`) is incomplete. It does not match a guessed day. `February 29, 2015` is invalid. The original string is kept on the comparison record.

### Parties

Each span keeps the full annotation, the legal name, and any quoted defined terms.

`ABC Corporation ("the Company")` has legal name `ABC Corporation` and defined term `the Company`. The legal name matches a prediction of `ABC Corporation`. The defined term is stored and is not the match key, so `ABC Corporation ("Company")` does not match `XYZ Inc ("Company")`.

`ABC Corporation (the Company)` and `ABC Corporation (Delaware)` are uncertain. The parenthetical is not a quoted defined term, so it is not deleted. A collective tag such as `(collectively the "Parties")` is not an entity. Party order does not matter. A missing party is not a match.

### Document titles

Title correctness is case and whitespace folding of the whole string. `Services Agreement` matches `SERVICES AGREEMENT`. `Transfer and Servicing Agreement` does not match `TRANSFER AND SERVICING AGREEMENT, d`.

If the title string matches and the title occurs more than once, the value is a true positive in v2 and the evidence remains ambiguous. Unique grounding is not claimed.

### Durations

`thirty (30) days`, `30 days`, and `thirty days` are 30 days. `Successive one (1) calendar year` and `successive 1 year` are 1 year. `calendar` does not change the unit. `30 business days` does not match `30 days`. `6 months` does not match `180 days`. If the word and the parenthetical digit disagree, as in `thirty (31) days`, the pair is uncertain.

`perpetual` matches `Perpetual` by case folding. It is not turned into a number of days.

## What each rate counts

Exact match rate and normalized match rate use the 88 gold-positive field instances as the denominator. Exact means the v1 string rule matched, whether or not v1 gave F1 credit. Normalized means v2 matched, and it includes the exact matches. Uncertain pairs are counted and are not matches.

Evidence occurrence, unique grounding, and ambiguous evidence use quotes, not fields. The unsupported-value rate uses fields that have a value and a located quote. None of those rates is folded into F1.

Precision is true positives over true positives plus false positives. Recall is true positives over true positives plus false negatives. Macro-F1 is the unweighted mean of the 13 field F1 scores. A zero-positive field would stay undefined; every active field on this sample has a defined F1.

## Audit

[EVALUATION_AUDIT.md](EVALUATION_AUDIT.md) reviews this scorer before a larger run. The published v1 and v2 numbers were left as stored. One implemented party rule in v2 is wider than the party section above: a trailing parenthetical is removed when it contains "together" or "collectively", including prose such as `(together with its subsidiaries)`. That is finding B1. Evaluation v2.1, in `contractiq.evaluation.normalization_v21`, removes a parenthetical only when the whole parenthetical equals a documented collective-label form. The v2 function and the v2 result files were not changed. The 82-contract v2.1 figures are recorded at the top of this page and in [82_CONTRACT_EXPERIMENT.md](82_CONTRACT_EXPERIMENT.md). They do not replace the earlier v1 and v2 methodology notes below.
