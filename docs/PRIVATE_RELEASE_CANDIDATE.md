# Private release candidate

Phase S8. 20 December 2026. This document describes the intended private GitHub release candidate and its validation status. It does not commit, push, tag, change visibility, or create a public release.

The repository remains private: `https://github.com/Murtaza1511/contractiq.git`.

## Verdict

**READY FOR COMMIT REVIEW**

The reviewed allowlist is staged. Secret scans of the staged tree and Git history found no leaks. Local tests, static checks, documentation links, and the offline showcase path passed. Hosted CI has not run. Docker-dependent tests were skipped because the Docker daemon was unavailable. Production remains not ready.

A later commit still needs explicit approval. This phase stops at the staged release candidate.

## Git state at preparation

| Item | Value |
| --- | --- |
| Branch | `main` |
| HEAD | `b707f6ae00eb6b3ff48134d22c1aef422af45126` |
| Commits | 1 |
| Remote | `https://github.com/Murtaza1511/contractiq.git` |
| Visibility | Private. Not changed |
| Tracked files before staging | 224 |
| Untracked, not ignored, before S8 docs | 203 |
| Public-candidate files before S8 docs | 427 |
| Staged files before this phase | 0 |

No reset, clean, checkout, history rewrite, commit, or push was performed.

## Intended private tree

The release candidate is the current working tree minus ignored local files. The S7 public manifest was the starting point. Every inclusion and exclusion was rechecked against the working tree.

Included categories:

- Application source, including showcase UI assets
- Tests
- Fictional demo PDF, parsed text, and offline extraction fixture
- Prompts and field catalog
- Current documentation and historical engineering records
- Architecture decision records and research reports
- CI workflow, Gitleaks config, and CI scripts
- Dependency lockfiles
- Development and research scripts
- Docker examples and helpers
- PostgreSQL schema
- Terraform source, lockfile, and configuration template
- Sanitized `data/manifests/` metadata

Excluded categories, left on disk:

- `.env`, `docker/staging.env`, `docker/staging.worker.env`
- Raw and processed CUAD files
- SQLite databases, backups, and logs
- Showcase runtime state under `data/showcase-demo/`
- `experiments/` generation-id artefacts
- Caches, virtualenv, and build output
- Terraform working files and state
- Personal machine-specific state

The live OpenRouter key remains in the ignored local `.env`. It was not printed and is not part of the staged tree.

## Questionable files reviewed

| Path | Decision | Reason |
| --- | --- | --- |
| `demo/fixtures/lumen_harbor_services_agreement.pdf` | Include | Fictional sample, 5032 bytes, SHA-256 `c8654bc272d480d39282754553f3a2ac01f9bc5d8fee2341e6c33be653b7c86a` |
| `data/manifests/*.json` | Include | Split ids, filenames, titles, and checksums. No contract text |
| `.github/workflows/ci.yml` | Include | Required before hosted CI can run |
| `docs/FIRST_COMMIT_MANIFEST.md` | Include | Historical first-commit plan |
| `docs/INTERVIEW_PREPARATION.md`, `docs/RESUME_PROJECT_ENTRY.md`, `docs/LINKEDIN_PROJECT_LAUNCH.md` | Include | Portfolio drafts with measured limits |
| `deploy/macos/com.contractiq.health.plist` | Include | Placeholders only |
| `infrastructure/terraform/` | Include | Paused design. No state files |
| Historical `docs/PHASE_*.md` | Include | Engineering record, not the setup guide |
| Study scripts | Include | Research runners. Historical demo PDFs stay outside the checkout unless `CONTRACTIQ_HISTORICAL_DEMO_DIR` is set |

## CI correction in this phase

`scripts/ci/secret_scan.sh` previously failed if any PDF or any path under `data/` was tracked. That rule would have rejected the intended sample PDF and `data/manifests/` after staging. The script now allows only:

- `data/manifests/`
- `demo/fixtures/lumen_harbor_services_agreement.pdf`

It still fails if `.env`, staging env files, `experiments/`, backups, SQLite files, other PDFs, or other `data/` paths are tracked. `tests/test_ci_security_17_2.py` records that allow rule.

