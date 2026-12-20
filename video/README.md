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

## Recruiter cut (S13)

```bash
.venv/bin/python video/recruiter.py
```

This builds a tighter 110-second picture (`video/assemble_recruiter.py`) and muxes a new original bed, *Independent Check* (`video/audio/compose_recruiter.py`, `video/mix_recruiter.py`):

- `video/output/contractiq-recruiter-silent.mp4`
- `video/output/contractiq-recruiter-master.mp4`
- `video/output/recruiter_assembly_report.md`
- `video/output/recruiter_qa_report.md`
- `video/output/recruiter_contact_sheet.png`

S10.5 and S13 v1 outputs were removed in workstation cleanup. Scene WebMs under `video/output/scenes/` are reused; they are not recaptured by this command. Generated media stays gitignored.

The recruiter edit cuts empty holds, keeps the Notice Period as the longest product beat, and states the differentiator on a card: a model-generated answer is not automatically trustworthy. Opening and closing wordmarks no longer have a green bar through the C.

## Recruiter cut v2 (S13.2) — approved film

```bash
.venv/bin/python video/recapture_v2.py   # only if scene webms must be recaptured
.venv/bin/python video/recruiter_v2.py
```

This builds a 102-second picture (`video/assemble_recruiter_v2.py`) with a realistic desktop pointer overlay and muxes a new original bed, *Burden of Proof* (`video/audio/compose_recruiter_v2.py`, `video/mix_recruiter_v2.py`).

Inputs: the eight scene pairs in `video/output/scenes/`, plus original music from `compose_recruiter_v2.py`. Older 160s and recruiter v1 masters are not required.

Outputs:

- `video/output/contractiq-recruiter-silent-v2.mp4`
- `video/output/contractiq-recruiter-master-v2.mp4` on a fresh tree
- `video/output/contractiq-recruiter-master-v2-rebuild.mp4` when the approved v2 master is already on disk with md5 `52284e7d2527f59291ae8412ed76af7a`
- `video/output/recruiter_v2_editing_report.md`
- `video/output/recruiter_v2_qa_report.md`
- `video/output/recruiter_v2_contact_sheet.png`

Do not overwrite the approved master. Generated media stays gitignored. Recapture needs Playwright’s ffmpeg helper (`playwright install ffmpeg`) after a cache cleanup.
