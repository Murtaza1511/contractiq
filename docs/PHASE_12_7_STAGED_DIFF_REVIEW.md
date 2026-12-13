# Phase 12.7 staged-diff review

Updated in Phase 12.8 on 13 December 2026, after the owner confirmed that the existing empty repository is the one to use. This file was rewritten after staging and is not staged.

No commit, push, remote, publish, deploy, or `LICENSE` file was created. The repository was not reinitialized. Historical experiment files were not modified.

## 1. Git initialization and repository state

The existing repository was used. It was not created, deleted, or reinitialized in this phase.

| Check | Result |
| --- | --- |
| Top level | ContractIQ project root |
| Branch | `main` |
| Commits | None. `git log --oneline` fails because `main` has no commits. |
| Remotes | None |
| Index before staging | Empty |
| Index after staging | 220 added files |

## 2. Staged file count

220 files, all added (`A`). `git diff --cached --stat` reports 32,579 insertions.

## 3. Staged directory breakdown

| Directory | Files |
| --- | ---: |
| `docs/` | 82 |
| `src/` | 81 |
| `tests/` | 25 |
| `scripts/` | 16 |
| repository root | 9 |
| `docker/` | 5 |
| `prompts/extraction/` | 2 |
| Total | 220 |

`src/contractiq.egg-info/` and `__pycache__/` stay unstaged because `.gitignore` excludes them.

## 4. Allowlist

Every staged path is on the Phase 12.6 allowlist. Off-allowlist count: 0.

Not staged, and still ignored:

- `.env`
- `docker/staging.env`
- `docker/staging.worker.env`
- `data/`
- `experiments/`
- `.venv/`

`contractiq-private-records` is outside this repository. `docs/PHASE_12_7_STAGED_DIFF_REVIEW.md` is untracked. The manifest names `docs/` as a directory, and this later instruction says not to stage this report. It was excluded with a pathspec while `docs/` was added.

### Staged paths

### (root) (9)

- `.dockerignore`
- `.env.example`
- `.gitignore`
- `Dockerfile`
- `README.md`
- `compose.yaml`
- `pyproject.toml`
- `requirements.lock`
- `requirements.runtime.txt`

### docker (5)

- `docker/Caddyfile`
- `docker/entrypoint.sh`
- `docker/init-storage.sh`
- `docker/staging.env.example`
- `docker/staging.worker.env.example`

### docs (82)