## Exact file counts

| Count | Value |
| --- | --- |
| Proposed release-candidate files | 428 |
| Index files after staging | 428 |
| Staged changes versus HEAD | 250 |
| Added files | 204 |
| Modified files | 46 |
| Unchanged tracked files already on `main` | 178 |
| Untracked, not ignored, after staging | 0 |
| Tracked files before this phase | 224 |

Category counts in the staged index: `src` 127, `docs` 168, `tests` 49, `scripts` 26, `infrastructure` 19, `db` 7, `data` 5, `docker` 5, `demo` 4, plus root packaging, CI, and template files.

## Staging

Staging used an explicit allowlist. `git add -A` and `git add .` were not used. Ignored files were not staged.

Commands used after the allowlist was written:

```bash
git add --pathspec-from-file=/tmp/contractiq-s8-allowlist.txt
git diff --cached --stat
git diff --cached --name-status
git diff --cached --check
git status --short
```

Results:

- `git diff --cached --stat`: 250 files changed, 37327 insertions, 417 deletions
- `git diff --cached --name-status`: 204 added, 46 modified
- `git status --short`: 250 staged lines, no unstaged tracked changes at inspection
- Index matched the allowlist exactly
- `.env`, `docker/staging.env`, `docker/staging.worker.env`, `data/raw/`, `experiments/`, and `data/showcase-demo/` remained ignored and unstaged

`git diff --cached --check` reported trailing whitespace in the fictional sample PDF xref table. The same check excluding that PDF passed after the release-candidate document ended with a single newline. The PDF bytes were not rewritten.

## Security scans

Gitleaks `8.30.1` was verified against the official Darwin arm64 tarball checksum `b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5`. The extracted binary matched the local scanner. Scans used `--redact` and the existing `.gitleaks.toml`. The allowlist was not expanded. `.gitleaksignore` remains empty.

| Scan | Result |
| --- | --- |
| Git history, 1 commit | No leaks found |
| Candidate working tree, 428 files | No leaks found |
| Staged snapshot, 428 files | No leaks found |
| `scripts/ci/secret_scan.sh` after staging | Passed |
| Local `.env` | 1 finding, rule `generic-api-key`, redacted. Ignored and unstaged |
| Local `docker/staging.env` | No leaks found |
| Local `docker/staging.worker.env` | No leaks found |

Staged-content inspection found no live key shape, no username `murtazatinwala`, no raw CUAD files, no SQLite databases, no backups, and no unexpected binaries. The only staged PDF is the fictional sample. Remaining `/Users/` matches are historical search-pattern notes in `docs/PHASE_12_7_STAGED_DIFF_REVIEW.md` and `docs/PUBLIC_RELEASE_SECURITY_AUDIT.md`.

## Validation

| Check | Result |
| --- | --- |
| Static checks | compile, import, lock, YAML, Compose, and scripts passed. Lock packages: 37 |
| Full suite | `455 passed, 44 skipped, 0 failed` |
| Hosted-CI equivalent without CUAD | `448 passed, 44 skipped, 7 deselected` |
| Focused CI tests | `6 passed` |
| Dependency audit | No known vulnerabilities found in `requirements.lock` |
| Documentation links | 92 checked, 0 missing |
| Showcase | `/health` `ok`, home HTTP 200, offline `showcase demo` completed with `duplicate=True` and `actual_model=contractiq-offline-demo` |
| Sample PDF | 5032 bytes, SHA-256 `c8654bc272d480d39282754553f3a2ac01f9bc5d8fee2341e6c33be653b7c86a` |
| Default demo provider calls | None. Offline fixture only |
| Ruff | Not installed. Project lint equivalent is `scripts/ci/static_checks.py` |
| Docker | CLI present, daemon unavailable |

Skipped tests:

- 41 PostgreSQL integration tests: Docker unavailable
- 2 S3-compatible tests: Docker unavailable
- 1 historical demo-PDF study: `CONTRACTIQ_HISTORICAL_DEMO_DIR` unset

