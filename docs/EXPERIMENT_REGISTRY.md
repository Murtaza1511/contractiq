# Experiment registry

This registry lists the completed ContractIQ research runs and the offline studies that read them. It does not add a result. Prompt v001 remains the production candidate. No model is the production winner.

| Record | ID | Contracts | Prompt | Status |
| --- | --- | ---: | --- | --- |
| 10-contract pilot | `20261212T143617Z-ef8fdf9e` | 10 | v001 | Finished. Both aliases completed. |
| 82-contract baseline | `20261212T153129Z-63e81c63` | 82 | v001 | Finished. Frozen development split. Official test set not opened. |
| Evidence failure analysis | same baseline | 82 | v001 | Offline. No model call. |
| Deterministic diagnostics | same baseline | 82 | v001 | Offline. No model call. |
| Experiment 6A | `20261212T173357Z-1dc3e2a6` | 82 | v002 against stored v001 | Finished. Party v002 rejected. |
| Experiment 6B | `20261212T183141Z-5ccab3fc` | 82 | v003 against stored v001 | Finished. Date v003 rejected as a global replacement. |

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

## Not run

No combined party-and-date prompt. No production installation of v002 or v003. No official CUAD test-set evaluation. No second model winner.
