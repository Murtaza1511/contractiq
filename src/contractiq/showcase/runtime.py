"""Start and stop the local showcase API and worker."""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

from contractiq.api.store import ServingStore
from contractiq.ops.permissions import prepare_serving_tree
from contractiq.showcase.paths import (
    REPO_ROOT,
    SAMPLE_PDF,
    ShowcasePathError,
    key_path,
    pid_path,
    resolve_data_dir,
    serving_dir,
)

HOST = "127.0.0.1"
DEFAULT_PORT = 8765


class ShowcaseRuntimeError(RuntimeError):
    """The local showcase runtime could not start or stop cleanly."""


def python_bin() -> str:
    venv = REPO_ROOT / ".venv" / "bin" / "python"
    if venv.is_file():
        return str(venv)
    return sys.executable


def check_dependencies() -> None:
    missing = [name for name in ("fastapi", "httpx", "pypdfium2", "uvicorn") if not _importable(name)]
    if missing:
        raise ShowcaseRuntimeError("missing dependencies: " + ", ".join(missing))
    if not SAMPLE_PDF.is_file():
        raise ShowcaseRuntimeError("the fictional showcase PDF is missing")


def _importable(name: str) -> bool:
    try:
        __import__(name)
    except ImportError:
        return False
    return True


def showcase_env(*, data_dir: Path, provider: str, port: int) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    env["CONTRACTIQ_DATA_DIR"] = str(data_dir)
    env["CONTRACTIQ_DATABASE_BACKEND"] = "sqlite"
    env["CONTRACTIQ_OBJECT_STORAGE_BACKEND"] = "local"
    env["CONTRACTIQ_REQUIRE_TLS"] = "false"
    env["CONTRACTIQ_BACKUP_ENCRYPT"] = "false"
    env["CONTRACTIQ_SERVING_BUDGET_USD"] = env.get("CONTRACTIQ_SERVING_BUDGET_USD") or "1"
    env["CONTRACTIQ_EXTRACTION_PROVIDER"] = provider
    env["CONTRACTIQ_MIN_FREE_BYTES"] = env.get("CONTRACTIQ_MIN_FREE_BYTES") or "20971520"
    env["CONTRACTIQ_LOG_LEVEL"] = env.get("CONTRACTIQ_LOG_LEVEL") or "INFO"
    if provider == "offline":
        env["OPENROUTER_API_KEY"] = ""
    env["CONTRACTIQ_SHOWCASE_PORT"] = str(port)
    env["CONTRACTIQ_SHOWCASE_UI"] = "true"
    return env


def initialize(data_dir: Path) -> Path:
    data_dir = resolve_data_dir(data_dir)
    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(data_dir, 0o700)
    serving = serving_dir(data_dir)
    prepare_serving_tree(serving)
    return data_dir


