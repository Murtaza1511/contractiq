# Phase 12.10 license cleanup

Date: 13 December 2026. Documentation only. Nothing was staged, committed, pushed, published, or deployed. Historical experiment files, prompts, schema, and evaluation logic were not modified.

## Current license statement

MIT was already selected in Phase 12.9. Copyright holder: Murtaza Tinwala. Year: 2026. This phase did not change that decision.

`README.md` and `docs/LICENSE_DECISION.md` already stated the completed decision, so this phase did not edit them again. Both still say:

- ContractIQ source code is MIT.
- The text is the root `LICENSE` file.
- CUAD is CC BY 4.0 and is not covered by MIT.
- Third-party dependencies keep their own licenses.
- Users must comply with those terms separately.

`docs/LICENSE_DECISION.md` still records why MIT was chosen and why Apache-2.0 was not.

## Files modified in this phase

Current-state wording:

| File | Change |
| --- | --- |
| `docs/DEMO_GUIDE.md` | The limits line now says source code is MIT and that CUAD and dependencies keep their own licenses. |
| `docs/LINKEDIN_PROJECT_LAUNCH.md` | The editing note now points at the root `LICENSE` file and the same dataset and dependency distinction. |

Dated follow-up notes. The original sentences were left in place:

| File | Note |
| --- | --- |
| `docs/PHASE_12_PORTFOLIO_AUDIT.md` | After the audit's "no project LICENSE file" sentence. |
| `docs/PHASE_12_5_RELEASE_AUDIT.md` | After the release-risk bullet that said no `LICENSE` file existed. |
| `docs/PHASE_12_6_RELEASE_PREPARATION.md` | After the remaining-blocker bullet. The opening line still says this phase created no license file, which is the record of Phase 12.6. |
| `docs/PHASE_12_INTEGRITY.md` | After "There is still no LICENSE file." This file was not in the named list, and it made the same current-state claim, so it received the same note. |
| `docs/PHASE_12_7_STAGED_DIFF_REVIEW.md` | After the license section and after the "no license file" blocker. Those sentences still describe the index at review time. |
| `docs/PHASE_12_9_LICENSE_IMPLEMENTATION.md` | After the paragraph that listed documents not edited in Phase 12.9. That paragraph remains the Phase 12.9 record. |

`docs/PHASE_12_10_LICENSE_CLEANUP.md` is this report. It is not staged.

## Checks

| Check | Result |
| --- | --- |
| `LICENSE` versus standard MIT text | Match. Copyright line is `Copyright (c) 2026 Murtaza Tinwala`. |
| `pyproject.toml` `license` | `MIT` |
| Full test suite | 223 passed, 1 Starlette `TestClient` warning, 5.43s |
| Prompt SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113` | Match |
| Schema | `1.0.0` |
| Evaluator | `v2.1` |
| Historical hashes | 41/41 |
| Sealed `test.json` and `CUADv1.json` | Both match |
| Index tree | `e4f2ff3c1393dc73b69d7f31432c60867b0a8a17` |
| Staged files | 220 added, 32,579 insertions |

A search of the Markdown docs still finds the original "no license file" sentences inside the phase reports. Each of those sentences now has a 13 December 2026 follow-up, except the Phase 12.6 opening line, which records what that phase itself did, and the Phase 12.9 sentences that describe the staged index bytes and the absence of per-file license headers. Those two Phase 12.9 statements are still accurate.

## Git

The index was not changed. No `git add`.

Working tree after this phase:

- `AM` for `README.md`, `pyproject.toml`, and `docs/LICENSE_DECISION.md` from Phase 12.9.
- `AM` for `docs/DEMO_GUIDE.md`, `docs/LINKEDIN_PROJECT_LAUNCH.md`, `docs/PHASE_12_PORTFOLIO_AUDIT.md`, `docs/PHASE_12_5_RELEASE_AUDIT.md`, `docs/PHASE_12_6_RELEASE_PREPARATION.md`, and `docs/PHASE_12_INTEGRITY.md`.
- Untracked: `LICENSE`, `docs/PHASE_12_7_STAGED_DIFF_REVIEW.md`, `docs/PHASE_12_9_LICENSE_IMPLEMENTATION.md`, and this report.
- The other staged paths remain `A`.
