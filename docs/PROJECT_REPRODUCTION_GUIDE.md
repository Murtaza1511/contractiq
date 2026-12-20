# ContractIQ project reproduction guide

Single restore-and-run reference for this workstation. Public `main` after the S14.1 commits is `9e1ae71`. Recruiter v2 video source, PHASE 8 UI, and this guide are in GitHub.

On 20 Dec 2026 a space reclaim removed local packages and regenerable data so the Mac could breathe. Follow **§0** to put the project back, then the numbered sections for details.

This document does not replace [SHOWCASE_LOCAL_SETUP.md](SHOWCASE_LOCAL_SETUP.md), [CI.md](CI.md), [DOCKER_SETUP.md](DOCKER_SETUP.md), [CUAD_DATASET.md](CUAD_DATASET.md), or [video/README.md](../video/README.md).

Do not treat a public GitHub clone as a full research machine. CUAD PDFs, `experiments/`, local SQLite workspaces, and rendered video masters are gitignored and are not reconstructed by cloning.

---

## 0. Restore after the 20 Dec 2026 space reclaim

### What was removed (regenerable)

| Removed | Approx. size | Why it was safe |
| --- | --- | --- |
| `.venv/` | ~359 MiB | Recreated with Python 3.12 and `pip install -e ".[dev]"` |
| `data/raw/cuad/` | ~120 MiB | Official CUAD download via `scripts/download_cuad.py` and `scripts/download_dev_pdfs.py` |
| `data/processed/` | ~27 MiB | Derived copies; rebuild from CUAD when needed |
| Showcase runtimes `data/showcase-demo`, `data/video-studio`, `data/readme-empty`, `data/phase85_*` | small | Recreated by `python -m contractiq.showcase start` |
| Python caches (`__pycache__`, `.pytest_cache`, `build/`) | small | Regenerated on import / test |
| Local `docker/staging.env` copies | tiny | Recopied from `docker/*.env.example` |
| Docker Desktop Linux VM (`Docker.raw` under `~/Library/Containers/com.docker.docker`, ~29 GiB on disk) | ~29 GiB | Optional. `Docker.app` stayed installed. macOS may leave a tiny container stub; first `open -a Docker` recreates the VM. Then `docker compose build` from [DOCKER_SETUP.md](DOCKER_SETUP.md) |

### What was kept on this disk

- Git clone at `/Users/murtazatinwala/Developer/code/python/contractiq` (`main` @ `9e1ae71`)
- Python **3.12.14** at `~/.local/bin/python3.12` (do not use Homebrew `python3` 3.14)
- Approved film `video/output/contractiq-recruiter-master-v2.mp4` (md5 `52284e7d2527f59291ae8412ed76af7a`, 6,055,430 bytes)
- Scene captures `video/output/scenes/` (needed to rebuild the film without recapture)
- `experiments/` (historical research artefacts; tests skip if this directory is absent)
- `data/manifests/` (tracked frozen split and checksums)
- `.env` if present (gitignored secrets)
- `/Applications/Docker.app` and `/Applications/Google Chrome.app`
- System FFmpeg at `/opt/homebrew/bin/ffmpeg`

Do **not** delete the approved v2 master or `experiments/` as part of a later tidy-up unless you accept losing the bit-exact film and the stored research files.

### Put the showcase back (usual path)

```bash
cd /Users/murtazatinwala/Developer/code/python/contractiq
~/.local/bin/python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
pip install -e ".[dev]"
.venv/bin/python -m contractiq.showcase start --detach
open http://127.0.0.1:8765/
```

Offline demo, no API key. Recreate the sample with `.venv/bin/python -m contractiq.showcase demo`.

### Put CUAD research files back (optional)

Needs network. Does not unseal the official test split for scoring.

```bash
.venv/bin/python scripts/download_cuad.py
.venv/bin/python scripts/download_dev_pdfs.py
```

Checksums in `data/manifests/` must match. Do not score the sealed 102-contract test split.

### Put Docker loopback back (optional)

```bash
open -a Docker
# wait until `docker info` works
cp docker/staging.env.example docker/staging.env
cp docker/staging.worker.env.example docker/staging.worker.env
docker compose build
docker compose up -d
```

Details: [DOCKER_SETUP.md](DOCKER_SETUP.md). Not required to run the local showcase.

### Put video extras back (optional)

```bash
.venv/bin/python -m pip install -r video/requirements-video.txt
.venv/bin/python -m playwright install ffmpeg
.venv/bin/python video/recruiter_v2.py
```

If the approved v2 master is still on disk with the published hash, mix writes `contractiq-recruiter-master-v2-rebuild.mp4` instead of overwriting it.

