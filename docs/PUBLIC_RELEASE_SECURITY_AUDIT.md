# Public release security and licensing audit

Phase S12.1. 20 December 2026. Read-only except for this report. Secret values are not recorded.

The previous S7 audit in git history described HEAD `b707f6a` (one commit, hosted CI not yet run). This report supersedes it for the **current** working tree and the three-commit `main` history.

**Verdict: READY WITH CONDITIONS.**

No live credential, raw CUAD payload, or unexpected binary is in Git history or in the public-release candidate. The repository is still private. The intended first public snapshot is **not** the current `origin/main` tip: S11 portfolio assets and video-studio source remain uncommitted. Do not change visibility until that candidate is committed and hosted CI is green on the new commit.

This phase did not stage, commit, push, rotate credentials, delete files, or change GitHub settings.

---

## 1. Repository state

| Item | Value | Classification |
| --- | --- | --- |
| Branch | `main` tracking `origin/main` | No issue found |
| HEAD | `a5f4e97556491bb31a25988f8a5988a7c1a52a5d` | No issue found |
| Latest commit | `fix: make hosted CI reproducible without local research artifacts` | No issue found |
| History | 3 commits (`b707f6a` → `f5e6bd8` → `a5f4e97`) | No issue found |
| Remote | `https://github.com/Murtaza1511/contractiq.git` | No issue found |
| Visibility | **Private** (`gh repo view`). Not changed | No issue found |
| Tracked files | 429 | No issue found |
| Staged files | **0**. This audit did not stage | No issue found |
| Modified tracked | 4: `.gitignore`, `README.md`, `docs/README.md`, `docs/SHOWCASE_ROADMAP.md` | Acceptable documented limitation until committed |
| Untracked, not ignored | 34 (S9–S11 docs, `docs/assets/`, video source, two scripts) | Acceptable documented limitation until committed |
| Ignored generated media | `video/output/**`, `video/tmp/**` except `.gitkeep` | No issue found |
| Hosted CI on HEAD | Run `50590497252` success. 485 passed, 9 skipped, 7 deselected, 1 warning | No issue found |

`git status -sb`: `## main...origin/main` plus the four modifications and 34 untracked paths listed in section 9.

Making the GitHub repository public **now** would publish HEAD without the README banner, screenshots, poster, or video-studio source. That is a **process condition**, not a secret leak.

---

## 2. Secret scan results

Scanner: Gitleaks **8.30.1** (`/tmp/gitleaks`). Darwin arm64 SHA-256 `ba52fb1bfabbcde42f032afad3d6e0b19dff8ed105229a16e7caa338bbc0e84f`. Config `.gitleaks.toml` (extend default; dummy OpenRouter fixture strings allowlisted). `--redact` on every run. Allowlist was not expanded.

| Scan | Scope | Result | Classification |
| --- | --- | --- | --- |
| Git history | 3 commits, ~3.28 MB | No leaks found | No issue found |
| Tracked files | 429 | Covered by candidate copy | No issue found |
| Public-release candidate | 463 files copied (tracked + untracked not ignored), ~3.41 MB scanned / 4.68 MB on disk | No leaks found | No issue found |
| S11 subset | 35 files (README, portfolio docs, `docs/assets/`, video **source** only, capture scripts) | No leaks found | No issue found |
| `scripts/ci/secret_scan.sh` | History + candidate, plus tracked-path guards | Passed | No issue found |
| Ignored `.env` | Local only, mode `0600` | 1 finding, rule `generic-api-key`, redacted. Live provider key present on the workstation | Acceptable documented limitation |
| Ignored `docker/staging.env` | Mode `0600` | No leaks found | No issue found |
| Ignored `docker/staging.worker.env` | Mode `0600` | No leaks found | No issue found |

Dummy test strings such as `sk-or-v1-phase165-do-not-log` remain allowlisted as exact fixtures. They are not live credentials.

Templates (`.env.example`, `docker/*.example`, `demo/showcase.env.example`, `deploy/cloud-staging.env.example`, `infrastructure/terraform/terraform.tfvars.example`) hold empty keys or `replace-me`. **No issue found.**

