# Recording checklist

Phase S10.1. Use this list with [MASTER_VIDEO_SCRIPT.md](MASTER_VIDEO_SCRIPT.md) and [MASTER_VIDEO_SHOT_LIST.md](MASTER_VIDEO_SHOT_LIST.md). The earlier S9 sequence remains in [PORTFOLIO_VIDEO_PLAN.md](PORTFOLIO_VIDEO_PLAN.md). No portfolio video has been recorded yet.

## Recommended tool

Use **OBS Studio** for the master take. Version 33.0.3 is installed on the current Mac.

OBS is the better choice because it can lock canvas size, frame rate, window capture, and microphone input, then export a constant-frame-rate file. Native macOS tools are available as a fallback:

| Tool | Status on this machine | Use |
| --- | --- | --- |
| OBS Studio 33.0.3 | Installed at `/Applications/OBS.app` | Preferred recorder |
| Screenshot toolbar / `screencapture -v` | Present | Fallback screen recording |
| QuickTime Player | Present | Fallback window recording |
| ffmpeg 9.0.2 | Installed | Transcode and inspect the finished file |

Do not install another recorder for this take.

Grant Screen Recording permission to OBS or the fallback tool before the first take. Record a five-second test and confirm that body text is sharp at 100 percent zoom.

## Exact setup

Current display, measured on 20 December 2026:

- Built-in Liquid Retina
- Logical size: 1470 × 956 at 60 Hz
- Backing pixels: 2940 × 1912

Recommended capture:

| Setting | Value |
| --- | --- |
| OBS canvas | 1920 × 1080 |
| OBS output | 1920 × 1080 |
| Frame rate | 30 fps |
| Capture source | Window Capture of the browser, or Display Capture cropped to the browser |
| Browser | Google Chrome or Safari |
| Browser window | 1440 × 900, or as large as the 1470 × 956 display allows |
| Browser zoom | 100 percent |
| Minimum usable width | 1280 pixels, so the left rail stays visible |
| Audio | Record picture first. Add narration later, or use the MacBook Air Microphone in a quiet room |

The application switches to a stacked mobile layout at 900 pixels and below. Do not record that layout for the portfolio video.

If the 1470-wide display cannot host a 1440-wide window plus OBS controls, hide the Dock, place OBS on another display if one is attached, or record Display Capture and crop in the editor. Do not scale the browser down to fit more desktop clutter.

Export H.264, 30 fps, high bitrate. After export, pause on the Notice Period quote and confirm the words `sixty (60) days` are readable.

## Before recording

- [ ] Repository checkout is the private ContractIQ tree.
- [ ] `.venv` exists and the showcase can start.
- [ ] `python scripts/prepare_recording.py` reports health `ok`, offline mode, and the sample PDF hash.
- [ ] Browser URL is `http://127.0.0.1:8765/`.
- [ ] Showcase mode is offline. Do not use `--live` for the main take.
- [ ] Sample file is `demo/fixtures/lumen_harbor_services_agreement.pdf`, 5032 bytes, SHA-256 `c8654bc272d480d39282754553f3a2ac01f9bc5d8fee2341e6c33be653b7c86a`.
- [ ] If the opening shot needs an empty workspace, stop, reset `data/showcase-demo` only, then prepare again.
- [ ] Close unrelated windows, notifications, and chat overlays.
- [ ] Hide bookmarks if they show personal URLs.
- [ ] Confirm the browser window is wider than 900 pixels and the left rail is visible.
- [ ] Confirm no API key, `.env` file, or generation id is on screen.
- [ ] Confirm `data/serving` and the authoritative demo directory are not open.
- [ ] Run one silent rehearsal of the click path in [MASTER_VIDEO_SHOT_LIST.md](MASTER_VIDEO_SHOT_LIST.md).
- [ ] Confirm the workspace is empty before the master opening.
- [ ] Confirm the sample click is **Use sample agreement** or **Try a sample agreement**. There is no separate start-extraction button on that path.

Preparation command:

```bash
.venv/bin/python scripts/prepare_recording.py
```

The script starts the showcase with `--detach` when it is not already running. It does not reset data and does not print the API key.

Foreground start remains available:

```bash
.venv/bin/python -m contractiq.showcase start
```

## During recording

- [ ] Open on the empty workspace if this is the master take.
- [ ] Click **Add a contract**, then **Use sample agreement**.
- [ ] Keep the pointer still while the job finishes.
- [ ] Show the four fact cards and the 13-field list.
- [ ] Show the Notice Period quote `sixty (60) days` and the lexical warning.
- [ ] Show semantic support not evaluated.
- [ ] Show License Grant as not found.
- [ ] Open Run details and keep Demo run visible.
- [ ] Do not describe the offline result as Luna or Terra output.
- [ ] Stop if a job ends as `outcome_unknown`. Do not submit that job again.
- [ ] Follow the 2:40 timing in [MASTER_VIDEO_SCRIPT.md](MASTER_VIDEO_SCRIPT.md).

## After recording

- [ ] Watch the take at full size. Reject it if text is soft, cropped, or blocked by the cursor.
- [ ] Confirm the sample filename is the fictional Lumen Harbor PDF.
- [ ] Confirm no secret, home-directory prompt, or CUAD page appears.
- [ ] Add the opening, architecture, and closing cards in the editor.
- [ ] Lay the narration from [MASTER_VIDEO_SCRIPT.md](MASTER_VIDEO_SCRIPT.md) onto the locked picture.
- [ ] Keep the spoken limits: not production-ready, not legal advice, offline demo is not model performance.
- [ ] Confirm the export is 2:40, 1920 × 1080, 30 fps.
- [ ] Store the master file outside the Git repository unless a later phase asks to add it.
- [ ] Stop the showcase when finished:

```bash
.venv/bin/python -m contractiq.showcase stop
```

## Narration notes

Speak slowly. Prefer short sentences.

Useful lines:

- ContractIQ extracts a fixed set of contract fields and checks every quote against the parsed PDF.
- The model proposes a value and a quote. Deterministic code decides whether that quote occurs in the document.
- This sample is fictional. The run details show a demo provider, not a live model score.
- The quote `sixty (60) days` is in the file. The extracted value `60 days` is not written in that passage.
- A located quote is not proof that the value is correct.

Do not say the product is production-ready, legally compliant, or deployed.
