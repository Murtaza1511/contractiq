# Public release security audit

Phase S7. 20 December 2026. This audit assesses whether the current working tree can become a public GitHub repository. It does not commit, push, stage, rewrite history, rotate credentials, or change visibility.

Secret values are not recorded here.

## Verdict

**NOT READY** for public release.

The working tree can be prepared for a later public commit, but the repository that GitHub would currently publish is still the first private commit. The current application, showcase, tests, CI workflow, and most documentation exist only as uncommitted work. Hosted CI has not run on this tree.

## 1. Repository state

| Item | Value |
| --- | --- |
| Branch | `main` |
| HEAD | `b707f6ae00eb6b3ff48134d22c1aef422af45126` |
| Commits | 1 |
| Remote | `https://github.com/Murtaza1511/contractiq.git` |
| Visibility | Private. Not changed in this phase |
| Tracked files | 224 |
| Untracked, not ignored | 201 at the start of the later inventory; S7 then added audit documents |
| Staged files | 0 |
| `git status --short` at start | 179 lines |

`.gitignore` ignores live env files, `data/*` except `data/manifests/`, `experiments/`, SQLite files, logs, backups, and PDFs other than the fictional sample.

Nothing was staged, committed, or pushed.

## 2. Secret security

Permissions after the S7 correction, values not printed:

| File | Tracked | Ignored | Mode | Live provider key |
| --- | --- | --- | --- | --- |
| `.env` | No | Yes | `0600` | Present |
| `docker/staging.env` | No | Yes | `0600` | Absent |
| `docker/staging.worker.env` | No | Yes | `0600` | Placeholder only |

S7 applied:

```bash
chmod 600 .env
chmod 600 docker/staging.env
```

Credentials were not modified or rotated.

Templates contain placeholders or non-secret configuration only:

- `.env.example`: empty `OPENROUTER_API_KEY`
- `docker/staging.env.example`: budget and retention settings
- `docker/staging.worker.env.example`: `replace-me`
- `demo/showcase.env.example`: empty `OPENROUTER_API_KEY`
- `deploy/cloud-staging.env.example`: placeholder cloud names
- `infrastructure/terraform/terraform.tfvars.example`: placeholder account and certificate values

No `.pem`, `.key`, or PKCS credential files were found in the working tree.

Local SQLite databases, showcase runtime state, CUAD files, and experiment artifacts remain on disk and gitignored. They were not deleted.

## 3. Secret scanner

Gitleaks was not on `PATH`. S7 downloaded Gitleaks `8.30.1` for Darwin arm64 from the official GitHub release and verified SHA-256 `b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5`. The binary reported version `8.30.1`.

Scans used `--redact` and the existing `.gitleaks.toml`. The allowlist was not expanded.

| Scan | Result |
| --- | --- |
| Git history, 1 commit | No leaks found |
| Tracked files, 224 files | No leaks found |
| Untracked, not ignored files | No leaks found |
| Working-tree public candidate, tracked plus untracked not ignored | No leaks found |
| `scripts/ci/secret_scan.sh` | Passed |
| Local `.env` | 1 finding, rule `generic-api-key`, redacted. This is the local live key. The file is ignored and untracked |
| Local `docker/staging.env` | No leaks found |
| Local `docker/staging.worker.env` | No leaks found |

Dummy fixtures such as `sk-or-v1-phase165-do-not-log` remain allowlisted as exact test strings. They are not live credentials.

No actual credential was found in Git history.

## 4. Git history

The repository has one commit. Live env files are not in that commit. History scan found no leaks. History was not rewritten.

The first commit does not contain the current showcase or later engineering work. Publishing `main` today would publish an incomplete snapshot.

## 5. Personal information and local paths

S7 searched for `/Users/`, personal usernames, home-directory paths, and machine-specific LaunchAgent paths.

Active application code and tests no longer contain personal home-directory paths. S6 had already removed the personal path from `backup.py`.

S7 replacements:

