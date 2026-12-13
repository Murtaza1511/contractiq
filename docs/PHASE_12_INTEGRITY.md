# Phase 12 integrity

Date: 13 December 2026. No model API call was made. No file under `experiments/`, `prompts/extraction/`, or `data/` was edited.

## Suite

`.venv/bin/pytest -o addopts= --tb=line -q`: `223 passed, 1 warning` in 5.64s. The warning is Starlette's deprecation notice for `httpx` and `TestClient`.

## Frozen configuration

| Check | Result |
| --- | --- |
| Prompt v001 SHA-1 | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | `1.0.0` |
| Evaluator | `v2.1` |
| Historical Phase 6B hashes | 41 of 41 match `historical_sha1_after` |
| Sealed `test.json` | SHA-256 matches `data/manifests/dev_split.json` |
| Sealed `CUADv1.json` | SHA-256 matches the same manifest |

The sealed files were hashed, not scored.

## Documentation checks

- Markdown links in `README.md` and `docs/**/*.md` resolve to a file or an http(s) URL. Broken relative links found: 0.
- Eight diagrams under `docs/diagrams/` start with `flowchart` or `stateDiagram-v2`.
- New portfolio pages contain no `gen-` generation id and no `sk-or-v1` key.

## Publication residual

The four operational reports now use placeholder generation ids. Unsanitized copies and the placeholder map sit outside this repository. `experiments/` still contains the original provider generation ids inside request and report files. Those research artifacts were not edited.

There is still no `LICENSE` file.

Follow-up, 13 December 2026: MIT was subsequently selected and implemented in Phase 12.9. See the root `LICENSE` file.

## Code

Application behavior was not changed. One stale sentence in `docs/API_REFERENCE.md` was corrected: the worker requires an explicit `CONTRACTIQ_SERVING_BUDGET_USD` and does not fall back to the research caps. Phase 1 design notes gained a status line pointing at the later documents.
