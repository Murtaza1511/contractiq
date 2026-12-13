# Phase 12 portfolio audit

Date: 13 December 2026. This audit reads the repository. It does not rewrite it and it does not call a model.

The portfolio documents that follow this file are the current public entry point. Phase 1 design notes stay in the tree as history.

## What already exists

Research records that name their sample size:

- `docs/CUAD_DATASET.md`, `docs/ADR/0001-seal-the-official-cuad-split.md`
- `docs/PARSER_BENCHMARK.md` — 10 development contracts, 174 gold spans, no model call
- `docs/EVIDENCE_VERIFICATION.md` — quote location is not semantic support
- `docs/MODEL_COMPARISON.md`, `docs/EVALUATION_METHODOLOGY.md`, `docs/EVALUATION_V2.md`, `docs/EVALUATION_AUDIT.md`
- `docs/82_CONTRACT_EXPERIMENT.md` — 82-contract development baseline
- `docs/EVIDENCE_FAILURE_ANALYSIS.md`, `docs/DETERMINISTIC_EVIDENCE_DIAGNOSTICS.md`
- `docs/TARGETED_EXTRACTION_EXPERIMENT.md`, `docs/EXPERIMENT_REGISTRY.md`, `docs/RESEARCH_FINAL_REPORT.md`

Serving and operations records:

- `docs/API_REFERENCE.md`, `docs/PHASE_8_ARCHITECTURE.md`, `docs/EXECUTION_RECOVERY.md`
- `docs/SECURITY_MODEL.md`, `docs/THREAT_MODEL.md`, `docs/PHASE_9_SECURITY_AUDIT.md`
- `docs/PRODUCTION_READINESS.md` — the system is not production-ready
- Docker, TLS, backup, quota, and monitoring docs from Phases 10 and 11

There is no project `LICENSE` file. CUAD is CC BY 4.0. That license is the dataset's, not this repository's.

Follow-up, 13 December 2026: MIT was subsequently selected and implemented in Phase 12.9. The source license is the root `LICENSE` file. CUAD remains CC BY 4.0, and dependencies keep their own licenses.

There are no PNG, SVG, or screenshot assets. The only diagram in the root README is a Phase 1 proposal, and it draws an OCR path the implementation does not run.

## What was missing for a portfolio reader

- A README that matches the finished research and the serving stack.
- Diagrams that separate gold-label evaluation from extraction.
- One narrative for the research program and one for the serving engineering.
- A short demo script that does not use sealed labels or live generation ids.
- Resume, interview, and launch text that keeps the negative results.

## Terminology that must stay split

| Term | Meaning in this repository |
| --- | --- |
| Pilot | 10 development contracts. All 13 active fields. |
| Baseline | 82-contract frozen development split. All 13 active fields. |
| v1 | Strict value score. A match also needs located evidence. |
| v2.1 | Normalized value score. Evidence is reported beside it, not inside F1. |
| Experiment 6A | Parties only. Party v002 against stored v001. |
| Experiment 6B | Agreement Date and Effective Date only. Date v003 against stored v001. |
| Official test set | 102 contracts. Sealed. No score exists here. |

`docs/RESEARCH_FINAL_REPORT.md` prints the v2.1 micro-F1 gap as `0.0003177542033628`. `docs/82_CONTRACT_EXPERIMENT.md` prints `0.0003177542033627745`. Both documents print the same two scores: Luna `0.696875`, Terra `0.6965572457966372`. The portfolio cites those two scores. It does not pick a third gap.

`docs/RESEARCH_FINAL_REPORT.md` says the suite then passed 167 tests. Later phases added tests. The recorded later counts are 184 (Phase 7), 198 (Phase 8), 210 (Phase 9), 217 (Phase 9.5), 219 (Phase 10), and 223 (Phase 11). The 167 figure is the consolidation-time count.

## Outdated instructions

The root README, before this phase, still said:

- Phase 1 had no application code.
- The paid pilot stopped at HTTP 402 and extracted nothing.
- Docker, the 82-contract run, and a vector database were all "not in this phase."
- The status table stopped at Phase 3.

Those sentences contradict `docs/RESEARCH_FINAL_REPORT.md`, `docs/82_CONTRACT_EXPERIMENT.md`, and `docs/DOCKER_SETUP.md`. The pilot that scored is run `20261212T143617Z-ef8fdf9e`. An earlier 402 happened before that scored run. The README was still describing the earlier failure.

`docs/PRD.md`, `docs/SYSTEM_ARCHITECTURE.md`, and `docs/TECH_STACK.md` still open with "Status: proposed." They are design notes. `docs/TECH_STACK.md` also says the pilot returned HTTP 402 and that Tesseract is the selected OCR implementation. Production OCR is detection only. Tesseract appears in the parser benchmark, not in the extraction path.

`docs/API_REFERENCE.md` said an unset `CONTRACTIQ_SERVING_BUDGET_USD` falls back to the research caps. The worker requires an explicit finite budget. That sentence is a documentation defect. This phase corrects the sentence. It does not change the code.

## Claims that need the artifact next to them

- Parser punctuation coverage 172/174 is the 10-contract benchmark, not the 82-contract extraction F1.
- Unique grounding is a quote-location rate. It is not semantic support. `semantic_support` remains `not_evaluated`.
- Party v002 improved party-quote grounding and lowered Parties F1. Both facts are in the 6A table. Grounding going up is not a reason to install the prompt.
- Luna and Terra v2.1 micro-F1 on 82 contracts are close. The documents refuse a winner. Terra's provider cost on that run is about ten times Luna's (`0.215911725` versus `2.04856225`).
- Passing 223 tests does not make the system production-ready. `docs/PRODUCTION_READINESS.md` lists the open gaps.

## Sensitive material

Do not publish:

- `.env`, `docker/staging.env`, `docker/staging.worker.env`
- `data/phase85_*/`, which holds local serving PDFs, logs, and SQLite files
- The unsanitized generation-id copies kept outside this repository

The four operational reports in `docs/` use placeholders. `experiments/` still stores the original provider generation ids and was not rewritten.

`sk-or-` appears in security docs as the prefix the redaction looks for. No live key is stored in the markdown that was inspected.

## Repeated explanations

The 82-contract scores are copied in `docs/82_CONTRACT_EXPERIMENT.md`, `docs/RESEARCH_FINAL_REPORT.md`, and `docs/EXPERIMENT_REGISTRY.md`. The portfolio case study points at the final report and repeats the headline table once. It does not create a new score file.

## Diagrams

None of the existing mermaid blocks show `outcome_unknown`, the worker split, or the gold-label boundary as implemented. New sources are under `docs/diagrams/`.