No `.pem`, `.key`, or PKCS files in the candidate. **No issue found.**

`rg` hits for `/Users/` in `docs/PHASE_12_7_STAGED_DIFF_REVIEW.md` and `docs/PRIVATE_RELEASE_CANDIDATE.md` are **search-pattern notes** (`\| `/Users/` or `/home/` absolute path \| 0 \|`), not workstation paths. **No issue found.**

**Do not print, commit, or screenshot `.env`.** The live key is a workstation risk if this machine is recorded or cloned locally. It is not a Git leak.

---

## 3. Dataset and licensing results

| Check | Result | Classification |
| --- | --- | --- |
| Tracked PDFs | Only `demo/fixtures/lumen_harbor_services_agreement.pdf` (fictional sample, 5032 bytes) | No issue found |
| PDFs in history | Same single path | No issue found |
| Raw CUAD JSON/CSV/PDFs | Present on disk under gitignored `data/raw/`; `git check-ignore` matches `data/*` including `test.json`, `CUADv1.json`, `master_clauses.csv` | No issue found |
| Official sealed test split | `test.json` ignored; not tracked; README and ADRs state it stays hashed and unscored | No issue found |
| `experiments/` | Gitignored; local directories exist (`model_comparison`, `prompt_improvement`, …); not in candidate | No issue found |
| SQLite / backups | `*.sqlite` ignored; none tracked | No issue found |
| `data/manifests/` | Tracked: split ids, titles, CSV filenames, SHA-256 checksums, public download URLs. No contract body text | Acceptable documented limitation (CUAD attribution metadata, not redistribution) |
| MIT vs CUAD | `LICENSE` is MIT for ContractIQ source. README: “CUAD is CC BY 4.0. That license covers the dataset, not this code.” | No issue found |
| S11 docs/scripts | No CUAD file copies; capture script uses the fictional sample only | No issue found |
| `scripts/download_cuad.py` | Downloader, not a payload | No issue found |

`data/manifests/dataset_checksums.json` records hashes and upstream Hugging Face / GitHub URLs for CUAD files, including `test.json`. That is checksum and provenance, not the sealed JSON. Keep the CUAD CC BY 4.0 notice when those manifests stay public.

---

## 4. Generated-media results

| Asset | Intent | Result | Classification |
| --- | --- | --- | --- |
| `docs/assets/contractiq-banner.svg` / `.png` | Publish | 1600×500 brand banner. No secrets in `strings` | No issue found |
| `docs/assets/contractiq-video-poster.png` | Publish | 1920×1080, cursor-free results overview on `#1b2826`. `strings` clean | No issue found |
| `docs/assets/screenshots/01`–`07` | Publish | 1440×900, cursor-free, fictional sample. `strings` clean of keys, `.env`, `/Users/`, `generation_id` | No issue found |
| `video/output/contractiq-final-master.mp4` | Local only | Gitignored (`video/output/**`) | No issue found |
| Scene WebMs | Local only | Gitignored | No issue found |
| `video/tmp/` | Local only | Gitignored | No issue found |
| `video/output/.gitkeep`, `video/tmp/.gitkeep` | Track | Un-ignored keepers | No issue found |
| `video/` source | Publish | Pipeline, cards, mix, `requirements-video.txt`, original-music LICENSE | No issue found |
| `scripts/capture_portfolio_assets.py` | Publish | Rebuilds banner/poster/screenshots; does not reset showcase-demo | No issue found |
| Tracked PNG/MP4/WebM/ZIP | None on `main` today | No issue found | No issue found |
| Candidate binary size | Screenshots + poster + banner ≈ 1.3 MB | Fine for Git | No issue found |

Visual review (S11.2 / S11.2.1): screenshots show the fictional `lumen_harbor_services_agreement.pdf`, Demo run / `contractiq-offline-demo`, and lexical-support warnings. No address bar, no API key, no CUAD filenames.

The README poster is a still. It is not a hosted video. README states the walkthrough will be hosted soon. **No issue found.**

---

## 5. Documentation accuracy

S11 README and `docs/GITHUB_PORTFOLIO_READINESS.md`, plus existing architecture/evaluation pages:

