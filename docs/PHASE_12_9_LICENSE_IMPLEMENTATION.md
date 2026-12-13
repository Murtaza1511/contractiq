# Phase 12.9 license implementation

Date: 13 December 2026. Licensing only. No commit, push, remote, publish, or deployment. The approved index was not changed. Historical experiment files, prompts, schema, and evaluation logic were not modified.

## 1. License selected

MIT.

The root `LICENSE` file is the standard MIT text. The only substitution is the copyright line. A byte comparison against that standard text matched.

## 2. Copyright holder and year

Copyright holder: Murtaza Tinwala. Year: 2026.

Notice: `Copyright (c) 2026 Murtaza Tinwala`.

## 3. Files created or modified

Working tree only:

| Path | Change |
| --- | --- |
| `LICENSE` | Created. Untracked. |
| `pyproject.toml` | SPDX license field added. Unstaged. |
| `README.md` | License section updated. Unstaged. |
| `docs/LICENSE_DECISION.md` | Decision recorded. Unstaged. |
| `docs/PHASE_12_9_LICENSE_IMPLEMENTATION.md` | This report. Untracked. |

No license headers were added to Python or other source files. The project has no header policy. The root `LICENSE` file and the metadata are the license record for this change.

`README.md`, `pyproject.toml`, and `docs/LICENSE_DECISION.md` were already in the approved 220-file index. Their index blobs were left as they were. Git therefore shows those three paths as `AM`: the staged copy is the pre-license text, and the license edit is only in the working tree.

## 4. Exact metadata change

In `pyproject.toml`, under `[project]`, immediately after `readme`:

```toml
license = "MIT"
```

Name, version `0.1.0`, description, Python requirement, dependencies, optional dependencies, and the build-system table were not changed.

An isolated wheel build with the project virtualenv produced `contractiq-0.1.0-py3-none-any.whl`. Wheel metadata:

- `Metadata-Version: 2.4`
- `License-Expression: MIT`
- `License-File: LICENSE`

## 5. Dataset and dependency licensing

The MIT license covers ContractIQ source code. It does not cover CUAD, downloaded contracts, or third-party dependencies.

CUAD v1 remains CC BY 4.0 from The Atticus Project. Dependencies keep the licenses in their own projects. `README.md` and `docs/LICENSE_DECISION.md` both say users must comply with those terms separately.

These earlier documents still describe the pre-decision state and were not edited in this phase: `docs/DEMO_GUIDE.md`, `docs/LINKEDIN_PROJECT_LAUNCH.md`, `docs/PHASE_12_INTEGRITY.md`, `docs/PHASE_12_PORTFOLIO_AUDIT.md`, `docs/PHASE_12_5_RELEASE_AUDIT.md`, `docs/PHASE_12_6_RELEASE_PREPARATION.md`, and the unstaged Phase 12.7 review. The current license statement is the root `LICENSE` file, `README.md`, `pyproject.toml`, and `docs/LICENSE_DECISION.md`.

Follow-up, 13 December 2026: Phase 12.10 updated the current-state wording in the demo guide and the LinkedIn draft, and added dated notes to the earlier reports. The paragraph above remains the Phase 12.9 record.

## 6. Tests and verification

| Check | Result |
| --- | --- |
| Full test suite | 223 passed, 1 Starlette `TestClient` warning, 5.38s |
| Wheel metadata | `License-Expression: MIT` |
| `LICENSE` versus standard MIT text | Match |
| README link to `LICENSE` | Resolves |
| Prompt SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113` | Match |
| Schema | `1.0.0` |
| Evaluator | `v2.1` |
| Historical hashes | 41/41 |
| Sealed `test.json` and `CUADv1.json` | Both match |
| Six experiment request and report files | Unchanged, 6/6 |

## 7. Staged snapshot

Unchanged.

| Check | Before edits | After edits |
| --- | --- | --- |
| Index tree | `e4f2ff3c1393dc73b69d7f31432c60867b0a8a17` | `e4f2ff3c1393dc73b69d7f31432c60867b0a8a17` |
| Staged files | 220 added | 220 added |
| Cached stat | 32,579 insertions | 32,579 insertions |

The staged `README.md` still says the repository has no `LICENSE` file. The staged `pyproject.toml` has no `license` field. The staged `docs/LICENSE_DECISION.md` still says no license has been selected. Those are the approved snapshot bytes. The MIT edits are unstaged.

## 8. Publication

No `git add`, `git commit`, or `git push`. No remote. No deploy.

This report is not staged.
