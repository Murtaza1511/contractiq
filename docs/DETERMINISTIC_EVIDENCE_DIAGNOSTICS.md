# Deterministic evidence diagnostics

Experiment `20261212T153129Z-63e81c63`. Dataset manifest `cuad-v1`, seed `20261211`.

This pass measures stored text. It does not call a model, does not change predictions, prompt v001, the parser, the context strategy, the evidence verifier, or any scorer, and it does not correct gold labels.

## Methodology

Page-marker cases are the six train spans the evidence study labeled `shown_context_splits_parser_span`, out of 261 missing active-field train spans. For each, adjacent page strings are joined with a newline and compared with the gold span. The production evidence search is the existing `search_occurrences` call on parser text, which joins pages with a form-feed separator. A hit is reported and not stored as an offset.

`<omitted>` cases are active-field spans in the development CSV for these 82 contracts. The 261 coverage misses used train JSON spans, which do not contain the marker, so this set is separate from those 261. A contiguous evidence span is called appropriate only when each piece has one ordered hit and the gap between them has no words. The marker is left in the gold file.

Document-name rows are one per recomputed occurrence of each of the 74 ambiguous quotes. Header, footer, recital, and body use the same page-margin rule as the evidence study: the first or last eighth of the page text, and a body hit whose preceding text says recital or whereas. A section rule is described only when ignoring headers and footers would leave one body or recital hit. No occurrence is selected.

Party rows are the 93 v2.1 false positives and false negatives, Luna 47 and Terra 46, out of 164 party predictions. Legal names and parentheticals use the v2.1 parser. Comparison results are not changed. A source quotation is the text around a legal name that has one production-matcher hit. Names with several hits are left unselected.

Date rows are the 47 inferred values and the 219 absent predictions on the three date fields. The date-slot denominator is 492 (3 fields × 82 contracts × 2 models). Explicit mentions are strings the existing date reader resolves. A numeric date that is valid both ways is not resolved. An incomplete gold value such as `[]/[]/2000` is not called a calendar date. An expiration date is not computed from a duration. A gold clause that is in the parser text, with no resolved surface of the gold answer, stays in its own row.

## Counts

Page-marker spans: 6. Adjacent-page join reproduces the span: 6. Production matcher locates the span: 6.

`<omitted>` spans in the 82-contract active-field CSV gold: 42.

Intentional omission:

| Item | Count |
| --- | --- |
| yes | 19 |
| no | 15 |
| undetermined | 8 |

Contiguous evidence span appropriate:

| Item | Count |
| --- | --- |
| no | 27 |
| yes | 15 |

Of the continuous joins, 15 have a gap that is only a page number or a separator line. A single evidence quote would include that material. All 42 joins match separate train spans.

Ambiguous title quotes: 74. Occurrence rows: 547.

Occurrence regions:

| Item | Count |
| --- | --- |
| footer | 336 |
| header | 187 |
| body | 22 |
| recital | 2 |

Disambiguation, one decision per quote:

| Item | Count |
| --- | --- |
| still_ambiguous_among_headers | 53 |
| section_rule_would_leave_one_body_or_recital_hit | 10 |
| still_ambiguous_between_headers_and_footers | 6 |
| still_ambiguous_in_body | 5 |

Region combination per quote. Footer hits are not a separate quote class; they sit on quotes that also have a header.

| Item | Count |
| --- | --- |
| header | 53 |
| body + header | 9 |
| footer + header | 6 |
| body + footer + header | 4 |
| body + footer + header + recital | 2 |

Party misses: 93. Flags overlap. Rows whose only flag is the unresolved parenthetical, with no missing name, no extra name, no boundary difference, and no alias: 13.

| Item | Count |
| --- | --- |
| evaluation_limitation | 50 |
| missing_entity | 49 |
| incorrect_name_boundary | 18 |
| alias_confusion | 1 |

Source location of gold legal names:

| Item | Count |
| --- | --- |
| ambiguous | 36 |
| partial | 24 |
| not_found | 23 |
| unique | 10 |

Clause layout, using uniquely located names only:

| Item | Count |
| --- | --- |
| not_fully_located | 89 |
| one_clause | 4 |

Date rows: 266. Absent rows are 219 of 219 expected. Inferred rows are 47 of 47 expected.

| Item | Count |
| --- | --- |
| no_gold_answer | 114 |
| ambiguous_gold_date | 28 |
| incomplete_gold_date | 23 |
| inferred_from_provision | 20 |
| missed_by_extraction | 19 |
| explicit_date_marked_inferred | 14 |
| gold_is_not_a_calendar_date | 14 |
| gold_clause_present_date_surface_absent | 12 |
| not_a_date_field | 9 |
| truly_absent_from_parser_text | 9 |
| inferred_date_not_in_parser_text | 4 |

Absent dates by field:

| Item | Count |
| --- | --- |
| Expiration Date / no_gold_answer | 56 |
| Effective Date / no_gold_answer | 41 |
| Agreement Date / no_gold_answer | 17 |
| Expiration Date / ambiguous_gold_date | 16 |
| Expiration Date / gold_is_not_a_calendar_date | 14 |
| Expiration Date / gold_clause_present_date_surface_absent | 12 |
| Effective Date / incomplete_gold_date | 9 |
| Effective Date / missed_by_extraction | 9 |
| Expiration Date / truly_absent_from_parser_text | 9 |
| Agreement Date / ambiguous_gold_date | 8 |
| Agreement Date / incomplete_gold_date | 8 |
| Agreement Date / missed_by_extraction | 8 |
| Expiration Date / incomplete_gold_date | 6 |
| Effective Date / ambiguous_gold_date | 4 |
| Expiration Date / missed_by_extraction | 2 |

Inferred values by field:

| Item | Count |
| --- | --- |
| Expiration Date / inferred_from_provision | 18 |
| Effective Date / explicit_date_marked_inferred | 8 |
| Agreement Date / explicit_date_marked_inferred | 4 |
| Effective Date / inferred_date_not_in_parser_text | 4 |
| Renewal Term / not_a_date_field | 4 |
| Effective Date / inferred_from_provision | 2 |
| Expiration Date / explicit_date_marked_inferred | 2 |
| Notice Period To Terminate Renewal / not_a_date_field | 2 |
| Governing Law / not_a_date_field | 1 |
| License Grant / not_a_date_field | 1 |
| Termination For Convenience / not_a_date_field | 1 |

Section labels on the recorded mentions, which can overlap:

| Item | Count |
| --- | --- |
| undetermined | 47 |
| introductory_paragraph | 11 |
| expiration_provision | 5 |
| effective_date_clause | 4 |
| signature_block | 3 |
| effective_date_clause|introductory_paragraph | 2 |

## Representative examples

- Page split, `changepointcorp 03 08 2000 ex 10 6 license and hosting agreement`, Cap On Liability, pages 8 9. Before: such breach of warranty can not be reasonably corrected at Changepoint's sole expense, Corio has the right to. After: terminate this Agreement and receive a. Join reproduces the span: True. Matcher locates it: True.
- `<omitted>` join, `remarkholdingsinc 20081114 10 q ex 10 24 2895649 ex 10 24 content license agreement`, License Grant. Pieces: 2. Intervening words: 17. Contiguous quote appropriate: no. Gap: [*] Confidential treatment requested; certain information omitted and filed separately with the SEC. Source: REMARK HOLDINGS, INC., 10-Q, 11.
- Title occurrence, `alliedesportsentertainmentinc 20190815 8 k ex 10 19 11788293 ex 10 19 content license agreement`, luna, page 1, header. Surrounding: Exhibit 10.19 JOINT CONTENT LICENSE AGREEMENT This JOINT CONTENT LICENSE AGREEMENT (the “Agreement”), dated February 1, 2018. Decision for the quote: still_ambiguous_among_headers.
- Party miss, `aurasystemsinc 06 16 2010 ex 10 25 strategic alliance agreement`, luna. Missing: AURA SYSTEMS INC. | ZANOTTI EAST INC.. Parenthetical: quoted_defined_term | quoted_defined_term | documented_collective_label. Layout: one_clause. Source location: unique.
- Inferred date, `bioamberinc 04 10 2013 ex 10 34 development agreement 1`, luna, Expiration Date. Predicted 2014-04-15. Gold 4/15/14. The quote discusses a term. No expiration was calculated.
- Absent date with text present, `bluerockresidentialgrowthreit inc 06 01 2016 ex 1 1 agency agreement`, luna, Effective Date. Gold 5/25/16. Pages 1. Sections undetermined.