| Claim | README / docs | Classification |
| --- | --- | --- |
| 13 extraction fields | Present | No issue found |
| Frozen 82-contract development experiment | Present; Luna/Terra near-tie; not a winner | No issue found |
| Official CUAD test split sealed and unscored | Present | No issue found |
| Semantic support not evaluated | `not_evaluated` in production copy | No issue found |
| OCR not implemented in production | `needs_ocr` stop; “does not run an OCR engine” | No issue found |
| Offline showcase is simulated, not live inference | Explicit on video section and run-details caption | No issue found |
| Hosted CI 485 / 9 skipped / 7 deselected / 1 warning | README matches the S12 brief and run `50590497252` | No issue found |
| Production accuracy | Not claimed. “Passing hosted CI does not make the system production-ready.” | No issue found |
| Semantic entailment as a product feature | Not claimed | No issue found |
| README relative links | 47 markdown links, 9 images; none missing | No issue found |
| CI badge URL | `https://github.com/Murtaza1511/contractiq/actions/workflows/ci.yml/badge.svg` matches workflow filename `ci.yml` | No issue found |

`docs/SHOWCASE_ROADMAP.md` still says hosted CI “0 failed” and does not mention the 1 warning. README is the public statement. **Acceptable documented limitation** (minor internal drift; not a false accuracy claim).

CI badge will not render for anonymous viewers while the repository is private. **Acceptable documented limitation.**

---

## 6. Git history findings

| Check | Result | Classification |
| --- | --- | --- |
| Gitleaks on 3 commits | No leaks | No issue found |
| Live `.env` / staging env files in history | Not present as paths | No issue found |
| Raw CUAD in history | Not present | No issue found |
| Unexpected PDFs | None | No issue found |
| Blobs > 500 KB in history | None | No issue found |
| Credential committed then deleted | No evidence in 3-commit history | No issue found |
| Author identity | GitHub account email on commits; MIT copyright “Murtaza Tinwala” | Acceptable documented limitation (public identity, not a secret) |

Ignored files (`.env`, `data/raw/`, `experiments/`, `video/output/**`) are excluded from the candidate copy. **No issue found.**

---

## 7. Dependency and CI findings

| Item | Result | Classification |
| --- | --- | --- |
| `requirements.lock` | Hash-pinned (`--hash=sha256`, 47 hashes). Docker and CI install `--require-hashes --no-deps` | No issue found |
| `requirements-ci.lock` | Hash-pinned (9 hashes) | No issue found |
| `scripts/ci/dependency_audit.py` | `pip-audit` on the production lock; HIGH/CRITICAL/UNKNOWN fail the job | No issue found |
| pip-audit 2.10.1 on current lock | “No known vulnerabilities found.” Not proof of complete supply-chain security | No issue found |
| GitHub Actions | `contents: read`. `actions/checkout` and `actions/setup-python` pinned by commit SHA. Gitleaks tarball SHA-256 checked in workflow | No issue found |
| Hosted CI | Green on HEAD | No issue found |
| Docker | `python:3.12.16-slim-bookworm` digest-pinned; lock installed with hashes; non-root `uid 10001` | No issue found |
| Video extras | `video/requirements-video.txt`: `playwright==1.66.1`, `numpy==2.2.6`. Version-pinned, **not** hash-pinned, **not** in the production image or hosted test job | Acceptable documented limitation |
| pip-audit CI install | Job runs `pip install pip-audit==2.10.1` without hashes | Acceptable documented limitation (auditor tool, not runtime) |

Do not treat a clean pip-audit as a forever guarantee. Re-run before a later public tag if time has passed.

---

## 8. Outstanding risks

