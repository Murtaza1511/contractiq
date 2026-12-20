# ContractIQ video studio

S10.3 records isolated application scenes. S10.4 assembles the silent 2:40 master. S10.5 adds an original music bed. There is no narration in this cut.

## Architecture

- Python orchestrator: `video/pipeline.py`
- Python Playwright with the installed Google Chrome (`channel="chrome"`)
- Isolated offline showcase on port **8766**
- Data directory: `data/video-studio`
- FFmpeg is reserved for later assembly

The existing showcase on port 8765 and `data/showcase-demo` are left untouched. The harness does not reset data, does not start a live provider, and does not download another browser.

## Setup

Use the project virtual environment:

```bash
.venv/bin/python -m pip install -r video/requirements-video.txt
.venv/bin/python -m playwright install ffmpeg
```

Do not run `playwright install` without arguments and do not download Chromium, Firefox, or WebKit. Capture uses `/Applications/Google Chrome.app`. Playwright video recording needs its own small ffmpeg helper, about 3 MiB extracted. The system FFmpeg install is separate and is reserved for later assembly.

## Capture

The workspace in `data/video-studio` must be empty so Scene 1 can show the empty state. The harness will not clear that directory.

```bash
.venv/bin/python video/pipeline.py
```

Outputs:

- `video/output/scenes/` scene videos, stills, and metadata
- `video/output/capture_report.json`
- `video/output/capture_report.md`
- `video/tmp/` temporary Playwright files

Generated media is gitignored.

## Scene order

1. Empty workspace
2. Upload page
3. Use sample agreement
4. Extraction lifecycle
5. Results overview and thirteen fields
6. Notice Period evidence
7. License Grant not found
8. Run details

If offline extraction finishes before the progress page can be held, Scene 4 records the real transition and documents that limitation.

## Silent master (S10.4)

```bash
.venv/bin/python video/assemble.py
```

This builds `video/output/contractiq-silent-master.mp4`: 1920×1080, 30 fps, H.264, 160 seconds, no audio.

Motion cards live in `video/graphics/`. Intermediate frames stay in `video/tmp/`. Generated media is gitignored.

## Final master (S10.5)

```bash
.venv/bin/python video/mix.py
```

This composes the original instrumental *Evidence Line*, loudness-normalizes it, and muxes AAC onto a copy of the silent picture:

- `video/output/audio/evidence-line-160s.wav`
- `video/output/contractiq-final-master.mp4`

The silent master is not modified. Licensing is recorded in `video/audio/LICENSE.md`.