## What can be fixed deterministically

A page-aware search over adjacent page text is possible without changing the parser. All 6 of these spans are reproduced by joining the two page strings with a newline, and the production matcher already locates all 6 in parser text. The coverage miss is the `[page N]` marker in the shown context. That search is not implemented here.

A section rule that sets aside running headers and footers would leave one body or recital hit for 10 of the 74 quotes. The other 64 stay ambiguous: 53 are header-only, 6 occur in both a header and a footer, and 5 repeat in the body. Footer-only quotes: 0. The rule is not applied here.

CSV `<omitted>` joins whose pieces are already adjacent can be one evidence quote. Joins with intervening words are separate train spans, which the pipeline already stores. They should stay separate quotes. The marker stays in the gold file.

## What requires model extraction

Party misses whose legal names are in the parser output are extraction differences: a missing entity, a name boundary, or an alias. Absent dates whose gold value or an equivalent resolved surface is in the parser text are extraction misses. Inferred dates whose quote states a term and does not contain the date need a model or an explicit derivation policy. This pass does not add that policy and does not accept the inferred value.

## What remains ambiguous

Title quotes that repeat in the body, or only in running headers, or only in running footers, stay ambiguous. A gold numeric date that is valid as both month/day and day/month stays unresolved. An incomplete gold date stays unresolved. Parentheticals outside the nine v2.1 collective forms stay preserved, including defined-term aliases the closed set does not list. When a party name has more than one hit, no page is selected. Semantic support stays `not_evaluated`.

## Limitations

Header and footer regions are a margin of the page text, not a layout model. A running title at the bottom of the extracted page is labeled footer. Clause layout uses a 500-character window and only names that have one hit. Section labels require explicit nearby words. The page image was not rendered, so the one unclassified span from the evidence study is not revisited. Historical SHA-1 values were checked before and after this write. No fix is implemented and no model is called.