---

## 1. Prerequisites

### Mandatory for the local showcase and tests that do not need CUAD

| Tool | This machine | Notes |
| --- | --- | --- |
| Python **3.12** | `~/.local/bin/python3.12` → 3.12.14 | `requires-python = ">=3.12"` in `pyproject.toml`. |
| Git | present | Public remote: `https://github.com/Murtaza1511/contractiq.git` |
| macOS | Apple Silicon, darwin 25 | Showcase docs assume macOS. |
| Disk | about 20 MiB for a fresh showcase runtime | A full local research + video tree is hundreds of MiB. |

On this workstation, Homebrew `python3` is **3.14.4**. Do not create the project venv with `python3` here. Use `python3.12`.

```bash
~/.local/bin/python3.12 --version   # expect Python 3.12.x
```

### Optional

| Tool | This machine | When you need it |
| --- | --- | --- |
| Docker Engine + Compose | `/Applications/Docker.app` remains; the **local Linux VM was deleted** in the space reclaim | Loopback HTTPS stack in `compose.yaml`. Recreate the VM with `open -a Docker`, then §5. Not required for the showcase. |
| Google Chrome | `/Applications/Google Chrome.app` | Video capture via Playwright `channel="chrome"`. |
| System FFmpeg | `/opt/homebrew/bin/ffmpeg` 9.0.2 | Video assembly and mix. Separate from Playwright’s tiny recording helper. |
| OpenRouter account | not required | Live extraction only. Incurs provider charges. |
| CUAD v1 corpus | **not on disk** after the space reclaim | Restore with `scripts/download_cuad.py` and `scripts/download_dev_pdfs.py`. Seven corpus tests deselect until then. |
| `experiments/` | kept locally (~4.3 MiB) | Historical research-artifact tests. Gitignored. |

### Environment variables

The showcase start command sets its own data dir, SQLite, local blobs, offline provider, and `CONTRACTIQ_SERVING_BUDGET_USD=1`. You do not need a `.env` for the default offline demo.

Optional / operator files on this machine (gitignored, never commit):

- `.env` — local secrets if present
- `docker/staging.env` — serving budget for Compose
- `docker/staging.worker.env` — worker provider key placeholder for Compose

Do not put a real key in `demo/showcase.env.example` or in this document.

---

## 2. Fresh environment setup

### Clone

```bash
git clone https://github.com/Murtaza1511/contractiq.git
cd contractiq
```

A clone from GitHub is the published tree. It does **not** include:

- `data/raw/cuad/`
- `experiments/`
- `data/showcase-demo/`
- `video/output/` masters (gitignored)
- local `.venv`, CUAD, and Docker images (restore with §0)

This workstation already has the clone at `/Users/murtazatinwala/Developer/code/python/contractiq`.

### Virtualenv (developer path)

Matches [README.md](../README.md) and [SHOWCASE_LOCAL_SETUP.md](SHOWCASE_LOCAL_SETUP.md), with an explicit 3.12 interpreter:

```bash
~/.local/bin/python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
pip install -e ".[dev]"
```

That installs runtime dependencies from `pyproject.toml` plus pytest. It is the local editable path. The container image does **not** use this path; it uses hashed `requirements.lock`.

### Hashed install (CI / image parity)

From [CI.md](CI.md):

```bash
~/.local/bin/python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes --no-deps -r requirements.lock
python -m pip install --require-hashes --no-deps -r requirements-ci.lock
python -m pip install --no-deps --no-build-isolation -e .
```

`requirements.lock` is the production image set. `requirements-ci.lock` adds pytest, PyYAML, and setuptools. `--no-deps` keeps hashed pins from being replaced.

### Video extras (optional)

Only if you will recapture or reassemble video. Install the project first (Pillow arrives via pdfplumber). Then:

```bash
.venv/bin/python -m pip install -r video/requirements-video.txt
.venv/bin/python -m playwright install ffmpeg
```

Do **not** run `playwright install` without arguments. Capture uses installed Chrome. The Playwright ffmpeg helper is about 3 MiB under `~/Library/Caches/ms-playwright/`. S14 deleted that cache. Recapture will fail until you re-run `playwright install ffmpeg`. System FFmpeg remains required for `video/assemble*.py` and `video/mix*.py`.

---

## 3. Run ContractIQ locally

Default mode is the **offline simulated provider**. No API key. Not live inference.

### Start

```bash
.venv/bin/python -m contractiq.showcase start --detach
```