- `docs/82_CONTRACT_EXPERIMENT.md`
- `docs/ADR/0001-seal-the-official-cuad-split.md`
- `docs/ADR/0002-score-spans-and-values-separately.md`
- `docs/ADR/0003-pdf-parser-interface.md`
- `docs/ADR/0004-llm-provider-port.md`
- `docs/ADR/0005-sqlite-and-filesystem.md`
- `docs/ADR/0006-no-vector-database-in-mvp.md`
- `docs/ADR/0007-openrouter-models-budgets-and-evidence.md`
- `docs/ADR/0008-structured-output-and-temperature.md`
- `docs/ADR/README.md`
- `docs/API_REFERENCE.md`
- `docs/BACKUP_AND_RESTORE.md`
- `docs/BACKUP_OPERATIONS.md`
- `docs/BLOB_GARBAGE_COLLECTION.md`
- `docs/CONTAINER_OPERATIONS.md`
- `docs/CONTAINER_SECURITY.md`
- `docs/CUAD_DATASET.md`
- `docs/DEMO_GUIDE.md`
- `docs/DEPENDENCY_SECURITY.md`
- `docs/DETERMINISTIC_EVIDENCE_DIAGNOSTICS.md`
- `docs/DOCKER_SETUP.md`
- `docs/ENCRYPTION_AT_REST.md`
- `docs/ENGINEERING_CASE_STUDY.md`
- `docs/EVALUATION_AUDIT.md`
- `docs/EVALUATION_METHODOLOGY.md`
- `docs/EVALUATION_V2.md`
- `docs/EVIDENCE_FAILURE_ANALYSIS.md`
- `docs/EVIDENCE_VERIFICATION.md`
- `docs/EXECUTION_RECOVERY.md`
- `docs/EXPERIMENT_PLAN.md`
- `docs/EXPERIMENT_REGISTRY.md`
- `docs/FIRST_COMMIT_MANIFEST.md`
- `docs/INCIDENT_RESPONSE.md`
- `docs/INTERVIEW_PREPARATION.md`
- `docs/LICENSE_DECISION.md`
- `docs/LINKEDIN_PROJECT_LAUNCH.md`
- `docs/MODEL_COMPARISON.md`
- `docs/MONITORING_AND_ALERTING.md`
- `docs/OPERATIONS_RUNBOOK.md`
- `docs/PARSER_BENCHMARK.md`
- `docs/PHASE_10_CONTAINER_ARCHITECTURE.md`
- `docs/PHASE_11_BACKUP_VALIDATION.md`
- `docs/PHASE_11_LIVE_VALIDATION.md`
- `docs/PHASE_11_STAGING_AUDIT.md`
- `docs/PHASE_12_5_RELEASE_AUDIT.md`
- `docs/PHASE_12_6_RELEASE_PREPARATION.md`
- `docs/PHASE_12_INTEGRITY.md`
- `docs/PHASE_12_PORTFOLIO_AUDIT.md`
- `docs/PHASE_7_AUDIT.md`
- `docs/PHASE_7_IMPLEMENTATION.md`
- `docs/PHASE_8_5_LIVE_VALIDATION.md`
- `docs/PHASE_8_5_PREFLIGHT.md`
- `docs/PHASE_8_5_RECOVERY_DRILLS.md`
- `docs/PHASE_8_ARCHITECTURE.md`
- `docs/PHASE_8_IMPLEMENTATION.md`
- `docs/PHASE_9_SECURITY_AUDIT.md`
- `docs/PRD.md`
- `docs/PRODUCTION_READINESS.md`
- `docs/PUBLIC_RESEARCH_SUMMARY.md`
- `docs/RESEARCH_CASE_STUDY.md`
- `docs/RESEARCH_FINAL_REPORT.md`
- `docs/RESUME_PROJECT_ENTRY.md`
- `docs/ROLLBACK_PROCEDURE.md`
- `docs/SCHEDULED_BACKUPS.md`
- `docs/SECURITY_MODEL.md`
- `docs/SERVICE_ACCOUNT_SETUP.md`
- `docs/STAGING_DEPLOYMENT.md`
- `docs/SYSTEM_ARCHITECTURE.md`
- `docs/TARGETED_EXTRACTION_EXPERIMENT.md`
- `docs/TECH_STACK.md`
- `docs/TENANT_QUOTAS.md`
- `docs/THREAT_MODEL.md`
- `docs/TLS_AND_REVERSE_PROXY.md`
- `docs/VISUAL_ASSET_CHECKLIST.md`
- `docs/diagrams/budget_reservation.mmd`
- `docs/diagrams/crash_recovery.mmd`
- `docs/diagrams/document_ingestion.mmd`
- `docs/diagrams/durable_job_lifecycle.mmd`
- `docs/diagrams/evaluation_architecture.mmd`
- `docs/diagrams/extraction_pipeline.mmd`
- `docs/diagrams/serving_architecture.mmd`
- `docs/diagrams/system_architecture.mmd`

### prompts (2)

- `prompts/extraction/v001.md`
- `prompts/extraction/v001_lexicon.json`

### scripts (16)

- `scripts/analyze_evidence_study.py`
- `scripts/benchmark_parsers.py`
- `scripts/build_dev_manifest.py`
- `scripts/build_field_catalog.py`
- `scripts/diagnose_evidence.py`
- `scripts/download_cuad.py`
- `scripts/download_dev_pdfs.py`
- `scripts/download_pilot_pdfs.py`
- `scripts/evaluate_evidence.py`
- `scripts/run_dev_eval.py`
- `scripts/run_experiment_6a.py`
- `scripts/run_experiment_6b.py`
- `scripts/run_pilot.py`
- `scripts/score_evaluation_v2.py`
- `scripts/score_evaluation_v2_1.py`
- `scripts/select_phase6_examples.py`

### src (81)

