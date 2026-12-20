# GitHub portfolio readiness

## S11.2.1 media polish

20 December 2026. Small correction only. Not staged, committed, pushed, or uploaded.

- Replaced `docs/assets/contractiq-video-poster.png`. The previous poster was a 01:40 frame from the final master and still showed the capture cursor. The new 1920×1080 still is composed from the cursor-free results overview screenshot (`docs/assets/screenshots/04-results-overview.png`) on `#1b2826`, with the existing title stack. The seven workspace screenshots were not modified. The final MP4 was not modified.
- README product-walkthrough section no longer wraps the poster in a `#product-walkthrough` link. Copy states the video will be hosted soon and that there is no public URL yet.

---

## S11.2 implementation status

Phase S11.2. 20 December 2026. The README first screen and published assets are in the working tree. This phase did not stage, commit, push, change visibility, or upload the video.

| S11.1 item | Status |
| --- | --- |
| Banner 1600×500 | Done. `docs/assets/contractiq-banner.svg` source and `docs/assets/contractiq-banner.png` raster |
| Video poster 16:9 | Superseded by S11.2.1. Now a cursor-free results-overview still, not a master frame |
| Seven cursor-free screenshots | Done. Isolated offline showcase; empty workspace from a temporary `data/readme-empty` on 8767; remaining shots from `data/video-studio` on 8766 without reset |
| CI badge | Done. `https://github.com/Murtaza1511/contractiq/actions/workflows/ci.yml/badge.svg` |
| Quick start moved up | Done |
| Hosted CI sentence | Done. 485 passed, 9 skipped, 7 deselected, 1 warning. Deselects and skips explained |
| Frozen evaluation caveats | Preserved |
| Video binary | Still gitignored. README states the video will be hosted soon; no dead link |
| `data/showcase-demo` and `data/video-studio` | Not reset. Port 8765 left running |

Empty workspace could not be taken from video-studio because that directory already holds the sample. A separate empty data directory was started and stopped instead of resetting either existing showcase tree.

The S11.1 audit below is unchanged except as this status section records.

---

Phase S11.1. 20 December 2026. Audit only. This note does not rewrite `README.md`, change application source, stage, commit, push, alter visibility, or upload the video.

The product video at `video/output/contractiq-final-master.mp4` passed S10.6 technical and visual QA. It remains gitignored.

## Inspection snapshot

| Item | Value |
| --- | --- |
| Branch | `main` tracking `origin/main` |
| HEAD | `a5f4e97556491bb31a25988f8a5988a7c1a52a5d` |
| Latest commit | `fix: make hosted CI reproducible without local research artifacts` |
| Commits on `main` | 3 |
| Remote | `https://github.com/Murtaza1511/contractiq.git` |
| Visibility | **Private.** Not changed |
| Tracked files | 429 |
| Uncommitted (not ignored) | `.gitignore`, `docs/README.md`, `docs/SHOWCASE_ROADMAP.md`, four recording docs, `scripts/prepare_recording.py`, `video/` source |
| Hosted CI | Run `50590497252` on HEAD: success. 485 passed, 9 skipped, 7 deselected |
| README | 346 lines, 21 KB, no badges, no images |
| `docs/assets/` | Absent |
| Video binaries | ~8.2 MB final master, ~4.2 MB silent master, eight WebMs, 2880×1800 stills. All under `video/output/`, gitignored |
| `video/` + `video/tmp/` on disk | ~121 MB. Must not enter Git |

`.gitignore` already excludes `video/output/**` and `video/tmp/**` except `.gitkeep`. `git check-ignore` confirms the final master, scene WebMs, QA report, and tmp frames are ignored.

---

## 1. Current README strengths

The working-tree README is already an engineering document, not a landing-page mock. That is the right bias for this project.

**First screen (title through the architecture link) already answers the five recruiter questions in prose:**

- **What:** extract a frozen set of 13 contract fields from a PDF and check every quote against parsed text.
- **Why:** a fluent JSON answer is not evidence; PDF text and citations drift.
- **What is technically interesting:** page-aware parsing, versioned prompt and schema, quote verification separate from fluency, sealed evaluation, crash-aware serving.
- **How to run:** three commands, `http://127.0.0.1:8765/`, **Try a sample agreement**, no API key for the default offline path.
- **Where the depth lives:** `docs/ARCHITECTURE_OVERVIEW.md` and `docs/README.md` on line 11.

