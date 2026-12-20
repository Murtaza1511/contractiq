"""Prepare the offline ContractIQ showcase for a portfolio recording.

This script starts the existing local showcase when needed, checks health,
and confirms the fictional sample PDF. It does not reset data, print API
keys, upload a contract, or start a live provider call.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
SAMPLE_PDF = ROOT / "demo" / "fixtures" / "lumen_harbor_services_agreement.pdf"
SAMPLE_SHA256 = "c8654bc272d480d39282754553f3a2ac01f9bc5d8fee2341e6c33be653b7c86a"
SAMPLE_BYTES = 5032
DATA_DIR = ROOT / "data" / "showcase-demo"
PID_FILE = DATA_DIR / "showcase.pids"
KEY_FILE = DATA_DIR / ".demo-api-key"
HOST = "127.0.0.1"
PORT = 8765
BASE = f"http://{HOST}:{PORT}"
FORBIDDEN_MARKERS = ("contractiq-demo-14-2", "contractiq-demo", "data/serving")


def python_bin() -> str:
    if VENV_PYTHON.is_file():
        return str(VENV_PYTHON)
    return sys.executable


def fail(message: str, code: int = 1) -> None:
    print(f"Recording preparation failed: {message}", file=sys.stderr)
    raise SystemExit(code)


def get_json(path: str) -> dict:
    request = urllib.request.Request(BASE + path, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        fail(f"{path} did not return JSON ({exc})")
    if not isinstance(payload, dict):
        fail(f"{path} returned an unexpected payload")
    return payload


def read_pids() -> dict[str, object]:
    if not PID_FILE.is_file():
        return {}
    try:
        payload = json.loads(PID_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def process_alive(pid: object) -> bool:
    if not isinstance(pid, int):
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def showcase_running() -> bool:
    pids = read_pids()
    return process_alive(pids.get("api")) and process_alive(pids.get("worker"))


def confirm_sample() -> None:
    if not SAMPLE_PDF.is_file():
        fail("the fictional sample PDF is missing")
    data = SAMPLE_PDF.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if len(data) != SAMPLE_BYTES or digest != SAMPLE_SHA256:
        fail("the fictional sample PDF does not match the checked-in recording fixture")
    print(f"Sample PDF: {SAMPLE_PDF.relative_to(ROOT)}")
    print(f"Sample bytes: {len(data)}")
    print(f"Sample SHA-256: {digest}")


def confirm_safe_data_dir() -> None:
    resolved = str(DATA_DIR.resolve()).lower()
    if any(marker in resolved for marker in FORBIDDEN_MARKERS):
        fail("the showcase data directory resolved to a forbidden path")
    if DATA_DIR.resolve() == (ROOT / "data" / "serving").resolve():
        fail("data/serving is refused for recording preparation")


def start_if_needed() -> str:
    if showcase_running():
        print("Showcase: already running")
        return "already_running"
    print("Showcase: starting offline runtime")
    completed = subprocess.run(
        [python_bin(), "-m", "contractiq.showcase", "start", "--detach"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "start failed").strip()
        fail(detail)
    if "OPENROUTER" in (completed.stdout + completed.stderr):
        fail("start output mentioned a provider key; refusing to continue")
    print("Showcase: started in offline mode")
    return "started"


def confirm_runtime() -> dict:
    health = get_json("/health")
    ready = get_json("/ready")
    if health.get("status") != "ok":
        fail("health endpoint did not return ok")
    if ready.get("status") != "ready":
        fail("ready endpoint did not return ready")
    session = get_json("/showcase/session")
    if session.get("mode") != "offline" or session.get("simulated") is not True:
        fail("the running showcase is not in offline demonstration mode")
    if session.get("sample_filename") != SAMPLE_PDF.name:
        fail("the showcase session did not report the fictional sample filename")
    documents = get_json("/showcase/documents").get("documents")
    if not isinstance(documents, list):
        fail("the showcase document list was unavailable")
    if KEY_FILE.is_file():
        mode = KEY_FILE.stat().st_mode & 0o777
        if mode != 0o600:
            fail("the local showcase key file is not mode 0600")
        print("API key file: present, mode 0600, value not printed")
    else:
        fail("the local showcase key file is missing")
    print("Health: ok")
    print("Ready: ready")
    print("Mode: offline demonstration")
    print(f"Workspace documents: {len(documents)}")
    if documents:
        print("The workspace already contains contracts. Reset only if the recording needs an empty opening shot.")
    else:
        print("The workspace is empty and ready for the sample-agreement shot.")
    return session


def main() -> None:
    confirm_safe_data_dir()
    confirm_sample()
    start_if_needed()
    confirm_runtime()
    print(f"Browser URL: {BASE}/")
    print("Live provider calls: not started")
    print("Showcase data: not deleted")
    print("Open the URL in a desktop browser window at least 1280 pixels wide.")


if __name__ == "__main__":
    main()
