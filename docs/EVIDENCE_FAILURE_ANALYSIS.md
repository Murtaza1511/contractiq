# Evidence failure analysis

Experiment `20261212T153129Z-63e81c63`. Dataset manifest `cuad-v1`, algorithm `sha256-rank`, seed `20261211`.

This study reads stored predictions and reparses the same 82 PDFs with pypdfium2. It does not call a model and does not change prompt v001, the context strategy, the parser, the evidence verifier, or the v1, v2, or v2.1 scorers. Semantic support is not judged.

## Methodology

Context recall is recomputed on the full-document shown text, including the `[page N]` markers the context builder inserts. A gold span is missing when its whitespace-collapsed form is absent from that shown text. The recomputed per-document recall matches `document_metrics.csv`. The production evidence matcher is then run on the parser text, which joins pages with a form feed and does not insert page markers. A second text extractor, pdfplumber, is used only as a read-only check on spans that stay unclassified. It does not replace the production parse.

v2.1 labels are recomputed from the stored values. Luna is 446/164/224 and Terra is 435/144/235, matching the published experiment. Party descriptions use `compare_values_v21` and do not add equivalences. Date surfaces use `read_date`. An ambiguous numeric date is not treated as a calendar date. Inferred values stay refused.

Historical artifact SHA-1 values were recorded before the study wrote this directory and checked again after the write.

## Failure categories

1. `text_absent_from_pdf`. The words are not on the page. Not assigned. The page image was not inspected.
2. `text_present_visually_absent_from_extract`. The words are visible and missing from the text extract. Not assigned. No page was rendered.
3. `text_altered_by_encoding_or_typography`. A named transform locates the span in the parser text after whitespace collapse misses it.
4. `text_present_not_located_by_evidence_matcher`. The words are in the parser text and the production evidence search does not return the span.
5. `gold_annotation_different_representation`. The gold string contains `<omitted>`, or its letters and digits occur contiguously while the gold characters differ.
6. `unclassified`. The checks above do not support a cause. Low token overlap stays here, including the unresolved pair between categories 1 and 2.

`shown_context_splits_parser_span` is recorded when the parser text contains the span and the shown context splits it with a page marker. That cause is supported, and it is not forced into categories 1 through 6.

The cross-stage taxonomy is source/document availability, PDF parsing, context coverage, model extraction, value normalization, evidence occurrence, evidence uniqueness, evidence support, evaluation limitation, and unknown. Evidence support is not assigned. The earliest stage with a positive check is the one recorded.

## Counts

Documents: 82. Documents whose shown text contains every active-field gold span: 23. Missing gold spans: 261.

Missing spans by category:

| Item | Count |
| --- | --- |
| text_altered_by_encoding_or_typography | 222 |
| gold_annotation_different_representation | 31 |
| shown_context_splits_parser_span | 6 |
| text_present_not_located_by_evidence_matcher | 1 |
| unclassified | 1 |

222 of the 261 missing spans are located by the production evidence matcher. Whitespace-only context recall misses them because the gold span uses a different quote, dash, or compatibility character. Those spans are in the parser text.

Second extractor on unclassified spans:

| Item | Count |
| --- | --- |
| not_checked | 260 |
| pdfplumber_contains_span | 1 |

Unresolved pairs:

| Item | Count |
| --- | --- |
| production_parser_missed_text_other_extractor_found | 1 |

Missing spans by field:

| Item | Count |
| --- | --- |
| License Grant | 45 |
| Cap On Liability | 42 |
| Audit Rights | 38 |
| Parties | 34 |
| Anti-Assignment | 29 |
| Expiration Date | 25 |
| Renewal Term | 16 |
| Notice Period To Terminate Renewal | 10 |
| Termination For Convenience | 9 |
| Effective Date | 8 |
| Agreement Date | 4 |
| Governing Law | 1 |

Documents with the most missing spans:

| Item | Count |
| --- | --- |
| upjohninc 20200121 10 12g ex 2 6 11948692 ex 2 6 manufacturing agreement supply agreement | 26 |
| jointcorp 09 19 2014 ex 10 15 franchise agreement | 13 |
| xpresspagroupinc 20190401 10 k ex 10 28 11599457 ex 10 28 marketing agreement | 12 |
| magenta therapeutics inc master development and manufacturing agreement | 10 |
| alliedesportsentertainmentinc 20190815 8 k ex 10 19 11788293 ex 10 19 content license agreement | 9 |
| bloomenergycorp 20180321 drsa on s 1 ex 10 11240356 ex 10 maintenance agreement | 9 |
| diversinetcorp 03 01 2012 ex 4 reseller agreement | 8 |
| mplxlp 06 17 2015 ex 10 1 transportation services agreement | 8 |

Ambiguous document-name quotes: 74.

