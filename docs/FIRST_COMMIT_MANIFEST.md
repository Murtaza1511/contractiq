# First commit manifest

This is the file set for a review of the first commit. It is not a commit. Do not run `git add` until the checks below have been read, and do not commit until the staged diff has been read in full.

The ignore rules were checked on 13 December 2026 by copying `.gitignore` into a temporary repository outside this project and running `git check-ignore` on every path except `.venv` and `.pytest_cache`. This project directory itself was not initialized. With `data/` and `experiments/` ignored, that simulation kept 220 files, including the Phase 12.6 documents, and kept nothing from `data/`, `experiments/`, `.env`, or the Docker staging env files. Re-run the status check in this directory before staging. A simulation is not a substitute for `git status` here.

There is no `requirements.txt`. Dependency pins are `requirements.runtime.txt` and `requirements.lock`. Install from `pyproject.toml` for local development.

## Allowlist

Stage these paths, and nothing else:

- `src/`
- `tests/`
- `prompts/extraction/v001.md`
- `prompts/extraction/v001_lexicon.json`
- `docs/`
- `scripts/`
- `docker/Caddyfile`
- `docker/entrypoint.sh`
- `docker/init-storage.sh`
- `docker/staging.env.example`
- `docker/staging.worker.env.example`
- `README.md`
- `pyproject.toml`
- `requirements.runtime.txt`
- `requirements.lock`
- `Dockerfile`
- `compose.yaml`
- `.dockerignore`
- `.gitignore`
- `.env.example`

`src/` includes the field catalog JSON. `tests/` uses synthetic credentials such as `sk-or-secret` and `gen-test`. Those are fixtures, not a live key. A scan of this allowlist found no live OpenRouter key and no live provider generation id.

## Denylist

Do not stage, and do not override with `git add -f`:

| Path | Why |
| --- | --- |
| `.env` | Live provider key. |
| `docker/staging.env` | Local serving budget file. |
| `docker/staging.worker.env` | Local worker env, even when it holds a placeholder. |
| `data/` | PDFs, SQLite, logs, Phase 8.5 runtime state, and dataset files. |
| `experiments/` | Live generation ids and stored predictions. Left unchanged. |
| `.venv/`, `__pycache__/`, `.pytest_cache/`, `build/` | Local tooling. |
| `*.sqlite`, `*.sqlite-wal`, `*.sqlite-shm`, `*.log`, `*.pdf`, `*.zip` | Runtime and document bytes. |
| `contractiq-private-records/` | Sibling directory, outside this project. Unsanitized reports and the placeholder map. Never copy it in. |

`experiments/` is excluded because six request and report files still contain original provider generation ids, and the prediction trees contain model outputs. Sanitizing them without changing metrics is a later, separate change. This phase does not edit those files.

`data/manifests/` holds split ids and checksums, not PDF bytes. It is still excluded from the first commit so the public tree does not start with dataset inventory files that were not part of the reviewed allowlist.

## Before staging

From this directory, after `git init` and before any `git add`:

```bash
git status --short --ignored
git check-ignore -v .env docker/staging.env docker/staging.worker.env data experiments .venv
git status --short --ignored | awk '{print $2}' | rg -n 'sk-or-v1-|gen-[0-9]{6,}-' || true
```

`git check-ignore` must print a matching rule for each of `.env`, the two staging env files, `data`, and `experiments`. If `.env` appears in the unignored status list, stop.

Search the allowlist, not the ignored trees:

```bash
rg -n 'sk-or-v1-[A-Za-z0-9_-]{8,}|gen-[0-9]{6,}-[A-Za-z0-9]{8,}' \
  src tests prompts docs scripts docker README.md pyproject.toml \
  requirements.runtime.txt requirements.lock Dockerfile compose.yaml .env.example \
  || true
```

A hit on a live key or a live generation id means stop. Fixture strings in tests that do not match those patterns are expected.

## Staging, still not a commit

Use the allowlist. Do not use `git add -A` or `git add .` for this first review, even though the ignore file should exclude the denylist.

```bash
git add src tests prompts docs scripts \
  docker/Caddyfile docker/entrypoint.sh docker/init-storage.sh \
  docker/staging.env.example docker/staging.worker.env.example \
  README.md pyproject.toml requirements.runtime.txt requirements.lock \
  Dockerfile compose.yaml .dockerignore .gitignore .env.example
git status --short
git diff --cached --stat
git diff --cached
```

Read the complete staged diff. Refuse the commit if the status contains `.env`, `docker/staging.env`, `docker/staging.worker.env`, anything under `data/` or `experiments/`, a PDF, a SQLite file, or a log. This manifest does not authorize `git commit` or `git push`.
