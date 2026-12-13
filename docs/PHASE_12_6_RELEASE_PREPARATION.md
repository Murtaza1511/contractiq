# Phase 12.6 release preparation

Date: 13 December 2026. No commit, push, deploy, or publication. `experiments/` was not modified. No license file was created. The OpenRouter key was not printed.

## Verified safe for the first commit review

A temporary Git repository outside this project loaded this `.gitignore` and classified every path except `.venv` and `.pytest_cache`. The final check kept 220 files, including the documents added in this phase. None were under `data/` or `experiments/`. None were `.env`, `docker/staging.env`, or `docker/staging.worker.env`.

The kept set is the allowlist in [FIRST_COMMIT_MANIFEST.md](FIRST_COMMIT_MANIFEST.md): `src/`, `tests/`, `prompts/extraction/v001.md`, `prompts/extraction/v001_lexicon.json`, `docs/`, `scripts/`, the Docker example and Caddy files, `README.md`, `pyproject.toml`, `requirements.runtime.txt`, `requirements.lock`, `Dockerfile`, `compose.yaml`, `.dockerignore`, `.gitignore`, and `.env.example`.

There is no `requirements.txt`. That is intentional.

A content scan of those paths found no live OpenRouter key and no live provider generation id. Tests contain fixture strings such as `sk-or-secret` and `gen-test`. Those do not match the live-key or live-generation patterns. Markdown links in `README.md` and `docs/` resolve. Missing links: 0.

This directory still has no `.git`. The classification above is not `git status` in this tree. The owner must repeat it here before staging.

## Excluded

| Path | Risk | Treatment |
| --- | --- | --- |
| `.env` | Live provider key | Exclude. Already ignored. |
| `.env.example` | Empty key assignment | Safe to retain. |
| `docker/staging.env` | Local budget file | Exclude. |
| `docker/staging.worker.env` | Placeholder worker env | Exclude. Examples are safe. |
| `data/` | PDFs, SQLite, logs, Phase 8.5 runtime, dataset files, manifests | Exclude the whole directory for this commit. |
| `experiments/` | Live generation ids and predictions in 418 files, including six known request and report files | Exclude until a later sanitizing change. Do not edit the originals in place for this phase. |
| `.venv/`, caches, `build/` | Local tooling | Exclude. |
| `*.pdf`, `*.sqlite`, `*.sqlite-wal`, `*.sqlite-shm`, `*.log`, `*.zip` | Documents and runtime | Exclude. |
| `contractiq-private-records/` | Unsanitized reports and the placeholder map, outside this project | Do not copy it in. |

Before this phase, `git check-ignore` would have kept all 418 `experiments/` files and five files under `data/manifests/`. `.gitignore` now ignores `data/` and `experiments/`. That is why the later simulation kept neither.

## Sanitized

`docs/PHASE_8_5_LIVE_VALIDATION.md`, `docs/PHASE_8_5_RECOVERY_DRILLS.md`, `docs/PHASE_11_LIVE_VALIDATION.md`, and `docs/PRODUCTION_READINESS.md` already use placeholders from Phase 12.5. This phase did not put generation ids back.

## Checks

| Check | Result |
| --- | --- |
| Full suite | `223 passed`, 1 Starlette `httpx` warning, 5.26s |
| Prompt SHA-1 | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | `1.0.0` |
| Evaluator | `v2.1` |
| Historical hashes | 41 of 41 |
| Sealed `test.json` and `CUADv1.json` | SHA-256 matches the manifest |
| Six unsanitized experiment files | SHA-256 unchanged from the start of this phase |
| Allowlist secret scan | 0 live keys, 0 live generation ids |

The six files are the pilot and 82-contract `report.json` and `requests.csv` copies named in [PHASE_12_5_RELEASE_AUDIT.md](PHASE_12_5_RELEASE_AUDIT.md). Their bytes were hashed, not edited.

## Not possible here

- `git status` in this directory. There is no repository.
- A scan of commit history. There are no commits.
- `gitleaks` or `trufflehog`. They are not installed. The scan was a local pattern check.
- Proving the ignore rules inside this directory until the owner runs `git check-ignore` after `git init`.

## Remaining blockers

- The owner has not yet reviewed a real staged diff.
- No `LICENSE` file. Public release waits on [LICENSE_DECISION.md](LICENSE_DECISION.md).

Follow-up, 13 December 2026: MIT was subsequently selected and implemented in Phase 12.9. See the root `LICENSE` file and [LICENSE_DECISION.md](LICENSE_DECISION.md).
- `experiments/` still holds live generation ids. It is excluded, not cleaned.
- `.env` still holds the live key on disk. It must stay untracked.

## Verdict

Ready for a first-commit review. Not ready to commit, push, or call the project public. The next action is the owner's, and it stops at reading `git diff --cached`.
