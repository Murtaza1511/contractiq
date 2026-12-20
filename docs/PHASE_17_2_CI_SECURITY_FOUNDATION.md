# Phase 17.2 CI, security scanning, and release gate foundation

19 December 2026.

This phase adds the first automated quality and security gate. It does not change extraction behaviour, prompts, schemas, evaluation, the production lock file, or application source. Nothing was committed or pushed. GitHub repository settings were inspected and left unchanged.

## 1. Existing CI state

Preflight on this checkout:

| Item | Observed state |
| --- | --- |
| Branch | `main` at `b707f6ae00eb6b3ff48134d22c1aef422af45126` |
| Remote | `https://github.com/Murtaza1511/contractiq.git`, private, owner type User |
| GitHub workflows | none |
| Branch protection | none. API returned "Branch not protected" |
| Rulesets | none |
| Dependabot alerts API | 404, not enabled or not visible to this token |
| `security_and_analysis` | null on the repository payload |
| Python | 3.12.14 locally |
| Test baseline before this phase | 374 passed, 1 Starlette deprecation warning |
| `pyproject.toml` | runtime deps unpinned ranges; pytest is a dev extra; no Ruff or mypy config |
| `requirements.lock` | hashed pip lock, 30 packages, install with `--require-hashes --no-deps` |
| `requirements.runtime.txt` | same pins without hashes |
| Dockerfile | digest-pinned Python 3.12.16 slim, hashed lock install, uid 10001 |
| Compose | one image, API and worker commands differ, worker env file holds the provider key |
| `.gitignore` | excludes `.env`, staging env files, `data/`, `experiments/`, SQLite, PDFs, backups |
| Working tree | large uncommitted work from earlier phases, preserved |

The CUAD corpus and manifests live under gitignored `data/`. Seven existing tests need that corpus. Hosted CI must not download or upload those contract files.

## 2. Workflow architecture

`.github/workflows/ci.yml` runs on pull request, push to `main`, and manual dispatch.

Permissions are `contents: read`. The workflow does not reference repository secrets, does not use `pull_request_target`, and does not publish images.

Jobs:

1. Secret scan
2. Static checks
3. Tests
4. Dependency audit
5. Container build

Actions are pinned by commit SHA:

- `actions/checkout` `3d3c42e5aac5ba805825da76410c181273ba90b1` (`v7.0.1`)
- `actions/setup-python` `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` (`v7.1.0`)

There is no matrix and no deploy job.

The workflow is not on GitHub until someone commits and pushes it. This phase did not do that.

## 3. Test execution

CI installs `requirements.lock` with hash verification, then `requirements-ci.lock` for pytest and PyYAML. The production lock was not changed. pytest is still absent from the image lock, which is correct.

`scripts/ci/run_tests.sh`:

- If the local CUAD corpus is present, runs the full suite.
- If the corpus is absent, deselects only the seven corpus-backed tests and prints that the full local suite remains required before release.

The test files themselves were not weakened or skipped in the repository. Local full suite after this phase: **379 passed**, 1 Starlette warning. That is the previous 374 plus 5 new CI tests.

Hosted-CI equivalent with the seven corpus tests deselected: **372 passed, 7 deselected**.

No provider call was made. Tests set an empty provider key.

## 4. Secret scanning

Tool: Gitleaks CLI 8.30.1, MIT licensed. The GitHub Action was not used, because it needs a separate license for organisation accounts and is unnecessary for a CLI scan.

`scripts/ci/secret_scan.sh`:

- Fails if `.env`, staging env files, `data/`, `experiments/`, backups, SQLite files, or PDFs are tracked
- Scans Git history
- Scans tracked and unignored working-tree files
- Uses `--redact`
- Does not print secret values

`.gitleaks.toml` extends the default rules and allowlists only exact dummy fixture strings used by offline tests. It does not exclude `src/`, `tests/`, or `docs/`.

Results on 19 December 2026:

- Git history of the current commit: no leaks
- Tracked and unignored working tree: no leaks after the dummy-fixture allowlist
- A filesystem scan of the whole checkout, including gitignored files, detected a provider key in local `.env`. That file is not tracked. The value was not printed, copied, or rotated
- No secret was found in Git history, so this is not a history-rewrite incident

`.env`, demo environments, backups, databases, and experiment outputs remain gitignored and dockerignored.

## 5. Dependency scanning

`requirements.lock` is a hashed pip requirements file. `pip-audit` 2.10.1 can consume it with `--require-hashes --disable-pip`. No lockfile replacement was required.

`scripts/ci/dependency_audit.py`:

- Audits production pins only
- Prints package, version, vulnerability id, and severity
- Blocks on Critical, High, or unknown severity
- Tracks Medium and Low without failing
- Does not pass `--fix`
- Does not upgrade packages

Result: no known vulnerabilities in the 30 locked production packages.

A clean scan is not proof of complete supply-chain security. It does not cover the Debian base image, native pdfium, GitHub Actions, or unpublished advisories.

CI currently installs `pip-audit==2.10.1` without hashes. The production lock remains hashed. Hashing the auditor itself can be added later without changing application dependencies.