- `src/contractiq/__init__.py`
- `src/contractiq/api/__init__.py`
- `src/contractiq/api/admin.py`
- `src/contractiq/api/budget_ledger.py`
- `src/contractiq/api/dependencies.py`
- `src/contractiq/api/errors.py`
- `src/contractiq/api/executor.py`
- `src/contractiq/api/keys.py`
- `src/contractiq/api/lifecycle.py`
- `src/contractiq/api/main.py`
- `src/contractiq/api/routes/__init__.py`
- `src/contractiq/api/routes/documents.py`
- `src/contractiq/api/routes/extractions.py`
- `src/contractiq/api/routes/health.py`
- `src/contractiq/api/schemas/__init__.py`
- `src/contractiq/api/schemas/models.py`
- `src/contractiq/api/services/__init__.py`
- `src/contractiq/api/services/documents.py`
- `src/contractiq/api/services/extractions.py`
- `src/contractiq/api/store.py`
- `src/contractiq/api/worker.py`
- `src/contractiq/catalog/__init__.py`
- `src/contractiq/catalog/fields.json`
- `src/contractiq/catalog/fields.py`
- `src/contractiq/config.py`
- `src/contractiq/cost.py`
- `src/contractiq/evaluation/__init__.py`
- `src/contractiq/evaluation/context_recall.py`
- `src/contractiq/evaluation/coverage.py`
- `src/contractiq/evaluation/dev_gold.py`
- `src/contractiq/evaluation/evidence_diagnostics.py`
- `src/contractiq/evaluation/evidence_study.py`
- `src/contractiq/evaluation/jaccard.py`
- `src/contractiq/evaluation/metrics.py`
- `src/contractiq/evaluation/normalization.py`
- `src/contractiq/evaluation/normalization_v21.py`
- `src/contractiq/evaluation/report.py`
- `src/contractiq/extraction/__init__.py`
- `src/contractiq/extraction/assemble.py`
- `src/contractiq/extraction/budget.py`
- `src/contractiq/extraction/context.py`
- `src/contractiq/extraction/errors.py`
- `src/contractiq/extraction/normalize.py`
- `src/contractiq/extraction/openrouter.py`
- `src/contractiq/extraction/pipeline.py`
- `src/contractiq/extraction/prompt.py`
- `src/contractiq/extraction/provider.py`
- `src/contractiq/extraction/response_schema.py`
- `src/contractiq/extraction/store.py`
- `src/contractiq/extraction/support.py`
- `src/contractiq/extraction/tokens.py`
- `src/contractiq/gold/__init__.py`
- `src/contractiq/gold/integrity.py`
- `src/contractiq/gold/load.py`
- `src/contractiq/gold/manifest.py`
- `src/contractiq/gold/records.py`
- `src/contractiq/identity.py`
- `src/contractiq/ingestion/__init__.py`
- `src/contractiq/ingestion/store.py`
- `src/contractiq/logging.py`
- `src/contractiq/ops/__init__.py`
- `src/contractiq/ops/backup.py`
- `src/contractiq/ops/blobs.py`
- `src/contractiq/ops/health.py`
- `src/contractiq/ops/permissions.py`
- `src/contractiq/ops/schedule.py`
- `src/contractiq/parsing/__init__.py`
- `src/contractiq/parsing/base.py`
- `src/contractiq/parsing/document.py`
- `src/contractiq/parsing/errors.py`
- `src/contractiq/parsing/hybrid.py`
- `src/contractiq/parsing/ocr.py`
- `src/contractiq/parsing/pdfplumber_parser.py`
- `src/contractiq/parsing/pypdfium_parser.py`
- `src/contractiq/parsing/quality.py`
- `src/contractiq/parsing/textnorm.py`
- `src/contractiq/schema/__init__.py`
- `src/contractiq/schema/models.py`
- `src/contractiq/schema/states.py`
- `src/contractiq/validation/__init__.py`
- `src/contractiq/validation/evidence.py`

### tests (25)

- `tests/conftest.py`
- `tests/test_boundary.py`
- `tests/test_config_and_cost.py`
- `tests/test_evaluation_audit.py`
- `tests/test_evaluation_metrics.py`
- `tests/test_evaluation_normalization.py`
- `tests/test_evaluation_v21.py`
- `tests/test_evidence.py`
- `tests/test_evidence_diagnostics.py`
- `tests/test_evidence_study.py`
- `tests/test_evidence_verification.py`
- `tests/test_experiment_6a_metrics.py`
- `tests/test_experiment_6b_metrics.py`
- `tests/test_gold.py`
- `tests/test_parser_benchmark.py`
- `tests/test_parsing_and_ingestion.py`
- `tests/test_phase10_operations.py`
- `tests/test_phase11_operations.py`
- `tests/test_phase3.py`
- `tests/test_phase6_preparation.py`
- `tests/test_phase7_reliability.py`
- `tests/test_phase8_serving.py`
- `tests/test_phase95_operations.py`
- `tests/test_phase9_security.py`
- `tests/test_schema_and_catalog.py`


## 5. Secret scan

`gitleaks`, `trufflehog`, and `detect-secrets` are not installed. They were not installed for this review, and no external scan service was called.

