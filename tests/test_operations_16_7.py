"""Phase 16.7 alert lifecycle, classification, and heartbeat. Temporary data only."""

import json
import os
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from test_operations_16_5 import (
    _backup,
    _check,
    _diagnose,
    _fresh,
    _job,
    _tree,
)
from contractiq.ops.health import sync_alert_history, write_worker_status

KEY = "sk-or-v1-phase167-do-not-log"
TEXT = "PHASE16_7_CONTRACT_TEXT"
OLD = "2020-01-01T00:00:00+00:00"
STAMP = "2026-01-01T00:00:00+00:00"


def _events(serving: Path) -> list[dict]:
    path = serving / "health-alerts.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _opened(serving: Path, alert: str) -> int:
    return sum(1 for event in _events(serving) if event["event"] == "opened" and event["alert"] == alert)


def test_alert_opens_once_then_recovers_and_can_recur(tmp_path: Path) -> None:
    serving = tmp_path / "serving"
    serving.mkdir()
    missing = sync_alert_history(serving, ["backup_failed"], now=datetime(2026, 1, 1, tzinfo=UTC))
    assert missing["previous"] == "missing"
    assert missing["transitions"][0]["event"] == "opened"
    assert missing["transitions"][0]["fingerprint"] == "backup_failed"
    for _ in range(5):
        again = sync_alert_history(serving, ["backup_failed"], now=datetime(2026, 1, 2, tzinfo=UTC))
        assert again["transitions"] == []
        assert again["open"] == ["backup_failed"]
    assert _opened(serving, "backup_failed") == 1
    recovered = sync_alert_history(serving, [], now=datetime(2026, 1, 3, tzinfo=UTC))
    assert recovered["transitions"][0]["event"] == "recovered"
    assert recovered["open"] == []
    recurred = sync_alert_history(serving, ["backup_failed"], now=datetime(2026, 1, 4, tzinfo=UTC))
    assert recurred["transitions"][0]["event"] == "opened"
    assert _opened(serving, "backup_failed") == 2
    assert [event["event"] for event in _events(serving)] == ["opened", "recovered", "opened"]
    rendered = (serving / "health-alerts.jsonl").read_text(encoding="utf-8")
    assert KEY not in rendered
    assert TEXT not in rendered


def test_empty_history_is_distinct_from_a_missing_file(tmp_path: Path) -> None:
    serving = tmp_path / "serving"
    serving.mkdir()
    absent = sync_alert_history(serving, [])
    assert absent["previous"] == "missing"
    assert absent["status"] == "missing"
    assert (serving / "health-alerts.jsonl").exists() is False
    (serving / "health-alerts.jsonl").write_text("", encoding="utf-8")
    empty = sync_alert_history(serving, [])
    assert empty["previous"] == "empty"
    assert empty["status"] == "empty"
    assert empty["transitions"] == []
    assert (serving / "health-alerts.jsonl").read_text(encoding="utf-8") == ""


