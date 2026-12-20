# Master video shot list

Phase S10.1. Shot-by-shot capture list for [MASTER_VIDEO_SCRIPT.md](MASTER_VIDEO_SCRIPT.md). Total runtime: 2:40. Canvas: 1920 × 1080 at 30 fps. This phase does not record the video.

Record Scenes 2–8 from the live workspace. Build Scenes 1, 9, and 10 in the editor.

## Timeline

| Scene | Time | Duration | Source | Picture | Audio |
| --- | --- | --- | --- | --- | --- |
| 1 | 0:00–0:12 | 12s | Editor card | Opening title | Opening narration |
| 2 | 0:12–0:29 | 17s | Application | Empty workspace | Workspace narration |
| 3 | 0:29–0:44 | 15s | Application | Add contract and sample action | Upload narration |
| 4 | 0:44–1:00 | 16s | Application | Extraction progress, or dissolve to results | Lifecycle narration |
| 5 | 1:00–1:25 | 25s | Application | Fact cards and 13-field list | Fields narration |
| 6 | 1:25–1:53 | 28s | Application | Notice Period quote and warning | Evidence narration |
| 7 | 1:53–2:05 | 12s | Application | License Grant not found | Absence narration |
| 8 | 2:05–2:17 | 12s | Application | Run details | Demo-run narration |
| 9 | 2:17–2:34 | 17s | Editor card | Architecture sequence | Architecture narration |
| 10 | 2:34–2:40 | 6s | Editor card | Closing frame | Closing narration |

## Scene 1 — Opening card

| Field | Direction |
| --- | --- |
| In | Fade up from `#1b2826`, 12 frames |
| Frame | Title `ContractIQ`. Subtitle `Evidence-Grounded Contract Intelligence` |
| Optional line | `Local workspace · Fictional sample · Offline demonstration` |
| Cursor | None |
| Overlay | None beyond the card itself |
| Out | Fade to workspace, 12 frames |
| Reject if | Glow, particles, or stock AI imagery |

## Scene 2 — Workspace overview

| Field | Direction |
| --- | --- |
| URL | `http://127.0.0.1:8765/` |
| Required state | Empty workspace after showcase reset |
| Must show | Left rail, `Your contracts`, empty-state sentence, `Add a contract`, `Try a sample agreement` |
| Cursor | Rest, then slow move to `Add a contract`, click once |
| Crop | Full browser window, rail visible |
| Overlay | `Local workspace` |
| Hold | 3 seconds on the empty workspace before the click |
| Reject if | A previous sample document is still listed |

## Scene 3 — Upload

| Field | Direction |
| --- | --- |
| Screen | `Bring a contract into your workspace` |
| Must show | Drop zone and `Use sample agreement` |
| Cursor | Pause on the sample button, click once |
| Do not | Open the file picker or drag a desktop file |
| Overlay | `Fictional sample: Lumen Harbor Software Services Agreement` |
| Note | This click uploads the PDF and starts extraction |

## Scene 4 — Extraction lifecycle

| Field | Direction |
| --- | --- |
| Screen | `Extracting terms` |
| Must show if visible | Filename, status pill, progress list |
| Status copy | `Waiting to start`, `Preparing`, `Reading the contract`, `Ready to review` |
| Cursor | Parked, no clicking |
| Overlay | `API stores the PDF · Worker parses and extracts` |
| If the page is too brief | 8-to-12-frame dissolve to the review page. Do not fake a longer job |
| Reject if | `outcome_unknown` or `Could not finish` |

## Scene 5 — Thirteen fields

| Field | Direction |
| --- | --- |
| Screen | `Your contract is ready to review` |
| Must show | Four fact cards, then `Extracted terms` |
| Fact cards | Parties; Effective date March 15, 2026; Governing law Delaware; Expiration March 14, 2028 |
| Scroll | Slow, continuous, through the field names |
| Overlay | `13 extracted fields` |
| Punch-in | None |
| Reject if | Field text is cropped or the rail disappears |

## Scene 6 — Notice Period evidence

| Field | Direction |
| --- | --- |
| Screen | Expanded `Notice Period To Terminate Renewal` card |
| Must show | Value `60 days`; quote `sixty (60) days`; `Quote found`; `Value does not appear in the quote`; `Semantic support not evaluated` |
| Cursor | Move to the quote, then to the warning pill. No click |
| Overlay | `Quote found · Value not in quote` |
| Punch-in | 108–112 percent only if the quote remains sharp |
| Hold | At least 8 seconds on the quote and warning |
| Reject if | The quote is cut off or the warning pill is unreadable |

## Scene 7 — License Grant

| Field | Direction |
| --- | --- |
| Screen | `License Grant` row |
| Must show | `Not found` and `No supporting clause returned` |
| Optional click | Open the card to show `No evidence quote was returned for this term.` |
| Overlay | `License Grant · Not found` |
| Hold | 4 seconds |
| Page order | This row sits below Notice Period. Do not reorder the product UI |

## Scene 8 — Run details

| Field | Direction |
| --- | --- |
| Action | Click `Run details` |
| Must show | `Demo run`, `offline-demo`, `contractiq-offline-demo`, `pypdfium2 5.15.2`, `1.0.0` |
| Do not emphasize | Requested model `~openai/gpt-luna-latest` |
| Overlay | `Demo run · Not a live model benchmark` |
| Punch-in | Optional, same 108–112 percent limit |
| Reject if | The take is described as a live Luna run |

## Scene 9 — Architecture card

| Field | Direction |
| --- | --- |
| Source | Editor, not the application |
| Sequence | PDF ingestion → Page-aware parsing → Context construction → Model provider → Structured validation → Evidence verification → Stored extraction results |
| Implemented labels | FastAPI upload and job; pypdfium2 page text; full-document context; OpenRouter or offline demonstration provider; schema 1.0.0; quote existence and lexical support; SQLite result |
| Exclusion line | `Not on this path: OCR extraction, semantic entailment, sealed test-set scoring` |
| Motion | Step reveal, 8 frames apart |
| Overlay | None |
| Do not show | 82-contract F1 numbers on this card |

## Scene 10 — Closing frame

| Field | Direction |
| --- | --- |
| Frame | `ContractIQ` / `Evidence-Grounded Contract Intelligence` / `Local demonstration · Not legal advice` |
| Hold | 6 seconds, including 12 frames after the last spoken word |
| Out | Fade on the dark field |
| Reject if | Public-release, production-ready, or legal-compliance language |

## Pickup shots

Record these only if the master take misses a required line of text.

| Pickup | Use |
| --- | --- |
| Empty workspace, no cursor | Repair Scene 2 |
| Add contract screen, no click | Repair Scene 3 |
| Review page top, fact cards | Repair Scene 5 |
| Notice Period card, locked frame | Repair Scene 6 |
| License Grant row | Repair Scene 7 |
| Run details open | Repair Scene 8 |

Pickup shots may reuse the existing sample document. The master opening may not.

## Continuity checks

- Browser width stays above 900 pixels for every application shot.
- Zoom stays at 100 percent.
- No API key, `.env`, generation id, or home-directory path appears.
- The sample filename remains `lumen_harbor_services_agreement.pdf`.
- Narration never calls the offline result a live model score.
- The finished file is 2:40, 1920 × 1080, 30 fps.
