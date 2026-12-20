# Demo screenshot plan

Status: historical. This plan captures the earlier API demo. The current screenshot list is in the repository README. The current local workspace is [SHOWCASE_DEMO_WALKTHROUGH.md](SHOWCASE_DEMO_WALKTHROUGH.md).

Capture these from the running application, the GitHub repository, or a research report that is already in the tree. Do not draw stand-in screens. Do not generate an image and label it as the product. Do not photograph a CUAD contract, a client contract, an API key, or a provider generation id.

Crop the shell prompt if it shows a home directory. Crop `X-API-Key` and the key printed by `create-key`.

No PNG, SVG, or screenshot file is in the repository today. This list is the capture plan. It does not create the images.

## 1. GitHub repository landing page

**Capture.** The repository home: name, the MIT license badge GitHub shows, the README title, and the first paragraph that says this is not a production system.

**Required state.** The default branch is `main` at commit `b707f6ae00eb6b3ff48134d22c1aef422af45126`. The repository is private. A screenshot of this page is visible only to someone who can open that private repo. Do not change visibility to take the picture.

## 2. README architecture diagram

**Capture.** The Mermaid flowchart in `README.md`: PDF to API to blobs and jobs, worker to pypdfium2 to the provider, and the dashed line from stored results to evaluator v2.1.

**Required state.** GitHub's rendered README, which loads that diagram through its Mermaid renderer. The raw source is also in the file. Do not redraw it. The gold-label box is research scoring, not a serving input.

## 3. API health and readiness

**Capture.** Two responses, unauthenticated:

- `GET /health` → `{"status":"ok"}`
- `GET /ready` → `{"status":"ready"}`

**Required state.** The API process is running against a serving directory this user owns. `/ready` returns 200 only when the serving database answers and the blob directory is a real directory. These routes do not call a model and do not return queue or budget detail.

## 4. PDF ingestion

**Capture.** `POST /api/v1/documents` for a one-page PDF you wrote: HTTP `201`, a document id, `duplicate: false`. Then the same bytes again: HTTP `200`, the same document id, `duplicate: true`.

**Required state.** A synthetic text-layer PDF, an `X-API-Key` for that tenant, and the API on loopback. The key is cropped. The file is not a CUAD download and not a confidential contract.

## 5. Extraction result JSON

**Capture.** `POST /api/v1/documents/{id}/extractions` showing `202` and `queued`, then `GET /api/v1/extractions/{id}` showing `completed` and one field's `state` and `value`.

**Required state.** The worker is running with `CONTRACTIQ_SERVING_BUDGET_USD` set to a positive decimal, and a provider key that can complete one small request. The model field in the request is `~openai/gpt-luna-latest`. If the account cannot spend, do not fake this frame. Skip it and use the research table in item 8.

## 6. Evidence spans

**Capture.** One evidence object from that completed result: the quote, whether it was found once, and `semantic_support` equal to `not_evaluated`.

**Required state.** The same completed toy-PDF job. The quote text on screen is from the PDF you wrote. A unique match is the thing to point at, together with the sentence that a unique quote does not prove the value.

## 7. Job status and budget information

**Capture.** The worker log line `serving_budget_configured` with `serving_budget_usd=1`, plus a status payload of `queued` or `completed`. If you intentionally show recovery, the status is `outcome_unknown` and you stop there.

**Required state.** The log contains a job id and a stage. It does not contain the provider key, PDF bytes, or a generation id. The `1` is the serving cap for this process. It is not the research `$15` cap, and it is not a measured provider bill unless a completed job's ledger line is also on screen.

## 8. Evaluation results

**Capture.** The 82-contract table in `README.md`: Luna v2.1 micro-F1 `0.696875`, Terra v2.1 micro-F1 `0.6965572457966372`, with the v1 rows still visible.

**Required state.** The README on `main`. This table is the published development-set result. It is not a screenshot of the toy PDF, and it is not an official test-set score. Do not add the 10-contract pilot to the same picture.

## What not to capture

- `.env`, `docker/staging.env`, or `docker/staging.worker.env`
- A CUAD PDF or any page of someone else's contract
- A provider generation id
- `docs/SYSTEM_ARCHITECTURE.md` presented as the current serving design. It is a Phase 1 note. The current pictures are the README diagram and `docs/diagrams/`.
- A chart drawn for the talk. `docs/VISUAL_ASSET_CHECKLIST.md` says no chart file was generated, because a picture would round the published decimals.
