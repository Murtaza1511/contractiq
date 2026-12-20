# Repository cleanup audit

Phase S6. 20 December 2026. This audit inventories the working tree before and after the safe cleanup in this phase. It does not commit, push, rewrite history, rotate secrets, or change repository visibility.

HEAD at inspection: `b707f6ae00eb6b3ff48134d22c1aef422af45126` on `main`. The remote remains the private GitHub repository. The working tree still contains a large uncommitted set from later engineering and showcase phases.

## 1. Initial repository structure

Top-level working tree at the start of S6:

```text
.env                  local secrets, gitignored
.env.example          tracked template
.gitignore
.github/              untracked CI workflow
docs/                 163 files, including 77 PHASE_*.md diaries
demo/                 fictional sample agreement and offline fixture
src/contractiq/       application, serving, showcase, research packages
tests/                49 test modules
scripts/              research runners, study scripts, CI helpers
prompts/extraction/   frozen v001 prompt and lexicon
infrastructure/       paused Terraform design
docker/ compose.yaml Dockerfile
deploy/               local LaunchAgent and cloud env example
db/postgres/          optional PostgreSQL schema
data/                 gitignored local data, manifests, CUAD, showcase runtime
experiments/          gitignored stored research artifacts
build/                gitignored packaging output
```

Git counts at inspection:

- Tracked files: 224
- Untracked, not ignored: 194
- `git status --short` lines: 173
- Staged files: none
- Commits: 1

The public `main` snapshot is still the first commit. Later serving, research, security, Terraform, CI, and showcase work exists only in the working tree.

## 2. KEEP — Core project

These files are required for the current local application, tests, or current setup.

| Path | Reason |
| --- | --- |
| `src/contractiq/` | Application, serving, showcase UI, evaluation, gold loaders |
| `tests/` | Automated suite, including showcase, security, and evaluation tests |
| `prompts/extraction/v001.md`, `v001_lexicon.json` | Frozen production prompt |
| `src/contractiq/catalog/fields.json` | 13 active fields |
| `demo/fixtures/lumen_harbor_services_agreement.pdf` | Fictional sample contract, 5032 bytes |
| `demo/fixtures/lumen_harbor_services_agreement.txt` | Parsed-text companion for the sample |
| `demo/fixtures/offline_extraction.json` | Offline demonstration fixture |
| `demo/showcase.env.example` | Showcase env names, no live key |
| `scripts/generate_showcase_pdf.py` | Regenerates the fictional sample |
| `scripts/ci/` | Static checks, secret scan, test runner |
| `.github/workflows/ci.yml` | Hosted CI, currently untracked |
| `pyproject.toml`, `requirements.lock`, `requirements.runtime.txt`, `requirements-ci.lock` | Install and pins |
| `Dockerfile`, `compose.yaml`, `docker/` examples | Optional local container path |
| `db/postgres/` | Optional PostgreSQL schema used by tests |
| `.env.example`, `docker/*.example` | Templates without live keys |
| `LICENSE`, `README.md` | License and current project entry |
| `docs/README.md`, `PROJECT_OVERVIEW.md`, `ARCHITECTURE_OVERVIEW.md` | Current documentation index and overviews |
| `docs/SHOWCASE_*.md` current setup and walkthrough pages | Local demo instructions |
| `docs/API_REFERENCE.md`, `SECURITY_MODEL.md`, `THREAT_MODEL.md` | Serving contract and security model |
| `docs/PRODUCTION_READINESS.md` | Honest limits page |
| `docs/diagrams/` | Current Mermaid sources |

Current setup instructions are `README.md`, `docs/SHOWCASE_LOCAL_SETUP.md`, `docs/SHOWCASE_DEMO_WALKTHROUGH.md`, and the S6 rewrite of `docs/DEMO_GUIDE.md`. The showcase UI is `http://127.0.0.1:8765/`. The sample file is `demo/fixtures/lumen_harbor_services_agreement.pdf`.

## 3. KEEP — Engineering research

These records demonstrate measured decisions. They stay in the tree even when they are not the first page a reader should open.