- UI: [http://127.0.0.1:8765/](http://127.0.0.1:8765/)
- Data directory: `data/showcase-demo` (created if missing)
- Local API key file: `data/showcase-demo/.demo-api-key` (mode 0600, not printed)

Foreground (Ctrl-C stops both processes):

```bash
.venv/bin/python -m contractiq.showcase start
```

### Sample agreement

In the browser: **Try a sample agreement**. The PDF is `demo/fixtures/lumen_harbor_services_agreement.pdf`.

Command-line (reads the showcase key, does not print it):

```bash
.venv/bin/python -m contractiq.showcase demo
```

### Health

```bash
curl -fsS http://127.0.0.1:8765/health
curl -fsS http://127.0.0.1:8765/ready
```

Unauthenticated bodies are `{"status":"ok"}` and `{"status":"ready"}`.

### Stop

```bash
.venv/bin/python -m contractiq.showcase stop
```

Stop is scoped by `--data-dir`. Default is `data/showcase-demo`. Isolated capture instances use other directories (see §7).

### Reset workspace (does not touch `data/serving`)

```bash
.venv/bin/python -m contractiq.showcase stop
.venv/bin/python -m contractiq.showcase reset
```

Do not reset `data/showcase-demo` if you need the current demo document. Do not point reset at research trees.

### Tests (no provider call)

Developer venv:

```bash
.venv/bin/pytest -o addopts= --tb=line -q
```

CI-shaped runner (deselects seven CUAD tests when `data/raw/cuad/master_clauses.csv` is absent):

```bash
PYTHON=.venv/bin/python scripts/ci/run_tests.sh
```

Hosted CI on `main` (workflow `.github/workflows/ci.yml`) reported **485 passed, 9 skipped, 7 deselected**. That is a clean checkout: no provider key, no raw CUAD, no `experiments/`. A full local research machine runs extra tests when those artefacts exist. Passing hosted CI does not make the system production-ready.

---

## 4. Optional live inference

Live mode spends OpenRouter budget. Keep the key in the process environment. Do not write it into the repository, screenshots, or this file.

```bash
export OPENROUTER_API_KEY
.venv/bin/python -m contractiq.showcase start --live --detach
```

Run details distinguish a **Demo run** from a **Live model run**. The browser never receives the local API key.

Direct API + worker without the showcase UI (operator path, not the default demo):

```bash
python -m contractiq.api.admin create-key --tenant local --label dev
export CONTRACTIQ_SERVING_BUDGET_USD=1
export OPENROUTER_API_KEY
uvicorn contractiq.api.main:create_app --factory
python -m contractiq.api.worker
```

The worker exits if the serving budget is missing.

---

## 5. Docker workflow

Docker is **optional**. The showcase does not start it. Commands below are the verified loopback stack from [DOCKER_SETUP.md](DOCKER_SETUP.md) (run 13 Dec 2026, image `contractiq:local`).

The 20 Dec 2026 space reclaim **quit Docker Desktop and deleted its Linux VM** (`~/Library/Containers/com.docker.docker`, about 29 GiB). `/Applications/Docker.app` was left in place. The first launch after that creates a new empty VM. Then rebuild:

```bash
open -a Docker
# wait until docker info succeeds
```

### Build and start

```bash
cp docker/staging.env.example docker/staging.env
cp docker/staging.worker.env.example docker/staging.worker.env
# Edit docker/staging.worker.env locally if you need a real key. Do not commit it.

docker compose build
docker compose up -d
docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt /tmp/contractiq-caddy-root.crt
curl -fsS --cacert /tmp/contractiq-caddy-root.crt https://contractiq.localhost:8443/health
curl -fsS --cacert /tmp/contractiq-caddy-root.crt https://contractiq.localhost:8443/ready
```

Compose publishes `127.0.0.1:8080` and `127.0.0.1:8443` only. Container port 8000 is not published. Project name in `compose.yaml` is `contractiq`. Image tag is `contractiq:local`. Named volumes: `contractiq-data`, `caddy-data`, `caddy-config`.

### Logs and inspect

```bash
docker compose ps
docker compose logs api
docker compose logs worker
docker compose exec api id
docker compose exec worker python -m contractiq.ops.health
```

### Stop

```bash
docker compose down
```

`down` removes containers and keeps named volumes.

### Project-specific cleanup (after inspect, never global prune)

```bash
docker compose down
docker image ls contractiq:local
docker volume ls | grep contractiq
# Only if the image and volumes are unused and exclusive to this project:
docker image rm contractiq:local
docker volume rm contractiq_contractiq-data contractiq_caddy-data contractiq_caddy-config
```

Do **not** run `docker system prune -a` or `docker volume prune` while other projects’ images still matter. The space reclaim already removed the shared Docker Desktop VM. To reclaim that VM again later, quit Docker Desktop first, then delete `~/Library/Containers/com.docker.docker` only. Do not uninstall `Docker.app` unless you also want to reinstall the application from Docker’s site.

---

## 6. Evaluation and research

### What the public repository contains

- Frozen split: `data/manifests/dev_split.json` (82 development contract ids)
- Manifests and checksums under `data/manifests/`
- Published scores in `docs/EVALUATION_METHODOLOGY.md` and `docs/RESEARCH_FINAL_REPORT.md`
- Prompt `prompts/extraction/v001.md` (SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113`)
- Schema 1.0.0, parser pypdfium2 5.15.2, evaluator v2.1

### What stays on this research machine only

| Path | Why it is not in GitHub |
| --- | --- |
| `data/raw/cuad/` | Raw CUAD files. Gitignored. Official test split must stay sealed. Removed in the space reclaim; restore with §0. |
| `data/processed/` | Local processed PDF copies for experiments. Gitignored. Removed in the space reclaim. |
| `experiments/` | Stored predictions and reports. Can contain generation ids. Gitignored. |

A public clone **cannot** reconstruct those artefacts. Do not imply otherwise. Do not score the official 102-contract CUAD test split.

### Tests that need CUAD

When `data/raw/cuad/master_clauses.csv` is missing, `scripts/ci/run_tests.sh` deselects:

- `tests/test_gold.py` (four tests)
- `tests/test_parsing_and_ingestion.py` (three tests)

### Tests that need `experiments/`

Listed in [CI.md](CI.md). They skip with an explicit reason when the files are absent. A skip is not a pass of the historical audit.

### Evaluation commands

Research scoring is a separate program. Extraction, the API, and `ops` must not import `contractiq.gold` or `contractiq.evaluation`. Published development figures are stored artefacts. Opening the README does not recompute them.

Do not call a provider to “refresh” F1. Do not unseal the test split.

---

## 7. Video reproduction

Video generation is **optional** and separate from running the showcase.

### Preserve (do not delete, do not commit)

Approved recruiter master on this machine:

`video/output/contractiq-recruiter-master-v2.mp4`

- md5 (20 Dec 2026, unchanged after S14): `52284e7d2527f59291ae8412ed76af7a`
- Size: 6,055,430 bytes

Do not overwrite that file. Do not commit the binary (`video/output/**` is gitignored). Scene captures under `video/output/scenes/` are also gitignored and stay on this disk.

S14 deleted the 160s master, recruiter v1, all silent masters, and wavs. They are not on disk and must not be treated as required inputs.

### Source that must stay

Already tracked:

- `video/pipeline.py`, `video/assemble.py`, `video/mix.py`, `video/audio/compose.py`
- `video/capture/cursor.py`, `scenes.py`, `selectors.py`
- `video/graphics/cards.py`
- `video/requirements-video.txt`, `video/audio/LICENSE.md`, `video/README.md`

Recruiter v2:

- `video/recruiter_v2.py`
- `video/assemble_recruiter_v2.py`
- `video/mix_recruiter_v2.py`
- `video/audio/compose_recruiter_v2.py`
- `video/recapture_v2.py`

Recruiter v1 pipeline (historical; not the approved film):

- `video/recruiter.py`, `video/assemble_recruiter.py`, `video/mix_recruiter.py`, `video/audio/compose_recruiter.py`

Title cards use macOS system fonts (`Iowan Old Style`, `Palatino`, `Avenir Next`). A non-macOS clone will fall back if those files are absent.

### Picture inputs that are already on this disk

`video/assemble_recruiter_v2.py` reads eight scene pairs from `video/output/scenes/` (`01_empty_workspace` … `08_run_details`, each `.webm` + `.png`). Those files are present after S14. Compose scripts can regenerate wavs into `video/tmp/`.

### Rebuild (preserved inputs only)

`python video/recruiter_v2.py` assembles silent v2 from `video/output/scenes/`, composes *Burden of Proof*, and muxes. It does **not** require the deleted 160s or recruiter v1 masters.

If `contractiq-recruiter-master-v2.mp4` is present with md5 `52284e7d2527f59291ae8412ed76af7a`, mix writes `contractiq-recruiter-master-v2-rebuild.mp4` instead of overwriting the approved file. On a fresh tree with no approved master, mix writes the canonical v2 name.

Silent v2 and wavs are regenerable. Recapture is only needed if the scene webms are missing.

### Capture prerequisites (only if recapturing scenes)

- Project venv with video extras (§2)
- Google Chrome
- Reinstall Playwright ffmpeg: `.venv/bin/python -m playwright install ffmpeg`
- Isolated showcase on **8766** / `data/video-studio` for scenes 2–8
- Empty showcase on **8767** / `data/readme-empty` for scene 1
- Existing showcase on **8765** / `data/showcase-demo` must stay untouched
- Do not reset `data/showcase-demo` for capture

```bash
.venv/bin/python video/recapture_v2.py
```

`video/pipeline.py` is the older S10 capture path. Prefer `recapture_v2.py` for the approved film.

### Assembly commands

S13.2 recruiter v2 (102s, *Burden of Proof*):

```bash
.venv/bin/python video/recruiter_v2.py
```

Older S10 / S13 entrypoints (`assemble.py`, `mix.py`, `recruiter.py`) still exist as source. They target deleted output names and are not the approved film.

### Generated locations (gitignored)

| Path | Role after S14 |
| --- | --- |
| `video/output/contractiq-recruiter-master-v2.mp4` | Approved final — **keep** |
| `video/output/scenes/` | Playwright webm/png — **kept**; regenerable via recapture |
| `video/output/recruiter_v2_*_report.md` and contact sheets | QA artefacts — kept locally, gitignored |
| `video/output/contractiq-recruiter-silent-v2.mp4` | Regenerable; **not** on disk |
| `video/output/audio/burden-of-proof-102s.wav` | Regenerable from `compose_recruiter_v2.py`; **not** on disk |
| `video/tmp/` | Intermediate encodes; emptied in S14 |
| `video/output/contractiq-final-master.mp4` | Deleted in S14 |
| `video/output/contractiq-recruiter-master.mp4` | Deleted in S14 |

README banner, poster, and screenshots live in `docs/assets/` and **are tracked**. Recapture them with `scripts/capture_portfolio_assets.py` only if the UI changes.

---

## 8. Maintenance and cleanup

Use explicit paths. Do not `git clean -fdx`, `git reset --hard`, or `docker system prune -a`.

Stop extra showcase processes first (data-dir scoped):

```bash
.venv/bin/python -m contractiq.showcase stop --data-dir data/showcase-demo
.venv/bin/python -m contractiq.showcase stop --data-dir data/video-studio
.venv/bin/python -m contractiq.showcase stop --data-dir data/readme-empty
```

Python caches:

```bash
find src tests video scripts -name '__pycache__' -type d -print
find src tests video scripts -name '__pycache__' -type d -exec rm -rf {} +
rm -rf .pytest_cache
```

Build leftovers:

```bash
rm -rf src/contractiq.egg-info
```

Video intermediates (keep the approved v2 master):

```bash
ls video/output/contractiq-recruiter-master-v2.mp4
# then remove only listed tmp/old files after approval
```

Recreate the venv after deleting `.venv`:

```bash
rm -rf .venv
# then follow §2
```

---

## 9. Quick command reference

```bash
# Interpreter on this Mac (not Homebrew python3)
~/.local/bin/python3.12 --version

# Venv
~/.local/bin/python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Showcase
.venv/bin/python -m contractiq.showcase start --detach
open http://127.0.0.1:8765/
.venv/bin/python -m contractiq.showcase demo
.venv/bin/python -m contractiq.showcase stop

# Tests
.venv/bin/pytest -o addopts= --tb=line -q
PYTHON=.venv/bin/python scripts/ci/run_tests.sh

# Live (charges)
export OPENROUTER_API_KEY
.venv/bin/python -m contractiq.showcase start --live --detach

# Docker loopback (optional)
docker compose build && docker compose up -d
docker compose down

# Recruiter v2 video (optional; do not overwrite the approved master)
.venv/bin/python -m pip install -r video/requirements-video.txt
.venv/bin/python -m playwright install ffmpeg   # required after S14 before recapture
.venv/bin/python video/recruiter_v2.py          # writes a rebuild file if approved v2 is present
```

---

## 10. What a public clone will not restore

- Frozen 82-contract prediction files under `experiments/` (kept on this machine; not in GitHub)
- CUAD PDFs and CSV under `data/raw/cuad/` (restore with §0)
- Rendered `video/output/*.mp4` and `video/output/scenes/` (v2 master and scenes kept on this machine)
- Showcase runtimes under `data/showcase-demo`, `data/video-studio`, and `data/readme-empty`

Study the source in `src/`, `prompts/`, `tests/`, and `docs/` from GitHub. Study measurements from the committed reports. Study the approved film from `video/output/contractiq-recruiter-master-v2.mp4` on this disk.
