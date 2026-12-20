"""Recapture S13.2 pointer scenes without resetting protected showcase data.

Scene 1 uses the empty workspace on 8767 (data/readme-empty).
Scenes 2–8 use video-studio on 8766. Does not reset data/showcase-demo.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from pathlib import Path

VIDEO_ROOT = Path(__file__).resolve().parent
REPO_ROOT = VIDEO_ROOT.parent
if str(VIDEO_ROOT) not in sys.path:
    sys.path.insert(0, str(VIDEO_ROOT))

from capture.scenes import (
    CaptureState,
    capture_empty_workspace,
    capture_license_grant,
    capture_lifecycle,
    capture_notice_period,
    capture_results_overview,
    capture_run_details,
    capture_sample_interaction,
    capture_upload_page,
    record_scene,
)

HOST = "127.0.0.1"
SCENES_DIR = VIDEO_ROOT / "output" / "scenes"
TMP_DIR = VIDEO_ROOT / "tmp" / "recapture_v2"
VENV = REPO_ROOT / ".venv" / "bin" / "python"


def port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((HOST, port)) == 0


def ensure_showcase(port: int, data_dir: Path) -> None:
    if port_open(port):
        print(f"port {port} already up")
        return
    print(f"starting showcase on {port} data={data_dir}")
    subprocess.check_call(
        [
            str(VENV),
            "-m",
            "contractiq.showcase",
            "start",
            "--port",
            str(port),
            "--data-dir",
            str(data_dir),
            "--detach",
        ],
        cwd=str(REPO_ROOT),
    )
    for _ in range(40):
        if port_open(port):
            return
        time.sleep(0.25)
    raise RuntimeError(f"showcase on {port} did not start")


def main() -> int:
    if not port_open(8765):
        raise RuntimeError("protected showcase on 8765 is not running")
    ensure_showcase(8767, REPO_ROOT / "data" / "readme-empty")
    ensure_showcase(8766, REPO_ROOT / "data" / "video-studio")
    SCENES_DIR.mkdir(parents=True, exist_ok=True)
    TMP_DIR.mkdir(parents=True, exist_ok=True)

    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            empty = CaptureState(base_url=f"http://{HOST}:8767")
            result = record_scene(
                browser,
                tmp_dir=TMP_DIR,
                output_dir=SCENES_DIR,
                capture_fn=capture_empty_workspace,
                state=empty,
            )
            print(f"captured {result.scene_id}")

            state = CaptureState(base_url=f"http://{HOST}:8766")
            for capture_fn in (
                capture_upload_page,
                capture_sample_interaction,
                capture_lifecycle,
                capture_results_overview,
                capture_notice_period,
                capture_license_grant,
                capture_run_details,
            ):
                result = record_scene(
                    browser,
                    tmp_dir=TMP_DIR,
                    output_dir=SCENES_DIR,
                    capture_fn=capture_fn,
                    state=state,
                )
                print(f"captured {result.scene_id} extraction={state.extraction_id}")
        finally:
            browser.close()
    print("recapture v2 complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