## 6. Static checks

Evaluated:

| Check | Decision |
| --- | --- |
| Python compile | Gate. Catches syntax errors. |
| Import of API, worker, and health modules | Gate. Catches broken imports. |
| Lock consistency | Gate. `requirements.lock` and `requirements.runtime.txt` must match, and every lock pin must have a hash. |
| YAML parse of Compose and the workflow | Gate. |
| Compose API/worker separation | Gate. |
| Ruff | Not a gate. Default Ruff 0.17.8 reported 198 findings, including import sorting and decimal style. Making it pass would require unrelated cleanup. |
| mypy | Not introduced. |
| Hadolint 2.17.0 | Not a gate. One warning: apt packages are not version-pinned (`DL3008`). Changing the Dockerfile for that pin is outside this phase. |
| Whole-repo formatter | Not run. |

`scripts/ci/static_checks.py` runs the selected gates.

## 7. Container validation

API and worker share one image. `scripts/ci/container_validate.sh`:

- Builds `contractiq:ci`
- Checks image user `10001:10001`
- Checks the image environment has no provider key assignment
- Starts the API with no provider key and waits for `/health`
- Confirms the API container has no provider key
- Starts the worker with no provider key and expects a non-zero exit
- Does not start a provider-backed worker
- Does not publish the image

Local result: build succeeded, API became healthy, API had no provider key, worker refused to start without a key.

Compose still defines health checks. The worker health check still only tests pid existence. That production gap remains.

## 8. Branch protection recommendations

These settings cannot be completed by workflow files alone.

Represented as code:

- CI workflow
- Least-privilege token permissions
- Secret scan, tests, audit, static checks, container build

Manual GitHub configuration still required:

- Protect `main`
- Require the five CI jobs before merge
- Require a pull request
- Require review
- Block force pushes
- Block direct pushes to `main`
- Enable secret scanning and push protection if the private plan offers them
- Enable Dependabot alerts or an equivalent vulnerability notice
- Restrict Actions to pinned or approved actions if desired

This phase did not change those settings. The repository payload did not show secret scanning as enabled.

## 9. Findings and exceptions

| Finding | Handling |
| --- | --- |
| Local `.env` contains a provider key | Gitignored. Not in Git history. Not printed. Rotate only with explicit authorization. |
| Dummy `sk-or-...` strings in tests | Exact allowlist entries. Not a directory exclusion. |
| Ruff findings | Tracked. Not a merge gate in this phase. |
| Hadolint apt pin warning | Tracked. Dockerfile unchanged. |
| CUAD tests cannot run on hosted CI | Deselected only in the hosted runner script. Full local suite remains required. |
| No known lockfile vulnerabilities | Recorded. Not treated as complete supply-chain proof. |

No Critical or High dependency finding was accepted. No blanket suppression was added. `.gitleaksignore` is empty.

## 10. How a finding is reviewed

1. Record the tool, identifier, file or package, and severity. Do not paste a secret value.
2. Critical: block immediately. Remove the secret or upgrade only with approval.
3. High: block unless a reviewer records why the finding is not exploitable in this codebase and who accepted it.
4. Medium: track and prioritize.
5. Low: track.
6. An allowlist entry must name the exact fixture or fingerprint, the reason, and the reviewer.
7. Remove the exception when the fixture or vulnerable pin is gone.
8. Do not disable a whole rule or directory to make CI green.

## 11. Limitations

- The workflow has not run on GitHub because nothing was pushed.
- Branch protection is not enabled.
- Hosted CI cannot run the seven CUAD-backed tests.
- Secret scanning of gitignored local files is a local hygiene check, not a GitHub control.
- Dependency scanning does not scan the container OS packages.
- Ruff and Hadolint are evaluated, not enforced.
- The worker container health check is still pid-only.
- GitHub secret scanning, push protection, and Dependabot were not enabled by this phase.
- A passing gate does not make the product production ready.

## 12. Manual GitHub configuration still required

After the workflow is committed and present on `main`:

1. Add a branch protection rule or ruleset for `main`.
2. Require pull requests and at least one review.
3. Require status checks: Secret scan, Static checks, Tests, Dependency audit, Container build.
4. Disallow force pushes and deletions.
5. Enable secret scanning and push protection if available on this private repository.
6. Enable Dependabot alerts.
7. Confirm Actions permissions remain read-only by default.

## 13. Next implementation phase

Phase 17.3 is the minimum identity model: organisation, user, membership, role, and API credential. Do not start it in this phase.

Before relying on the remote gate, commit the CI files in a later authorized commit, push, and turn on branch protection. Keep the full local 379-test suite as the release comparison until a private corpus runner exists.

## Release gate policy

A pull request may merge only when:

- Full tests pass. On a machine with the CUAD corpus, that is the full suite. Hosted CI currently runs the corpus-free subset and does not replace the local full suite.
- Secret scanning passes.
- Dependency audit passes the High/Critical/unknown policy.
- Static checks pass.
- Container build and separation checks pass.

Critical findings block immediately. High findings block unless formally reviewed and explicitly accepted. Medium findings are tracked and prioritized. Low findings are tracked.
