# Phase 14.1 release verification

Date: 13 December 2026. No application code was changed. No prompt, schema, evaluator, prediction, or historical experiment file was edited. Nothing was committed or pushed. No remote setting was changed. No model API call was made. No contract was uploaded.

## GitHub verification

| Check | Result |
| --- | --- |
| Remote | `origin` `https://github.com/Murtaza1511/contractiq.git` |
| `git status --short` | Empty. Clean before these three new documents. |
| Branch | `main`, tracking `origin/main` |
| `HEAD` | `b707f6ae00eb6b3ff48134d22c1aef422af45126` |
| `HEAD^{tree}` | `6831bccd69a98f7198eba281294db47e11c5e546` |
| `git ls-remote origin refs/heads/main` | The same commit |
| Commit count | 1. Message: `Initial commit: ContractIQ AI document intelligence pipeline` |
| Files in that commit | 224. Insertions on `git show --stat`: 33,139 |
| Unexpected commits or files | None in `HEAD` |
| Visibility | Private. Read with `gh repo view`. It was not changed. |
| License | GitHub reports MIT License (`licenseInfo.key` = `mit`). The committed `LICENSE` file is the standard MIT text with `Copyright (c) 2026 Murtaza Tinwala`. |
| README render | GitHub's rendered HTML includes the MIT sentence, the 82-contract figure `0.696875`, and a Mermaid block (`data-type="mermaid"`). Relative links in `README.md` resolve to files in the tree. |

A visitor who is not authenticated to this private repository cannot open the landing page. That is a visibility fact, not a guess. Changing it is an owner action. This phase did not do it.

## Environment readiness

Preflight used a temporary data directory outside the repository and `OPENROUTER_API_KEY=replace-me` in those processes, so the live key was not passed to them and no provider call was made.

| Check | Result |
| --- | --- |
| Python | 3.12.14 in `.venv` |
| Imports | fastapi 0.168.0, uvicorn 0.56.0, pydantic 2.14.4, pypdfium2, httpx 0.29.0, structlog 26.1.0 |
| Provider key in the parent environment | Present, not empty, not `replace-me`, length 73. The value was not printed and was not used. |
| `CONTRACTIQ_SERVING_BUDGET_USD` | Unset in the environment and in `.env`. The worker requires it. The demo must export a positive decimal, such as `1`. |
| `data/serving` | Absent. The first local demo has to create it. |
| `permissions prepare` | Succeeded on the temporary tree. |
| `GET /health` | `{"status":"ok"}` |
| `GET /ready` | `{"status":"ready"}` |
| Worker `--once` before a second prepare | Exit 1: `serving.sqlite is accessible to other users`. The API had created the database with a broader mode. |
| Worker `--once` after `permissions prepare` | Exit 0. Log: `serving_budget_configured` `serving_budget_usd=1`. No generation id. No live key. |

The API process was stopped after the check. The temporary directory was not copied into the repo.

## Demo material

- `docs/DEMO_PRESENTATION_SCRIPT.md` follows `docs/DEMO_GUIDE.md` for about six minutes.
- `docs/DEMO_SCREENSHOT_PLAN.md` lists real frames and the state each one requires. No image was generated.
- `docs/SYSTEM_ARCHITECTURE.md` was read as a Phase 1 design note. The script tells the presenter to use the README and `docs/diagrams/` when the design note disagrees, including the OCR flowchart.
- `docs/ENGINEERING_CASE_STUDY.md` and `docs/RESEARCH_CASE_STUDY.md` supply the decision sentences and the published numbers. Those numbers are not remeasured here.

## Limitations kept in the script

- SQLite is single-machine.
- No production model winner has been selected.
- OCR remains incomplete. Low-text jobs stop at `needs_ocr`.
- Semantic support verification is not implemented.
- No public production deployment.
- Encryption at rest is unverified, and the operating-system backup schedule is not installed by the application.

## Next actions

1. Decide whether the private GitHub page is what the audience should see. This phase does not change visibility.
2. Write the one-page synthetic PDF. Do not use a CUAD file.
3. Export `CONTRACTIQ_SERVING_BUDGET_USD=1`, create a demo API key off camera, start the API with `umask 077`, and run `python -m contractiq.ops.permissions prepare` before the worker.
4. If the provider account cannot spend, skip the live extraction and show the README table.
5. Capture the screenshots in `docs/DEMO_SCREENSHOT_PLAN.md` from that run.
6. These three documents are untracked. They are not part of commit `b707f6ae`. Commit them only under a separate instruction.

## Tests

The suite was not re-run. The preflight imported the installed stack and exercised health, readiness, and a worker pass with an empty queue. No application file changed.