| Path | Reason |
| --- | --- |
| `docs/EVALUATION_METHODOLOGY.md`, `EVALUATION_V2.md`, `EVALUATION_AUDIT.md` | v1, v2, and v2.1 scoring |
| `docs/82_CONTRACT_EXPERIMENT.md`, `RESEARCH_FINAL_REPORT.md`, `RESEARCH_CASE_STUDY.md`, `PUBLIC_RESEARCH_SUMMARY.md` | Frozen 82-contract development results |
| `docs/MODEL_COMPARISON.md`, `EXPERIMENT_REGISTRY.md` | Experiment ids and comparison record |
| `docs/PARSER_BENCHMARK.md` | pypdfium2 versus pdfplumber |
| `docs/EVIDENCE_VERIFICATION.md`, `EVIDENCE_FAILURE_ANALYSIS.md`, `DETERMINISTIC_EVIDENCE_DIAGNOSTICS.md` | Quote verification research |
| `docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md` and Phase 14.5–15.2 study reports | Parser recovery evidence, including the decision not to adopt recovery |
| `docs/PHASE_16_0_SEMANTIC_SUPPORT_STUDY.md` | Offline semantic study; production remains `not_evaluated` |
| `docs/ADR/` | Architecture decision records, including the sealed test split |
| `docs/CUAD_DATASET.md` | Split, licensing, and sealed 102-contract test set |
| `docs/SECURITY_MODEL.md`, `THREAT_MODEL.md`, Phase 17 security and tenancy reports | Security and tenant-isolation research |
| `docs/PRODUCTION_READINESS.md`, `PRODUCTION_READINESS_AUDIT.md`, `PRODUCTION_GAP_REGISTER.md`, `PRODUCTION_ROADMAP.md` | Production-hardening assessments |
| `docs/PHASE_17_11_*.md`, `infrastructure/terraform/` | Paused AWS design. Terraform is retained |
| `scripts/run_*.py`, `benchmark_parsers.py`, `score_evaluation_*.py`, `study_*.py`, `download_cuad.py` | Research reproduction scripts |
| `data/manifests/` | Frozen 82-contract split and checksums. No secrets or personal paths |
| `experiments/` | Stored predictions and scores. Local only until generation ids are sanitized |

Published 82-contract v2.1 figures remain those already in the README and research reports. This phase did not rescore any split.

`experiments/model_comparison/v2_1/` is the 10-contract pilot. The 82-contract scores live in `experiments/model_comparison/82_contracts/`. Both directories stay.

## 4. ARCHIVE — Historical documentation

These files are valuable engineering history. They clutter the primary documentation path. S6 did **not** move them. Current documents still link to the existing `docs/PHASE_*.md` paths, including `README.md`, `docs/README.md`, `docs/RESEARCH_CASE_STUDY.md`, `docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md`, `docs/PRODUCTION_ROADMAP.md`, `docs/EXPERIMENT_REGISTRY.md`, and `infrastructure/terraform/README.md`. Moving them now would break those references.

Recommended later structure, after a dedicated link rewrite:

```text
docs/archive/README.md          already created as the historical index
docs/archive/phase-1/           PRD, SYSTEM_ARCHITECTURE, TECH_STACK, EXPERIMENT_PLAN
docs/archive/phase-diaries/     PHASE_*.md implementation logs
docs/archive/demo-history/      older screenshot and presentation scripts
docs/archive/release-history/   Phase 12 commit and license diaries
docs/archive/aws-design/        Phase 17.10 and 17.11 notes, if they leave the main docs folder
```

Until that move happens, `docs/archive/README.md` lists the historical files at their current paths.

Historical files that remain in place:

- All 77 `docs/PHASE_*.md` reports
- Phase 1 design notes: `docs/PRD.md`, `docs/SYSTEM_ARCHITECTURE.md`, `docs/TECH_STACK.md`, `docs/EXPERIMENT_PLAN.md`
- Older demo material: `docs/DEMO_PRESENTATION_SCRIPT.md`, `docs/DEMO_SCREENSHOT_PLAN.md`, `docs/PHASE_17_0_DEMO_PREFLIGHT.md`, `docs/PHASE_17_0_DEMO_SCRIPT.md`, `docs/PHASE_17_0_SCREENSHOT_PLAN.md`
- S1 planning snapshots: `docs/SHOWCASE_PROJECT_AUDIT.md`, `docs/SHOWCASE_DEMO_PLAN.md`, `docs/SHOWCASE_REPOSITORY_CLEANUP_PLAN.md`
- Release diaries: `docs/FIRST_COMMIT_MANIFEST.md`, Phase 12 reports
- Portfolio drafts: `docs/INTERVIEW_PREPARATION.md`, `docs/RESUME_PROJECT_ENTRY.md`, `docs/LINKEDIN_PROJECT_LAUNCH.md`
- `docs/VISUAL_ASSET_CHECKLIST.md`

`docs/PHASE_16_0_SEMANTIC_SUPPORT_STUDY.md` stays on the documentation index because it is the current evidence that production semantic support is unimplemented.

