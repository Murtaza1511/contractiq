"""Phase 16.6 exit codes and alert semantics. Temporary directories only."""

import json
import os
import stat
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from test_operations_16_5 import (
    _backup,
    _check,
    _diagnose,
    _env,
    _fresh,
    _job,
    _tree,
)
from contractiq.ops.health import (
    EXIT_ALERTS,
    EXIT_HEALTHY,
    EXIT_PERMISSIONS,
    EXIT_SKIPPED,
    EXIT_UNABLE,
    HealthLock,
    main,
)

KEY = "sk-or-v1-phase166-do-not-log"
TEXT = "PHASE16_6_CONTRACT_TEXT"
OLD = "2020-01-01T00:00:00+00:00"


def _payload(completed: subprocess.CompletedProcess[str]) -> dict:
    assert KEY not in completed.stdout + completed.stderr
    assert TEXT not in completed.stdout + completed.stderr
    return json.loads(completed.stdout)


def test_exit_codes_are_distinct(tmp_path: Path) -> None:
    healthy_root = tmp_path / "healthy"
    healthy_root.mkdir()
    healthy = _tree(healthy_root)
    _fresh(healthy)
    ok = _check(healthy.parent, tmp_path)
    ok_body = _payload(ok)
    assert ok.returncode == EXIT_HEALTHY
    assert ok_body["outcome"] == "healthy"
    assert ok_body["exit_code"] == 0
    assert ok_body["alerts"] == []
    assert ok_body["notification"] == "unchanged"

    empty = tmp_path / "empty" / "data"
    (empty / "serving").mkdir(parents=True)
    alerts = _check(empty, tmp_path)
    alerts_body = _payload(alerts)
    assert alerts.returncode == EXIT_ALERTS
    assert alerts_body["outcome"] == "alerts"
    assert alerts_body["exit_code"] == 1
    assert alerts_body["alerts"]

    held = HealthLock(healthy / ".health.lock")
    assert held.acquire() is True
    try:
        skipped = _check(healthy.parent, tmp_path)
    finally:
        held.release()
    skipped_body = _payload(skipped)
    assert skipped.returncode == EXIT_SKIPPED
    assert skipped_body["outcome"] == "skipped"
    assert skipped_body["exit_code"] == 2
    assert skipped_body["alerts"] == []
    assert skipped.returncode != ok.returncode

    env = _env(tmp_path / "missing-config")
    env["CONTRACTIQ_SERVING_BUDGET_USD"] = KEY
    configured = subprocess.run(
        [sys.executable, "-m", "contractiq.ops.health", "--check"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    configured_body = _payload(configured)
    assert configured.returncode == EXIT_PERMISSIONS
    assert configured_body["outcome"] == "permissions"
    assert configured_body["reason"] == "configuration_invalid"
    assert configured_body["error_type"] == "ValidationError"
    assert "not-a-decimal" not in configured.stdout
    assert (tmp_path / "missing-config").exists() is False

    usage = subprocess.run(
        [sys.executable, "-m", "contractiq.ops.health", "--not-a-flag"],
        cwd=tmp_path,
        env=_env(tmp_path / "usage"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert usage.returncode == 64
    assert usage.returncode not in {EXIT_HEALTHY, EXIT_ALERTS, EXIT_SKIPPED, EXIT_UNABLE, EXIT_PERMISSIONS}


def test_service_user_mismatch_exits_permissions(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    env = _env(serving.parent)
    env["CONTRACTIQ_SERVICE_USER"] = "not-the-current-user"
    completed = subprocess.run(
        [sys.executable, "-m", "contractiq.ops.health", "--check"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    body = _payload(completed)
    assert completed.returncode == EXIT_PERMISSIONS
    assert body["outcome"] == "permissions"
    assert body["alerts"] == []
    assert body["permission_failures"] == ["service_user"]
    assert "not-the-current-user" not in completed.stdout


def test_missing_and_inaccessible_storage_stay_structured(tmp_path: Path) -> None:
    absent = tmp_path / "absent-data"
    missing = _check(absent, tmp_path)
    missing_body = _payload(missing)
    assert missing.returncode == EXIT_ALERTS
    assert absent.exists() is False
    assert missing_body["database_reason"] == "missing"
    assert missing_body["disk"] == "unavailable"
    assert missing_body["disk_reason"] == "missing"
    assert "database_unavailable" in missing_body["alerts"]
    assert "disk_unavailable" in missing_body["alerts"]
    assert str(absent) not in missing.stdout

    parent = tmp_path / "hidden"
    serving = parent / "serving"
    serving.mkdir(parents=True)
    os.chmod(parent, 0)
    try:
        hidden = _check(parent, tmp_path)
    finally:
        os.chmod(parent, 0o700)
    hidden_body = _payload(hidden)
    assert hidden.returncode == EXIT_ALERTS
    assert hidden_body["database_reason"] == "inaccessible"
    assert hidden_body["database_reason"] != "missing"
    assert "Permission" not in hidden.stdout
    assert list(serving.iterdir()) == []


def test_inaccessible_database_does_not_stop_the_other_checks(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    database = serving / "serving.sqlite"
    os.chmod(database, 0)
    try:
        report = _diagnose(serving)
    finally:
        os.chmod(database, 0o600)
    assert report["database"] == "unavailable"
    assert report["database_reason"] == "inaccessible"
    assert report["worker"] == "running"
    assert report["last_backup_status"] == "ok"
    assert report["alerts"] == ["database_unavailable"]


def test_inaccessible_and_malformed_backup_status(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    backups = serving / "backups"
    os.chmod(backups, 0)
    try:
        blocked = _diagnose(serving)
    finally:
        os.chmod(backups, 0o700)
    assert blocked["last_backup_status"] == "inaccessible"
    assert blocked["backup_reason"] == "inaccessible"
    assert blocked["database"] == "ok"
    assert blocked["worker"] == "running"
    assert blocked["alerts"] == ["backup_inaccessible"]

    (backups / "latest.json").write_text("{", encoding="utf-8")
    malformed = _diagnose(serving)
    assert malformed["last_backup_status"] == "malformed"
    assert malformed["backup_reason"] == "malformed"
    assert malformed["alerts"] == ["backup_malformed"]
    (backups / "latest.json").write_text(json.dumps({"status": "purple", "note": TEXT}), encoding="utf-8")
    status = _diagnose(serving)
    assert status["last_backup_status"] == "malformed"
    assert status["backup_reason"] == "status"
    assert TEXT not in json.dumps(status)
    assert status["alerts"] == ["backup_malformed"]


def test_permission_error_and_stale_pid(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)

    def denied(_pid: int, _signal: int) -> None:
        raise PermissionError

    monkeypatch.setattr("contractiq.ops.health.os.kill", denied)
    monkeypatch.setattr("contractiq.ops.health._process_uid", lambda _pid: os.getuid() + 1)
    denied_report = _diagnose(serving)
    assert denied_report["worker"] == "not_owned"
    assert denied_report["worker_process"] == "present"
    assert denied_report["worker_owner"] == "other"
    assert denied_report["worker_responsive"] == "not_checked"
    assert denied_report["alerts"] == ["worker_not_owned"]

    monkeypatch.undo()
    (serving / "worker.json").write_text(json.dumps({"pid": 2_000_000_000}), encoding="utf-8")
    stale = _diagnose(serving)
    assert stale["worker"] == "stale"
    assert stale["worker_process"] == "absent"
    assert stale["worker_owner"] == "unknown"
    assert stale["alerts"] == ["worker_stopped"]


def test_running_row_is_not_proof_the_process_is_alive(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _backup(serving, "ok", datetime.now(UTC).isoformat())
    _job(serving, "running-job", "running", datetime.now(UTC).isoformat())
    report = _diagnose(serving)
    assert report["worker"] == "stopped"
    assert report["worker_activity"] == "leased"
    assert report["worker_responsive"] == "not_running"
    assert report["alerts"] == ["worker_stopped"]


def test_resolved_backup_clears_and_failed_jobs_stay_unresolved(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    moment = datetime.now(UTC).isoformat()
    _job(serving, "done", "completed", moment)
    _job(serving, "local", "failed", moment, "invalid_pdf")
    quiet = _diagnose(serving)
    assert quiet["failed_jobs"] == 1
    assert quiet["local_failures"] == 1
    assert quiet["provider_failures"] == 0
    assert quiet["alerts"] == []
    assert quiet["alert_groups"]["events"] == []
    assert quiet["alert_groups"]["unresolved"] == []

    _job(serving, "provider", "failed", OLD, "provider_error")
    _backup(serving, "failed", moment)
    first = _diagnose(serving)
    assert first["alerts"] == ["backup_failed", "provider_failures"]
    assert first["alert_groups"]["current"] == ["backup_failed"]
    assert first["alert_groups"]["unresolved"] == ["provider_failures"]
    assert first["alert_groups"]["counters"]["local_failures"] == 1
    again = _diagnose(serving)
    assert again["alerts"] == first["alerts"]
    _backup(serving, "ok", datetime.now(UTC).isoformat())
    resolved = _diagnose(serving)
    assert "backup_failed" not in resolved["alerts"]
    assert resolved["alerts"] == ["provider_failures"]
    assert resolved["failed_jobs"] == 2


def test_notification_failure_keeps_the_health_result(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    (serving / "health-alerts.jsonl").mkdir()
    completed = _check(serving.parent, tmp_path)
    body = _payload(completed)
    assert completed.returncode == EXIT_HEALTHY
    assert body["outcome"] == "healthy"
    assert body["alerts"] == []
    assert body["notification"] == "failed"
    assert body["notification_error"]
    assert str(serving) not in body["notification_error"]
    assert list((serving / "health-alerts.jsonl").iterdir()) == []


def test_timeout_releases_the_lock_and_does_not_exit_healthy(tmp_path: Path) -> None:
    data = tmp_path / "data"
    serving = data / "serving"
    serving.mkdir(parents=True)
    script = """
import time
import contractiq.ops.health as health
health.HEALTH_TIMEOUT_SECONDS = 1

def slow(*_args, **_kwargs):
    time.sleep(30)
    raise AssertionError("alarm did not stop the check")

health.diagnose = slow
health.main(["--check"])
"""
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env=_env(data),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert completed.returncode == EXIT_UNABLE
    body = _payload(completed)
    assert body["outcome"] == "unable"
    assert body["alerts"] == ["health_check_timeout"]
    assert body["exit_code"] == 3
    lock = HealthLock(serving / ".health.lock")
    assert lock.acquire() is True
    lock.release()
    assert stat.S_IMODE((serving / ".health.lock").stat().st_mode) == 0o600


def test_alert_file_has_no_secret_and_check_does_not_create_serving(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    env = _env(serving.parent)
    env["OPENROUTER_API_KEY"] = KEY
    (serving / "worker.json").unlink()
    completed = subprocess.run(
        [sys.executable, "-m", "contractiq.ops.health", "--check"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    body = _payload(completed)
    assert completed.returncode == EXIT_ALERTS
    recorded = (serving / "health-alerts.jsonl").read_text(encoding="utf-8")
    assert KEY not in recorded
    assert TEXT not in recorded
    assert "worker_stopped" in recorded
    assert body["outcome"] == "alerts"
    assert stat.S_IMODE((serving / "health-alerts.jsonl").stat().st_mode) == 0o600

    missing = tmp_path / "not-created"
    monkeypatch.setenv("CONTRACTIQ_DATA_DIR", str(missing))
    monkeypatch.setenv("CONTRACTIQ_MIN_FREE_BYTES", "1")
    monkeypatch.delenv("CONTRACTIQ_SERVING_BUDGET_USD", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(SystemExit) as caught:
        main(["--check"])
    assert caught.value.code == EXIT_ALERTS
    assert missing.exists() is False
