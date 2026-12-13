# Evaluation v2 audit

Audit of the stored 10-contract evaluation before any larger development run. No model was called. Prompt v001, the stored predictions, the frozen split, and the published v1 and v2 score files were not modified. The official CUAD test set was not opened.

**Verdict for v2: NOT READY**

The date, duration, metric, evidence, and reproducibility checks passed. One party rule is wider than the written policy and can grant a full party match after deleting a non-alias parenthetical. Party F1 feeds macro-F1, so this scorer is not safe as the decision metric for the 82-contract run. That run was not started.

The v2.1 correction is in the last section. It does not replace the findings above.

The stored v1 and v2 numbers remain the historical record. The defect did not fire on the 10-contract party gold, so those published party true positives still stand.

## Findings

| ID | Area | Severity | Result |
| --- | --- | --- | --- |
| A | Date normalization | Pass, with notes | Rules match the written policy and stay on date fields when the value is a string |
| B1 | Party parentheticals | Major | Any parenthetical containing "together" or "collectively" is deleted |
| B | Party set matching | Pass, aside from B1 | Aliases are not legal names, and a partial set gets no credit |
| C1 | Duration articles | Minor | `a` and `an` count as 1, which the methodology paragraph does not say |
| C | Duration units | Pass | Months stay months, and business days stay distinct from calendar days |
| D | Metric integrity | Pass | One field produces one label. A substitution is one false positive and one false negative |
| E | Evidence independence | Pass | Value credit does not write offsets or move the evidence rates |
| F | Reproducibility | Pass | The stored pilot recount matches the published files |

### A — Dates

`read_date` resolves ISO `YYYY-MM-DD`, unambiguous `MM/DD/YYYY` and `MM/DD/YY`, written months, and ordinals (`14th day of April, 2015`, `May 5th, 2015`) to one calendar date. Two-digit years use the documented window on that value alone: 00–69 become 2000–2069, and 70–99 become 1970–1999. `4/14/00` is 2000-04-14. `4/14/99` is 1999-04-14. `4/14/69` is 2069-04-14. `4/14/70` is 1970-04-14.

These stay unresolved, with no canonical date:

- Both components are 12 or less, so both orders are possible: `01/02/15`, `11/12/18`. The comparison is `uncertain` and is not a match.
- The month is greater than 12: `14/04/2015` stays invalid. Day/month/year is not substituted.
- The calendar date is impossible: `02/31/2015`, `2015-02-31`, `February 29, 2015`. `February 29, 2016` resolves.
- A component is blank: `08/[]/2019`, `August __, 2019`.

Date equivalence runs only for Agreement Date, Effective Date, and Expiration Date, and only when the prediction is a string. `2015-04-14` versus `4/14/15` is a normalized date match on Agreement Date. The same pair on Document Name, Governing Law, or Renewal Term is not a date match.

Notes, neither of which raises F1:

- An uncertain date pair with values on both sides is labeled `fp_fn`. It is counted in precision and recall as a miss. Holding those rows out would raise F1, so the current treatment is the conservative one. Four of the five stored uncertain rows are `11/12/18` against `2018-11-12` (Agreement Date and Effective Date, both models). The fifth is a Luna party span with an unquoted parenthetical.
- A list stored on a date field is compared with the party matcher, because `compare_values` sends every list down that path before the date check. `["2015-04-14"]` does not match `4/14/15`. The stored pilot has no non-party list values, so the published date scores are unaffected. This under-counts a future list-valued date.

### B — Parties

Multiple parties are one set. Order does not matter. `ABC Corporation` plus `XYZ Inc` matches the same two legal names with quoted roles attached, and that field still receives one label.

These do not match:

- The defined term alone: `Company` or `("Company")` against `ABC Corporation ("Company")`.
- A subset: one legal name against two.
- An extra name: the legal name plus the alias `Company` against the one legal name.
- A fragment: `ABC` against `ABC Corporation ("ABC")`.
- An unquoted parenthetical: `ABC Corporation (Delaware)` and `ABC Corporation (the Company)` stay uncertain, and the parenthetical stays on the span.

**B1, major.** `_is_collective` is true for any parenthetical whose text contains "collectively" or "together":

```563:565:src/contractiq/evaluation/normalization.py
def _is_collective(group: str) -> bool:
    folded = group.casefold()
    return "collectively" in folded or "together" in folded
```

The written policy removes a trailing parenthetical when it is a quoted defined term or a collective tag such as `(collectively the "Parties")`. The implementation also removes `(together with its subsidiaries)`. `Acme` currently matches `Acme (together with its subsidiaries)` under `legal_entity_name`. That is a full party-set credit after deleting words that are not an alias. On a larger set this can raise party F1 and macro-F1.