## 5. REMOVE — Confirmed unnecessary files

Only generated local clutter was removed. None of these paths were tracked. None are imported by application code, tests, or documentation.

| Path | Why it was unnecessary | Tracked | Referenced |
| --- | --- | --- | --- |
| `build/` | Packaging output from an earlier install, about 53 MiB | No, gitignored | No |
| `src/contractiq.egg-info/` | Editable-install metadata | No, gitignored | No |
| `.pytest_cache/` | Pytest cache | No, gitignored | No |
| `.ruff_cache/` | Ruff cache | No, gitignored | No |
| `**/__pycache__/` | Bytecode caches | No, gitignored | No |

Not removed:

- Untracked source, tests, docs, Terraform, CI, and showcase files
- `data/` including CUAD, processed research stores, phase 8.5 runtime directories, and `data/showcase-demo`
- `experiments/`
- `.env` and Docker env files
- Terraform, including the tiny local `.terraform` cache
- Authoritative demo directory outside this repository
- Research reports, ADRs, or tests

No tracked project file was deleted.

## 6. Outdated documentation

| Document | Decision | Action in S6 |
| --- | --- | --- |
| `docs/DEMO_GUIDE.md` | Update to the current implementation | Rewritten around the showcase on port 8765 and the fictional sample PDF. The older `demo-agreement.pdf` and port 8000 curl path is no longer presented as current setup |
| `docs/DEMO_PRESENTATION_SCRIPT.md` | Label as historical | Banner added. Current walkthrough is `docs/SHOWCASE_DEMO_WALKTHROUGH.md` |
| `docs/DEMO_SCREENSHOT_PLAN.md` | Label as historical | Banner added. Current screenshot list is in the README |
| `docs/PHASE_17_0_*` demo and screenshot notes | Label as historical | Banner added. They record the earlier external demo directory |
| `docs/SYSTEM_ARCHITECTURE.md` | Already labelled Phase 1 design | Left in place. Index continues to call it a Phase 1 note |
| `docs/TECH_STACK.md` | Already labelled Phase 1 design | Left in place |
| `docs/PRD.md` | Already labelled Phase 1 design | Left in place |
| `docs/EXPERIMENT_PLAN.md` | Label as historical | Banner added. Its opening status still says the 82-contract run had not started; later reports supersede that sentence |
| `docs/SHOWCASE_DEMO_PLAN.md`, `docs/SHOWCASE_PROJECT_AUDIT.md` | Label as S1 historical snapshots | Banner added. They describe the repository before the frontend existed |
| `docs/VISUAL_ASSET_CHECKLIST.md` | Label as historical | Banner added |
| `README.md`, `docs/README.md` | Point to current authoritative docs | Updated to the S6 index, cleanup audit, and archive index |

Port 8000 remains correct in container and TLS documents: Compose does not publish the API container port. That is not the showcase UI port.

## 7. Sensitive data and public-release hygiene

Secret values were not printed.

| Item | Tracked | Ignored | In Git history | Safe to publish | Action before public release |
| --- | --- | --- | --- | --- | --- |
| `.env` | No | Yes | No commit added this path | No | Keep ignored. Mode is currently `0644`. Intended later change: `chmod 600 .env`. Do not copy contents into docs or screenshots. A live provider key is present |
| `docker/staging.env` | No | Yes | No | No | Keep ignored. Mode is currently `0644`. Intended later change: `chmod 600`. Current contents are local staging settings, not a provider key |
| `docker/staging.worker.env` | No | Yes | No | No | Keep ignored. Mode is `0600`. Current value is the placeholder `replace-me`, not a live key |
| `.env.example` and Docker examples | Yes | No | Yes, templates only | Yes | Empty or placeholder values only |
| `data/showcase-demo/.demo-api-key` | No | Yes, with `data/` | No | No | Local showcase key. Never print |
| SQLite files under `data/` | No | Yes | No | No | Runtime and research stores. Do not commit |
| `data/raw/` including `test.json` and `CUADv1.json` | No | Yes | No | No | CUAD material, including the sealed test set. Do not publish |
| `data/processed/`, `data/phase85_*` | No | Yes | No | No | Local research and earlier live-validation stores |
| `experiments/` | No | Yes | No | No until sanitized | May contain generation ids |
| `demo/fixtures/lumen_harbor_services_agreement.pdf` | Untracked, un-ignored | Exception in `.gitignore` | No | Yes | Fictional sample. Keep |
| Dummy `sk-or-v1-...` fixtures in tests and gitleaks allowlist | Some tracked | No | Dummy fixtures only | Yes, as fixtures | Not live keys. Length and allowlist distinguish them from the live `.env` key |
| Personal absolute paths | Mixed | n/a | Some historical docs are tracked | No for a public README | See remaining blockers |

