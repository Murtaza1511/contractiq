"""S10.3 capture harness. Records isolated offline showcase scenes. Does not assemble the master video."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

VIDEO_ROOT = Path(__file__).resolve().parent
REPO_ROOT = VIDEO_ROOT.parent
if str(VIDEO_ROOT) not in sys.path:
    sys.path.insert(0, str(VIDEO_ROOT))

from capture.scenes import SCENE_FUNCS, CaptureError, CaptureState, record_scene

HOST = "127.0.0.1"
PORT = 8766
PROTECTED_PORT = 8765
DATA_DIR = REPO_ROOT / "data" / "video-studio"
PROTECTED_DATA_DIR = REPO_ROOT / "data" / "showcase-demo"
SERVING_DIR = REPO_ROOT / "data" / "serving"
SAMPLE_PDF = REPO_ROOT / "demo" / "fixtures" / "lumen_harbor_services_agreement.pdf"
SAMPLE_SHA256 = "c8654bc272d480d39282754553f3a2ac01f9bc5d8fee2341e6c33be653b7c86a"
SAMPLE_BYTES = 5032
OUTPUT_DIR = VIDEO_ROOT / "output"
SCENES_DIR = OUTPUT_DIR / "scenes"
TMP_DIR = VIDEO_ROOT / "tmp"
VENV_PYTHON = REPO_ROOT / ".venv" / "bin" / "python"
MIN_FREE_BYTES = 200 * 1024 * 1024
CHROME_APP = Path("/Applications/Google Chrome.app")


class PipelineError(RuntimeError):
    """The capture harness could not complete safely."""


def python_bin() -> str:
    if VENV_PYTHON.is_file():
        return str(VENV_PYTHON)
    return sys.executable


def fail(message: str) -> None:
    raise PipelineError(message)


def free_bytes(path: Path) -> int:
    usage = shutil.disk_usage(path)
    return usage.free


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((HOST, port)) == 0


def get_json(port: int, path: str) -> dict:
    request = urllib.request.Request(f"http://{HOST}:{port}{path}", method="GET")
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        fail(f"{path} on port {port} did not return JSON ({exc})")
    if not isinstance(payload, dict):
        fail(f"{path} on port {port} returned an unexpected payload")
    return payload


def pid_file(data_dir: Path) -> Path:
    return data_dir / "showcase.pids"


def read_pids(data_dir: Path) -> dict[str, int]:
    path = pid_file(data_dir)
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return {str(key): int(value) for key, value in payload.items() if str(value).isdigit()}


def process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def snapshot_tree(root: Path, *, ignore_runtime_noise: bool = False) -> list[dict[str, object]]:
    if not root.exists():
        return []
    rows = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if ignore_runtime_noise and (
            relative.parts[:1] == ("logs",)
            or path.name in {"worker.json", "showcase.pids"}
            or path.suffix in {".log", ".sqlite-wal", ".sqlite-shm"}
        ):
            continue
        if path.name == ".demo-api-key":
            rows.append({"path": str(path.relative_to(REPO_ROOT)), "present": True, "hashed": False})
            continue
        rows.append(
            {
                "path": str(path.relative_to(REPO_ROOT)),
                "size": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    return rows


def verify_sample() -> None:
    if not SAMPLE_PDF.is_file():
        fail("sample PDF is missing")
    if SAMPLE_PDF.stat().st_size != SAMPLE_BYTES:
        fail("sample PDF size does not match the frozen fixture")
    digest = sha256_file(SAMPLE_PDF)
    if digest != SAMPLE_SHA256:
        fail("sample PDF SHA-256 does not match the frozen fixture")


def verify_environment() -> None:
    if free_bytes(REPO_ROOT) < MIN_FREE_BYTES:
        fail("less than 200 MiB of disk space is free")
    if not CHROME_APP.is_dir():
        fail("Google Chrome is not installed at /Applications/Google Chrome.app")
    try:
        import playwright  # noqa: F401
    except ImportError:
        fail("Python Playwright is not installed in this interpreter")


def verify_session(port: int) -> dict:
    health = get_json(port, "/health")
    ready = get_json(port, "/ready")
    session = get_json(port, "/showcase/session")
    if health.get("status") != "ok":
        fail(f"port {port} /health is not ok")
    if ready.get("status") not in {"ok", "ready"}:
        fail(f"port {port} /ready is not ready")
    if session.get("mode") != "offline" or session.get("simulated") is not True:
        fail(f"port {port} session is not offline")
    if session.get("extraction_provider") != "offline":
        fail(f"port {port} extraction provider is not offline")
    if session.get("sample_filename") != SAMPLE_PDF.name:
        fail(f"port {port} sample filename is unexpected")
    if session.get("field_count") != 13:
        fail(f"port {port} field_count is not 13")
    if session.get("schema_version") != "1.0.0":
        fail(f"port {port} schema_version is not 1.0.0")
    return session


def documents_on(port: int) -> list[dict]:
    payload = get_json(port, "/showcase/documents")
    documents = payload.get("documents")
    if not isinstance(documents, list):
        fail("document list is unavailable")
    return documents


def start_isolated_showcase() -> bool:
    """Start port 8766 if needed. Return True only when this process owns it."""
    if DATA_DIR.resolve() == PROTECTED_DATA_DIR.resolve():
        fail("video studio data directory must not be the existing showcase directory")
    if port_open(PORT):
        pids = read_pids(DATA_DIR)
        if not pids or not all(process_alive(pid) for pid in (pids.get("api", 0), pids.get("worker", 0))):
            fail("port 8766 is already in use by an unrelated process")
        verify_session(PORT)
        return False
    if any(process_alive(pid) for pid in read_pids(DATA_DIR).values()):
        fail("video-studio pid file points at live processes but port 8766 is closed")
    command = [
        python_bin(),
        "-m",
        "contractiq.showcase",
        "start",
        "--detach",
        "--port",
        str(PORT),
        "--data-dir",
        str(DATA_DIR),
    ]
    completed = subprocess.run(
        command,
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "showcase start failed").strip().splitlines()
        fail(detail[-1] if detail else "showcase start failed")
    deadline = time.time() + 20
    while time.time() < deadline:
        if port_open(PORT):
            try:
                verify_session(PORT)
                return True
            except PipelineError:
                time.sleep(0.2)
                continue
        time.sleep(0.2)
    fail("isolated showcase on port 8766 did not become ready")
    return True


def stop_owned_showcase(owned: bool) -> None:
    if not owned:
        return
    subprocess.run(
        [
            python_bin(),
            "-m",
            "contractiq.showcase",
            "stop",
            "--data-dir",
            str(DATA_DIR),
        ],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def inspect_ready_payload() -> None:
    ready = get_json(PORT, "/ready")
    if not ready:
        fail("/ready returned an empty payload")


def write_report(payload: dict) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUTPUT_DIR / "capture_report.json"
    json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# S10.3 capture report",
        "",
        f"- Status: {payload['status']}",
        f"- Isolated showcase: `{payload['base_url']}`",
        f"- Data directory: `{payload['data_dir']}`",
        f"- Sample SHA-256: `{payload['sample_sha256']}`",
        f"- Owned port 8766 process: {payload['owned_showcase']}",
        f"- Protected port 8765 untouched: {payload['protected_showcase_untouched']}",
        f"- Protected showcase data untouched: {payload['protected_data_untouched']}",
        "",
        "## Scenes",
        "",
    ]
    for scene in payload.get("scenes", []):
        lines.append(f"{scene['order']}. {scene['title']} — `{scene['scene_id']}`")
        for limitation in scene.get("limitations") or []:
            lines.append(f"   - Limitation: {limitation}")
    if payload.get("error"):
        lines.extend(["", f"Error: {payload['error']}"])
    (OUTPUT_DIR / "capture_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run() -> int:
    owned = False
    scenes = []
    error = None
    protected_before = snapshot_tree(PROTECTED_DATA_DIR, ignore_runtime_noise=True)
    serving_before = snapshot_tree(SERVING_DIR, ignore_runtime_noise=True)
    protected_pids_before = read_pids(PROTECTED_DATA_DIR)
    try:
        verify_environment()
        verify_sample()
        if not port_open(PROTECTED_PORT):
            fail("existing showcase on port 8765 is not running; capture will not start or replace it")
        verify_session(PROTECTED_PORT)
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        SCENES_DIR.mkdir(parents=True, exist_ok=True)
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        owned = start_isolated_showcase()
        inspect_ready_payload()
        session = verify_session(PORT)
        existing = documents_on(PORT)
        if existing:
            fail(
                "data/video-studio already contains documents. "
                "Empty-workspace capture requires an empty isolated workspace. "
                "The harness does not reset data automatically."
            )

        from playwright.sync_api import sync_playwright

        state = CaptureState(base_url=f"http://{HOST}:{PORT}")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            try:
                for capture_fn in SCENE_FUNCS:
                    result = record_scene(
                        browser,
                        tmp_dir=TMP_DIR,
                        output_dir=SCENES_DIR,
                        capture_fn=capture_fn,
                        state=state,
                    )
                    scenes.append(result.to_dict())
                    print(f"captured {result.order:02d} {result.scene_id}")
            finally:
                browser.close()

        if [scene["order"] for scene in scenes] != list(range(1, 9)):
            fail("captured scenes are not in the required order")
        for scene in scenes:
            video = Path(scene["video"])
            still = Path(scene["still"])
            if not video.is_file() or video.stat().st_size <= 0:
                fail(f"missing or empty video for {scene['scene_id']}")
            if not still.is_file() or still.stat().st_size <= 0:
                fail(f"missing or empty still for {scene['scene_id']}")

        protected_after = snapshot_tree(PROTECTED_DATA_DIR, ignore_runtime_noise=True)
        serving_after = snapshot_tree(SERVING_DIR, ignore_runtime_noise=True)
        protected_pids_after = read_pids(PROTECTED_DATA_DIR)
        protected_untouched = (
            protected_before == protected_after
            and serving_before == serving_after
            and protected_pids_before == protected_pids_after
            and port_open(PROTECTED_PORT)
        )
        if not protected_untouched:
            fail("protected showcase data or the port 8765 process changed during capture")
        verify_session(PROTECTED_PORT)

        report = {
            "status": "ok",
            "phase": "S10.3",
            "base_url": f"http://{HOST}:{PORT}",
            "data_dir": "data/video-studio",
            "sample_filename": SAMPLE_PDF.name,
            "sample_sha256": SAMPLE_SHA256,
            "session": {
                "mode": session.get("mode"),
                "simulated": session.get("simulated"),
                "extraction_provider": session.get("extraction_provider"),
                "sample_filename": session.get("sample_filename"),
                "schema_version": session.get("schema_version"),
                "field_count": session.get("field_count"),
            },
            "owned_showcase": owned,
            "protected_showcase_untouched": True,
            "protected_data_untouched": True,
            "viewport": {"width": 1440, "height": 900, "device_scale_factor": 2},
            "browser": "Google Chrome via Playwright channel=chrome",
            "scenes": scenes,
            "disk_free_bytes": free_bytes(REPO_ROOT),
        }
        write_report(report)
        print("S10.3 capture complete.")
        print(f"scenes: {len(scenes)}")
        print(f"output: {SCENES_DIR}")
        print("protected showcase on 8765: untouched")
        return 0
    except Exception as exc:
        error = str(exc)
        write_report(
            {
                "status": "failed",
                "phase": "S10.3",
                "base_url": f"http://{HOST}:{PORT}",
                "data_dir": "data/video-studio",
                "sample_sha256": SAMPLE_SHA256,
                "owned_showcase": owned,
                "protected_showcase_untouched": snapshot_tree(PROTECTED_DATA_DIR, ignore_runtime_noise=True) == protected_before,
                "protected_data_untouched": snapshot_tree(PROTECTED_DATA_DIR, ignore_runtime_noise=True) == protected_before,
                "scenes": scenes,
                "error": error,
            }
        )
        print(f"S10.3 capture failed: {error}", file=sys.stderr)
        return 1
    finally:
        stop_owned_showcase(owned)


def main() -> None:
    raise SystemExit(run())


if __name__ == "__main__":
    main()
