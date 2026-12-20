"""Static checks that do not reformat the codebase."""

from __future__ import annotations

import ast
import compileall
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "requirements.lock"
RUNTIME = ROOT / "requirements.runtime.txt"
COMPOSE = ROOT / "compose.yaml"
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


def _fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def check_compile() -> None:
    ok = compileall.compile_dir(ROOT / "src", quiet=1) and compileall.compile_dir(ROOT / "tests", quiet=1)
    if not ok:
        _fail("Python compile check failed.")
    print("compile_ok")


def check_imports() -> None:
    sys.path.insert(0, str(ROOT / "src"))
    import contractiq.api.main  # noqa: F401
    import contractiq.api.worker  # noqa: F401
    import contractiq.ops.health  # noqa: F401

    print("import_ok")


def _lock_pins() -> dict[str, str]:
    pins: dict[str, str] = {}
    current: str | None = None
    hashed = False
    for raw in LOCK.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("--hash="):
            hashed = True
            continue
        match = re.match(r"^([A-Za-z0-9_.-]+)==([^\s\\]+)", line)
        if not match:
            _fail(f"Unrecognised lock line: {line}")
        if current is not None and not hashed:
            _fail(f"{current} is missing a hash in requirements.lock")
        current = match.group(1).lower().replace("_", "-").replace(".", "-")
        pins[current] = match.group(2)
        hashed = False
    if current is not None and not hashed:
        _fail(f"{current} is missing a hash in requirements.lock")
    return pins


def check_lock_consistency() -> None:
    pins = _lock_pins()
    runtime: dict[str, str] = {}
    for raw in RUNTIME.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, version = line.split("==", 1)
        runtime[name.lower().replace("_", "-").replace(".", "-")] = version
    if runtime != pins:
        missing = sorted(set(runtime) - set(pins))
        extra = sorted(set(pins) - set(runtime))
        mismatched = sorted(name for name in runtime.keys() & pins.keys() if runtime[name] != pins[name])
        _fail(f"Lock mismatch missing={missing} extra={extra} mismatched={mismatched}")
    print(f"lock_ok packages={len(pins)}")


def check_yaml() -> None:
    for path in (COMPOSE, WORKFLOW):
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            _fail(f"{path.name} did not parse as a mapping")
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    permissions = workflow.get("permissions") or {}
    if permissions.get("contents") != "read":
        _fail("CI workflow must set permissions.contents to read")
    if "secrets." in WORKFLOW.read_text(encoding="utf-8"):
        _fail("CI workflow must not reference repository secrets")
    print("yaml_ok")


def check_compose_separation() -> None:
    payload = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    services = payload["services"]
    api_env = services["api"].get("env_file") or []
    worker_env = services["worker"].get("env_file") or []
    if "docker/staging.worker.env" in api_env:
        _fail("API service must not load the worker provider env file")
    if "docker/staging.worker.env" not in worker_env:
        _fail("Worker service must load the worker provider env file")
    if services["api"].get("user") != "10001:10001" or services["worker"].get("user") != "10001:10001":
        _fail("API and worker must run as uid 10001")
    if "healthcheck" not in services["api"] or "healthcheck" not in services["worker"]:
        _fail("API and worker health checks must remain configured")
    print("compose_ok")


def check_workflow_syntax_tree() -> None:
    ast.parse((ROOT / "scripts" / "ci" / "static_checks.py").read_text(encoding="utf-8"))
    print("scripts_ok")


def main() -> int:
    check_compile()
    check_imports()
    check_lock_consistency()
    check_yaml()
    check_compose_separation()
    check_workflow_syntax_tree()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