The staged diff was read in full: 33,899 lines, about 1.6 MB. A line scan of every added line found:

| Pattern | Hits |
| --- | ---: |
| Live OpenRouter key (`sk-or-v1-` plus 8 or more key characters) | 0 |
| Live generation id (`gen-` plus 6 or more digits, a hyphen, and 8 or more id characters) | 0 |
| Private-key block | 0 |
| AWS-style access key | 0 |
| `/Users/` or `/home/` absolute path | 0 |
| Database or Redis connection string | 0 |

`.env.example` has an empty `OPENROUTER_API_KEY`. `docker/staging.worker.env.example` uses `OPENROUTER_API_KEY=replace-me`. The same placeholder appears in the staged docs and README. No secret values are printed in this report.

Limitation: this is a pattern scan of the staged diff, not a dedicated secret scanner. It does not score entropy, and it does not see ignored files.

## 6. Full-diff findings

Reviewed and classified, not treated as live credentials:

- `src/contractiq/extraction/openrouter.py` compiles redaction patterns for `Bearer` and the `sk-or-v1-` shape, and sends `Authorization: Bearer` from the configured key. The key is read from the environment. It is not a literal in the source.
- `tests/test_phase7_reliability.py` and `tests/test_phase9_security.py` use short synthetic bearer fixtures. Their shapes are shorter than a live key, and the one dotted fixture does not match the live-key pattern. `test-key`, `local-test-key`, and `ciq_livekey` are fixtures.
- `src/contractiq/api/admin.py` prints a newly created tenant key on the create-key command. That is CLI output of a generated value, not a stored credential.
- Placeholder generation ids `gen-phase85-*` and `gen-phase11-*` remain in the four sanitized operational reports. No live generation id is in the staged diff.
- `docs/RESEARCH_FINAL_REPORT.md` calls prompt v001 a production candidate. That means the frozen prompt kept after the rejected party and date drafts. The same report says no production model winner is declared. `docs/PRODUCTION_READINESS.md` and the README say the system is not production-ready.
- `docs/ADR/0003-pdf-parser-interface.md` uses "winner" for a future parser measurement. It does not declare an extraction-model winner. The measured parser result remains pypdfium2.
- Public research pages keep v2.1 separate from official CUAD evaluation, leave the official test set unscored, and do not claim statistical significance.
- No staged markdown uses "MIT License", "Apache License", or "licensed under". `docs/LICENSE_DECISION.md` says no license is selected.
- Relative links in the 76 staged Markdown files resolve to staged paths. None point at `data/`, `experiments/`, or a missing file.
- No staged file contains `WHEREAS`, `hereinafter`, or `IN WITNESS WHEREOF`.

`git diff --cached --check` reports two extra blank lines at end of file:

- `docs/TARGETED_EXTRACTION_EXPERIMENT.md:325`
- `requirements.lock:102`

Those are whitespace nits. They are not secrets, and this review does not edit them.

## 7. Integrity and tests

Full suite: 223 passed, 1 warning, 5.41s. The warning is Starlette's deprecation notice about `httpx` and `TestClient` in the installed FastAPI package.

| Check | Result |
| --- | --- |
| Prompt SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113` | Match |
| Schema | `1.0.0` |
| Evaluator | `v2.1` |
| Historical hashes | 41/41 |
| Sealed `test.json` SHA-256 | Match |
| Sealed `CUADv1.json` SHA-256 | Match |
| Six experiment request and report files | Unchanged, 6/6 |
| Live generation ids in the staged diff | 0 |
| Live credentials in the staged diff | 0 |

## 8. License

No `LICENSE` file is staged. None was added. The copyright holder still has to choose one before a public repository is presented as licensed.

Follow-up, 13 December 2026: MIT was subsequently selected and implemented in Phase 12.9. This section records the index at the time of the staged-diff review.

## 9. Remaining blockers

None inside the staged set for this review.

Still true, and outside this staged diff:

- No license file.

Follow-up, 13 December 2026: the missing-license blocker above was closed in Phase 12.9. The other items in this list describe the staged diff at the time of this review.
- `experiments/` stays ignored because it still holds live generation ids and predictions.
- `.env` stays ignored and was not staged.
- The system is not production-ready.
- This report is unstaged. Staging it would change the reviewed count of 220.

## 10. Verdict

`STAGED DIFF APPROVED`

Approval covers the staged diff only. It does not authorize a commit, a push, a remote, or a public release.