**Accuracy is unusually careful for a portfolio README.** It preserves the facts this phase must not dilute:

- 13 active fields
- Python, FastAPI, Pydantic, pypdfium2 5.15.2
- Provider port, OpenRouter live adapter, offline showcase fixture
- Deterministic `verify_quote` plus lexical support
- `semantic_support` stays `not_evaluated`
- OCR is a `needs_ocr` stop, not an extraction stage
- Frozen 82-contract development experiment; no model winner
- Official CUAD test split sealed and unscored
- Offline showcase is simulated demonstration output

**Other strengths that should survive S11.2:**

- Local demo is the default path. Live OpenRouter is clearly optional and budgeted.
- Two mermaid diagrams describe the implemented local path, not a fantasy AWS topology. The second diagram separates serving from the research scorer.
- Evaluation tables keep v1 vs v2.1, pilot vs 82-contract, and cost vs quality distinct.
- Limits and later work names what is implemented, experimental, and absent.
- Negative results (Party v002, Date v003, glyph recovery) stay in the tree.
- MIT license and CUAD CC BY 4.0 are stated without mixing them.
- Frozen-configuration table at the end is interview-useful.

Do not flatten this README into a generic “AI SaaS” page. The job is to add a visual first screen and shorten the climb, not to replace the engineering voice.

---

## 2. Gaps and recommendations

### First-screen gaps

A GitHub visitor on a laptop sees roughly the title, three paragraphs, two doc links, and the start of **Stack**. They do not see the product. They do not see a video. They do not see CI. The Screenshots section currently says the repository has no screenshot files and lists paths that do not exist.

| Gap | Why it matters | Recommendation |
| --- | --- | --- |
| No banner / social preview | GitHub, Slack, and LinkedIn unfurl as a text blob | Add `docs/assets/banner.png` from the opening card (`#1b2826`, ContractIQ, evidence line). 1280×640 for `og:image` / repo social preview |
| No video on the first screen | The 2:40 master is the strongest proof of the workspace | Poster image linking to a **hosted** video. Do not commit the MP4 |
| No application screenshots | Recruiters scan UI in two seconds | Five published PNGs under `docs/assets/screenshots/` (see §4) |
| No CI badge | Hosted CI already passes on `main` | Shields badge for `CI` on `main` only after the README commit sits on the same HEAD |
| 346-line wall | Applied engineers will read it; recruiters will not | Keep the voice. Move long F1 decimals, cost tables, and the layout tree below a short visual demo |
| Stale test sentence | README cites `455 passed, 44 skipped`. Hosted CI on HEAD is `485 passed, 9 skipped, 7 deselected` | Update the README figure to the hosted run and keep the “passing tests do not make it production-ready” caveat |
| Screenshot list asks for a filled workspace | Capture scene 1 is the **empty** workspace. No still shows the sample listed on the dashboard | Publish the empty workspace honestly, or recapture one clean “recent contracts” frame after a completed job. Do not crop a letterboxed video frame that still has the film caption |
| Capture cursor baked into stills | `02_upload_page.png` and `08_run_details.png` show the synthetic cursor on **Use sample agreement** and **ACTUAL MODEL** | S11.2 must export **cursor-free** screenshots. The evidence shot may keep a pointer on the lexical chip if it is the only overlay |
| `docs/diagrams/serving_architecture.mmd` is the wrong hero | That source is Caddy, uid 10001, and loopback TLS | Keep the README mermaid that is already there (browser → gateway → FastAPI → worker → pypdfium2 → provider → schema → quotes). Do not paste the Docker serving diagram as the portfolio hero |
| No lightweight motion in-repo | A GIF would autoplay on GitHub | Skip a 1080p GIF. A 5 s 800 px GIF of Notice Period would still be 1–4 MB and would compete with the hosted video. Use a static poster |

### What the README does **not** need

- A second architecture rewrite. The two mermaid charts are accurate.
- A “winning model” callout. Luna and Terra are a near tie; leave them that way.
- Stock neural-network art.
- The 8.2 MB master inside `docs/` or `README.md`.
- Live OpenRouter as the default quick start.

### Documentation index

`docs/README.md` is a strong map: architecture, evidence, evaluation, local setup, ADRs, security. It already links the video script and recording checklist (those files are still untracked). S11.2 should add this audit to the index. It should not promote 77 `PHASE_*.md` diaries onto the README.