| Item | Count |
| --- | --- |
| repeated_running_header | 53 |
| repeated_across_regions | 21 |

Party v2.1 false positives and false negatives: 93. Pattern counts overlap on the same row.

| Item | Count |
| --- | --- |
| parenthetical_preserved | 50 |
| omitted_additional_entity | 49 |
| descriptive_text_in_name | 13 |
| punctuation_difference | 5 |
| value_mismatch | 4 |
| single_party_from_multi | 3 |
| subsidiary_language_only_in_gold | 2 |
| alias_instead_of_legal_name | 1 |

Inferred values: 47. Absent date predictions: 219. Of the absent dates, 114 have an empty gold answer, and 105 have a gold value.

Inferred readings:

| Item | Count |
| --- | --- |
| luna | Expiration Date | quote_discusses_a_term_and_does_not_contain_the_date | 17 |
| luna | Effective Date | equivalent_date_inside_quote | 5 |
| terra | Effective Date | equivalent_date_inside_quote | 3 |
| terra | Renewal Term | not_a_date_field | 3 |
| luna | Agreement Date | equivalent_date_inside_quote | 2 |
| luna | Effective Date | resolved_date_not_found_in_parser_text | 2 |
| terra | Agreement Date | equivalent_date_inside_quote | 2 |
| terra | Effective Date | resolved_date_not_found_in_parser_text | 2 |
| luna | Effective Date | quote_discusses_a_term_and_does_not_contain_the_date | 1 |
| luna | Expiration Date | equivalent_date_inside_quote | 1 |
| luna | Notice Period To Terminate Renewal | not_a_date_field | 1 |
| luna | Renewal Term | not_a_date_field | 1 |
| terra | Effective Date | quote_discusses_a_term_and_does_not_contain_the_date | 1 |
| terra | Expiration Date | equivalent_date_inside_quote | 1 |
| terra | Expiration Date | quote_discusses_a_term_and_does_not_contain_the_date | 1 |
| terra | Governing Law | not_a_date_field | 1 |
| terra | License Grant | not_a_date_field | 1 |
| terra | Notice Period To Terminate Renewal | not_a_date_field | 1 |
| terra | Termination For Convenience | not_a_date_field | 1 |

Absent dates:

| Item | Count |
| --- | --- |
| terra | Expiration Date | 66 |
| luna | Expiration Date | 49 |
| terra | Effective Date | 35 |
| luna | Effective Date | 28 |
| terra | Agreement Date | 23 |
| luna | Agreement Date | 18 |

Taxonomy stages across investigated rows:

| Item | Count |
| --- | --- |
| pdf_parsing | 226 |
| model_extraction | 205 |
| unknown | 141 |
| evidence_uniqueness | 71 |
| evaluation_limitation | 44 |
| context_coverage | 6 |
| evidence_occurrence | 1 |

v2.1 value misses (false negatives, counting a wrong value once): 459. Gold answer or gold span present in the shown context: 398. Absent from the shown context: 61.

Every document fit the 180,000-token full-document budget on the reparse, so none of these misses is a truncated context window.

## Field patterns

| Field | Luna misses | Luna gold text shown | Luna gold text absent | Terra misses | Terra gold text shown | Terra gold text absent | Missing spans |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Document Name | 17 | 17 | 0 | 18 | 18 | 0 | 0 |
| Parties | 47 | 47 | 0 | 46 | 46 | 0 | 34 |
| Agreement Date | 38 | 38 | 0 | 39 | 38 | 1 | 4 |
| Effective Date | 37 | 36 | 1 | 38 | 37 | 1 | 8 |
| Expiration Date | 29 | 18 | 11 | 39 | 25 | 14 | 25 |
| Renewal Term | 12 | 7 | 5 | 8 | 3 | 5 | 16 |
| Notice Period To Terminate Renewal | 2 | 2 | 0 | 3 | 2 | 1 | 10 |
| Governing Law | 9 | 9 | 0 | 6 | 6 | 0 | 1 |
| Anti-Assignment | 4 | 4 | 0 | 7 | 7 | 0 | 29 |
| Cap On Liability | 19 | 14 | 5 | 19 | 14 | 5 | 42 |
| Termination For Convenience | 7 | 2 | 5 | 7 | 2 | 5 | 9 |
| License Grant | 1 | 1 | 0 | 0 | 0 | 0 | 45 |
| Audit Rights | 2 | 1 | 1 | 5 | 4 | 1 | 38 |

## Document patterns

23 documents have no missing active-field gold span. The remaining 59 documents carry 261 missing spans. The eight documents with the most missing spans are listed above. Party failures and date rows are spread across the set; the per-document counts are in `document_failure_summary.csv`.

## Representative examples

