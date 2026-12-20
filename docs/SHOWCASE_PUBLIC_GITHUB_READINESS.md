# Showcase public GitHub readiness

Status: historical S1 readiness note. Later S6 findings, including the `backup.py` path removal, are in [REPOSITORY_CLEANUP_AUDIT.md](REPOSITORY_CLEANUP_AUDIT.md).

Phase S1. 20 December 2026. The repository is not ready to become public. This note records the blockers. It does not rewrite history, rotate keys, or change visibility.

Current remote: `https://github.com/Murtaza1511/contractiq.git`. Visibility checked with GitHub: **private**. Default branch: `main`. History: one commit, `b707f6a` (`Initial commit: ContractIQ AI document intelligence pipeline`). Tracked files in that commit: 224.

## Uncommitted work

Working tree status during this audit:

- 42 modified tracked files
- 111 untracked paths

That uncommitted set includes serving, PostgreSQL, security, CI, Terraform, tests, and unfinished Phase 17.12 edits. A public showcase requires a deliberate commit later. Phase S1 does not commit.

Until that commit exists, the public GitHub repository does not contain the system described in the current README working tree. The published `main` branch is the earlier research-and-SQLite snapshot.

## Tracked environment files

Tracked templates only:

- `.env.example`
- `docker/staging.env.example`
- `docker/staging.worker.env.example`

These templates contain empty or placeholder values. `.env.example` has an empty `OPENROUTER_API_KEY`. The worker example uses `replace-me`.

Not tracked, correctly ignored:

- `.env`
- `docker/staging.env`
- `docker/staging.worker.env`

Git history search found no commit that added those live files.

## Secrets in current files

This audit did not print secret values.

| Check | Result |
| --- | --- |
| `.env` present | Yes |
| `.env` mode | `0644` |
| `OPENROUTER_API_KEY` in `.env` | Non-empty |
| `docker/staging.env` present | Yes, mode `0644` |
| `docker/staging.worker.env` present | Yes, mode `0600`, key non-empty |
| Live `sk-or-v1-...` pattern in non-secret working-tree files | 0 hits |
| `AKIA...` pattern in working-tree files | 0 hits |
| Dummy `sk-or-` fixtures in tests | Present and allowlisted |

`gitleaks` was not installed on this machine during the audit. CI is written to install Gitleaks 8.30.1. A later public-readiness phase must run that scan on the working tree and on history.

Local secret files are a workstation risk even while Git ignores them. Mode `0644` on `.env` is too open for a machine that will be recorded or shared.

## Secrets in Git history

History pattern counts, values not printed:

- OpenRouter live-key pattern: 0
- AWS access-key pattern: 0
- `OPENROUTER_API_KEY=` assignments in history: 10, consistent with templates and documentation placeholders

The repository has a single commit, which makes history review tractable. That review still has to happen with a real secret scanner before visibility changes. Absence of a matching regex is not a complete secret audit.

## API keys, database credentials, local paths

- No database password belongs in Git. Local PostgreSQL tests use disposable trust auth.
- At the S1 audit, `src/contractiq/ops/backup.py` contained a personal absolute path to the authoritative demo serving directory. That path was later removed. Live-data refusal now uses path markers, not a personal home directory.
- At the S1 audit, untracked docs and study scripts contained personal home-directory paths. Those paths should not ship in a public README or demo script.

## Customer or confidential data

No customer contract store was found in the repository working tree. `data/serving` was absent. `*.pdf` and `*.sqlite` are gitignored.

The authoritative demo directory exists outside the repository and was not opened. Do not copy its databases, keys, or PDF into Git.

## CUAD redistribution

CUAD v1 is present locally under gitignored `data/raw/`, including `test.json` and `CUADv1.json`. Those files must not be committed. The official test set stays sealed and unscored.

CUAD is CC BY 4.0. The code license is MIT. A public README must keep that distinction.

`data/manifests/` is also ignored because `.gitignore` ignores all of `data/`. The frozen split and checksums are not in Git. A public research story needs those manifests, not the raw dataset.

`experiments/` is gitignored. That is currently the right default if the stored runs contain generation ids. Publish sanitized metrics, not raw provider transcripts.

## Generated and large artifacts

Tracked files are source, docs, tests, and lockfiles. The largest tracked files are ordinary Python sources.

Local-only bulk:

- `.venv/` about 157 MiB
- `build/` about 53 MiB
- gitignored `data/` and `experiments/`
- Terraform provider cache, currently small after earlier disk cleanup

Do not commit virtualenvs, caches, PDFs, SQLite files, or Terraform state.

## README and setup

The working-tree README is a strong research document and a weak product setup guide for a public visitor:

- It still describes the editable install, not a one-command demo.
- It does not mention that there is no UI.
- It does not mention PostgreSQL, even though that code now exists uncommitted.
- Quick start requires three processes and a provider key for any extraction.
- `pip install -e ".[dev]"` does not install the hashed lockfile used by the image.

A public repository needs a new first screen: what the project is, how to run the local demo, what is measured, and what is not claimed.

## Exact actions before making the repository public

1. Keep the repository private until the remaining steps pass.
2. Preserve and review all uncommitted work. Do not reset or discard it.
3. Run Gitleaks on the working tree and on Git history. Do not print findings that contain secret values.
4. Confirm `.env`, staging env files, SQLite, PDFs, `data/raw/`, and unsanitized `experiments/` remain untracked.
5. Tighten local secret file modes.
6. Remove personal absolute paths from code and public docs.
7. Track sanitized manifests and checksums. Continue ignoring raw CUAD and the sealed test files.
8. Decide whether sanitized experiment summaries belong in Git.
9. Rewrite the README for the local showcase.
10. Archive or clearly subordinate phase diaries and paused AWS docs.
11. Run the test suite on a machine with enough disk and record the exact counts.
12. Commit only after the owner asks. Then re-scan the new commit.
13. Change visibility only after that scan and a README that does not claim production readiness.

Do not rewrite Git history in the showcase track unless a secret is actually found in a commit. None was found by the pattern scan in this audit.

## Residual risks

- The live key exists on disk in ignored files.
- The public remote does not yet contain the current system.
- Test status is not currently proven green.
- Personal paths remain in code and notes.
- CUAD files are local and must stay unpublished.