The 10-contract development gold was inspected for the pilot contract ids only. Every parenthetical that this rule removed was an actual collective label, including `(together "Parties")`, `(each "Party," collectively "Parties")`, and `(collectively the "Parties")`. No published v2 party true positive depends on the subsidiaries-style deletion. The v2 files were not rewritten.

Further notes:

- Quoted defined terms are recognized with ASCII double quotes. A curly-quoted alias such as `ABC Corporation (“Company”)` stays uncertain. That withholds credit.
- Duplicate legal names collapse to one set member. The field still yields one label.
- A span that is only `("Company")` has an empty legal name and does not match a company.

### C — Durations

On Renewal Term and Notice Period To Terminate Renewal:

- `1 year` and `one (1) calendar year` are 1 year. `calendar` does not change the unit.
- `12 months` and `1 year` differ. `180 days` and `6 months` differ. Months are not converted to days.
- `30 business days`, `30 working days`, and `30 days` are three different units.
- `thirty (31) days` is uncertain because the word and the digit disagree.

The same phrases on Governing Law, Document Name, and Expiration Date do not use the duration rule. `30 days` versus `thirty (30) days` fails on Governing Law. `1 year` versus `one year` fails on Expiration Date.

**C1, minor.** `a` and `an` count as 1, so `a year` matches `1 year` on a duration field. The quantity and the unit are the same. The methodology paragraph does not mention this article rule. It is recorded here so a later change is visible. It does not equate months with days.

### D — Metric integrity

Each field has one gold answer and one prediction. `calibrated_label` returns one label. A party field with two legal names is still one decision. One prediction cannot satisfy a second field, and one gold field cannot collect two true-positive credits. The v1 span aligner is separate: it pairs quotes one-to-one and is not the v2 value F1.

| Label | When | Counters |
| --- | --- | --- |
| `tp` | Gold is positive, a value was emitted, and the comparison is `exact` or `normalized` | +1 TP |
| `fp` | A value was emitted and gold is negative | +1 FP |
| `fn` | Gold is positive and the model abstained | +1 FN |
| `fp_fn` | Both sides have a value and the comparison misses, including `uncertain` | +1 FP and +1 FN |
| `tn` | Both sides are empty | excluded from precision and recall |
| `gold_answer_missing` | Gold has spans and an empty answer | excluded; the counter ignores this label |

Precision is TP / (TP + FP). Recall is TP / (TP + FN). Micro-F1 is the F1 of those two rates. Macro-F1 is the unweighted mean of the 13 field F1 scores. An abstention does not enter the precision denominator. A substitution enters both denominators once. That is one error in both rates, not a second true positive.

The stored v2 report satisfies those identities:

| Model | TP | FP | FN | Precision denominator | Recall denominator |
| --- | --- | --- | --- | --- | --- |
| Luna v2 | 74 | 9 | 14 | 83 | 88 |
| Terra v2 | 75 | 8 | 13 | 83 | 88 |

Recall uses the 88 gold-positive fields. TP + FP is 83 for each model. Macro-F1 equals the mean of the 13 stored field F1 values. All 69 classification changes are `fp_fn` to `tp`. Every stored v1 true positive remains a true positive under v2.

### E — Evidence independence

`compare_values` takes the field, the prediction, and the gold string. The comparison record stores the originals, the equivalence, the rule, and the reason. It stores no offsets.

A normalized value match does not locate a quote. Luna's v2 value true positives rose from 39 to 74 while the evidence block stayed on the v1 figures: 105 quotes, 95 unique, 8 ambiguous, 2 not found, occurrence 0.9809523809523809, unique grounding 0.9047619047619048, unsupported 9/76. Terra stayed at 100 quotes, 89 unique, 11 ambiguous, 0 not found, occurrence 1.0, unique grounding 0.89, unsupported 10/76. The v2 report's grounding keys equal the v1 comparison file.

`quote_is_located` is true only for exact, whitespace-normalized, and production-normalized matches. An ambiguous span is refused by `EvidenceSpan` when offsets are present. Occurrence counts a quote that was found at least once, including ambiguous quotes. Unique grounding counts a quote with one chosen offset. The unsupported-value rate counts a value whose located quote does not contain it. Normalized value matching does not enter that rate.

### F — Reproducibility

The v2 report records `evaluation_version: v2` and source batch `20261212T143617Z-ef8fdf9e`. Its v1 recount is Luna 39/44/49 and Terra 41/42/47, which matches `experiments/model_comparison/model_comparison.csv`. Each of the 69 rows in `classification_changes.csv` names the rule that moved the label (`canonical_calendar_date`, `legal_entity_name`, `canonical_duration`, `case_whitespace`, or `strict_value`).