def test_truncated_tail_is_kept_and_a_malformed_line_stops_transitions(tmp_path: Path) -> None:
    serving = tmp_path / "serving"
    serving.mkdir()
    path = serving / "health-alerts.jsonl"
    opened = json.dumps(
        {"event": "opened", "alert": "backup_failed", "fingerprint": "backup_failed", "at": STAMP},
        sort_keys=True,
    )
    fragment = '{"event":"op'
    path.write_bytes((opened + "\n" + fragment).encode("utf-8"))
    first = sync_alert_history(serving, ["backup_failed", "disk_low"], now=datetime(2026, 2, 1, tzinfo=UTC))
    assert first["status"] == "ok"
    assert [item["reason"] for item in first["defects"]] == ["truncated"]
    assert [item["event"] for item in first["transitions"]] == ["opened"]
    assert first["transitions"][0]["alert"] == "disk_low"
    retained = path.read_bytes()
    assert fragment.encode("utf-8") in retained
    second = sync_alert_history(serving, ["backup_failed", "disk_low"])
    assert second["status"] == "malformed"
    assert second["transitions"] == []
    assert second["open"] is None
    assert fragment.encode("utf-8") in path.read_bytes()
    assert path.read_bytes().startswith(retained.split(b"\n", 1)[0])

    middle = tmp_path / "middle"
    middle.mkdir()
    record = middle / "health-alerts.jsonl"
    secret_line = json.dumps({"event": "opened", "alert": KEY, "fingerprint": KEY, "quote": TEXT})
    record.write_text(opened + "\n" + secret_line + "\n" + opened + "\n", encoding="utf-8")
    blocked = sync_alert_history(middle, ["backup_failed", "disk_low"])
    assert blocked["status"] == "malformed"
    assert blocked["transitions"] == []
    assert {"line": 2, "reason": "shape"} in blocked["defects"]
    assert KEY not in json.dumps(blocked)
    assert TEXT not in json.dumps(blocked)
    assert secret_line in record.read_text(encoding="utf-8")