The seven deselected hosted-CI tests are the CUAD corpus tests listed in `scripts/ci/run_tests.sh`. Local full-suite runs still execute those tests because the corpus is present on this machine.

README local-demo instructions match the current showcase commands. The default path needs no API key.

## CI readiness

The workflow at `.github/workflows/ci.yml` uses Python 3.12, hashed lock installs, Gitleaks, static checks, pytest with an empty `OPENROUTER_API_KEY`, `pip-audit`, and a container build. It does not require repository secrets. Hosted CI deselects seven CUAD corpus tests when the gitignored dataset is absent.

Hosted GitHub Actions cannot be verified until an approved push. This document does not claim a successful hosted CI result.

## Remaining concerns

1. The release candidate is staged and uncommitted. Public `main` is still the first commit.
2. Hosted CI has not run on this tree.
3. Docker was unavailable, so PostgreSQL, S3-compatible, and container jobs were not re-run here.
4. `experiments/` remains local until generation ids are sanitized.
5. Raw CUAD files and the sealed test set stay unpublished.
6. Local `.env` still holds a live provider key. It is ignored and mode `0600`.
7. Production remains not ready. AWS deployment remains paused.
8. The repository remains private.

## Exact allowlist

- `.dockerignore`
- `.env.example`
- `.github/workflows/ci.yml`
- `.gitignore`
- `.gitleaks.toml`
- `.gitleaksignore`
- `Dockerfile`
- `LICENSE`
- `README.md`
- `compose.yaml`
- `data/manifests/dataset_checksums.json`
- `data/manifests/dev82_pdf_checksums.json`
- `data/manifests/dev_split.json`
- `data/manifests/pilot_10.json`
- `data/manifests/pilot_pdf_checksums.json`
- `db/postgres/001_schema.sql`
- `db/postgres/002_roles_and_rls.sql`
- `db/postgres/003_worker_claim.sql`
- `db/postgres/004_serving_runtime.sql`
- `db/postgres/005_operator_runtime.sql`
- `db/postgres/006_object_storage.sql`
- `db/postgres/007_data_lifecycle.sql`
- `demo/fixtures/lumen_harbor_services_agreement.pdf`
- `demo/fixtures/lumen_harbor_services_agreement.txt`
- `demo/fixtures/offline_extraction.json`
- `demo/showcase.env.example`
- `deploy/cloud-staging.env.example`
- `deploy/macos/com.contractiq.health.plist`
- `docker/Caddyfile`
- `docker/entrypoint.sh`
- `docker/init-storage.sh`
- `docker/staging.env.example`
- `docker/staging.worker.env.example`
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
- `docs/ARCHITECTURE_OVERVIEW.md`
- `docs/BACKUP_AND_RESTORE.md`
- `docs/BACKUP_OPERATIONS.md`
- `docs/BLOB_GARBAGE_COLLECTION.md`
- `docs/CONTAINER_OPERATIONS.md`
- `docs/CONTAINER_SECURITY.md`
- `docs/CUAD_DATASET.md`
- `docs/DEMO_GUIDE.md`
- `docs/DEMO_PRESENTATION_SCRIPT.md`
- `docs/DEMO_SCREENSHOT_PLAN.md`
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
- `docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md`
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
- `docs/PHASE_12_10_LICENSE_CLEANUP.md`
- `docs/PHASE_12_5_RELEASE_AUDIT.md`
- `docs/PHASE_12_6_RELEASE_PREPARATION.md`
- `docs/PHASE_12_7_STAGED_DIFF_REVIEW.md`
- `docs/PHASE_12_9_LICENSE_IMPLEMENTATION.md`
- `docs/PHASE_12_INTEGRITY.md`
- `docs/PHASE_12_PORTFOLIO_AUDIT.md`
- `docs/PHASE_14_1_RELEASE_VERIFICATION.md`
- `docs/PHASE_14_2_DEMO_EXECUTION.md`
- `docs/PHASE_14_4_FIRST_EXTRACTION_AUDIT.md`
- `docs/PHASE_14_5_EVIDENCE_VERIFICATION_STUDY.md`
- `docs/PHASE_14_6_PARSER_RECOVERY_STUDY.md`
- `docs/PHASE_14_7_GLYPH_RECOVERY_PROPOSAL.md`
- `docs/PHASE_14_8_GLYPH_RECOVERY_REGRESSION_GATE.md`
- `docs/PHASE_14_9_GLYPH_RECOVERY_SEMANTICS.md`
- `docs/PHASE_15_0_SHADOW_IMPLEMENTATION.md`
- `docs/PHASE_15_1_GLYPH_RECOVERY_SHADOW_STUDY.md`
- `docs/PHASE_15_2_RESEARCH_CLOSURE.md`
- `docs/PHASE_16_0_SEMANTIC_SUPPORT_STUDY.md`
- `docs/PHASE_16_1_PROVIDER_INTERRUPTION.md`
- `docs/PHASE_16_2_PROVIDER_RETRY_AUDIT.md`
- `docs/PHASE_16_3_SERVING_BUDGET_SAFETY.md`
- `docs/PHASE_16_4_MULTI_REQUEST_RECOVERY.md`
- `docs/PHASE_16_5_OPERATIONAL_MONITORING.md`
- `docs/PHASE_16_6_MONITORING_RELIABILITY.md`
- `docs/PHASE_16_7_MONITORING_DEPLOYMENT_READINESS.md`
- `docs/PHASE_17_0_DEMO_PREFLIGHT.md`
- `docs/PHASE_17_0_DEMO_SCRIPT.md`
- `docs/PHASE_17_0_SCREENSHOT_PLAN.md`
- `docs/PHASE_17_10_CONSOLIDATED_READINESS_AUDIT.md`
- `docs/PHASE_17_10_DEPLOYMENT_PREFLIGHT.md`
- `docs/PHASE_17_10_OPERATIONAL_READINESS.md`
- `docs/PHASE_17_10_SECURITY_ACCEPTANCE_CRITERIA.md`
- `docs/PHASE_17_11_AWS_ARCHITECTURE.md`
- `docs/PHASE_17_11_COST_ESTIMATE.md`
- `docs/PHASE_17_11_DEPLOYMENT_RUNBOOK.md`
- `docs/PHASE_17_11_INFRASTRUCTURE_DESIGN.md`
- `docs/PHASE_17_11_SECURITY_CONFIGURATION.md`
- `docs/PHASE_17_2_CI_SECURITY_FOUNDATION.md`
- `docs/PHASE_17_3_AUTHORIZATION_MATRIX.md`
- `docs/PHASE_17_3_IDENTITY_ARCHITECTURE.md`
- `docs/PHASE_17_3_MIGRATION_STRATEGY.md`
- `docs/PHASE_17_4_BLOB_AND_BUDGET_ISOLATION.md`
- `docs/PHASE_17_4_LEGACY_MIGRATION_PLAN.md`
- `docs/PHASE_17_4_POSTGRESQL_ARCHITECTURE.md`
- `docs/PHASE_17_4_RLS_SECURITY_DESIGN.md`
- `docs/PHASE_17_5_POSTGRES_SERVING_INTEGRATION.md`
- `docs/PHASE_17_5_TEST_EVIDENCE.md`
- `docs/PHASE_17_6_BACKUP_RESTORE_EVIDENCE.md`
- `docs/PHASE_17_6_OPERATIONAL_TOOLING.md`
- `docs/PHASE_17_6_WORKER_FENCING.md`
- `docs/PHASE_17_7_BACKUP_CONSISTENCY.md`
- `docs/PHASE_17_7_DOCUMENT_LIFECYCLE.md`
- `docs/PHASE_17_7_OBJECT_STORAGE_ARCHITECTURE.md`
- `docs/PHASE_17_7_STORAGE_SECURITY_TESTS.md`
- `docs/PHASE_17_8_DATA_LIFECYCLE.md`
- `docs/PHASE_17_8_DELETION_WORKFLOW.md`
- `docs/PHASE_17_8_ENCRYPTION_AND_KEY_MANAGEMENT.md`
- `docs/PHASE_17_8_OBJECT_RECOVERY.md`
- `docs/PHASE_17_8_TENANT_EXPORT.md`
- `docs/PHASE_17_9_ENCRYPTION_IMPLEMENTATION.md`
- `docs/PHASE_17_9_KEY_MANAGEMENT.md`
- `docs/PHASE_17_9_SECRETS_SECURITY.md`
- `docs/PHASE_17_9_SECURITY_TEST_EVIDENCE.md`
- `docs/PHASE_17_9_SECURITY_THREAT_MODEL.md`
- `docs/PHASE_7_AUDIT.md`
- `docs/PHASE_7_IMPLEMENTATION.md`
- `docs/PHASE_8_5_LIVE_VALIDATION.md`
- `docs/PHASE_8_5_PREFLIGHT.md`
- `docs/PHASE_8_5_RECOVERY_DRILLS.md`
- `docs/PHASE_8_ARCHITECTURE.md`
- `docs/PHASE_8_IMPLEMENTATION.md`
- `docs/PHASE_9_SECURITY_AUDIT.md`
- `docs/PRD.md`
- `docs/PRIVATE_RELEASE_CANDIDATE.md`
- `docs/PRODUCTION_GAP_REGISTER.md`
- `docs/PRODUCTION_READINESS.md`
- `docs/PRODUCTION_READINESS_AUDIT.md`
- `docs/PRODUCTION_ROADMAP.md`
- `docs/PRODUCTION_TARGET_ARCHITECTURE.md`
- `docs/PROJECT_OVERVIEW.md`
- `docs/PUBLIC_RELEASE_SECURITY_AUDIT.md`
- `docs/PUBLIC_REPOSITORY_MANIFEST.md`
- `docs/PUBLIC_RESEARCH_SUMMARY.md`
- `docs/README.md`
- `docs/REPOSITORY_CLEANUP_AUDIT.md`
- `docs/RESEARCH_CASE_STUDY.md`
- `docs/RESEARCH_FINAL_REPORT.md`
- `docs/RESUME_PROJECT_ENTRY.md`
- `docs/ROLLBACK_PROCEDURE.md`
- `docs/SCHEDULED_BACKUPS.md`
- `docs/SECURITY_MODEL.md`
- `docs/SERVICE_ACCOUNT_SETUP.md`
- `docs/SHOWCASE_DEMO_PLAN.md`
- `docs/SHOWCASE_DEMO_WALKTHROUGH.md`
- `docs/SHOWCASE_LOCAL_SETUP.md`
- `docs/SHOWCASE_OFFLINE_MODE.md`
- `docs/SHOWCASE_PROJECT_AUDIT.md`
- `docs/SHOWCASE_PUBLIC_GITHUB_READINESS.md`
- `docs/SHOWCASE_REPOSITORY_CLEANUP_PLAN.md`
- `docs/SHOWCASE_ROADMAP.md`
- `docs/SHOWCASE_SAMPLE_CONTRACT.md`
- `docs/SHOWCASE_UI.md`
- `docs/STAGING_DEPLOYMENT.md`
- `docs/SYSTEM_ARCHITECTURE.md`
- `docs/TARGETED_EXTRACTION_EXPERIMENT.md`
- `docs/TECH_STACK.md`
- `docs/TENANT_QUOTAS.md`
- `docs/THREAT_MODEL.md`
- `docs/TLS_AND_REVERSE_PROXY.md`
- `docs/VISUAL_ASSET_CHECKLIST.md`
- `docs/archive/README.md`
- `docs/diagrams/budget_reservation.mmd`
- `docs/diagrams/crash_recovery.mmd`
- `docs/diagrams/document_ingestion.mmd`
- `docs/diagrams/durable_job_lifecycle.mmd`
- `docs/diagrams/evaluation_architecture.mmd`
- `docs/diagrams/extraction_pipeline.mmd`
- `docs/diagrams/serving_architecture.mmd`
- `docs/diagrams/system_architecture.mmd`
- `infrastructure/terraform/.terraform.lock.hcl`
- `infrastructure/terraform/README.md`
- `infrastructure/terraform/locals.tf`
- `infrastructure/terraform/main.tf`
- `infrastructure/terraform/modules/database/main.tf`
- `infrastructure/terraform/modules/ecs/main.tf`
- `infrastructure/terraform/modules/iam/main.tf`
- `infrastructure/terraform/modules/ingress/main.tf`
- `infrastructure/terraform/modules/kms/main.tf`
- `infrastructure/terraform/modules/monitoring/main.tf`
- `infrastructure/terraform/modules/network/main.tf`
- `infrastructure/terraform/modules/secrets/main.tf`
- `infrastructure/terraform/modules/security_groups/main.tf`
- `infrastructure/terraform/modules/storage/main.tf`
- `infrastructure/terraform/outputs.tf`
- `infrastructure/terraform/providers.tf`
- `infrastructure/terraform/terraform.tfvars.example`
- `infrastructure/terraform/variables.tf`
- `infrastructure/terraform/versions.tf`
- `prompts/extraction/v001.md`
- `prompts/extraction/v001_lexicon.json`
- `pyproject.toml`
- `requirements-ci.lock`
- `requirements.lock`
- `requirements.runtime.txt`
- `scripts/analyze_evidence_study.py`
- `scripts/benchmark_parsers.py`
- `scripts/build_dev_manifest.py`
- `scripts/build_field_catalog.py`
- `scripts/ci/container_validate.sh`
- `scripts/ci/dependency_audit.py`
- `scripts/ci/run_tests.sh`
- `scripts/ci/secret_scan.sh`
- `scripts/ci/static_checks.py`
- `scripts/diagnose_evidence.py`
- `scripts/download_cuad.py`
- `scripts/download_dev_pdfs.py`
- `scripts/download_pilot_pdfs.py`
- `scripts/evaluate_evidence.py`
- `scripts/generate_showcase_pdf.py`
- `scripts/run_dev_eval.py`
- `scripts/run_experiment_6a.py`
- `scripts/run_experiment_6b.py`
- `scripts/run_pilot.py`
- `scripts/score_evaluation_v2.py`
- `scripts/score_evaluation_v2_1.py`
- `scripts/select_phase6_examples.py`
- `scripts/study_evidence_verification_14_5.py`
- `scripts/study_glyph_shadow_15_1.py`
- `scripts/study_parser_recovery_14_6.py`
- `scripts/study_semantic_support_16_0.py`
- `src/contractiq/__init__.py`
- `src/contractiq/access/__init__.py`
- `src/contractiq/access/audit.py`
- `src/contractiq/access/authentication.py`
- `src/contractiq/access/authorization.py`
- `src/contractiq/access/directory.py`
- `src/contractiq/access/migration.py`
- `src/contractiq/access/models.py`
- `src/contractiq/access/worker.py`
- `src/contractiq/api/__init__.py`
- `src/contractiq/api/admin.py`
- `src/contractiq/api/backend.py`
- `src/contractiq/api/budget_ledger.py`
- `src/contractiq/api/dependencies.py`
- `src/contractiq/api/errors.py`
- `src/contractiq/api/executor.py`
- `src/contractiq/api/keys.py`
- `src/contractiq/api/lease.py`
- `src/contractiq/api/lifecycle.py`
- `src/contractiq/api/main.py`
- `src/contractiq/api/pg_store.py`
- `src/contractiq/api/routes/__init__.py`
- `src/contractiq/api/routes/documents.py`
- `src/contractiq/api/routes/export.py`
- `src/contractiq/api/routes/extractions.py`
- `src/contractiq/api/routes/health.py`
- `src/contractiq/api/schemas/__init__.py`
- `src/contractiq/api/schemas/models.py`
- `src/contractiq/api/services/__init__.py`
- `src/contractiq/api/services/documents.py`
- `src/contractiq/api/services/export.py`
- `src/contractiq/api/services/extractions.py`
- `src/contractiq/api/services/lifecycle.py`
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
- `src/contractiq/extraction/offline.py`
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
- `src/contractiq/ops/backup_crypto.py`
- `src/contractiq/ops/blobs.py`
- `src/contractiq/ops/health.py`
- `src/contractiq/ops/permissions.py`
- `src/contractiq/ops/schedule.py`
- `src/contractiq/parsing/__init__.py`
- `src/contractiq/parsing/base.py`
- `src/contractiq/parsing/document.py`
- `src/contractiq/parsing/errors.py`
- `src/contractiq/parsing/glyph_shadow.py`
- `src/contractiq/parsing/hybrid.py`
- `src/contractiq/parsing/ocr.py`
- `src/contractiq/parsing/pdfplumber_parser.py`
- `src/contractiq/parsing/pypdfium_parser.py`
- `src/contractiq/parsing/quality.py`
- `src/contractiq/parsing/textnorm.py`
- `src/contractiq/persistence/__init__.py`
- `src/contractiq/persistence/live_guard.py`
- `src/contractiq/persistence/migrate_plan.py`
- `src/contractiq/persistence/pg_docker.py`
- `src/contractiq/persistence/pool.py`
- `src/contractiq/persistence/schema.py`
- `src/contractiq/schema/__init__.py`
- `src/contractiq/schema/models.py`
- `src/contractiq/schema/states.py`
- `src/contractiq/security/__init__.py`
- `src/contractiq/security/crypto.py`
- `src/contractiq/security/keys.py`
- `src/contractiq/security/secrets.py`
- `src/contractiq/security/staging.py`
- `src/contractiq/security/tls.py`
- `src/contractiq/showcase/__init__.py`
- `src/contractiq/showcase/__main__.py`
- `src/contractiq/showcase/cli.py`
- `src/contractiq/showcase/demo.py`
- `src/contractiq/showcase/gateway.py`
- `src/contractiq/showcase/paths.py`
- `src/contractiq/showcase/runtime.py`
- `src/contractiq/showcase/static/app.css`
- `src/contractiq/showcase/static/app.js`
- `src/contractiq/showcase/static/index.html`
- `src/contractiq/storage/__init__.py`
- `src/contractiq/storage/base.py`
- `src/contractiq/storage/credentials.py`
- `src/contractiq/storage/factory.py`
- `src/contractiq/storage/local.py`
- `src/contractiq/storage/s3.py`
- `src/contractiq/storage/s3_docker.py`
- `src/contractiq/validation/__init__.py`
- `src/contractiq/validation/evidence.py`
- `tests/conftest.py`
- `tests/test_boundary.py`
- `tests/test_ci_security_17_2.py`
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
- `tests/test_glyph_shadow_15_0.py`
- `tests/test_gold.py`
- `tests/test_identity_17_3.py`
- `tests/test_legacy_reservation_16_10.py`
- `tests/test_lifecycle_17_8.py`
- `tests/test_multi_request_recovery_16_4.py`
- `tests/test_object_storage_17_7.py`
- `tests/test_operations_16_5.py`
- `tests/test_operations_16_6.py`
- `tests/test_operations_16_7.py`
- `tests/test_parser_benchmark.py`
- `tests/test_parser_recovery_14_6.py`
- `tests/test_parser_recovery_14_8.py`
- `tests/test_parsing_and_ingestion.py`
- `tests/test_phase10_operations.py`
- `tests/test_phase11_operations.py`
- `tests/test_phase3.py`
- `tests/test_phase6_preparation.py`
- `tests/test_phase7_reliability.py`
- `tests/test_phase8_serving.py`
- `tests/test_phase95_operations.py`
- `tests/test_phase9_security.py`
- `tests/test_postgres_17_4.py`
- `tests/test_postgres_serving_17_5.py`
- `tests/test_provider_interruption_16_1.py`
- `tests/test_provider_retry_audit_16_2.py`
- `tests/test_s3_credentials_17_12.py`
- `tests/test_schema_and_catalog.py`
- `tests/test_security_17_9.py`
- `tests/test_semantic_support_16_0.py`
- `tests/test_serving_retry_budget_16_3.py`
- `tests/test_showcase_s2.py`
- `tests/test_showcase_s3.py`
- `tests/test_staging_17_11.py`
- `tests/test_worker_fencing_17_6.py`
