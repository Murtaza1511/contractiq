# Showcase repository cleanup plan

Phase S1. 20 December 2026. This is an inventory only. Nothing was deleted, moved, or renamed.

Cleanup later should keep the application, tests, research record, and a short documentation set. Historical AWS material can remain as optional architecture notes. Generated caches and local secrets stay out of Git.

## A. Essential application code

| Path | Why it exists | Used | Showcase need | Archive | Delete |
| --- | --- | --- | --- | --- | --- |
| `src/contractiq/` | Application package | Yes | Yes | No | No |
| `prompts/extraction/v001.md` and lexicon | Frozen prompt | Yes | Yes | No | No |
| `src/contractiq/catalog/fields.json` | 13 active fields | Yes | Yes | No | No |
| `db/postgres/` | Optional PostgreSQL schema | Tests and opt-in serving | Secondary | No | No |
| `Dockerfile`, `compose.yaml`, `docker/` | Local container path | Yes, when Docker works | Useful, not the first demo | No | No |
| `pyproject.toml`, `requirements.lock`, `requirements.runtime.txt` | Install and image pins | Yes | Yes | No | No |

Keep PostgreSQL, storage, security, and worker code. They are part of the engineering story even if the first demo uses SQLite.

## B. Essential tests

| Path | Why it exists | Used | Showcase need | Archive | Delete |
| --- | --- | --- | --- | --- | --- |
| `tests/` | 47 modules, 478 collected tests | Yes | Yes | No | No |
| `scripts/ci/` | Static checks, secret scan, test runner | CI | Yes | No | No |
| `.github/workflows/ci.yml` | Hosted checks | Untracked, intended for GitHub | Yes | No | No |
| `requirements-ci.lock` | Hashed CI tools | CI | Yes | No | No |
| `.gitleaks.toml`, `.gitleaksignore` | Secret scan config | CI | Yes | No | No |

Do not drop tests to make the repository look smaller. A green, documented suite is part of the portfolio.

## C. Valuable AI research and evaluation material

| Path | Why it exists | Used | Showcase need | Archive | Delete |
| --- | --- | --- | --- | --- | --- |
| `docs/RESEARCH_FINAL_REPORT.md`, `docs/RESEARCH_CASE_STUDY.md`, `docs/PUBLIC_RESEARCH_SUMMARY.md` | Measured results | Readers | Yes | No | No |
| `docs/EVALUATION_*.md`, `docs/MODEL_COMPARISON.md`, `docs/82_CONTRACT_EXPERIMENT.md` | Scoring method and baselines | Readers | Yes | No | No |
| `docs/PARSER_BENCHMARK.md`, glyph and evidence studies | Parser and quote evidence | Readers | Yes, condensed | Optional later | No |
| `docs/ADR/` | Frozen decisions | Readers | Yes | No | No |
| `scripts/run_*.py`, `scripts/benchmark_parsers.py`, `scripts/download_cuad.py` | Reproduce research | Optional | Keep, mark as research | No | No |
| `data/manifests/` | Frozen split and checksums | Research | Yes, but currently gitignored with `data/` | No | No |
| `experiments/` | Stored predictions and scores | Research | Valuable after sanitizing generation ids | Keep local until sanitized | No |
| `data/raw/` | CUAD files | Local research | Do not publish the dataset | Keep local | No |

`data/manifests/dev_split.json` is required to explain the 82-contract split. `.gitignore` currently ignores all of `data/`, so a public clone would not receive the manifests. A later phase should track the manifests and checksums while continuing to ignore raw CUAD files.

Six historical experiment files were previously required to remain byte-identical. Do not rewrite scores.

## D. Important architecture and security documentation

Keep and later elevate:

- `README.md`
- `docs/ENGINEERING_CASE_STUDY.md`
- `docs/API_REFERENCE.md`
- `docs/SECURITY_MODEL.md`, `docs/THREAT_MODEL.md`
- `docs/diagrams/`
- `docs/PRODUCTION_READINESS.md` as an honest limits page
- `LICENSE`

Keep as supporting material:

- Serving, backup, quota, Docker, and TLS docs from Phases 8–11
- Phase 17 architecture notes that describe PostgreSQL, tenancy, and storage

These support the README. They should not be the first page a recruiter sees.

## E. Local development configuration

| Path | Why it exists | Used | Showcase need | Archive | Delete |
| --- | --- | --- | --- | --- | --- |
| `.env.example` | Local env template | Yes | Yes | No | No |
| `docker/staging.env.example`, `docker/staging.worker.env.example` | Compose templates | Yes | Yes | No | No |
| `.env`, `docker/staging.env`, `docker/staging.worker.env` | Local secrets and settings | Yes, locally | Never commit | No | No |
| `.venv/` | Local interpreter | Yes | No | No | No, local only |
| `deploy/macos/` | LaunchAgent templates | Local ops | Optional | Yes | No |