| Area | Previous issue | Remediation |
| --- | --- | --- |
| `scripts/study_evidence_verification_14_5.py` | Hardcoded personal demo path | `CONTRACTIQ_HISTORICAL_DEMO_DIR`, otherwise a non-existent local placeholder path |
| `scripts/study_parser_recovery_14_6.py` | Hardcoded personal demo path | Same env var |
| `scripts/study_glyph_shadow_15_1.py` | Hardcoded personal demo database path | Same env var |
| `deploy/macos/com.contractiq.health.plist` | Personal interpreter and data paths | `REPLACE_WITH_ABSOLUTE_REPO_ROOT` placeholders |
| Historical demo and monitoring notes | Personal checkout, demo, username, and uid paths | Generic placeholders |
| S1 and S6 audit notes | Quoted the personal paths as findings | Rewritten to describe the finding without repeating the home directory |

The authoritative demo directory was not opened.

GitHub owner name and the copyright name in `LICENSE` are public project identity, not local machine paths. The private email address in the existing commit metadata was not copied into documentation.

After remediation, the only remaining `/Users/` match in publishable project files is the historical search-pattern note in `docs/PHASE_12_7_STAGED_DIFF_REVIEW.md`.

Local gitignored SQLite databases under `data/phase85_*`, `data/processed/`, and `data/showcase-demo/` still contain historical absolute paths. Those databases stay excluded from the public tree.

## 6. CUAD licensing and redistribution

CUAD v1 is documented as CC BY 4.0 by The Atticus Project. ContractIQ source is MIT. Those licenses are distinct.

Local storage currently holds raw CUAD material under gitignored `data/raw/`, including PDFs, `CUADv1.json`, `train_separate_questions.json`, and the sealed `test.json`. Those files must not be published. The official 102-contract test split stays sealed and unpublished.

Safe to include, with attribution and without claiming that ContractIQ owns the dataset:

- Download instructions that point to the official Hugging Face and GitHub sources
- Checksums and the frozen development-split manifest
- Aggregate metrics and methodology already published in the research reports
- CUAD contract ids, filenames, and titles in `data/manifests/`

`data/manifests/dev_split.json` contains `contract_id`, `csv_filename`, and `train_title`. It does not contain contract text, gold spans, or secrets. Publishing those identifiers is a metadata disclosure, not a copy of the raw contracts. CC BY 4.0 attribution is still required if those identifiers are treated as dataset material.

This audit does not claim a broader redistribution right than the documented CC BY 4.0 grant. Users should download CUAD from the official source.

## 7. Public documentation review

Current public-facing docs do not contain live keys or personal home-directory paths. They retain architecture, security, evaluation, and limits documentation.

Historical phase diaries remain in `docs/` and are indexed from `docs/archive/README.md`. They are engineering records, not the current setup path.

The current demo path is the showcase on port 8765 and `demo/fixtures/lumen_harbor_services_agreement.pdf`.

## 8. CI readiness

`.github/workflows/ci.yml` exists in the working tree and is untracked. It defines:

- Gitleaks secret scan of history and the working tree
- Static checks: compile, import, lock consistency, YAML, Compose
- Pytest with `OPENROUTER_API_KEY` empty
- `pip-audit` of the production lock, failing on HIGH or CRITICAL
- Container build validation

The workflow does not require repository secrets. Hosted CI cannot load gitignored CUAD files. `scripts/ci/run_tests.sh` deselects the corpus tests when the dataset is absent.

Normal CI:

- Secret scan
- Static checks
- Tests that do not need CUAD files
- Dependency audit
- Container build, on a runner with Docker

Optional or local-only:

- Full suite with the downloaded CUAD corpus
- Docker PostgreSQL and S3-compatible tests, skipped when Docker is unavailable
- Historical study scripts that need `CONTRACTIQ_HISTORICAL_DEMO_DIR`

A clean public checkout also needs the untracked showcase, tests, CI workflow, sample PDF, and manifests. Those files are not on `main` yet.

Python 3.12 is the declared requirement. CI pins 3.12.

## 9. Remaining blockers

