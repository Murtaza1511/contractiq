# Public repository manifest

Phase S7, revalidated in Phase S8. 20 December 2026. This is the proposed public file set. S8 staged the reviewed private release candidate. It is not a commit, and it does not change repository visibility.

The public tree is the current working tree minus ignored local files, plus the files that are untracked but not ignored. `.gitignore` is necessary and not sufficient: tracked files were inspected separately from ignored files.

## Publish

These categories belong in a public repository.

| Category | Paths | Notes |
| --- | --- | --- |
| Application source | `src/contractiq/` | Serving, showcase, extraction, evaluation, gold loaders |
| Tests | `tests/` | Includes showcase, security, and evaluation tests |
| Prompts and schema inputs | `prompts/extraction/`, `src/contractiq/catalog/fields.json` | Frozen prompt v001 |
| Fictional demo | `demo/fixtures/lumen_harbor_services_agreement.pdf`, `.txt`, `offline_extraction.json`, `demo/showcase.env.example` | Invented sample, not CUAD |
| Current documentation | `README.md`, `docs/README.md`, architecture, evaluation, showcase, security, and limits pages | Current setup path |
| Research documentation | Evaluation, parser, evidence, prompt, ADR, and production-readiness reports | Keep the engineering record |
| Historical documentation | `docs/PHASE_*.md`, `docs/archive/README.md` | History, not the setup guide |
| Scripts | `scripts/`, including `scripts/ci/` and research runners | Research scripts are not the demo path |
| CI | `.github/workflows/ci.yml`, `.gitleaks.toml`, `.gitleaksignore`, `requirements-ci.lock` | Currently untracked |
| Packaging | `pyproject.toml`, `requirements.lock`, `requirements.runtime.txt` | |
| Containers | `Dockerfile`, `compose.yaml`, `docker/` examples and helpers | Not the live env files |
| Database schema | `db/postgres/` | Optional PostgreSQL path |
| Terraform | `infrastructure/terraform/` | Paused design. No state files |
| Templates | `.env.example`, `docker/*.example`, `deploy/cloud-staging.env.example`, `terraform.tfvars.example` | Placeholders only |
| Manifests | `data/manifests/*.json` | Split ids, filenames, titles, checksums. No contract text |
| License | `LICENSE` | MIT for source code |
| LaunchAgent template | `deploy/macos/com.contractiq.health.plist` | Placeholders only |

The fictional sample PDF is un-ignored by `.gitignore` and is currently untracked. It must be included in the later public commit.

## Exclude

These files stay local. They were not deleted.

| Category | Paths | Reason |
| --- | --- | --- |
| Live secrets | `.env`, `docker/staging.env`, `docker/staging.worker.env` | Credentials or local staging settings |
| Raw CUAD | `data/raw/` including PDFs, `CUADv1.json`, `train_separate_questions.json`, `test.json` | Dataset copies and the sealed test split |
| Processed research stores | `data/processed/` | Local experiment databases and PDF blobs |
| Earlier live-validation stores | `data/phase85_*` | Local SQLite, logs, and PDFs |
| Showcase runtime | `data/showcase-demo/` | Local databases, logs, and API key file |
| Experiment artifacts | `experiments/` | Stored predictions and generation ids |
| Databases and backups | `*.sqlite`, `backups/` | Runtime state |
| Logs | `*.log` | Local operational output |
| Virtualenv and caches | `.venv/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/` | Generated |
| Terraform working files | `.terraform/`, `*.tfstate`, `*.tfvars` | Local provider cache and state |
| Editor files | `.cursor/`, `.idea/`, `.vscode/`, `.DS_Store` | Local tooling |

No tracked file is currently a SQLite database, raw CUAD PDF, or live env file.

## Needs review before the later commit

| Item | Why it needs review |
| --- | --- |
| Uncommitted working tree | Public `main` does not contain this application yet |
| `data/manifests/` | Safe metadata, but currently untracked. Include with CUAD attribution |
| `experiments/` | Keep excluded until generation ids are removed without changing metrics |
| Historical phase diaries | Publish as history, or later move under `docs/archive/` after rewriting links |
| CI workflow | Must be committed before hosted checks can run |
| Sample PDF and showcase source | Untracked. Required for the public demo |
| Docker and PostgreSQL tests | Optional integration tests. They skip without Docker |
| CUAD corpus tests | Local full-suite tests. Hosted CI deselects them |

## Tracked versus untracked

S7 inspection, before staging:

- Tracked files: 224, from the first commit
- Public-candidate files, tracked plus untracked not ignored: 425 before the S7 audit documents
- The difference is later engineering and showcase work

S8 revalidation and staging:

- Proposed release-candidate files: 428
- Index files after staging: 428
- Staged changes versus HEAD: 250 files, 204 added and 46 modified
- Unchanged tracked files already on `main`: 178
- Untracked, not ignored, after staging: 0

A public release that uses only the original 224 tracked files would omit the showcase, most tests added after the first commit, Terraform, CI, and current documentation.

The exact staged allowlist is in [PRIVATE_RELEASE_CANDIDATE.md](PRIVATE_RELEASE_CANDIDATE.md).

## Accidental-inclusion checks

The proposed public tree must not include:

- Live credentials
- Raw CUAD contract PDFs or JSON copies
- Local SQLite databases
- Backups
- Provider logs
- Personal machine paths
- Showcase runtime state

S7 confirmed those local files remain ignored. Gitleaks found no leaks in the public-candidate file set.

S8 staged only the reviewed allowlist. `.env`, Docker env files, raw CUAD, SQLite databases, backups, logs, showcase runtime, and `experiments/` remain ignored and unstaged. Gitleaks found no leaks in the staged snapshot or in Git history.

## Recommended later commit contents

Commit the Publish categories only. Leave Exclude categories on the local machine. Do not use `git add -A` or `git add .`.

S8 staged the reviewed tree for commit review. This phase does not create that commit.