def ensure_api_key(data_dir: Path) -> Path:
    path = key_path(data_dir)
    if path.is_file() and path.stat().st_size > 0:
        os.chmod(path, 0o600)
        return path
    store = ServingStore(serving_dir(data_dir) / "serving.sqlite")
    _key_id, plaintext = store.create_key("showcase", "local-demo")
    path.write_text(plaintext + "\n", encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((HOST, port)) == 0


def read_pids(data_dir: Path) -> dict[str, int]:
    path = pid_path(data_dir)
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


def already_running(data_dir: Path) -> bool:
    pids = read_pids(data_dir)
    return any(process_alive(pid) for pid in pids.values())


def wait_ready(port: int, timeout_s: float = 20.0) -> None:
    deadline = time.time() + timeout_s
    url = f"http://{HOST}:{port}/ready"
    while time.time() < deadline:
        try:
            response = httpx.get(url, timeout=1.0)
            if response.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise ShowcaseRuntimeError("API did not become ready")


def start(
    *,
    data_dir: Path | None = None,
    provider: str = "offline",
    port: int = DEFAULT_PORT,
    detach: bool = False,
) -> dict[str, object]:
    os.umask(0o077)
    check_dependencies()
    if free_bytes(REPO_ROOT) < 20 * 1024 * 1024:
        raise ShowcaseRuntimeError("less than 20 MiB of disk space is free")
    if provider not in {"offline", "openrouter"}:
        raise ShowcaseRuntimeError("provider must be offline or openrouter")
    data_dir = initialize(data_dir)
    if already_running(data_dir):
        raise ShowcaseRuntimeError("showcase processes are already running")
    if port_open(port):
        raise ShowcaseRuntimeError(f"port {port} is already in use")
    if provider == "openrouter" and not os.environ.get("OPENROUTER_API_KEY"):
        raise ShowcaseRuntimeError("OPENROUTER_API_KEY is required for live extraction")
    env = showcase_env(data_dir=data_dir, provider=provider, port=port)
    log_dir = data_dir / "logs"
    log_dir.mkdir(mode=0o700, exist_ok=True)
    api_log = open(log_dir / "api.log", "ab")
    worker_log = open(log_dir / "worker.log", "ab")
    api = subprocess.Popen(
        [
            python_bin(),
            "-m",
            "uvicorn",
            "contractiq.api.main:create_app",
            "--factory",
            "--host",
            HOST,
            "--port",
            str(port),
        ],
        cwd=REPO_ROOT,
        env=env,
        stdout=api_log,
        stderr=subprocess.STDOUT,
    )
    try:
        wait_ready(port)
        prepare_serving_tree(serving_dir(data_dir))
        key_file = ensure_api_key(data_dir)
        worker = subprocess.Popen(
            [python_bin(), "-m", "contractiq.api.worker"],
            cwd=REPO_ROOT,
            env=env,
            stdout=worker_log,
            stderr=subprocess.STDOUT,
        )
    except Exception:
        api.send_signal(signal.SIGTERM)
        api.wait(timeout=10)
        api_log.close()
        worker_log.close()
        raise
    pid_path(data_dir).write_text(
        json.dumps({"api": api.pid, "worker": worker.pid, "port": port, "provider": provider}),
        encoding="utf-8",
    )
    info = {
        "data_dir": str(data_dir),
        "api": f"http://{HOST}:{port}",
        "ui": f"http://{HOST}:{port}/",
        "provider": provider,
        "simulated": provider == "offline",
        "sample_pdf": str(SAMPLE_PDF),
        "api_key_file": str(key_file),
        "api_pid": api.pid,
        "worker_pid": worker.pid,
    }
    if detach:
        return info
    print_startup(info)
    try:
        while True:
            if api.poll() is not None or worker.poll() is not None:
                raise ShowcaseRuntimeError("a showcase process exited")
            time.sleep(0.5)
    except KeyboardInterrupt:
        stop(data_dir)
    return info


def print_startup(info: dict[str, object]) -> None:
    mode = "SIMULATED offline extraction" if info["simulated"] else "live OpenRouter extraction"
    print("ContractIQ showcase is running.")
    print(f"UI: {info['ui']}")
    print(f"API: {info['api']}")
    print(f"Mode: {mode}")
    print(f"Data directory: {info['data_dir']}")
    print(f"Sample PDF: {info['sample_pdf']}")
    print(f"API key file: {info['api_key_file']} (value not printed)")
    print("Stop with: .venv/bin/python -m contractiq.showcase stop")
    print("Browser demo: open the UI URL, then run the fictional sample contract.")
    print("Command-line demo: .venv/bin/python -m contractiq.showcase demo")


def reset(data_dir: Path | None = None) -> Path:
    """Clear showcase documents and jobs. Live and authoritative paths are refused."""
    data_dir = resolve_data_dir(data_dir)
    if already_running(data_dir):
        raise ShowcaseRuntimeError("stop the showcase before resetting its data")
    serving = serving_dir(data_dir)
    if serving.exists():
        shutil.rmtree(serving)
    key = key_path(data_dir)
    if key.exists():
        key.unlink()
    stale_pids = pid_path(data_dir)
    if stale_pids.exists():
        stale_pids.unlink()
    return initialize(data_dir)


def stop(data_dir: Path | None = None) -> None:
    data_dir = resolve_data_dir(data_dir)
    pids = read_pids(data_dir)
    for name in ("worker", "api"):
        pid = pids.get(name)
        if pid and process_alive(pid):
            os.kill(pid, signal.SIGTERM)
    deadline = time.time() + 10
    for pid in pids.values():
        while process_alive(pid) and time.time() < deadline:
            time.sleep(0.1)
        if process_alive(pid):
            os.kill(pid, signal.SIGKILL)
    path = pid_path(data_dir)
    if path.exists():
        path.unlink()


def free_bytes(path: Path) -> int:
    usage = shutil.disk_usage(path)
    return int(usage.free)