| File | SHA-1 |
| --- | --- |
| `experiments/model_comparison/model_comparison.csv` | `0e7c48880920f5140bcec5c27e03b16c6f8312d7` |
| `experiments/model_comparison/field_metrics.csv` | `5508f34210cc6666ebcd55ca2eee2ca49ccc4d91` |
| `experiments/model_comparison/failures.csv` | `fff18c4dc196d1748dbc3ea8484b7e279812b268` |
| `experiments/model_comparison/report.json` | `18d2ce627a23a63d8d2bfec8a71dd4fed8a10eb3` |
| `experiments/model_comparison/v2/report.json` | `f580b4e270c02b72be1112055b6e49c8da95f995` |
| `experiments/model_comparison/v2/classification_changes.csv` | `d346df596cf7e14d0abe63785b17ff1dc6f8fea2` |
| `experiments/model_comparison/v2/field_metrics.csv` | `d2b18f1c66cd079ca54740ead7a2880ed64c5fca` |
| `experiments/model_comparison/v2/uncertain.csv` | `73cd6aac4e7dc02bb6e2dced2845c8969935f5bc` |
| `experiments/model_comparison/v2_1/model_metrics.json` | `5c4ee293f39cfa09ee5287809d6fa03dfd5e288c` |
| `experiments/model_comparison/v2_1/comparison_report.md` | `c70be9604150e85a58b846bec4c8e7fcc907b9cc` |
| `experiments/model_comparison/v2_1/field_metrics.csv` | `d38c34046af21ea9cff0e3be8ec2246805c9da5a` |
| `experiments/model_comparison/v2_1/classification_changes.csv` | `d341a2ca5ba2667ea225c0e5233d9a8cb76f3988` |
| `experiments/model_comparison/v2_1/party_matching_audit.csv` | `e228d5e6ffa138a85bf3602325d4bfe40bb5641b` |
| `prompts/extraction/v001.md` | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| `data/manifests/dev_split.json` | `20fb1efea9247d7d66beb300c0c67bd6ce817036` |
| `experiments/model_comparison/82_contracts/comparison_report.md` | `491a6d5139019d035c1600217075d373c4cf2750` |
| `experiments/model_comparison/82_contracts/cost_and_latency.json` | `56551146242fe87ba3508edfb3a54dc6bc6647fa` |
| `experiments/model_comparison/82_contracts/document_metrics.csv` | `4a4ea0174e2f7590dc70892a0842df15baf21f72` |
| `experiments/model_comparison/82_contracts/evidence_metrics.json` | `66dcd1dbd37ef391ce99bdd550dd9edaa6123551` |
| `experiments/model_comparison/82_contracts/experiment_manifest.json` | `cd4e9ca965e7c6023508f7da493fad048ed67502` |
| `experiments/model_comparison/82_contracts/failure_analysis.csv` | `8ff8d0a747bc6690a768450694fc6cd8173c55d0` |
| `experiments/model_comparison/82_contracts/field_metrics.csv` | `c61cca3ba85e5f1ce8293b8734a3c89c82585017` |
| `experiments/model_comparison/82_contracts/model_metrics.json` | `655ed15022dfcd31605a7b7c0dfa4fd45ddd143f` |
| `experiments/model_comparison/82_contracts/preflight_report.md` | `50ac44260fc9af96999df6e335e554a400301930` |
| `experiments/model_comparison/82_contracts/requests.csv` | `177c977711308ae83fa67ab654b4d2917c4d02b9` |
| `data/processed/dev82/20261212T153129Z-63e81c63/experiments.sqlite` | `555b85498e136b5e9214abf3ba3c8d3ab70b5619` |
| `experiments/model_comparison/82_contracts/evidence_study/coverage_failures.csv` | `664a8faba74613118e520747f7af3439af364139` |
| `experiments/model_comparison/82_contracts/evidence_study/document_name_ambiguities.csv` | `ee96f69ae9b9dbf65d1eda312f3ff05f82242a46` |
| `experiments/model_comparison/82_contracts/evidence_study/party_failures.csv` | `37de73f64ad4ddbac65c7d8a7317f5994e0869d5` |
| `experiments/model_comparison/82_contracts/evidence_study/date_failures.csv` | `b56b61e89a4cf5ea59e457bf1d2a8b890f69dee4` |
| `experiments/model_comparison/82_contracts/evidence_study/failure_taxonomy.csv` | `400ee240dba1c9296822db3211a2b981a5ff39fb` |
| `experiments/model_comparison/82_contracts/evidence_study/field_failure_summary.csv` | `9c6453a83d22e7c021a1109a48c47bfaf061c0ff` |
| `experiments/model_comparison/82_contracts/evidence_study/document_failure_summary.csv` | `230cc62b6d4f7b737b24ca0dbe37ee1d3928ea1a` |
| `experiments/model_comparison/82_contracts/evidence_study/evidence_study_report.md` | `07e04c7560fe060a57463c21fe58046dc802d7ab` |
| `docs/EVIDENCE_FAILURE_ANALYSIS.md` | `07e04c7560fe060a57463c21fe58046dc802d7ab` |
