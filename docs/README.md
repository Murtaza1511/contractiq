# ContractIQ documentation

This index points to the documents that describe the implemented system. Phase diaries remain in the tree as history. Where a Phase 1 design note disagrees with a later report or the README, the later document wins.

Start with the repository [README](../README.md), then [PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md). To restore this machine after time away, use [PROJECT_REPRODUCTION_GUIDE.md](PROJECT_REPRODUCTION_GUIDE.md).

## Architecture

| Document | Role |
| --- | --- |
| [ARCHITECTURE_OVERVIEW.md](ARCHITECTURE_OVERVIEW.md) | Current components, data flow, and undeployed infrastructure |
| [diagrams/](diagrams/) | Mermaid sources for serving, extraction, evaluation, jobs, and budget |
| [ENGINEERING_CASE_STUDY.md](ENGINEERING_CASE_STUDY.md) | Why the serving path is split, reserved, and crash-aware |
| [API_REFERENCE.md](API_REFERENCE.md) | HTTP routes, status codes, and auth |
| [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) | Phase 1 design note |

## Extraction pipeline

| Document | Role |
| --- | --- |
| [SHOWCASE_OFFLINE_MODE.md](SHOWCASE_OFFLINE_MODE.md) | Deterministic demonstration provider |
| [PARSER_BENCHMARK.md](PARSER_BENCHMARK.md) | pypdfium2 versus pdfplumber on 10 development contracts |
| [GLYPH_RECOVERY_RESEARCH_CONCLUSION.md](GLYPH_RECOVERY_RESEARCH_CONCLUSION.md) | Why edge-glyph recovery was measured and not adopted |
| [ADR/0003-pdf-parser-interface.md](ADR/0003-pdf-parser-interface.md) | Parser default and license constraint |
| [ADR/0004-llm-provider-port.md](ADR/0004-llm-provider-port.md) | Provider port and post-model checks |
| [ADR/0008-structured-output-and-temperature.md](ADR/0008-structured-output-and-temperature.md) | JSON schema routing; temperature not sent |

## Evidence verification

| Document | Role |
| --- | --- |
| [EVIDENCE_VERIFICATION.md](EVIDENCE_VERIFICATION.md) | Production quote search and lexical support |
| [EVIDENCE_FAILURE_ANALYSIS.md](EVIDENCE_FAILURE_ANALYSIS.md) | 82-contract evidence failure categories |
| [DETERMINISTIC_EVIDENCE_DIAGNOSTICS.md](DETERMINISTIC_EVIDENCE_DIAGNOSTICS.md) | Page markers, omitted spans, parties, and dates |
| [PHASE_16_0_SEMANTIC_SUPPORT_STUDY.md](PHASE_16_0_SEMANTIC_SUPPORT_STUDY.md) | Offline semantic study; production remains `not_evaluated` |
| [ADR/0002-score-spans-and-values-separately.md](ADR/0002-score-spans-and-values-separately.md) | Spans and values are different outputs |

## Evaluation and benchmarks

| Document | Role |
| --- | --- |
| [EVALUATION_METHODOLOGY.md](EVALUATION_METHODOLOGY.md) | v1, v2, and v2.1 rules, plus frozen development results |
| [82_CONTRACT_EXPERIMENT.md](82_CONTRACT_EXPERIMENT.md) | 82-contract run record |
| [RESEARCH_FINAL_REPORT.md](RESEARCH_FINAL_REPORT.md) | Consolidated scores, rejected prompts, and freeze |
| [PUBLIC_RESEARCH_SUMMARY.md](PUBLIC_RESEARCH_SUMMARY.md) | Short restatement of published figures |
| [EXPERIMENT_REGISTRY.md](EXPERIMENT_REGISTRY.md) | Experiment ids and artifact locations |
| [CUAD_DATASET.md](CUAD_DATASET.md) | Dataset split and licensing |
| [ADR/0001-seal-the-official-cuad-split.md](ADR/0001-seal-the-official-cuad-split.md) | Official test set remains sealed |

Authoritative score artifacts live under `experiments/` on a research machine. That directory is gitignored because it can contain generation ids. The published reports above restate the stored figures. Do not rescore the sealed test set.

## Engineering decisions

| Document | Role |
| --- | --- |
| [PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md) | Decisions, evidence distinction, and limits |
| [ADR/README.md](ADR/README.md) | Accepted architecture decision records |
| [RESEARCH_CASE_STUDY.md](RESEARCH_CASE_STUDY.md) | Measurement narrative, including rejected prompts |
| [RESEARCH_FINAL_REPORT.md](RESEARCH_FINAL_REPORT.md) | Prompt retention and rejection |