| Risk | Severity | Classification | Action |
| --- | --- | --- | --- |
| Public visibility flipped before S11/S12 files are committed | Process | **Current release blocker** (for the *act of going public*, not for file eligibility) | Commit the candidate; wait for CI; then change visibility |
| Live OpenRouter key in ignored `.env` | Workstation | Acceptable documented limitation | Keep ignored, mode `0600`. Do not screenshot. Rotation is out of scope here |
| `experiments/` generation ids on disk | Local | Acceptable documented limitation | Stay gitignored |
| Raw CUAD including `test.json` on disk | Local | Acceptable documented limitation | Stay gitignored. Do not `git add -A` |
| `video/output/` ~8 MB master plus WebMs | Local | Acceptable documented limitation | Stay gitignored. Host later; do not commit |
| Video Python extras without hashes | Supply chain (studio only) | Acceptable documented limitation | Optional later lock; not required for API image |
| `SHOWCASE_ROADMAP.md` “0 failed” vs README “1 warning” | Docs drift | Acceptable documented limitation | Optional one-line fix in a later docs commit |
| Private-repo CI badge | Cosmetic | Acceptable documented limitation | Resolves if the repo becomes public |
| 77 historical `PHASE_*.md` diaries | Noise, not a secret | Acceptable documented limitation | Archive move is a later cleanup |

No remediation was applied. Approval is required before any of the optional doc or visibility steps.

---

## 9. Files eligible for public release

**Include:** every currently **tracked** path on `main` (429 files), plus the **untracked, not ignored** working-tree paths below, plus this audit file after it is saved.

Untracked, not ignored (34), all eligible:

```text
docs/GITHUB_PORTFOLIO_READINESS.md
docs/MASTER_VIDEO_SCRIPT.md
docs/MASTER_VIDEO_SHOT_LIST.md
docs/PORTFOLIO_VIDEO_PLAN.md
docs/RECORDING_CHECKLIST.md
docs/assets/README.md
docs/assets/contractiq-banner.png
docs/assets/contractiq-banner.svg
docs/assets/contractiq-video-poster.png
docs/assets/screenshots/01-empty-workspace.png
docs/assets/screenshots/02-workspace-dashboard.png
docs/assets/screenshots/03-upload.png
docs/assets/screenshots/04-results-overview.png
docs/assets/screenshots/05-notice-period.png
docs/assets/screenshots/06-license-grant.png
docs/assets/screenshots/07-run-details.png
scripts/capture_portfolio_assets.py
scripts/prepare_recording.py
video/README.md
video/assemble.py
video/audio/LICENSE.md
video/audio/compose.py
video/capture/__init__.py
video/capture/cursor.py
video/capture/scenes.py
video/capture/selectors.py
video/graphics/README.md
video/graphics/__init__.py
video/graphics/cards.py
video/mix.py
video/output/.gitkeep
video/pipeline.py
video/requirements-video.txt
video/tmp/.gitkeep
```

Modified tracked files eligible with their current working-tree content:

```text
.gitignore
README.md
docs/README.md
docs/SHOWCASE_ROADMAP.md
```

Already-tracked categories (unchanged eligibility from S8): `src/contractiq/`, `tests/`, `prompts/`, `demo/fixtures/` (fictional sample), `docs/` (architecture, evaluation, ADRs, phase diaries), `.github/workflows/ci.yml`, lockfiles, Docker/Compose examples, `db/postgres/`, `infrastructure/terraform/` source without state, `data/manifests/*.json`, `LICENSE`.

**Exclude (present on disk, must not enter the public commit):**

```text
.env
docker/staging.env
docker/staging.worker.env
data/raw/                  # includes sealed test.json
data/processed/
data/showcase-demo/
data/video-studio/
data/readme-empty/
experiments/
*.sqlite
backups/
.venv/
video/output/**            # except .gitkeep
video/tmp/**               # except .gitkeep
infrastructure/terraform/*.tfstate
infrastructure/terraform/*.tfvars
```

Do not `git add -A`.

---

## 10. Final recommendation

**READY WITH CONDITIONS.**

| Question | Answer |
| --- | --- |
| Can these files be published without leaking secrets or CUAD payloads? | Yes, if ignored paths stay ignored |
| Can visibility be switched on the current `origin/main` tip? | **No.** That tip lacks the S11 README media the project now presents |
| Secret/CUAD/history blockers in Git? | None found |
| Required before public GitHub | 1. Review and commit the eligible working-tree set (no ignored files). 2. Confirm hosted CI on that commit. 3. Then change visibility, if still desired |

This audit does not authorize a commit, a push, a visibility change, a credential rotation, or a video upload.

Stop here.