This audit did not re-run `scripts/score_evaluation_v2.py`. That script overwrites `experiments/model_comparison/v2/`. Re-running it after a rule edit would replace the historical v2 files. A correction belongs in a new version directory.

The published files were hashed before and after the audit tests. These digests were unchanged:

| File | SHA-1 |
| --- | --- |
| `experiments/model_comparison/model_comparison.csv` | `0e7c48880920f5140bcec5c27e03b16c6f8312d7` |
| `experiments/model_comparison/v2/report.json` | `f580b4e270c02b72be1112055b6e49c8da95f995` |
| `experiments/model_comparison/v2/classification_changes.csv` | `d346df596cf7e14d0abe63785b17ff1dc6f8fea2` |

## Proposed correction

Do not patch `normalization.py` in place. That function produced the published v2 numbers.

Evaluation v2.1 should be a new comparison, writing `experiments/model_comparison/v2_1/` and leaving v1 and v2 untouched.

1. Treat a trailing parenthetical as a collective label only when, after ASCII and curly quoted strings are removed, every remaining word is one of `collectively`, `together`, `the`, `and`, `or`, `each`, `as`, `party`, or `parties`, and the group contains `collectively` or `together`. `(together "Parties")` and `(collectively the "Parties")` still drop. `(together with its subsidiaries)` stays unresolved.
2. Re-score the stored 10-contract rows into the new directory. Publish the party counts beside the v2 counts. If a historical party true positive moves, keep both numbers.
3. Keep curly-quoted defined terms as a separate measured change. Accepting them can add true positives, so it should not ride along inside the B1 fix uncounted.
4. Keep date and duration rules on those fields when the stored value is a list. The current list path under-counts.

## Tests

`tests/test_evaluation_audit.py` adds 11 tests. The full suite is **105 passed** (94 existing plus these 11). No test calls a model or opens the sealed test set.

The tests lock the passing rules: date forms and the year window, unresolved ambiguous and invalid dates, date rules confined to date fields, alias and partial-set failures, unquoted parentheticals, duration unit separation, one label per field, uncertain and absent handling, ambiguous evidence without offsets, and arithmetic equality of the stored v1 and v2 reports.

`test_audit_collective_word_currently_drops_a_non_alias_parenthetical` records the B1 behavior as it is today, so a fix cannot land without a version change. `test_audit_a_year_matches_one_year_and_a_date_list_skips_date_rules` records C1 and the list-routing note the same way.

## Known limitations

- The two-digit year window is a policy applied to each value alone. A contract from 1968 written as `68` would be read as 2068.
- Uncertain dates are misses, not excluded rows.
- `a` / `an` equals 1 on duration fields.
- A list on a non-party field skips date and duration rules. The pilot store has no such rows.
- Curly-quoted aliases stay uncertain.
- Semicolons split party spans.
- Duplicate legal names collapse inside one field.
- v2 value credit includes rows whose quote is ambiguous or whose value is not inside the quote. Those facts remain in the evidence rates. A v2 F1 figure is not an evidence figure.
- `fp_fn` puts one substitution into both the precision and the recall denominator.

## 82-contract run

The 82-contract development run should not begin on the v2 scorer. Finding B1 can inflate party F1, and macro-F1 includes that field. Dates, durations, evidence rates, and the metric identities are fit to keep. After v2.1 is scored on the stored pilot and the party counts are shown next to v2, the larger run can be reconsidered. This audit stops here.

## Evaluation v2.1

**Verdict for v2.1: READY WITH CAVEATS**

The corrected party rule is conservative enough to score the 82-contract development experiment. A parenthetical is removed only when its complete normalized contents equal one of nine documented forms. Extra words keep the parenthetical on the span, so the v2 defect (`Acme` matching `Acme (together with its subsidiaries)`) no longer awards a party match. This phase did not start the 82-contract run. v2 remains the historical scorer and stays NOT READY for that run.

v2.1 lives in `contractiq.evaluation.normalization_v21`. Dates, durations, titles, quoted defined terms, and the metric definitions are the v2 rules. `scripts/score_evaluation_v2_1.py` reads the stored pilot rows and writes only `experiments/model_comparison/v2_1/`. The v2 module and the v2 result files were not edited.

### Closed collective-label forms

Whitespace, case, curly quotes, and the separators comma, semicolon, colon, and period fold into one token sequence. A parenthesis, digit, hyphen, or any other character rejects the form. The article `a` is accepted only inside `each a "party"`.

