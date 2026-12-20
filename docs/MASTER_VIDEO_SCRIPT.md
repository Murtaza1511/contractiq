# Master video script

Phase S10.1. 20 December 2026. Production script for a 2-minute-40-second portfolio video. This phase does not record or generate the video.

Companion shot list: [MASTER_VIDEO_SHOT_LIST.md](MASTER_VIDEO_SHOT_LIST.md). Capture setup: [RECORDING_CHECKLIST.md](RECORDING_CHECKLIST.md).

ContractIQ is a local contract-intelligence workspace. The master take uses the offline showcase at `http://127.0.0.1:8765/` and the fictional agreement `demo/fixtures/lumen_harbor_services_agreement.pdf`. The sample run is deterministic demonstration output. It is not a live model benchmark.

## Production facts

| Item | Value |
| --- | --- |
| Runtime | 2:40 |
| Canvas | 1920 × 1080 |
| Frame rate | 30 fps |
| Browser window | 1440 × 900 at 100 percent zoom |
| Recorder | OBS Studio 33.0.3 |
| Application URL | `http://127.0.0.1:8765/` |
| Sample file | `lumen_harbor_services_agreement.pdf` |
| Mode | Offline demonstration |

The left rail stays visible only when the browser is wider than 900 pixels. Do not record the stacked mobile layout.

There is no separate **Start extraction** button on the sample path. **Try a sample agreement** and **Use sample agreement** upload the PDF and start extraction in one action. The progress page then shows **Waiting to start**, **Preparing**, **Reading the contract**, and **Ready to review**.

On the review page, **Notice Period To Terminate Renewal** appears above **License Grant**. Follow that page order.

## Visual system

Use the product palette. Do not add generic AI graphics.

| Role | Treatment |
| --- | --- |
| Dark field | `#1b2826`, the workspace rail |
| Paper field | `#f4f0e8`, the workspace background |
| Ink | `#1c1917` |
| Accent | `#1f4f48` |
| Warning | `#8a3b12` on `#f7eadf` |
| Title face | Palatino or Iowan Old Style, matching the product serif |
| Body face | Avenir Next or Segoe UI, matching the product sans |

Opening and closing cards are still frames with a short fade. No glow, particles, neural-network stock footage, or animated circuit boards.

## Full narration

Read at a measured pace, about 145 words per minute. Leave a short breath after each scene change.

> ContractIQ. Evidence-grounded contract intelligence.
>
> A fluent answer is not evidence. ContractIQ extracts a fixed set of contract fields, then checks every quote against the parsed document.
>
> This is the local workspace. Add an agreement, extract the key terms, and review the clauses behind each finding. The sample is a fictional agreement, written for demonstration. It is not a CUAD contract, and it is not legal advice.
>
> I open Add contract and use the sample agreement. The file is the Lumen Harbor PDF. The API stores those bytes. Extraction starts from the stored document, not from the browser.
>
> The worker reads the file. Status moves from waiting, to preparing, to reading the contract, then to ready to review. The API itself does not call the model.
>
> The review page shows thirteen fields. Parties, effective date, governing law, and expiration sit at the top. March fifteenth, Delaware, March fourteenth, twenty twenty-eight. Each finding keeps the clause that was returned with it.
>
> Notice Period To Terminate Renewal is stored as sixty days. The quote is sixty, in parentheses, days. The quote is in the PDF. The extracted value is not written in that passage. Quote existence and lexical support are different checks. Semantic support is not currently evaluated. A located quote is not proof that the value is correct.
>
> License Grant is not found. The agreement uses the word license, and still grants none. The system reports that absence instead of inventing a grant.
>
> Run details show a demo run. The actual model is the offline demonstration provider. This take is not a live benchmark.
>
> Behind the workspace: PDF ingestion, page-aware parsing, context construction, a model provider, structured validation, evidence verification, and a stored result. Evaluation is a separate program. Published scores come from the frozen eighty-two-contract development experiment, not the sealed official test split.
>
> ContractIQ. Evidence-grounded contract intelligence. A production-oriented portfolio system.

Spoken length: about 320 words. At a measured pace that leaves room for the title cards and the Notice Period hold.

## Scene 1. Opening

**Time:** 0:00–0:12  
**Duration:** 12 seconds  
**Picture:** Full-frame title card on `#1b2826`.

On-screen text, stacked and left-weighted or centered with generous margin:

```text
ContractIQ
Evidence-Grounded Contract Intelligence
```

Optional third line, smaller and muted:

```text
Local workspace  ·  Fictional sample  ·  Offline demonstration
```

**Action:** No application footage yet. Fade in over 12 frames. Hold. Fade out over 12 frames into the workspace.

**Narration:**

> ContractIQ. Evidence-grounded contract intelligence.
>
> A fluent answer is not evidence. ContractIQ extracts a fixed set of contract fields, then checks every quote against the parsed document.

**Do not:** animate a brain, glow the title, or show a model logo.

## Scene 2. Workspace overview

**Time:** 0:12–0:29  
**Duration:** 17 seconds  
**Picture:** Empty workspace. Left rail, **Your contracts**, and the empty-state line **Your workspace is empty. Add a contract to get started.**

