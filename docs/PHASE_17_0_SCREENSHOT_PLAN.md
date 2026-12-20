# Phase 17.0 — Screenshot plan

Status: historical. These frames belong to the earlier external demo. The current screenshot list is in the repository README.

Six frames from the running demo. Capture them after the preflight reads. Do not submit an extraction to make a frame. Crop API keys and the generation id before saving any image.

| # | Frame | What it shows | How to capture | Verified before the shot |
| --- | --- | --- | --- | --- |
| 1 | Health and readiness | `GET /health` is `{"status":"ok"}` and `GET /ready` is `{"status":"ready"}` | Two curls against `127.0.0.1:8000` | Both returned 200 |
| 2 | Serving path | API stores the document and the job; the worker parses, calls the provider, and checks quotes | `docs/diagrams/serving_architecture.mmd` rendered beside `docs/diagrams/extraction_pipeline.mmd` | Files are in the repo. This frame is a diagram, not a live call |
| 3 | Stored document | `200`, filename `demo-agreement.pdf`, 1710 bytes | `GET /api/v1/documents/b62a242c932109ffe47a368baa357b3d227a0992d224b60f510058b31d9a694f` with the owning key | `200` and those two fields. The file bytes match the stored document |
| 4 | Completed job | `status` `completed`, requested model `~openai/gpt-luna-latest` | `GET /api/v1/extractions/2554a8eb8dc348b197eb6074ba329456` | `200`, no error code |
| 5 | Evidence labels | One field object with `existence`, `lexical_support`, and `semantic_support`, plus the issue count | Result URL for the same extraction. Hide `generation_id`, `value`, and `quote` | 13 fields, 12 evidence rows, 2 `value_not_in_evidence` issues, every `semantic_support` is `not_evaluated` |
| 6 | Tenant isolation | Owning key `200` beside the other demo key `404` on the same status URL | Two curls. Do not include the header values | `.demo-a.key` is 200. `.demo-b.key` is 404 |

## Narration tied to the frames

Use the script in `docs/PHASE_17_0_DEMO_SCRIPT.md`. The spoken track has seven beats. The frames above cover the implementation. The evaluation numbers are a README table, not a seventh product screenshot.

1. Problem: a fluent answer can cite a sentence the file does not contain.
2. Architecture: frame 2.
3. Workflow: frames 3 and 4. Say the `POST` that queues a job is not sent in this recording.
4. Evidence: frame 5. Exact quote existence is not the same as a correct value. `semantic_support` stays `not_evaluated`.
5. Evaluation: README v2.1 micro-F1, Luna `0.696875` and Terra `0.6965572457966372`, development split only.
6. Safeguards: frame 1, plus the held `outcome_unknown` state and the serving budget being separate from the research cap.
7. Limits: single host, SQLite, no OCR, official test set sealed, this demo job is not the benchmark.

## Do not capture

- `.env`, `cutover.env`, or either demo key file.
- `generation_id`, field values, or quote text.
- A new `POST /extractions`. That would make the worker call the provider.
- The LaunchAgent. It is not loaded, and its plist points at `contractiq/data`, not this demo directory.