| Pattern | Example | Why it is safe to remove |
| --- | --- | --- |
| `collectively` | `(collectively)` | The parenthetical is only the collective marker |
| `together` | `(together)` | The parenthetical is only the collective marker. Any further word stays attached |
| `together the "parties"` | `(together, the "Parties")` | Marker, the article the, and the quoted group name |
| `each a "party"` | `(each, a "Party")` | each, the article a, and the quoted role Party |
| `collectively the "parties"` | `(collectively the "Parties")` | Marker, the, and quoted Parties. This is the Aura gold label |
| `together "parties"` | `(together "Parties")` | Marker and quoted Parties. This is the Biofrontera gold label |
| `each "party" collectively "parties"` | `(each "Party," collectively "Parties")` | Quoted Party and Parties with each and collectively. This is the TransMontaigne gold label |
| `"party" or collectively as the "parties"` | `("Party", or collectively as the "Parties")` | Quoted Party and Parties with or, collectively, as, and the. This is the PennTex gold label |
| `"party" and collectively as the "parties"` | `("Party" and collectively as the "Parties")` | The PennTex form with and. This is the XpresSpa gold label |

These stay attached, and the comparison does not match by deleting them: `(together with its subsidiaries)`, `(collectively owned subsidiary)`, `(together with the "Parties")`, `(Delaware)`, `(a Delaware corporation)`, an empty `()`, a nested parenthesis, and a missing closer.

### Stored pilot, v1 beside v2 beside v2.1

Same stored predictions and development gold. No model call.

| Model | Version | TP | FP | FN | Micro-F1 | Macro-F1 |
| --- | --- | --- | --- | --- | --- | --- |
| Luna | v1 | 39 | 44 | 49 | 0.456140350877193 | 0.43186813186813183 |
| Luna | v2 | 74 | 9 | 14 | 0.8654970760233919 | 0.8553975436328377 |
| Luna | v2.1 | 74 | 9 | 14 | 0.8654970760233919 | 0.8553975436328377 |
| Terra | v1 | 41 | 42 | 47 | 0.47953216374269003 | 0.45750915750915755 |
| Terra | v2 | 75 | 8 | 13 | 0.8771929824561404 | 0.8630898513251454 |
| Terra | v2.1 | 75 | 8 | 13 | 0.8771929824561404 | 0.8630898513251454 |

Party field:

| Model | v2 TP/FP/FN | v2.1 TP/FP/FN | Classifications changed |
| --- | --- | --- | --- |
| Luna | 8/2/2 | 8/2/2 | 0 |
| Terra | 9/1/1 | 9/1/1 | 0 |

No party row changed label. There is no affected prediction to list. The pilot's collective parentheticals are the Aura, Biofrontera, TransMontaigne, PennTex, and XpresSpa forms in the table above. v2.1 records the rule `collective_label` and the pattern id on those rows. Quoted-alias rows stay on `legal_entity_name`. Luna's `(Distributor)` stays unresolved, the same `fp_fn` as v2. Terra's legal-name match on that contract stays a true positive.

`classification_changes.csv` has the 69 v1-to-v2.1 label movements. `changed_from_v2` is false on every row. Evidence rates remain the v1 block.

### Historical files

SHA-1 before the v2.1 write and after it are the same. The full table is in `experiments/model_comparison/v2_1/comparison_report.md`. The v2 report digest remains `f580b4e270c02b72be1112055b6e49c8da95f995`. The v1 comparison digest remains `0e7c48880920f5140bcec5c27e03b16c6f8312d7`.

### Tests

`tests/test_evaluation_v21.py` covers the subsidiaries defect, `collectively owned subsidiary`, Delaware, `a Delaware corporation`, the nine genuine forms, punctuation and whitespace, empty and nested and malformed parentheses, quoted aliases, multi-party sets, and partial sets. The v2 bug test still expects the old match, so the published rule cannot change in place. The full suite is **131 passed**.

### Caveats that remain

- A collective formula outside the nine forms is preserved and scored as a miss. Party recall on a larger set can be lower when a contract uses unseen wording. That withholds credit.
- Adding a form requires a new evaluation version. It does not belong in a silent edit of v2.1.
- Uncertain dates, the `a`/`an` duration count, list-valued non-party fields, curly-quoted aliases, and the separation of value F1 from evidence are unchanged from the v2 audit.
- v2.1 value credit still does not locate a quote.

The 82-contract development run was later executed and scored with v2.1. Its report is [82_CONTRACT_EXPERIMENT.md](82_CONTRACT_EXPERIMENT.md). This audit's v2 and v2.1 findings are unchanged.
