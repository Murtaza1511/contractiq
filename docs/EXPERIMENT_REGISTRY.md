# Experiment registry

This registry lists the completed ContractIQ research runs and the offline studies that read them. It does not rescore a published extraction. Prompt v001 remains the production candidate. No model is the production winner.

| Record | ID | Contracts | Prompt | Status |
| --- | --- | ---: | --- | --- |
| 10-contract pilot | `20261212T143617Z-ef8fdf9e` | 10 | v001 | Finished. Both aliases completed. |
| 82-contract baseline | `20261212T153129Z-63e81c63` | 82 | v001 | Finished. Frozen development split. Official test set not opened. |
| Evidence failure analysis | same baseline | 82 | v001 | Offline. No model call. |
| Deterministic diagnostics | same baseline | 82 | v001 | Offline. No model call. |
| Experiment 6A | `20261212T173357Z-1dc3e2a6` | 82 | v002 against stored v001 | Finished. Party v002 rejected. |
| Experiment 6B | `20261212T183141Z-5ccab3fc` | 82 | v003 against stored v001 | Finished. Date v003 rejected as a global replacement. |
| Glyph recovery shadow | no extraction id | 82 | v001 not called | Finished. 0 of 1,665 pages eligible. Parser unchanged. |

## 10-contract pilot

Artifacts: `experiments/model_comparison/`.

The scored batch is `20261212T143617Z-ef8fdf9e`. Strict v1 lives in `model_comparison.csv`, `field_metrics.csv`, and `report.json`. Normalized v2 lives in `experiments/model_comparison/v2/`. Normalized v2.1 lives in `experiments/model_comparison/v2_1/`. On the published v2.1 field file, every v2 field row equals the corresponding v2.1 field row.

Luna routed to `openai/gpt-6-luna`. Terra routed to `openai/gpt-6.1-terra`. Provider spend was $0.00950435 for Luna and $0.21166965 for Terra. All 10 first responses for each model were schema-valid. Temperature was not sent.

## 82-contract baseline

Artifacts: `experiments/model_comparison/82_contracts/`.

Both models completed all 82 development contracts. The sqlite is `data/processed/dev82/20261212T153129Z-63e81c63/experiments.sqlite`. Prompt v001, schema 1.0.0, parser pypdfium2 5.15.2, full-document context, and evaluation v2.1. All 164 requests succeeded, with schema repair 0 and retry count 0. Provider spend was $2.264473975.

This run is variant A for Experiments 6A and 6B. Those experiments did not call the models again for v001.

## Evidence studies

Evidence failure analysis: `experiments/model_comparison/82_contracts/evidence_study/` and `docs/EVIDENCE_FAILURE_ANALYSIS.md`.

Deterministic diagnostics: `experiments/model_comparison/82_contracts/evidence_study/deterministic_diagnostics/` and `docs/DETERMINISTIC_EVIDENCE_DIAGNOSTICS.md`.

Both studies read the stored baseline. They did not change predictions, the parser, the evidence verifier, or the scorer.

## Experiment 6A

Artifacts: `experiments/prompt_improvement/phase_6/experiment_6a/`.

Variant A reuses the 82-contract baseline. Variant B is `prompt_v002_parties_draft.md`, scored on Parties only. The draft was not installed. Additional provider spend was $2.314140475. The decision is to reject Party v002.

## Experiment 6B

Artifacts: `experiments/prompt_improvement/phase_6/experiment_6b/`.

Variant A reuses the same baseline. Variant C is `prompt_v003_explicit_dates_draft.md`, scored on Agreement Date and Effective Date. Party v002 is not in that prompt. Expiration Date was not derived and was not scored. Additional provider spend was $2.245175725. The decision is to reject Date v003 as a global production replacement.

## Consolidation

`experiments/research_consolidation/` copies figures from the files above into `summary.json`, `field_comparison.csv`, and `cost_comparison.csv`. The narrative is `docs/RESEARCH_FINAL_REPORT.md`.

## Glyph recovery shadow

No extraction id. The script is `scripts/study_glyph_shadow_15_1.py`. The report is `docs/PHASE_15_1_GLYPH_RECOVERY_SHADOW_STUDY.md`. The conclusion is `docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md`.

Question. On the frozen 82-contract development PDFs, does the approved edge-glyph rule find a unique, outside, pdfplumber-confirmed insertion?

Dataset. `data/manifests/dev_split.json`, seed `20261211`, 82 development contracts. SHA-256 checked against `data/manifests/dev82_pdf_checksums.json`. 82 of 82 matched. Official test files were not opened. Gold labels were not an input.

Result. 1,665 pages inspected. 0 eligible pages. 0 accepted glyphs. 100 `alignment_failed` pages. 7 `interior_drop` pages, with 56 interior glyphs in 31 runs on a replay of the same rule, all 56 inside the page box. 0 pdfplumber opens. 0 model calls. Bounded text and stored `job_results` hashes did not change. pypdfium2 5.15.2 and pdfplumber 0.11.11.

Decision. Do not enable recovery. `get_text_bounded` stays the production source. `CONTRACTIQ_GLYPH_RECOVERY` defaults to `off`. `on` is unsupported.

Limitations. A zero eligible count does not mean every parser disagreement is gone. The 100 alignment failures and 7 interior drops were refused by the rule. They were not repaired, and they were not scored as extraction quality. The 56 glyph and 31 run figures are from the replay, not from the production glyph counter, which stays 0 before confirmation.

Reopening. A later checksum-verified corpus or parser version that produces eligible outside glyphs, confirmed by pdfplumber under the same unique-index rule, plus a separate measurement of quote or value movement. Gold labels must not choose the insertion. This row is not that measurement.

## Not run

No combined party-and-date prompt. No production installation of v002 or v003. No official CUAD test-set evaluation. No second model winner.
