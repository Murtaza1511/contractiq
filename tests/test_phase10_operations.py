"""Process boundaries for the API and the worker. No provider call."""

import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

from contractiq.ops.permissions import prepare_serving_tree


def _child_env(data_dir: Path, **extra: str) -> dict[str, str]:
    src = str(Path(__file__).resolve().parents[1] / "src")
    current = os.environ.get("PYTHONPATH", "")
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(data_dir),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "CONTRACTIQ_DATA_DIR": str(data_dir),
        "PYTHONPATH": src if not current else src + os.pathsep + current,
    }
    env.update(extra)
    return env


def test_api_process_does_not_import_the_provider_client(tmp_path: Path) -> None:
    script = tmp_path / "check_api.py"
    script.write_text(
        textwrap.dedent(
            """
            import sys
            from pathlib import Path

            from contractiq.api.main import create_app
            from contractiq.config import Settings

            create_app(Settings(data_dir=Path(sys.argv[1]), openrouter_api_key=""))
            if "contractiq.extraction.openrouter" in sys.modules:
                raise SystemExit("provider client was imported")
            """
        ),
        encoding="utf-8",
    )
    completed = subprocess.run(
        [sys.executable, str(script), str(tmp_path / "data")],
        cwd=tmp_path,
        env=_child_env(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "sk-or-" not in completed.stdout
    assert "sk-or-" not in completed.stderr


def test_worker_clears_status_on_sigterm(tmp_path: Path) -> None:
    prepare_serving_tree(tmp_path / "serving")
    process = subprocess.Popen(
        [sys.executable, "-m", "contractiq.api.worker"],
        cwd=tmp_path,
        env=_child_env(
            tmp_path,
            OPENROUTER_API_KEY="local-test-key",
            CONTRACTIQ_SERVING_BUDGET_USD="1",
        ),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    status = tmp_path / "serving" / "worker.json"
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and not status.is_file():
        if process.poll() is not None:
            stdout, stderr = process.communicate()
            raise AssertionError(f"worker exited early\n{stdout}\n{stderr}")
        time.sleep(0.05)
    assert status.is_file()
    process.send_signal(signal.SIGTERM)
    stdout, stderr = process.communicate(timeout=15)
    assert process.returncode == 0
    assert not status.exists()
    combined = f"{stdout}\n{stderr}"
    assert "local-test-key" not in combined
    assert "sk-or-" not in combined
    assert "worker_shutdown_requested" in combined