**Start state:** Showcase reset, offline, empty `data/showcase-demo`. Browser at `http://127.0.0.1:8765/`.

**Action:**

1. Hold on the full workspace for 3 seconds.
2. Move the cursor slowly to **Try a sample agreement**, then to **Add a contract**.
3. Click **Add a contract**.

**Overlay, lower left, 4 seconds:** `Local workspace`

**Narration:**

> This is the local workspace. Add an agreement, extract the key terms, and review the clauses behind each finding. The sample is a fictional agreement, written for demonstration. It is not a CUAD contract, and it is not legal advice.

## Scene 3. Upload the Lumen Harbor agreement

**Time:** 0:29–0:44  
**Duration:** 15 seconds  
**Picture:** Add contract screen. Heading **Bring a contract into your workspace**. Drop zone **Drop a PDF here**. Sample card **Try a sample agreement** with **Use sample agreement**.

**Action:**

1. Hold on the drop zone for 2 seconds. Do not open the system file picker.
2. Move to **Use sample agreement**.
3. Click once.

The application uploads `lumen_harbor_services_agreement.pdf` and starts extraction. That single click is both the upload and the start of extraction.

**Overlay:** `Fictional sample: Lumen Harbor Software Services Agreement`

**Narration:**

> I open Add contract and use the sample agreement. The file is the Lumen Harbor PDF. The API stores those bytes. Extraction starts from the stored document, not from the browser.

## Scene 4. Extraction lifecycle

**Time:** 0:44–1:00  
**Duration:** 16 seconds  
**Picture:** Progress page. Filename `lumen_harbor_services_agreement.pdf`. Status labels **Waiting to start**, **Preparing**, **Reading the contract**, **Ready to review**.

**Action:**

1. Keep the cursor still.
2. If the page advances immediately, hold on **Ready to review** and **Review findings** rather than inventing a longer wait.
3. The application usually routes to the result page when the job completes. Follow that real navigation. Do not click extra controls to slow it down.

Offline extraction of this sample is fast. If the progress page is visible for less than two seconds, use a 8-to-12-frame dissolve from the upload click to the review page, and keep the lifecycle narration.

**Overlay:** `API stores the PDF  ·  Worker parses and extracts`

**Narration:**

> The worker reads the file. Status moves from waiting, to preparing, to reading the contract, then to ready to review. The API itself does not call the model.

## Scene 5. Thirteen extracted fields

**Time:** 1:00–1:25  
**Duration:** 25 seconds  
**Picture:** Review page. Heading **Your contract is ready to review**. Fact cards: Parties, Effective date, Governing law, Expiration. Then **Extracted terms**.

Actual sample values to keep readable:

- Parties: Northline Analytics LLC; Cedar and Quill Press Inc.
- Effective date: March 15, 2026
- Governing law: Delaware
- Expiration: March 14, 2028

The 13 fields, in product order:

1. Document Name
2. Parties
3. Agreement Date
4. Effective Date
5. Expiration Date
6. Renewal Term
7. Notice Period To Terminate Renewal
8. Governing Law
9. Anti-Assignment
10. Cap On Liability
11. Termination For Convenience
12. License Grant
13. Audit Rights

**Action:**

1. Hold on the four fact cards for 4 seconds.
2. Scroll slowly through **Needs a closer look** without stopping yet.
3. Scroll the field list so at least the first eight field names are readable.
4. Do not open every card.

**Overlay:** `13 extracted fields`

**Narration:**

> The review page shows thirteen fields. Parties, effective date, governing law, and expiration sit at the top. March fifteenth, Delaware, March fourteenth, twenty twenty-eight. Each finding keeps the clause that was returned with it.

## Scene 6. Notice Period evidence and lexical warning

**Time:** 1:25–1:53  
**Duration:** 28 seconds  
**Picture:** **Notice Period To Terminate Renewal** is already expanded when lexical support is `not_supported`.

Keep these lines readable:

- Extracted value: `60 days`
- Evidence quote: `sixty (60) days`
- Pills: `Page 1`, `Quote found`, `Value does not appear in the quote`, `Semantic support not evaluated`
- Sentence: **The quote was found in the document, but the extracted value is not written in that passage.**

**Action:**

1. Scroll until the Notice Period card is fully in frame.
2. Hold for 8 seconds.
3. Move the cursor to the quote, then to the warning pill. Do not click.

**Overlay:** `Quote found  ·  Value not in quote`

**Narration:**

> Notice Period To Terminate Renewal is stored as sixty days. The quote is sixty, in parentheses, days. The quote is in the PDF. The extracted value is not written in that passage. Quote existence and lexical support are different checks. Semantic support is not currently evaluated. A located quote is not proof that the value is correct.

Renewal Term shows the same class of warning. Use Notice Period as the master example. Do not spend a second beat on Renewal Term unless the Notice Period card is cropped.

## Scene 7. License Grant not found

**Time:** 1:53–2:05  
**Duration:** 12 seconds  
**Picture:** **License Grant** row: value **Not found**, summary **No supporting clause returned**.

**Action:**