`docs/PROJECT_OVERVIEW.md`, `ARCHITECTURE_OVERVIEW.md`, and `EVALUATION_METHODOLOGY.md` are the correct depth pages. Point at them; do not duplicate their tables on the first screen.

---

## 3. Recommended README structure

Keep every frozen fact. Change order and add media. Proposed outline for S11.2:

1. **Title and one-line subtitle** (keep).
2. **Banner** (`docs/assets/banner.png`).
3. **Video poster** — `docs/assets/video-poster.png` linking to the hosted 2:40 master. Alt text: “ContractIQ local workspace, 2 minutes 40 seconds, offline demonstration.” Caption: offline showcase, fictional sample, not live inference, not legal advice.
4. **Three-paragraph pitch** (keep, lightly tightened). End the third paragraph with the existing “not a hosted product / not legal advice” line.
5. **Quick start** — move the current **Local demo** block here, before Stack, so a hiring manager can run it without scrolling through F1.
6. **What you will see** — five screenshots in a 2+2+1 or vertical stack, each with one factual caption (empty workspace, add contract, thirteen fields, Notice Period lexical miss, demo run details).
7. **Stack** — keep the running-system list. One line for lockfile location.
8. **How the serving path works** — keep the nine-step walkthrough and the first mermaid. Drop the second, larger mermaid from the README or collapse it into a link to `ARCHITECTURE_OVERVIEW.md` so GitHub’s first paint stays light.
9. **Key engineering capabilities** — keep. This is the applied-AI section.
10. **Evaluation, with caveats** — keep the 82-contract table. Round display to four decimals in the README (`0.6969` / `0.6966`) and point to `EVALUATION_METHODOLOGY.md` for the stored full-precision values. Keep: not a test-set score, not a significance test, not a model winner, pilot is a different sample, unique grounding is not semantic support.
11. **Evidence verification** — keep the four-fact table and the Lumen Harbor Renewal Term / Notice Period examples. Those two examples are the product thesis.
12. **Engineering decisions** — keep, slightly shorter. Parser, OCR stop, provider port, sealed test, semantic not claimed.
13. **Limits and later work** — keep the three lists. Update the test-count sentence to hosted CI.
14. **Docs table, layout, license, frozen configuration** — keep at the bottom.

CI badge belongs under the title once the README commit is on `main` and the workflow file is already tracked (it is).

Do not add a “Features” emoji grid. Do not add a live-demo URL. The demo is loopback.

---

## 4. Recommended screenshots

Source captures already exist at `video/output/scenes/*.png` (2880×1800, Playwright, device scale 2). They are gitignored. S11.2 should **derive** published assets from clean captures, then commit only the derived files under `docs/assets/`.

Downscale to 1440×900 (1× CSS pixels) or 1600 px wide JPEG/PNG. Target ≤ 250 KB each. sRGB. No film letterbox, no kicker, no “Local workspace” caption bar, no `#1b2826` 1920 pad.

| Publish as | Source | Must show | Do not show |
| --- | --- | --- | --- |
| `docs/assets/screenshots/workspace.png` | Recapture empty workspace **without** the synthetic cursor, or crop `01_empty_workspace.png` after removing the cursor | Left rail, empty recent-contracts state, **Try a sample agreement** | Capture cursor on **Add a contract**; video letterbox |
| `docs/assets/screenshots/upload-contract.png` | `02_upload_page.png` without cursor | Drop zone, **Use sample agreement**, fictional-sample path | Cursor covering the sample button |
| `docs/assets/screenshots/review-fields.png` | `05_results_overview.png` | Thirteen-field review, parties/dates, **Needs a closer look** | Provider generation ids; live key; CUAD filenames |
| `docs/assets/screenshots/review-evidence.png` | `06_notice_period.png` | `sixty (60) days`, value-not-in-quote, **Semantic support not evaluated**, License Grant Not found in the same frame if it fits | Zoom that crops the limitation chips |
| `docs/assets/screenshots/run-details.png` | Recapture `08_run_details.png` **without** the cursor on **ACTUAL MODEL** | Demo run, `offline-demo`, `contractiq-offline-demo`, `pypdfium2 5.15.2`, schema `1.0.0` | Emphasis on `~openai/gpt-luna-latest` as if it were a live call |

Optional sixth still, not on the first screen: License Grant expanded (`07_license_grant.png`) for `docs/EVIDENCE_VERIFICATION.md`.

**Do not publish**