`.env` and `docker/staging.env` were mode `0644` during this audit. Tighten local modes later. Do not copy their contents into docs.

## F. Historical AWS and deployment infrastructure

| Path | Why it exists | Used | Showcase need | Archive | Delete |
| --- | --- | --- | --- | --- | --- |
| `infrastructure/terraform/` | Paused staging design | Validate only | Optional architecture appendix | Yes, after README points to it | No |
| `deploy/cloud-staging.env.example` | Cloud env names | Unused for local demo | Optional | Yes | No |
| `docs/PHASE_17_11_*.md`, `docs/PHASE_17_10_*.md` | AWS readiness record | Historical | Appendix only | Yes | No |
| `docs/PRODUCTION_GAP_REGISTER.md`, `docs/PRODUCTION_ROADMAP.md` | Production gap tracking | Historical | Not the main narrative | Yes | No |
| Uncommitted Phase 17.12 code | Task-role S3 auth and IAM edits | Incomplete | Preserve until a later decision | Do not discard now | No |

AWS work is paused. Keep the Terraform as evidence of infrastructure thinking. Do not spend showcase time applying it.

## G. Generated files and caches

| Path | Why it exists | Used | Showcase need | Archive | Delete later? |
| --- | --- | --- | --- | --- | --- |
| `__pycache__/`, `.pytest_cache/`, `.ruff_cache/` | Tool caches | Local | No | No | Yes, local only |
| `build/`, `src/contractiq.egg-info/` | Packaging output | Local | No | No | Yes, if untracked |
| `infrastructure/terraform/.terraform/` | Provider cache | Local | No | No | Yes, local only |
| `*.sqlite`, `backups/`, `*.log` | Runtime state | Local | No | No | Never commit |
| `.DS_Store` | macOS | Local | No | No | Yes, local only |

This phase deleted none of these. Disk space was low; cleanup of caches is a later local maintenance step, not a Git change.

## H. Duplicated or outdated documentation

The `docs/` folder has 133 Markdown files. Many are phase logs. They are historically useful and publicly noisy.

Candidates to keep on the main path:

- Research summary, engineering case study, demo guide, API reference, evaluation methodology, production limits

Candidates to archive under something like `docs/history/` in a later phase:

- `docs/PHASE_*.md` implementation diaries
- `docs/PHASE_12_PORTFOLIO_AUDIT.md` after the new showcase docs supersede it
- Phase 1 design docs where they disagree with later reports: `docs/PRD.md`, `docs/TECH_STACK.md`, `docs/SYSTEM_ARCHITECTURE.md`, `docs/EXPERIMENT_PLAN.md`

`docs/PHASE_12_PORTFOLIO_AUDIT.md` already notes that Phase 1 diagrams mentioned OCR the extractor does not run. The current README is closer to the truth, and it still omits PostgreSQL and the later serving work.

Do not archive by deletion. Move only after the showcase README exists.

## I. Unused scripts and dependencies

| Item | Assessment |
| --- | --- |
| Research scripts | Used for historical experiments. Keep. Do not run them for the product demo |
| Study scripts `scripts/study_*.py` | Research follow-ups. Keep with research docs |
| `botocore` and Phase 17.12 credential code | Added for paused AWS task-role work. Harmless locally. Revisit after showcase priorities settle |
| pdfplumber | Parser benchmark and optional shadow diagnostic. Keep |
| Terraform AWS provider | Unused unless someone inspects IaC. Keep with Terraform |

No dependency was removed in this phase.

## J. Potentially sensitive files

| Path | Risk | Action later |
| --- | --- | --- |
| `.env` | Live provider key present, file mode `0644` | Keep gitignored. Tighten mode. Never screenshot |
| `docker/staging.worker.env` | Provider key present, mode `0600` | Keep gitignored |
| `docker/staging.env` | Local staging settings, mode `0644` | Keep gitignored |
| `data/raw/` including `test.json` and `CUADv1.json` | Sealed CUAD test material | Never publish. Never score |
| `experiments/` | May contain generation ids | Sanitize before any public research dump |
| `src/contractiq/ops/backup.py` | Hardcoded absolute demo-directory path | Replace with a non-personal guard before public release |
| Docs with personal home-directory paths | Local path disclosure | Rewrite before public release |
| Authoritative demo directory outside the repo | Live demo databases and keys | Do not copy into the repository |

## Cleanup order for a later phase

1. Keep all current uncommitted work intact until it is reviewed.
2. Decide the public documentation set.
3. Track safe manifests. Continue ignoring raw CUAD, PDFs, SQLite, and secrets.
4. Remove personal absolute paths from code and docs.
5. Archive phase diaries after the showcase README lands.
6. Leave Terraform in an appendix.
7. Delete only local caches, and only after confirming they are untracked.
