# Portfolio video plan

Phase S9. 20 December 2026. This plan prepares a 2–3 minute product recording. It does not record the video.

ContractIQ is a local portfolio system. The recording should show the real workspace at [http://127.0.0.1:8765/](http://127.0.0.1:8765/), the fictional Lumen Harbor agreement, and the evidence checks. It should not present the offline fixture as Luna or Terra performance, and it should not claim a production deployment.

Companion checklist: [RECORDING_CHECKLIST.md](RECORDING_CHECKLIST.md). Preparation script: `scripts/prepare_recording.py`.

## Recommended workflow

Use the browser workspace, not the command-line demo.

1. Start the offline showcase.
2. Open the empty workspace.
3. Choose **Try a sample agreement** or **Add contract** → **Use sample agreement**.
4. Let the progress page advance, then review the 13 fields.
5. Open the Renewal Term or Notice Period warning.
6. Open **Run details** and show that this is a demo run.
7. Cut to a short architecture card, then close.

The sample action is the cleanest recording path. It uses `demo/fixtures/lumen_harbor_services_agreement.pdf` and does not require a file-picker dialog. A manual upload of the same PDF is acceptable if the shot needs the drop zone.

Do not record:

- `.env`, API keys, or `data/showcase-demo/.demo-api-key`
- `data/serving` or the authoritative demo directory
- CUAD PDFs
- Terminal windows that print environment variables
- A live OpenRouter run, unless a later take is explicitly labeled as live provider output

## What the current product actually shows

The workspace is a static HTML application served by the local API. The left rail stays visible only when the browser window is wider than 900 pixels.

On the fictional sample, the current offline result shows:

- Parties: Northline Analytics LLC; Cedar and Quill Press Inc.
- Effective date: March 15, 2026
- Governing law: Delaware
- Expiration: March 14, 2028
- License Grant: Not found
- Renewal Term and Notice Period To Terminate Renewal: quote found, value not in quote
- Semantic support: not evaluated
- Run details: Demo run, provider `offline-demo`, actual model `contractiq-offline-demo`

The requested-model field can still show `~openai/gpt-luna-latest`. Narration must follow **Run type** and **Actual model**. The sample PDF did not produce the 82-contract development scores.

Offline extraction of this sample completed in well under a second on the current machine. Do not linger on the progress page.

## Sequence and timings

Target length: 2 minutes 40 seconds. Acceptable range: 2:20 to 3:00.

| Time | Shot | On screen | Narration beat |
| --- | --- | --- | --- |
| 0:00–0:12 | Opening card | Title: ContractIQ — Evidence-Grounded Contract Intelligence | A fluent JSON answer is not evidence. |
| 0:12–0:28 | Workspace overview | Empty workspace, product rail, **Try a sample agreement** | This is the local ContractIQ workspace. |
| 0:28–0:46 | Sample agreement | Add-contract screen or the sample action, then the filename `lumen_harbor_services_agreement.pdf` | The sample is a fictional agreement, not a CUAD contract. |
| 0:46–1:02 | Extraction lifecycle | Progress labels: Waiting to start, Preparing, Reading the contract, Ready to review | The API stores the PDF. The worker parses, extracts, and checks quotes. |
| 1:02–1:32 | Structured results | Four fact cards, then the 13-field list, including License Grant not found | Thirteen frozen fields. Schema-valid output can still need review. |
| 1:32–2:04 | Evidence and warnings | Notice Period quote `sixty (60) days`, lexical warning, semantic support not evaluated | The quote is in the PDF. The extracted value is not written in that passage. |
| 2:04–2:16 | Run details | Demo run, `contractiq-offline-demo`, parser `pypdfium2 5.15.2`, schema `1.0.0` | This take uses the offline demonstration provider. |
| 2:16–2:32 | Architecture card | README or architecture diagram: browser → gateway → API → worker → parser → provider → schema → quote check | Gold labels never enter the serving path. |
| 2:32–2:40 | Close | Product name, local demo, measured limits | Production-oriented portfolio system. Not legal advice. Not a hosted product. |

Hold each important text block for at least two seconds. Scroll slowly. Do not zoom the browser below 100 percent.

## Cursor and navigation

1. Start on the empty workspace. Pause on the heading **Your contracts**.
2. Move to **Try a sample agreement**. Click once.
3. If the progress page appears, keep the pointer still and let the status change.
4. On the review page, pause on the four fact cards.
5. Scroll to **Needs a closer look**.
6. Scroll to Notice Period To Terminate Renewal. Pause on the quote and the warning pills.
7. Scroll to License Grant so the not-found state is visible.
8. Open **Run details**. Pause on Demo run and actual model.
9. Stop the application recording, then add the architecture and closing cards in the editor.

Keep the pointer away from the address bar after the first URL confirmation. Do not open developer tools.

## Architecture and closing cards

The application has no architecture screen. Use a title card or the existing README diagram. The accurate serving path is:

Browser workspace → loopback showcase gateway → FastAPI → SQLite and local blobs → worker → pypdfium2 → provider port → schema 1.0.0 → `verify_quote` → stored result.

Say that evaluation is a separate program. Do not put the 82-contract F1 numbers on the sample-result shot. If a later cut shows those figures, label them as frozen development-set measurements from experiment `20261212T153129Z-63e81c63`: Luna `0.696875`, Terra `0.6965572457966372`. They are not test-set scores, and they are not a model winner.

The repository is currently private. The closing card can name ContractIQ and the local demo. It should not imply that a public clone is already available.

## Reset between takes

The recording workspace is `data/showcase-demo`. Reset only that directory, and only after the showcase is stopped:

```bash
.venv/bin/python -m contractiq.showcase stop
.venv/bin/python -m contractiq.showcase reset
.venv/bin/python scripts/prepare_recording.py
```

Reset refuses to run while the showcase is started. It does not modify `data/serving` or the authoritative demo directory. Do not delete those paths by hand.

Restarting without reset keeps the existing sample document. A second sample upload reuses the same bytes. That is useful for a review-only pickup shot, and wrong for an empty-workspace opening.

## Claims the video must not make

- The offline fixture is not model accuracy.
- A located quote is not proof that the extracted value is correct.
- Semantic support is not implemented.
- The system is not production-ready.
- The official CUAD test set was not scored.
- No customer, compliance, or cloud-deployment claim.