- `04_extraction_lifecycle.png` as a hero (it is the “Waiting to start” hold).
- Contact sheets, waveforms, QA frames.
- Any frame that includes `.env`, Terminal, Finder, or `data/` paths.
- A workspace filled with CUAD contracts.

**Architecture visual**

Use the existing README mermaid (local serving path). Optionally export `docs/diagrams/extraction_pipeline.mmd` as a PNG for people who view the README in environments that do not render mermaid. Do not invent a new diagram. Do not use `serving_architecture.mmd` (Compose/TLS) as the portfolio graphic.

**Banner and video poster**

- Banner: opening-card composition already in `video/graphics/cards.py` (`ContractIQ` / Evidence-Grounded Contract Intelligence / Local workspace · Fictional sample · Offline demonstration).
- Poster: results overview or Notice Period, 1920×1080, with a simple play affordance that does not cover the quote. Prefer Notice Period: that frame is the differentiator.

---

## 5. Video hosting recommendation

| Option | Size / cost | README behaviour | Verdict |
| --- | --- | --- | --- |
| Commit `contractiq-final-master.mp4` (8.2 MB) | Under GitHub’s 100 MB file cap; clone tax forever; LFS not in use | GitHub Markdown does not play MP4 | **Do not commit** |
| Commit silent master + eight WebMs (~7 MB more) | Same problem, plus studio leftovers | None | **Do not commit** |
| GitHub Release asset | Same bytes, not in clone | Link only | Acceptable backup |
| YouTube **unlisted** (or Vimeo) | Zero clone cost; recruiters already have a player | Thumbnail in README → link. No iframe (GitHub strips it) | **Preferred** |
| In-repo GIF | 1–4 MB for a short 800 px loop | Autoplays, looks dated, duplicates the hosted video | **Skip** |

**S11.2 should not upload.** This audit only records the plan:

1. Keep `video/output/**` gitignored.
2. In S11.2, add `docs/assets/video-poster.png` and a README link whose href is a placeholder (`#video` or a `TODO` comment in the S11.2 PR description) until the operator uploads the unlisted video.
3. Caption every video mention: 2:40, 1080p30, original music bed *Evidence Line*, no narration, offline demonstration, fictional Lumen Harbor sample, not a live model benchmark, not legal advice.
4. Host the **final** master only (`contractiq-final-master.mp4`). Do not publish the silent master, scene WebMs, or QA frames.
5. If a GitHub Release is used later, attach that one MP4 to a `portfolio-video` release. Still do not put it on `main`.

Repository-size implication if someone force-adds the studio tree: `video/` is 121 MB on disk. GitHub warns at 50 MB per file and rejects at 100 MB. The master is safe as a file but wrong as a clone payload. `video/tmp/` is capture debris.

---

## 6. Security and licensing considerations

### Git hygiene (this tree)

| Path | Status | Public-commit risk |
| --- | --- | --- |
| `.env` | Ignored, mode `0600`, live provider key present | Must stay ignored. Do not screenshot it |
| `docker/staging.env`, `docker/staging.worker.env` | Ignored, mode `0600` | Must stay ignored |
| `data/showcase-demo/`, `data/video-studio/` | Ignored | Local keys and SQLite. Never add |
| `data/raw/` CUAD including `test.json` | Ignored | Sealed test split. Never add |
| `experiments/` | Ignored | May contain generation ids |
| `*.pdf` except `demo/fixtures/lumen_harbor_services_agreement.pdf` | Ignored | Correct |
| `video/output/**`, `video/tmp/**` | Ignored | Correct |
| `demo/fixtures/lumen_harbor_services_agreement.pdf` | Un-ignored; already in the committed tree from the S8 release | Fictional sample. Keep |
| `video/__pycache__/` | Covered by global `__pycache__/` ignore | Do not force-add |

S7 gitleaks on history and the public-candidate tree found no leaks. Dummy `sk-or-v1-…` fixtures remain allowlisted. This phase did not rescan and did not print secrets.

Uncommitted work that **should** enter a later private commit (not this phase): `video/` source (pipeline, cards, mix, `LICENSE.md` for the original cue), recording docs, this audit, derived `docs/assets/*`. Uncommitted work that **must not** enter Git: anything under `video/output/` or `video/tmp/`.

### Licensing to state on the README (already mostly present)

