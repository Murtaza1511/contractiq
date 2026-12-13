# Phase 12.5 release audit

Date: 13 December 2026. No application code, prompt, schema, evaluator, prediction, or metric file was edited. Nothing was committed, pushed, or deployed. Git history was not rewritten.

## 1. Secret scan

`gitleaks`, `trufflehog`, and `detect-secrets` are not installed. The scan was a local walk of the tree, excluding `.venv`, for OpenRouter key material, bearer tokens, `ciq_` keys, AWS-style keys, private-key blocks, password assignments, and provider generation ids. Matching values were not printed.

| Finding | Location | What it is |
| --- | --- | --- |
| One live OpenRouter key | `.env` only | Present on disk. Not in documentation. |
| Empty provider key | `.env.example` | Assignment with no value. |
| Placeholder provider key | `docker/staging.worker.env` | The example value `replace-me`. |
| No provider key | `docker/staging.env` | Budget and retention only. |
| Synthetic bearer strings | `tests/test_phase7_reliability.py` | Redaction fixtures, not a credential. |
| `_SECRET` assignment | `src/contractiq/extraction/openrouter.py` | The redaction regex. Not a credential. |

No private-key block and no AWS-style key was found. Documentation has no live OpenRouter key and, after this phase, no live generation id.

## 2. Generation id sanitization

The four public reports now use placeholders. Costs, token counts, aliases, routed model names, job ids, and conclusions are unchanged.

| Public file | Placeholders |
| --- | --- |
| `docs/PHASE_8_5_LIVE_VALIDATION.md` | `gen-phase85-01` through `gen-phase85-08` |
| `docs/PHASE_8_5_RECOVERY_DRILLS.md` | `gen-phase85-01`, the same id as the first live job |
| `docs/PHASE_11_LIVE_VALIDATION.md` | `gen-phase11-01`, `gen-phase11-02` |
| `docs/PRODUCTION_READINESS.md` | the two Phase 11 placeholders |

Unsanitized copies and the placeholder map are outside this repository, in `contractiq-private-records` next to the project directory. Those files are mode `0600`. Do not copy that directory into the public remote.

A rescan of `docs/` and `README.md` found zero live generation ids and zero live OpenRouter keys.

Six files under `experiments/` still contain live generation ids, including pilot `report.json` and `requests.csv` copies and `experiments/model_comparison/82_contracts/requests.csv`. Those research records were not modified. `data/phase85_live/jobs.json` also still has the Phase 8.5 ids. That path is now gitignored.

## 3. Git hygiene

This directory is not a Git repository. There is no `.git`, no commit history, no index, no staged files, and no Git LFS attributes. A history scan was not possible because there is nothing to scan. No committed credential was found, because nothing has been committed.

Do not run `git filter-repo` or any history rewrite. There is no history to rewrite. Before the first commit, run `git status` and confirm the ignored paths below are absent from the file list. Do not use `git add -f` on them.

## 4. Sensitive file exclusions

`.gitignore` already excluded `.env`, the Docker staging env files, `data/raw/`, `data/processed/`, and `*.sqlite`. This phase also excludes:

- `data/phase85_*/` — local serving PDFs, logs, SQLite, and `jobs.json`
- `*.log`
- `*.sqlite-wal` and `*.sqlite-shm`

Those WAL names do not match `*.sqlite`. None were present on disk during this scan. The PDFs and logs that were present sit under `data/phase85_*` and `data/raw/` or `data/processed/`.

`.dockerignore` already excludes `.env`, staging env files, `data/`, `experiments/`, and `*.pdf`. That protects the image build. It does not protect a Git publish. `experiments/` is still eligible for a future commit.

On disk, and ignored if this `.gitignore` is used: 195 PDFs, 24 SQLite files, 9 logs, and one dataset zip, all under `data/`.

## 5. Documentation accuracy

Public documentation still says the system is not production-ready, OCR is not an extraction capability, `semantic_support` is `not_evaluated`, neither alias is a winner, and the official test set is sealed and unscored.

The 10-contract, 82-contract, Parties-only, and date-only figures stay in separate tables. Prompt v001 is still called the frozen production candidate. That phrase means the prompt that survived the experiments. It does not mean the serving stack is a production deployment.

`docs/PRD.md` mentions a parties-span count on the official test split. That is a dataset-shape note from the original inspection, not an extraction score.

## 6. Remaining release risks

- Publishing `experiments/` publishes live provider generation ids. Leave that directory out of the public remote, or sanitize a copy in a later change that does not alter metrics or predictions.
- There is no `LICENSE` file. A public push without one does not grant reuse.

Follow-up, 13 December 2026: MIT was subsequently selected and implemented in Phase 12.9. See the root `LICENSE` file.
- The first `git add` is the moment `.env` could be committed. The ignore rule is present. It has never been tested by an actual commit in this directory.
- Job ids and document hashes remain in the Phase 8.5 and Phase 11 reports. They are not provider credentials. The document hashes are the content addresses of the development PDFs.
- Host copies of contract PDFs remain under `data/`. They are ignored. They are not deleted.

Revocation is not indicated by this audit. The live key is only in `.env`, and that file has no commit history here. Revoke it if it is later committed, pasted, or copied into the public tree. A history cleanup would then be a separate, explicit decision. Do not do it blindly.

## 7. Test results

`.venv/bin/pytest -o addopts= --tb=line -q`: `223 passed, 1 warning` in 5.54s. The warning is Starlette's `httpx` deprecation notice.

## 8. Historical integrity

| Check | Result |
| --- | --- |
| Prompt v001 SHA-1 | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | `1.0.0` |
| Evaluator | `v2.1` |
| Phase 6B historical hashes | 41 of 41 match |
| Sealed `test.json` and `CUADv1.json` | SHA-256 matches `data/manifests/dev_split.json` |

The sealed files were hashed, not scored.

## 9. Publication decision

The source, tests, prompts, and `docs/` tree are safe to publish after `git init`, with this `.gitignore`, and after `git status` shows `.env`, `docker/staging.env`, `docker/staging.worker.env`, and `data/` untracked.

The repository as a whole is not safe to publish with `git add -A` while `experiments/` is included. Those files still carry live generation ids, and they were intentionally left unchanged.

Do not commit or push as part of this phase.
