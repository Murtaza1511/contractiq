# Public research summary

This page restates results that are already in the linked reports. It does not rescore anything. Product-specific v2.1 is not official CUAD span evaluation. The official 102-contract test set stayed sealed and has no score here. No gap below is a significance test, and neither research alias is a production winner. The serving stack is not production-ready.

## Dataset and split

Ground truth is CUAD v1, expert annotations on EDGAR commercial contracts. The official files divide 408 training contracts from 102 test contracts. ContractIQ ranks the training ids with seed `20261211` and freezes the first 82 as the development set. Gold loaders and the evaluator are not imported by extraction, the API, or `ops`.

Thirteen of 41 CUAD categories are active. Prompt v001, schema 1.0.0, parser pypdfium2 5.15.2, and evaluator v2.1 are frozen. Prompt SHA-1 is `d4383e7256986c65d8e7a6ab9e2406ee1755b113`.

Two rulers are reported on the same predictions:

- **v1** requires a value match and a quote located once.
- **v2.1** scores a normalized value. Evidence rates sit beside F1. A located quote does not prove the value.

Sources: [CUAD_DATASET.md](CUAD_DATASET.md), [ADR/0001-seal-the-official-cuad-split.md](ADR/0001-seal-the-official-cuad-split.md), [EVALUATION_METHODOLOGY.md](EVALUATION_METHODOLOGY.md), [RESEARCH_FINAL_REPORT.md](RESEARCH_FINAL_REPORT.md).

## Parser comparison

On the first 10 development contracts, 174 gold spans, no model call. After the punctuation profile, pypdfium2 5.15.2 and pdfplumber 0.11.11 both locate 172/174 spans. pypdfium2 took 0.345 seconds. pdfplumber took 10.573 seconds. The hybrid never replaced a page. Two spans stay missing because the gold text has `14t h` where the PDF text layer has `14th`. A fuzzy join was rejected.

Whitespace-only coverage is 126/174. That is not the punctuation result and not an extraction F1. Tesseract ran inside this benchmark only. Extraction does not OCR. Low-text documents stop at `needs_ocr`.

Source: [PARSER_BENCHMARK.md](PARSER_BENCHMARK.md).

## Glyph recovery

Shadow mode asked whether characters dropped outside the page box could be restored when the alignment is unique and pdfplumber confirms the same characters. On the frozen 82-contract development split, 82 of 82 checksums matched and 1,665 pages were inspected. Eligible pages: 0. Accepted glyphs: 0. Alignment failures: 100. Interior-drop pages: 7, with 56 glyphs in 31 runs on the replay, all inside the page box. pdfplumber was not opened. No model was called. Extraction text and stored results did not change. The production call remains `get_text_bounded`. `CONTRACTIQ_GLYPH_RECOVERY` defaults to `off`. `on` fails startup.

This is not a claim that parsing is complete, and it is not a change to the F1 tables below.

Source: [GLYPH_RECOVERY_RESEARCH_CONCLUSION.md](GLYPH_RECOVERY_RESEARCH_CONCLUSION.md), [PHASE_15_1_GLYPH_RECOVERY_SHADOW_STUDY.md](PHASE_15_1_GLYPH_RECOVERY_SHADOW_STUDY.md).

## Evidence grounding

`verify_quote` asks whether a quote occurs once in the parsed text. More than one hit is ambiguous and stores no character offset. On the same 174 spans, unique coverage after the punctuation profile is 127/174. Forty-five spans are ambiguous. Two stay unresolved.

On the 82-contract baseline, all-field unique grounding is `0.8350125944584383` for Luna and `0.8776595744680851` for Terra. Unique grounding is not semantic support. `semantic_support` remains `not_evaluated`.

Source: [EVIDENCE_VERIFICATION.md](EVIDENCE_VERIFICATION.md).

## 82-contract development baseline

Run on the frozen 82-contract development list, prompt v001, all 13 active fields. Both aliases finished every contract. Schema repair was 0. This is not an official test score. The 10-contract pilot is a different sample and is not repeated here.

| Model | View | Micro-F1 | Macro-F1 |
| --- | --- | ---: | ---: |
| Luna | v1 | 0.40156250000000004 | 0.4311766330156225 |
| Luna | v2.1 | 0.696875 | 0.7244957983524827 |
| Terra | v1 | 0.4163330664531626 | 0.4327014986497932 |
| Terra | v2.1 | 0.6965572457966372 | 0.7173751617017798 |

Provider cost for that same run was `$0.215911725` for Luna and `$2.04856225` for Terra.

The v2.1 micro-F1 values are close. Strict v1 leans the other way by a small margin. Terra's provider cost on this run is about ten times Luna's. Mean request latency was about 8494 ms for Luna and 15476 ms for Terra. Those facts do not select a model. Routed ids observed in that research window are not a promise about a later call.

Source: [RESEARCH_FINAL_REPORT.md](RESEARCH_FINAL_REPORT.md), [82_CONTRACT_EXPERIMENT.md](82_CONTRACT_EXPERIMENT.md).

## Prompt experiments

Party v002 and Date v003 were scored against the stored v001 predictions. Neither was installed. Their scores are not 13-field overall scores.

Party v002 was Parties only. Unique party-quote grounding rose. Parties v2.1 F1 fell from `0.4268292682926829` to `0.11320754716981132` for Luna and from `0.43902439024390244` to `0.09032258064516129` for Terra. Complete party sets fell from 50 to 14 for Luna and from 51 to 8 for Terra. No document gained a complete set.

Date v003 was Agreement Date and Effective Date only. Inferred dates fell to zero. Micro-F1 rose because false positives fell. The retain rule required explicit successes not to fall for any model on either field. Luna's Agreement Date explicit successes moved from 29 to 28, so the rule failed.

Source: [RESEARCH_FINAL_REPORT.md](RESEARCH_FINAL_REPORT.md), [EXPERIMENT_REGISTRY.md](EXPERIMENT_REGISTRY.md).

## Engineering and serving checks

The API stores a PDF and a job. A separate worker calls the provider. An uncertain provider outcome becomes `outcome_unknown` and is not retried. The budget reservation stays. Tenant keys are hashed. Cross-tenant reads return 404.

Phase 8.5 completed eight serving jobs for `$0.03687945`. Phase 11 completed two container jobs, Luna alias only, for `$0.0022806`, under a USD 1 serving budget. Those are staging checks on development documents. They are not the 82-contract benchmark and not a model selection.

Loopback TLS uses a local certificate. Encryption at rest was not enabled. One SQLite file does not share a budget across hosts.

Sources: [ENGINEERING_CASE_STUDY.md](ENGINEERING_CASE_STUDY.md), [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md).

## Limitations

- No official CUAD test score.
- v2.1 is not official CUAD evaluation.
- A unique quote is not a correct value.
- OCR is not implemented.
- Edge-glyph recovery was measured on 1,665 development pages and was not adopted.
- No production model is selected.
- The system is not production-ready.
- Passing the test suite does not close those gaps.