- Source: MIT (`LICENSE`).
- CUAD: CC BY 4.0; dataset license is not a code license; do not redistribute raw CUAD.
- Sample PDF: fictional, written for demonstration.
- Video music: original synthesis *Evidence Line*; record is `video/audio/LICENSE.md`. No stock-music obligation.
- Output is not legal advice.

### Visibility

The GitHub repository is private. S11.2 must not change visibility. A recruiter-facing README can be prepared while the remote stays private.

### History

Do not rewrite history. HEAD is a clean 3-commit `main`. S8.2 hosted CI is green. Future asset commits are additive.

---

## 7. Proposed exact changes for S11.2

S11.2 is a documentation-and-assets pass. No application behaviour change. No remux of the master. No commit until that phase is asked to commit.

### A. Create published media (derived, committed)

1. Add `docs/assets/README.md` stating: assets are local-showcase captures of the fictional sample; no live keys; no CUAD.
2. Render `docs/assets/banner.png` from `video/graphics/cards.py` opening composition, 1280×640.
3. Recapture or export **cursor-free** screenshots into:
   - `docs/assets/screenshots/workspace.png`
   - `docs/assets/screenshots/upload-contract.png`
   - `docs/assets/screenshots/review-fields.png`
   - `docs/assets/screenshots/review-evidence.png`
   - `docs/assets/screenshots/run-details.png`
4. Export `docs/assets/video-poster.png` (Notice Period or results, 1920×1080).
5. Do not copy `video/output/scenes/*.png` verbatim if they include the capture cursor.
6. Do not add MP4, WebM, GIF, contact sheets, or `video/tmp/`.

### B. Rewrite README.md (structure only; keep claims)

1. Insert banner immediately under the H1.
2. Insert video poster + caption after the three-paragraph pitch (or immediately after the banner if the pitch stays above). Href remains a placeholder until the operator hosts the file.
3. Move **Local demo** above **Stack**.
4. Replace the placeholder Screenshots table with the five images and one-line factual captions.
5. Keep 13 fields, provider port, quote verification, semantic `not_evaluated`, OCR not in production, 82-contract development experiment, sealed CUAD test, offline demo ≠ live inference.
6. Display 82-contract micro-F1 as `0.6969` (Luna) and `0.6966` (Terra) with a sentence that full-precision stored values live in `docs/EVALUATION_METHODOLOGY.md`.
7. Replace the test-count sentence with hosted CI: run `50590497252` on `a5f4e97`, **485 passed, 9 skipped, 7 deselected, 0 failed**. Keep “passing tests do not make the system production-ready.”
8. Add a CI badge pointing at `.github/workflows/ci.yml` on `main`.
9. Optionally drop the second mermaid from the README and link `docs/ARCHITECTURE_OVERVIEW.md` instead.
10. Do not add a public live URL. Do not add “production-ready.” Do not name a winning model.

### C. Index and video source

1. Add this file to `docs/README.md` under a short “Portfolio presentation” row.
2. Track `video/` **source** (`pipeline.py`, `assemble.py`, `mix.py`, `capture/`, `graphics/`, `audio/compose.py`, `audio/LICENSE.md`, `requirements-video.txt`, `README.md`) so the capture pipeline is part of the engineering record.
3. Leave `video/output/` and `video/tmp/` ignored. Confirm `.gitkeep` files remain.

### D. Out of scope for S11.2

- Uploading to YouTube or GitHub Releases (operator step after README poster exists).
- Changing repository visibility.
- Archiving 77 phase diaries (link rewrite is a later cleanup, not a README blocker).
- Rotating the local OpenRouter key.
- Re-recording the master to fix the extraction “Waiting to start” hold.
- Git LFS.

### E. Acceptance checks for S11.2

- `README.md` renders locally with images resolving.
- `git check-ignore -v video/output/contractiq-final-master.mp4` still matches.
- `git grep` on the README still contains: `13`, `not_evaluated`, `needs_ocr` or “does not run an OCR engine”, `82-contract`, `sealed`, `offline`.
- No screenshot contains an API key, a home-directory path, or a CUAD filename.
- `docs/GITHUB_PORTFOLIO_READINESS.md` remains the audit; S11.2 may add a short “implemented” note rather than rewriting this file.

---

## Verdict

The README is already a strong AI-engineering artifact. It is a weak GitHub **first screen** because it has no product picture and no video. The missing work is media and order, not a new story.

**Ready for an S11.2 README and asset pass. Not ready to go public.** Visibility stays private. The 8.2 MB master stays out of Git. Host it, then link it.

This phase stops here.