`.env` permissions were inspected and left unchanged. This phase documents the intended mode change and does not apply it.

`src/contractiq/ops/backup.py` previously hardcoded a personal demo-directory path. `_refuse_live` already refuses any path containing `contractiq-demo`, and `live_guard.py` does the same. S6 removed the personal path from `backup.py` and replaced personal paths in showcase and fencing tests with non-personal equivalents. The live-data refusal remains.

## 8. Git history safety

- Current HEAD is `b707f6ae00eb6b3ff48134d22c1aef422af45126`.
- One commit exists.
- `.env`, `docker/staging.env`, and `docker/staging.worker.env` are not in that commit.
- History search for a live OpenRouter key prefix matched only dummy fixtures and documentation of the search pattern. No live key value is recorded here.
- No AWS access-key pattern was found in the working tree.
- This phase did not reset, clean, rewrite, commit, or push.

Untracked files include the showcase application, later tests, Terraform, CI, and most current documentation. They are project work, not disposable clutter.

## 9. Recommended public repository structure

Keep the current layout. Extra directory layers are unnecessary while application code and docs still use the existing paths.

```text
src/                 application source
tests/               automated tests
demo/                fictional demo assets
docs/                current documentation
docs/archive/        historical index now; optional later home for moved diaries
docs/ADR/            decision records
docs/diagrams/       Mermaid sources
prompts/             frozen extraction prompt
scripts/             research and CI scripts
infrastructure/      paused Terraform design
db/                  optional PostgreSQL schema
docker/              container helpers and env examples
data/manifests/      frozen split and checksums, after they are tracked
```

Leave ignored and unpublished:

```text
.env
docker/staging.env
docker/staging.worker.env
data/raw/
data/processed/
data/showcase-demo/
data/phase85_*/
experiments/
*.sqlite
backups/
```

## 10. `.gitignore` change

`data/` previously ignored the whole data directory, including `data/manifests/`. The manifests contain the frozen development split and checksums. They contain no personal paths and no provider keys. Tests already read `data/manifests/dev_split.json`.

S6 now ignores `data/*` and un-ignores `data/manifests/`. Raw CUAD files, processed stores, showcase runtime, and phase 8.5 directories remain ignored. The manifests are untracked until a later commit. This phase does not add them to Git.

## 11. Remaining public-release blockers

These items were left in place because rewriting historical evidence or changing local secret-file modes was outside the safe S6 cleanup, or because a later commit is required.

1. The working tree is uncommitted. Public `main` does not yet contain the showcase or later engineering work.
2. `.env` still has mode `0644` and a live provider key. Tighten the mode locally before any recording or public clone of this machine.
3. `docker/staging.env` is still mode `0644`.
4. At the S6 audit, historical docs and study scripts still contained personal home-directory paths. S7 later replaced those paths with placeholders or `CONTRACTIQ_HISTORICAL_DEMO_DIR`.
5. `data/manifests/` is un-ignored but not yet tracked.
6. `experiments/` remains gitignored until generation ids are sanitized.
7. CUAD raw files and the sealed test set must stay unpublished.
8. A real secret scan of the working tree and the single commit is still required. `gitleaks` was not installed during this phase.
9. Phase diaries remain on their current paths until a dedicated archive move rewrites inbound links.
10. Production remains not ready. AWS deployment remains paused.

## 12. Validation after cleanup

- HEAD remained `b707f6ae00eb6b3ff48134d22c1aef422af45126`. Nothing was committed or pushed.
- Documentation links from `README.md`, `docs/README.md`, `docs/DEMO_GUIDE.md`, `docs/archive/README.md`, and this audit resolved: 113 checked, 0 missing.
- Focused tests: 60 passed, 7 skipped.
- Full suite: `455 passed, 43 skipped, 0 failed`. The 43 skips were Docker-dependent PostgreSQL or S3-compatible tests.
- Showcase restarted in offline mode on port 8765. `/health` returned `ok`. The workspace listed `lumen_harbor_services_agreement.pdf` and the review page still showed the sample extraction.
- Sample PDF remains at `demo/fixtures/lumen_harbor_services_agreement.pdf`, 5032 bytes.
- `.env` mode remained `0644`. Permissions were not changed.

S6 stops here. Public publication is a later phase.