## Local development

| Document | Role |
| --- | --- |
| [PROJECT_REPRODUCTION_GUIDE.md](PROJECT_REPRODUCTION_GUIDE.md) | Restore the venv, showcase, tests, Docker, research, and video pipeline |
| [SHOWCASE_LOCAL_SETUP.md](SHOWCASE_LOCAL_SETUP.md) | Start, stop, and reset the local workspace |
| [SHOWCASE_DEMO_WALKTHROUGH.md](SHOWCASE_DEMO_WALKTHROUGH.md) | Browser and command-line demo path |
| [DEMO_GUIDE.md](DEMO_GUIDE.md) | Current local demonstration |
| [SHOWCASE_UI.md](SHOWCASE_UI.md) | Workspace architecture and auth boundary |
| [SHOWCASE_SAMPLE_CONTRACT.md](SHOWCASE_SAMPLE_CONTRACT.md) | Fictional sample agreement |
| [SHOWCASE_ROADMAP.md](SHOWCASE_ROADMAP.md) | Showcase phases |
| [PORTFOLIO_VIDEO_PLAN.md](PORTFOLIO_VIDEO_PLAN.md) | 2–3 minute product recording sequence |
| [MASTER_VIDEO_SCRIPT.md](MASTER_VIDEO_SCRIPT.md) | 2:40 production script, narration, and edit direction |
| [MASTER_VIDEO_SHOT_LIST.md](MASTER_VIDEO_SHOT_LIST.md) | Scene-by-scene capture list |
| [RECORDING_CHECKLIST.md](RECORDING_CHECKLIST.md) | macOS recording setup and take checklist |
| [GITHUB_PORTFOLIO_READINESS.md](GITHUB_PORTFOLIO_READINESS.md) | GitHub first-screen audit and S11.2 implementation status |
| [assets/](assets/) | README banner, video poster, and workspace screenshots |
| [DOCKER_SETUP.md](DOCKER_SETUP.md) | Loopback container stack |
| [CI.md](CI.md) | Hosted CI install, default tests, and optional local artefacts |
| [REPOSITORY_CLEANUP_AUDIT.md](REPOSITORY_CLEANUP_AUDIT.md) | S6 inventory, retained research, and remaining public-release blockers |
| [PUBLIC_RELEASE_SECURITY_AUDIT.md](PUBLIC_RELEASE_SECURITY_AUDIT.md) | S7 secret, history, licensing, and CI readiness audit |
| [PUBLIC_REPOSITORY_MANIFEST.md](PUBLIC_REPOSITORY_MANIFEST.md) | Proposed public, excluded, and review file categories |
| [PRIVATE_RELEASE_CANDIDATE.md](PRIVATE_RELEASE_CANDIDATE.md) | S8 staged private release candidate and validation status |
| [archive/README.md](archive/README.md) | Historical phase diaries and older demo notes |

## Security and operational design

| Document | Role |
| --- | --- |
| [SECURITY_MODEL.md](SECURITY_MODEL.md) | Serving security model |
| [THREAT_MODEL.md](THREAT_MODEL.md) | Threat model |
| [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md) | What is verified and what is not |
| [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md) | Local backup procedure |
| [OPERATIONS_RUNBOOK.md](OPERATIONS_RUNBOOK.md) | Operational checks |

AWS design notes from Phase 17 are historical engineering records. They are not a deployment claim. Phase diaries stay in `docs/` and are indexed from [archive/README.md](archive/README.md). Current public-release findings are in [PUBLIC_RELEASE_SECURITY_AUDIT.md](PUBLIC_RELEASE_SECURITY_AUDIT.md). The staged private release candidate is in [PRIVATE_RELEASE_CANDIDATE.md](PRIVATE_RELEASE_CANDIDATE.md). Recording preparation is in [PORTFOLIO_VIDEO_PLAN.md](PORTFOLIO_VIDEO_PLAN.md) and [RECORDING_CHECKLIST.md](RECORDING_CHECKLIST.md). The production script is [MASTER_VIDEO_SCRIPT.md](MASTER_VIDEO_SCRIPT.md). The earlier S1 readiness note remains [SHOWCASE_PUBLIC_GITHUB_READINESS.md](SHOWCASE_PUBLIC_GITHUB_READINESS.md).