- `text_altered_by_encoding_or_typography` on `transmontaignepartnersllc 03 13 2020 ex 10 9 services agreement`, field Parties, page 1. Gold: The above-named entities are sometimes referred to in this Agreement (as defined herein) each as a "Party" and collectively as the "Parties.". Parser comparison: The above-named entities are sometimes referred to in this Agreement (as defined herein) each as a “Party” and collectively as the “Parties.”. The production evidence search locates this span. Whitespace collapse alone does not. The difference is inside the production transform list.
- `gold_annotation_different_representation` on `rangeresourceslouisianainc 20150417 8 k ex 10 5 9045501 ex 10 5 transportation agreement`, field Agreement Date, page 1. Gold: 14t h day of April, 2015. Parser comparison: 14th day of April, 2015. The gold span's letters and digits occur contiguously in the parser text. The gold string and that parser slice are not the same character sequence. This study does not decide which string is the annotation error.
- `shown_context_splits_parser_span` on `changepointcorp 03 08 2000 ex 10 6 license and hosting agreement`, field Cap On Liability, page 8. Gold: Changepoint will replace any defective media returned to Changepoint during the Warranty Period. In the event any such breach of warranty can not be reasonably corrected at Changep. Parser comparison: Changepoint will replace any defective media returned to Changepoint during the Warranty Period. In the event any such breach of warranty can not be reasonably…. The whitespace-collapsed span occurs in the parser text. The shown context inserts a page marker between pages, so context recall misses a span that crosses that join. The production evidence matcher locates it. No evidence offset is stored from this check.
- `text_present_not_located_by_evidence_matcher` on `ceres inc 01 25 2012 ex 10 20 collaboration agreement`, field License Grant, page unknown. Gold: IGER hereby grants CERES under IGER'S interest in any JOINT INTELLECTUAL PROPERTY and OTHER RESEARCH RESULTS, the IGER INTELLECTUAL PROPERTY set forth in ANNEX I, and the IGER BACK. Parser comparison: (none). Token hit rate 1.00. The words occur in order in the parser text and not as a contiguous span the matcher accepts.
- `unclassified` on `whitesmoke inc 11 08 2011 ex 10 26 promotion and distribution agreement`, field Cap On Liability, page unknown. Gold: Subject to Clauses 9.1 and 9.2, neither party shall be liable under this Agreement (whether in contract, tort or otherwise) for any: (a) loss of anticipated savings; (b) loss of bu. Parser comparison: (none). Token hit rate 1.00. Some words occur in the parser text. That overlap does not identify encoding, a matcher miss, or a gold-form difference. pdfplumber's text contains the whitespace-collapsed span and the production parser text does not. The page image was not inspected.

## Uncertain and unclassified cases

Categories 1 and 2 have no assignments because no page was rendered. This run has one unclassified span, and pdfplumber's text contains it while the production parser text does not. No span was left in the unresolved pair between a missing PDF text layer and a visual-only span. The method would have left a low token-overlap span there rather than calling it a parser failure.

A parenthetical v2.1 preserves is an evaluation limitation. This study does not score it as a match. An ambiguous month/day date is not resolved. Semantic support remains `not_evaluated`.

## Limitations

The page image was not rendered and OCR was not run. pdfplumber is a second text extractor, not a visual reader. Token overlap can false-trigger on common legal words. The alphanumeric check requires 12 letters or digits, so short gold forms are not classified that way. Page regions for titles use a margin of the page text; a short page can put real body text in that margin. Cross-page title occurrences are described, not chosen. Historical hashes:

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

## Recommendation

1. The largest identifiable source of value failure is model extraction on text that was in the shown context: 398 of 459 v2.1 value misses. 61 value misses have neither the gold answer nor a gold span in the shown context.
2. Context-window truncation accounts for 0 misses: all 82 documents fit the full-document budget. Gold text absent from the shown context accounts for 61 value misses. Model extraction on visible gold text accounts for 398.
3. The next targeted experiment should stay on stored outputs for the fields with the most visible-text misses: Parties (93 misses with gold text in the shown context, 93 misses total), Agreement Date (76 misses with gold text in the shown context, 77 misses total), Effective Date (73 misses with gold text in the shown context, 75 misses total), Expiration Date (43 misses with gold text in the shown context, 68 misses total).
4. pdfplumber contains 1 span the production parser misses. Page-marker splits: 6. Spans the production matcher already locates despite a whitespace-only coverage miss: 222. Matcher misses: 1.
5. Deterministic work that does not need a model call is a review of the stored rows: page-marker splits, `<omitted>` joins, ambiguous title repetitions, and inferred dates whose quotes discuss a term. This phase does not implement those changes and does not accept inferred dates.
6. A future model experiment is required for value misses whose gold text is already in the shown context, especially parties and dates where the model abstains or returns a different entity or calendar date.
7. These counts do not justify a context-strategy change. A parser change is not justified from the pdfplumber difference alone; that difference is recorded and the production parser stays in place.