1. The working tree is uncommitted. Public `main` is the first commit only.
2. The CI workflow, sample PDF, manifests, showcase, and most current docs are untracked.
3. A deliberate commit of the proposed public tree has not been reviewed or made.
4. Hosted GitHub Actions have not run on the current tree.
5. `experiments/` remains local until generation ids are sanitized. Eight experiment files matched a generation-id pattern.
6. Raw CUAD files and the sealed test set must stay unpublished.
7. Local `.env` still holds a live provider key. It is ignored and mode `0600`, but it must never be committed or screenshotted.
8. Docker was unavailable locally, so PostgreSQL, S3, and container CI jobs were not re-run here.
9. Production remains not ready. AWS deployment remains paused.

## 10. Recommended release procedure

Do not make the repository public in this phase.

When a later release is explicitly requested:

1. Review the proposed public manifest in `docs/PUBLIC_REPOSITORY_MANIFEST.md`.
2. Confirm `.env`, Docker env files, `data/raw/`, `experiments/`, SQLite files, and showcase runtime remain ignored.
3. Commit only the public-tree files. Do not commit secrets or raw CUAD data.
4. Run hosted CI on the private repository.
5. Re-run Gitleaks on the new commit history.
6. Change visibility only after those checks pass and after an explicit request.

## 11. Validation in this phase

- Disk checked before tests: about 4.7 GiB free.
- Environment files confirmed mode `0600` and untracked.
- Final public-candidate Gitleaks scan: no leaks found.
- Personal home-directory paths removed from publishable files, except the historical search-pattern note.
- Static checks: compile, import, lock, YAML, and Compose passed.
- Focused tests: `56 passed, 1 skipped`. The skip is the historical demo-PDF study, which now requires `CONTRACTIQ_HISTORICAL_DEMO_DIR`.
- Full suite: `454 passed, 44 skipped, 0 failed`. The extra skip compared with the S6 suite is that historical demo-PDF test. The other 43 skips are Docker-dependent PostgreSQL or S3-compatible tests.
- Documentation links from the README, docs index, and the two S7 audit pages: 88 checked, 0 missing.
- Showcase restarted in offline mode. `/health` returned `ok` and the workspace returned HTTP 200. No provider call was made.
- HEAD remained `b707f6ae00eb6b3ff48134d22c1aef422af45126`. Nothing was staged, committed, or pushed.

## 12. Phase S8 private release-candidate update

S8 prepared a staged private release candidate. The repository remains private. Nothing was committed or pushed.

| Item | S8 result |
| --- | --- |
| Proposed file count | 428 |
| Staged change count versus HEAD | 250 |
| Index file count | 428 |
| Gitleaks history | No leaks found |
| Gitleaks staged snapshot | No leaks found |
| `scripts/ci/secret_scan.sh` after staging | Passed |
| Local `.env` | 1 redacted `generic-api-key` finding. Ignored and unstaged |
| Full suite | `455 passed, 44 skipped, 0 failed` |
| Hosted-CI equivalent without CUAD | `448 passed, 44 skipped, 7 deselected` |
| Static checks | Passed |
| `pip-audit` of `requirements.lock` | No known vulnerabilities found |
| Documentation links | 92 checked, 0 missing |
| Showcase | Offline demo completed. No provider call |
| Hosted CI | Not run. Requires an approved push |
| Verdict for commit review | READY FOR COMMIT REVIEW |
| Verdict for public release | Still not ready |

S8 corrected `scripts/ci/secret_scan.sh` so the intended sample PDF and `data/manifests/` can be tracked. The script still rejects live env files, other `data/` paths, other PDFs, SQLite files, `experiments/`, and backups.

`git diff --cached --check` reported trailing whitespace in the fictional sample PDF xref table. Text files passed the same check. The PDF bytes were not rewritten.

Remaining public-release blockers are unchanged in kind: no commit yet, hosted CI unverified, Docker jobs skipped locally, `experiments/` unpublished, raw CUAD unpublished, live local `.env`, and production not ready.

Details: [PRIVATE_RELEASE_CANDIDATE.md](PRIVATE_RELEASE_CANDIDATE.md).