1. Scroll down to License Grant.
2. Hold for 4 seconds.
3. If the card is closed, click it once to show **No evidence quote was returned for this term.**

**Overlay:** `License Grant  ·  Not found`

**Narration:**

> License Grant is not found. The agreement uses the word license, and still grants none. The system reports that absence instead of inventing a grant.

## Scene 8. Run details

**Time:** 2:05–2:17  
**Duration:** 12 seconds  
**Picture:** Open **Run details**.

Actual labels:

- Run type: `Demo run`
- Provider: `offline-demo`
- Requested model: `~openai/gpt-luna-latest`
- Actual model: `contractiq-offline-demo`
- Parser: `pypdfium2 5.15.2`
- Schema: `1.0.0`

**Action:**

1. Click **Run details**.
2. Hold on **Demo run** and **Actual model**.
3. Do not linger on the requested-model line. Narration follows run type and actual model.

**Overlay:** `Demo run  ·  Not a live model benchmark`

**Narration:**

> Run details show a demo run. The actual model is the offline demonstration provider. This take is not a live benchmark.

## Scene 9. Architecture

**Time:** 2:17–2:34  
**Duration:** 17 seconds  
**Picture:** Full-frame architecture card. The application has no architecture screen. Build this in the editor.

Sequence, one line or a vertical stack:

```text
PDF ingestion
Page-aware parsing
Context construction
Model provider
Structured validation
Evidence verification
Stored extraction results
```

Implemented mapping, small type under the sequence:

```text
FastAPI upload and job
pypdfium2 page text
Full-document context
OpenRouter or offline demonstration provider
Schema 1.0.0
Quote existence and lexical support
SQLite result
```

A second, quieter line:

```text
Not on this path: OCR extraction, semantic entailment, sealed test-set scoring
```

**Action:** Reveal the seven steps in order, 8 frames apart. No spinning diagram.

**Narration:**

> Behind the workspace: PDF ingestion, page-aware parsing, context construction, a model provider, structured validation, evidence verification, and a stored result. Evaluation is a separate program. Published scores come from the frozen eighty-two-contract development experiment, not the sealed official test split.

Do not place the 82-contract F1 figures on this card. If a later cut needs the numbers, they belong on a separate research card labeled as development-set measurements: Luna `0.696875`, Terra `0.6965572457966372`, experiment `20261212T153129Z-63e81c63`. Those figures are not a model winner, and they did not come from the sample PDF.

## Scene 10. Closing frame

**Time:** 2:34–2:40  
**Duration:** 6 seconds  
**Picture:** Same dark field as the opening.

```text
ContractIQ
Evidence-Grounded Contract Intelligence

Local demonstration  ·  Not legal advice
```

**Narration:**

> ContractIQ. Evidence-grounded contract intelligence. A production-oriented portfolio system.

Hold the last frame for 12 frames after the voice ends. Fade to the dark field, not to black with a logo sting.

## Editing direction

**Transitions.** Use 8-to-12-frame dissolves between application scenes. Use a straight cut from the opening card into the workspace, and from the architecture card into the close. Do not use wipes, zooms through the logo, or flash frames.

**Text overlays.** Lower-left, 28 to 32 px, cream or ink depending on the plate. Keep overlays off the evidence quote. Fade overlays in over 8 frames and out before the next scene.

**Cursor emphasis.** Use the real macOS cursor. Do not add a yellow halo. Pause the cursor for at least 12 frames before each click. After the sample click, park the cursor off the status labels.

**Zoom and crop.** Record the 1440 × 900 browser window into the 1920 × 1080 canvas with even margins. A 108 to 112 percent punch-in is allowed on the Notice Period quote and on Run details, provided `sixty (60) days` and `contractiq-offline-demo` stay sharp. Do not crop the left rail out of the workspace overview. Do not zoom the browser itself.

**Music.** Low, dry, and sparse. Felt piano or muted guitar, no vocal, no trailer percussion. Duck music 8 to 10 dB under narration. No music under the Notice Period hold if it competes with the warning text. Fade music out under the closing line.

**Pacing.** Hold readable text for at least 2 seconds. Cut dead cursor travel. Do not speed-ramp the extraction wait into a blur.

## Capture order

Record picture first. Add narration in the edit.

1. Reset and prepare the empty offline workspace.
2. Record Scenes 2 through 8 as one continuous take if the path is clean.
3. If the progress page disappears too quickly, keep the take and cover the gap in the edit.
4. Build Scenes 1, 9, and 10 in the editor.
5. Lay narration to the locked picture.
6. Watch the export at full size. Reject the take if `sixty (60) days` is soft.

Reset between attempts:

```bash
.venv/bin/python -m contractiq.showcase stop
.venv/bin/python -m contractiq.showcase reset
.venv/bin/python scripts/prepare_recording.py
```

Reset only `data/showcase-demo`. Do not touch `data/serving` or the authoritative demo directory.

## Claims this video must not make

- The offline sample is not model accuracy.
- A located quote is not proof that the extracted value is correct.
- Semantic support is not implemented.
- The system is not production-ready, hosted, or legally compliant.
- The official CUAD test split was not scored.
- The repository is currently private. Do not imply that a public clone is already available.