def test_concurrent_checks_open_an_alert_once(tmp_path: Path) -> None:
    serving = tmp_path / "serving"
    serving.mkdir()
    script = """
import json, sys
from pathlib import Path
from contractiq.ops.health import sync_alert_history
print(json.dumps(sync_alert_history(Path(sys.argv[1]), ["backup_failed"])))
"""
    env = os.environ.copy()
    src = str(Path(__file__).resolve().parents[1] / "src")
    current = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = src if not current else src + os.pathsep + current
    processes = [
        subprocess.Popen(
            [sys.executable, "-c", script, str(serving)],
            cwd=tmp_path,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(2)
    ]
    outputs = [process.communicate(timeout=15) for process in processes]
    assert all(process.returncode == 0 for process in processes)
    for stdout, stderr in outputs:
        assert KEY not in stdout + stderr
    assert _opened(serving, "backup_failed") == 1
    for line in (serving / "health-alerts.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            json.loads(line)


def test_history_write_failure_does_not_change_the_health_result(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    (serving / "health-alerts.jsonl").mkdir()
    completed = _check(serving.parent, tmp_path)
    body = json.loads(completed.stdout)
    assert completed.returncode == 0
    assert body["outcome"] == "healthy"
    assert body["alerts"] == []
    assert body["notification"] == "failed"
    assert body["worker_responsive"] == "responsive"
    assert KEY not in completed.stdout
    assert list((serving / "health-alerts.jsonl").iterdir()) == []


def test_database_outage_does_not_recover_job_alerts(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    _job(serving, "provider", "failed", datetime.now(UTC).isoformat(), "provider_error")
    first = _check(serving.parent, tmp_path)
    assert json.loads(first.stdout)["notification"] == "written"
    assert _opened(serving, "provider_failures") == 1
    (serving / "serving.sqlite").write_text("not a database", encoding="utf-8")
    second = _check(serving.parent, tmp_path)
    body = json.loads(second.stdout)
    assert "database_unavailable" in body["alerts"]
    assert "provider_failures" not in body["alerts"]
    assert _opened(serving, "provider_failures") == 1
    assert not any(event["event"] == "recovered" and event["alert"] == "provider_failures" for event in _events(serving))


def test_failure_classes_stay_distinct(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    moment = datetime.now(UTC).isoformat()
    _job(serving, "local", "failed", moment, "invalid_pdf")
    _job(serving, "provider", "failed", moment, "provider_error")
    _job(serving, "budget", "failed", moment, "budget_exhausted")
    _job(serving, "other", "failed", moment, "unexpected")
    _job(serving, "unknown", "outcome_unknown", moment, "provider_outcome_unconfirmed")
    report = _diagnose(serving)
    assert report["local_failures"] == 1
    assert report["provider_failures"] == 1
    assert report["budget_exhausted_jobs"] == 1
    assert report["unclassified_failures"] == 1
    assert report["outcome_unknown_jobs"] == 1
    assert report["alert_groups"]["provider"] == ["provider_failures"]
    assert report["alert_groups"]["budget"] == ["budget_exhausted"]
    assert report["alert_groups"]["uncertain"] == ["outcome_unknown"]
    assert report["alert_groups"]["other"] == ["unclassified_failure"]
    assert "invalid_pdf" not in json.dumps(report["alerts"])


def test_pid_existence_is_not_responsiveness(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    fresh = _diagnose(serving, heartbeat_max_age_seconds=60)
    assert fresh["worker"] == "running"
    assert fresh["worker_responsive"] == "responsive"
    assert "worker_unresponsive" not in fresh["alerts"]

    payload = json.loads((serving / "worker.json").read_text(encoding="utf-8"))
    payload["heartbeat_at"] = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    (serving / "worker.json").write_text(json.dumps(payload), encoding="utf-8")
    stale = _diagnose(serving, heartbeat_max_age_seconds=60)
    assert stale["worker"] == "running"
    assert stale["worker_process"] == "present"
    assert stale["worker_responsive"] == "stale"
    assert stale["alerts"] == ["worker_unresponsive"]

    del payload["heartbeat_at"]
    (serving / "worker.json").write_text(json.dumps(payload), encoding="utf-8")
    invalid = _diagnose(serving, heartbeat_max_age_seconds=60)
    assert invalid["worker_responsive"] == "invalid"
    assert invalid["alerts"] == ["worker_heartbeat_invalid"]

    os.chmod(serving / "worker.json", 0)
    try:
        blocked = _diagnose(serving, heartbeat_max_age_seconds=60)
    finally:
        os.chmod(serving / "worker.json", 0o600)
    assert blocked["worker_responsive"] == "inaccessible"
    assert blocked["worker"] == "unreadable"
    assert blocked["alerts"] == ["worker_stopped"]


def test_monitoring_simulation_covers_failure_recovery_and_recurrence(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    connection = sqlite3.connect(serving / "serving.sqlite")
    connection.execute(
        "INSERT INTO jobs (job_id, tenant_id, document_id, requested_model, status, error_code, provider_dispatched, created_at, updated_at) VALUES ('note', 'tenant', ?, 'model', 'completed', NULL, 0, ?, ?)",
        ("b" * 64, datetime.now(UTC).isoformat(), datetime.now(UTC).isoformat()),
    )
    connection.execute(
        "INSERT INTO budget_reservations (reservation_id, job_id, estimated_usd, reserved_usd, provider_usd, debited_usd, state, note, created_at, updated_at) VALUES ('res-note', 'note', '0.01', '0.01', NULL, '0.01', 'committed', ?, ?, ?)",
        (f"{TEXT} {KEY}", OLD, OLD),
    )
    connection.commit()
    connection.close()

    def run() -> dict:
        completed = _check(serving.parent, tmp_path)
        body = json.loads(completed.stdout)
        rendered = json.dumps(body) + (serving / "health-alerts.jsonl").read_text(encoding="utf-8") if (serving / "health-alerts.jsonl").is_file() else json.dumps(body)
        assert KEY not in rendered
        assert TEXT not in rendered
        body["exit"] = completed.returncode
        return body

    healthy = run()
    assert healthy["exit"] == 0
    assert healthy["outcome"] == "healthy"
    assert healthy["worker_responsive"] == "responsive"
    assert healthy["notification"] == "unchanged"
    assert healthy["alert_history"]["status"] == "missing"

    (serving / "worker.json").unlink()
    stopped = run()
    assert stopped["exit"] == 1
    assert stopped["alerts"] == ["worker_stopped"]
    assert stopped["worker_responsive"] == "not_running"
    assert stopped["alert_groups"]["worker"] == ["worker_stopped"]
    assert [item["event"] for item in stopped["alert_history"]["transitions"]] == ["opened"]

    (serving / "worker.json").write_text(json.dumps({"pid": 2_000_000_000, "started_at": OLD}), encoding="utf-8")
    stale = run()
    assert stale["exit"] == 1
    assert stale["worker"] == "stale"
    assert stale["worker_responsive"] == "not_running"
    assert stale["alert_history"]["transitions"] == []
    assert _opened(serving, "worker_stopped") == 1

    write_worker_status(serving)
    payload = json.loads((serving / "worker.json").read_text(encoding="utf-8"))
    payload["heartbeat_at"] = OLD
    (serving / "worker.json").write_text(json.dumps(payload), encoding="utf-8")
    unresponsive = run()
    assert unresponsive["exit"] == 1
    assert unresponsive["worker"] == "running"
    assert unresponsive["worker_responsive"] == "stale"
    assert unresponsive["alerts"] == ["worker_unresponsive"]
    assert [item["event"] + ":" + item["alert"] for item in unresponsive["alert_history"]["transitions"]] == [
        "recovered:worker_stopped",
        "opened:worker_unresponsive",
    ]

    moment = datetime.now(UTC).isoformat()
    _job(serving, "provider", "failed", moment, "provider_error")
    provider = run()
    assert provider["exit"] == 1
    assert provider["alert_groups"]["provider"] == ["provider_failures"]
    assert "budget_exhausted" not in provider["alerts"]
    assert _opened(serving, "provider_failures") == 1

    _job(serving, "budget", "failed", moment, "budget_exhausted")
    budget = run()
    assert budget["alert_groups"]["budget"] == ["budget_exhausted"]
    assert budget["provider_failures"] == 1
    assert budget["budget_exhausted_jobs"] == 1
    assert _opened(serving, "budget_exhausted") == 1
    assert _opened(serving, "provider_failures") == 1

    _job(serving, "unknown-job", "outcome_unknown", moment, "provider_outcome_unconfirmed")
    unknown = run()
    assert unknown["alert_groups"]["uncertain"] == ["outcome_unknown"]
    assert _opened(serving, "outcome_unknown") == 1

    _backup(serving, "failed", moment)
    backup = run()
    assert "backup_failed" in backup["alert_groups"]["backup"]
    assert _opened(serving, "backup_failed") == 1

    _job(serving, "queued", "queued", OLD)
    delayed = run()
    assert delayed["exit"] == 1
    assert "queue_stale" in delayed["alert_groups"]["queue"]
    assert _opened(serving, "queue_stale") == 1

    write_worker_status(serving)
    _backup(serving, "ok", datetime.now(UTC).isoformat())
    connection = sqlite3.connect(serving / "serving.sqlite")
    connection.execute("UPDATE jobs SET status = 'completed', error_code = NULL")
    connection.commit()
    connection.close()
    recovered = run()
    assert recovered["exit"] == 0
    assert recovered["alerts"] == []
    recovered_names = {item["alert"] for item in recovered["alert_history"]["transitions"] if item["event"] == "recovered"}
    assert recovered_names == {
        "worker_unresponsive",
        "provider_failures",
        "budget_exhausted",
        "outcome_unknown",
        "backup_failed",
        "queue_stale",
    }
    assert not any(item["event"] == "opened" for item in recovered["alert_history"]["transitions"])

    connection = sqlite3.connect(serving / "serving.sqlite")
    connection.execute("UPDATE jobs SET status = 'failed', error_code = 'provider_error' WHERE job_id = 'provider'")
    connection.commit()
    connection.close()
    recurred = run()
    assert recurred["exit"] == 1
    assert recurred["alerts"] == ["provider_failures"]
    assert [item["event"] for item in recurred["alert_history"]["transitions"]] == ["opened"]
    assert _opened(serving, "provider_failures") == 2
    assert sum(1 for event in _events(serving) if event["event"] == "recovered" and event["alert"] == "provider_failures") == 1
