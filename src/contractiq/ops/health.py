"""Local diagnostics. Public health responses stay in the API module."""

import fcntl
import json
import os
import shutil
import signal
import sqlite3
import subprocess
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

HEALTH_TIMEOUT_SECONDS = 60
EXIT_HEALTHY = 0
EXIT_ALERTS = 1
EXIT_SKIPPED = 2
EXIT_UNABLE = 3
EXIT_PERMISSIONS = 4

_LOCAL_FAILURES = (
    "invalid_pdf",
    "not_found",
    "storage_rejected",
    "unsupported_context",
    "quota_documents",
    "quota_storage",
    "quota_jobs",
    "quota_daily",
    "needs_ocr",
)
_BUDGET_FAILURES = ("budget_exhausted",)
_PROVIDER_CODES = ("provider_error",)
_CURRENT_ALERTS = frozenset(
    {
        "database_unavailable",
        "worker_stopped",
        "worker_not_owned",
        "worker_unverified",
        "worker_unresponsive",
        "worker_heartbeat_invalid",
        "disk_low",
        "disk_unavailable",
        "backup_failed",
        "backup_missing",
        "backup_inaccessible",
        "backup_malformed",
        "backup_unreadable",
        "backup_stale",
        "queue_stale",
    }
)
_UNRESOLVED_ALERTS = frozenset(
    {"outcome_unknown", "provider_failures", "budget_exhausted", "unclassified_failure"}
)
_JOB_ALERTS = frozenset(
    {"outcome_unknown", "provider_failures", "budget_exhausted", "unclassified_failure", "queue_stale"}
)
_ALERT_CATEGORIES = {
    "infrastructure": frozenset({"database_unavailable", "disk_low", "disk_unavailable"}),
    "worker": frozenset(
        {
            "worker_stopped",
            "worker_not_owned",
            "worker_unverified",
            "worker_unresponsive",
            "worker_heartbeat_invalid",
        }
    ),
    "provider": frozenset({"provider_failures"}),
    "budget": frozenset({"budget_exhausted"}),
    "uncertain": frozenset({"outcome_unknown"}),
    "backup": frozenset(
        {
            "backup_failed",
            "backup_missing",
            "backup_inaccessible",
            "backup_malformed",
            "backup_unreadable",
            "backup_stale",
        }
    ),
    "queue": frozenset({"queue_stale"}),
    "other": frozenset({"unclassified_failure"}),
}
_KNOWN_ALERTS = _CURRENT_ALERTS | _UNRESOLVED_ALERTS
_ALERT_EXIT = {
    "healthy": EXIT_HEALTHY,
    "alerts": EXIT_ALERTS,
    "skipped": EXIT_SKIPPED,
    "unable": EXIT_UNABLE,
    "permissions": EXIT_PERMISSIONS,
}


def write_worker_status(serving_dir: Path) -> None:
    """Record the worker pid and a fresh heartbeat. The original start time is kept."""
    path = serving_dir / "worker.json"
    started_at = datetime.now(UTC).isoformat()
    existing = _read_json_object(path)
    if (
        isinstance(existing, dict)
        and existing.get("pid") == os.getpid()
        and isinstance(existing.get("started_at"), str)
    ):
        started_at = existing["started_at"]
    payload = {
        "pid": os.getpid(),
        "started_at": started_at,
        "heartbeat_at": datetime.now(UTC).isoformat(),
    }
    _atomic_json(path, payload)


def clear_worker_status(serving_dir: Path) -> None:
    path = serving_dir / "worker.json"
    if path.is_symlink():
        return
    path.unlink(missing_ok=True)


def diagnose(
    serving_dir: Path,
    *,
    budget_usd: str | None,
    min_free_bytes: int,
    backup_max_age_seconds: int = 172800,
    queue_max_age_seconds: int = 900,
    heartbeat_max_age_seconds: int = 300,
) -> dict:
    """Operator view. Callers must not log contract text into this result.

    A missing or unreadable serving directory is a report. This function does
    not create or repair that directory.
    """
    kind = _classify_path(serving_dir)
    if kind != "directory":
        report = _tree_unavailable(kind, budget_usd)
    else:
        database, jobs, database_reason = _database_report(serving_dir / "serving.sqlite")
        backend = "sqlite"
        disk, free_bytes, disk_reason = _disk(serving_dir / "blobs", serving_dir, min_free_bytes)
        backup = _backup_status(serving_dir / "backups" / "latest.json")
        worker = _worker_status(serving_dir / "worker.json", heartbeat_max_age_seconds=heartbeat_max_age_seconds)
        report = {
            "backend": backend,
            "database": database,
            "database_reason": database_reason,
            "blob_permissions": _blob_permissions(serving_dir / "blobs"),
            "free_bytes": free_bytes,
            "disk": disk,
            "disk_reason": disk_reason,
            "last_backup_status": backup["status"],
            "backup_reason": backup["reason"],
            "last_backup_at": backup["finished_at"],
            "backup_age_seconds": backup["age_seconds"],
            "serving_budget_usd": budget_usd,
            "worker_activity": jobs.get("worker_activity", "unknown"),
            **worker,
            **jobs,
        }
    report["alerts"] = _alerts(
        report,
        backup_max_age_seconds=backup_max_age_seconds,
        queue_max_age_seconds=queue_max_age_seconds,
    )
    report["alert_groups"] = _alert_groups(report)
    _group_alerts(report)
    return report


def diagnose_postgres(
    serving_dir: Path,
    *,
    settings,
    budget_usd: str | None,
    min_free_bytes: int,
    backup_max_age_seconds: int = 172800,
    queue_max_age_seconds: int = 900,
    heartbeat_max_age_seconds: int = 300,
) -> dict:
    """Operator view for the PostgreSQL backend. SQLite serving files are not opened."""
    from contractiq.api.backend import open_serving_store

    kind = _classify_path(serving_dir)
    if kind != "directory":
        report = _tree_unavailable(kind, budget_usd)
        report["backend"] = "postgres"
        return report
    store = open_serving_store(settings, role="operator")
    try:
        store.ping()
        database, database_reason = "ok", "ok"
        jobs = _empty_jobs()
        jobs["worker_activity"] = "unknown"
    except Exception:
        database, database_reason = "unavailable", "postgres_error"
        jobs = _empty_jobs()
    finally:
        close = getattr(store, "close", None)
        if callable(close):
            close()
    disk, free_bytes, disk_reason = _disk(serving_dir / "blobs", serving_dir, min_free_bytes)
    backup = _backup_status(serving_dir / "backups" / "latest.json")
    worker = _worker_status(serving_dir / "worker.json", heartbeat_max_age_seconds=heartbeat_max_age_seconds)
    report = {
        "backend": "postgres",
        "database": database,
        "database_reason": database_reason,
        "blob_permissions": _blob_permissions(serving_dir / "blobs"),
        "free_bytes": free_bytes,
        "disk": disk,
        "disk_reason": disk_reason,
        "last_backup_status": backup["status"],
        "backup_reason": backup["reason"],
        "last_backup_at": backup["finished_at"],
        "backup_age_seconds": backup["age_seconds"],
        "serving_budget_usd": budget_usd,
        "worker_activity": jobs.get("worker_activity", "unknown"),
        **worker,
        **jobs,
    }
    report["alerts"] = _alerts(
        report,
        backup_max_age_seconds=backup_max_age_seconds,
        queue_max_age_seconds=queue_max_age_seconds,
    )
    report["alert_groups"] = _alert_groups(report)
    _group_alerts(report)
    return report


def _tree_unavailable(kind: str, budget_usd: str | None) -> dict:
    reason = {
        "missing": "missing",
        "inaccessible": "inaccessible",
        "symlink": "symlink",
        "unreadable": "unreadable",
    }.get(kind, "not_a_directory")
    empty = _empty_jobs()
    return {
        "backend": "sqlite",
        "database": "unavailable",
        "database_reason": reason,
        "blob_permissions": "unavailable",
        "free_bytes": None,
        "disk": "unavailable",
        "disk_reason": reason,
        "last_backup_status": "missing" if reason == "missing" else "inaccessible",
        "backup_reason": reason,
        "last_backup_at": None,
        "backup_age_seconds": None,
        "serving_budget_usd": budget_usd,
        "worker": "stopped",
        "worker_process": "unknown",
        "worker_owner": "unknown",
        "worker_responsive": "not_checked",
        "worker_activity": "unknown",
        **empty,
    }


def _empty_jobs() -> dict:
    return {
        "queued_jobs": None,
        "oldest_queued_age_seconds": None,
        "failed_jobs": None,
        "local_failures": None,
        "budget_exhausted_jobs": None,
        "unclassified_failures": None,
        "outcome_unknown_jobs": None,
        "provider_failures": None,
        "budget_debited_usd": None,
        "budget_uncertain_usd": None,
        "worker_activity": "unknown",
    }


def _classify_path(path: Path) -> str:
    """Return a stable access class. The exception text is not returned."""
    try:
        if path.is_symlink():
            return "symlink"
        if path.is_file():
            return "file"
        if path.is_dir():
            return "directory"
        if path.exists():
            return "other"
        return "missing"
    except PermissionError:
        return "inaccessible"
    except OSError:
        return "unreadable"


def _blob_permissions(blobs: Path) -> str:
    try:
        if blobs.is_symlink() or not blobs.is_dir():
            return "unavailable"
        mode = blobs.stat().st_mode
    except OSError:
        return "unavailable"
    if mode & 0o077:
        return "open"
    return "private"


def _disk(blobs: Path, serving_dir: Path, min_free_bytes: int) -> tuple[str, int | None, str]:
    target = None
    try:
        if blobs.is_dir() and not blobs.is_symlink():
            target = blobs
        elif serving_dir.is_dir() and not serving_dir.is_symlink():
            target = serving_dir
    except OSError:
        return "unavailable", None, "unreadable"
    if target is None:
        return "unavailable", None, "missing"
    try:
        free = int(shutil.disk_usage(target).free)
    except OSError:
        return "unavailable", None, "unreadable"
    if free < min_free_bytes:
        return "low", free, "below_minimum"
    return "ok", free, "ok"


def _database_report(path: Path) -> tuple[str, dict, str]:
    empty = _empty_jobs()
    kind = _classify_path(path)
    if kind == "missing":
        return "unavailable", empty, "missing"
    if kind == "inaccessible":
        return "unavailable", empty, "inaccessible"
    if kind == "symlink":
        return "unavailable", empty, "symlink"
    if kind != "file":
        return "unavailable", empty, "not_a_database"
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            row = connection.execute("PRAGMA quick_check").fetchone()
            if row is None or row[0] != "ok":
                return "unavailable", empty, "quick_check_failed"
            return "ok", _job_stats(connection), "ok"
        finally:
            connection.close()
    except sqlite3.Error as exc:
        return "unavailable", empty, _sqlite_reason(exc)


def _sqlite_reason(exc: sqlite3.Error) -> str:
    text = str(exc).lower()
    if "not a database" in text or "malformed" in text or "disk image" in text:
        return "not_a_database"
    if "unable to open" in text or "permission denied" in text:
        return "inaccessible"
    return "sqlite_error"


def _job_stats(connection: sqlite3.Connection) -> dict:
    counts = {str(status): int(total) for status, total in connection.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status")}
    oldest = connection.execute(
        "SELECT created_at FROM jobs WHERE status = 'queued' ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    age = None
    if oldest is not None:
        try:
            moment = datetime.fromisoformat(str(oldest[0]))
            age = max(0, int((datetime.now(UTC) - moment).total_seconds()))
        except ValueError:
            age = None
    local_marks = ",".join("?" for _ in _LOCAL_FAILURES)
    budget_marks = ",".join("?" for _ in _BUDGET_FAILURES)
    provider_marks = ",".join("?" for _ in _PROVIDER_CODES)
    classified = _LOCAL_FAILURES + _BUDGET_FAILURES + _PROVIDER_CODES
    classified_marks = ",".join("?" for _ in classified)
    provider = connection.execute(
        f"""
        SELECT COUNT(*) FROM jobs
        WHERE status = 'failed' AND COALESCE(error_code, '') IN ({provider_marks})
        """,
        _PROVIDER_CODES,
    ).fetchone()
    local = connection.execute(
        f"""
        SELECT COUNT(*) FROM jobs
        WHERE status = 'failed' AND COALESCE(error_code, '') IN ({local_marks})
        """,
        _LOCAL_FAILURES,
    ).fetchone()
    budget = connection.execute(
        f"""
        SELECT COUNT(*) FROM jobs
        WHERE status = 'failed' AND COALESCE(error_code, '') IN ({budget_marks})
        """,
        _BUDGET_FAILURES,
    ).fetchone()
    unclassified = connection.execute(
        f"""
        SELECT COUNT(*) FROM jobs
        WHERE status = 'failed' AND COALESCE(error_code, '') NOT IN ({classified_marks})
        """,
        classified,
    ).fetchone()
    running = connection.execute("SELECT COUNT(*) FROM jobs WHERE status = 'running'").fetchone()
    debited = _decimal_sum(
        connection,
        "SELECT debited_usd FROM budget_reservations WHERE state = 'committed' AND debited_usd IS NOT NULL",
    )
    uncertain = _decimal_sum(
        connection,
        "SELECT reserved_usd FROM budget_reservations WHERE state = 'uncertain'",
    )
    return {
        "queued_jobs": counts.get("queued", 0),
        "oldest_queued_age_seconds": age,
        "failed_jobs": counts.get("failed", 0),
        "local_failures": int(local[0]),
        "budget_exhausted_jobs": int(budget[0]),
        "unclassified_failures": int(unclassified[0]),
        "outcome_unknown_jobs": counts.get("outcome_unknown", 0),
        "provider_failures": int(provider[0]),
        "budget_debited_usd": str(debited),
        "budget_uncertain_usd": str(uncertain),
        "worker_activity": "leased" if int(running[0]) else "idle",
    }


def _decimal_sum(connection: sqlite3.Connection, query: str) -> Decimal:
    total = Decimal("0")
    for (value,) in connection.execute(query):
        total += Decimal(str(value))
    return total


def _alerts(report: dict, *, backup_max_age_seconds: int, queue_max_age_seconds: int) -> list[str]:
    found: list[str] = []
    if report["database"] != "ok":
        found.append("database_unavailable")
    worker = report["worker"]
    if worker in {"stopped", "stale", "unreadable"}:
        found.append("worker_stopped")
    elif worker == "not_owned":
        found.append("worker_not_owned")
    elif worker != "running":
        found.append("worker_unverified")
    if worker == "running" and report.get("worker_responsive") == "stale":
        found.append("worker_unresponsive")
    elif worker == "running" and report.get("worker_responsive") == "invalid":
        found.append("worker_heartbeat_invalid")
    if report["disk"] == "low":
        found.append("disk_low")
    elif report["disk"] != "ok":
        found.append("disk_unavailable")
    status = report["last_backup_status"]
    if status == "failed":
        found.append("backup_failed")
    elif status == "inaccessible":
        found.append("backup_inaccessible")
    elif status == "malformed":
        found.append("backup_malformed")
    elif status == "unreadable":
        found.append("backup_unreadable")
    elif status != "ok":
        found.append("backup_missing")
    age = report["backup_age_seconds"]
    if status == "ok" and (age is None or age > backup_max_age_seconds):
        found.append("backup_stale")
    if report["outcome_unknown_jobs"]:
        found.append("outcome_unknown")
    if report["provider_failures"]:
        found.append("provider_failures")
    if report.get("budget_exhausted_jobs"):
        found.append("budget_exhausted")
    if report.get("unclassified_failures"):
        found.append("unclassified_failure")
    queued_age = report["oldest_queued_age_seconds"]
    if queued_age is not None and queued_age > queue_max_age_seconds:
        found.append("queue_stale")
    return found


def _alert_groups(report: dict) -> dict:
    """Counters are not alerts. Lifecycle events live in the JSONL file, not here."""
    groups = {
        "counters": {
            "budget_debited_usd": report.get("budget_debited_usd"),
            "budget_exhausted_jobs": report.get("budget_exhausted_jobs"),
            "budget_uncertain_usd": report.get("budget_uncertain_usd"),
            "failed_jobs": report.get("failed_jobs"),
            "local_failures": report.get("local_failures"),
            "outcome_unknown_jobs": report.get("outcome_unknown_jobs"),
            "provider_failures": report.get("provider_failures"),
            "queued_jobs": report.get("queued_jobs"),
            "unclassified_failures": report.get("unclassified_failures"),
        },
        "current": [],
        "events": [],
        "unresolved": [],
    }
    for name in _ALERT_CATEGORIES:
        groups[name] = []
    return groups


def _group_alerts(report: dict) -> None:
    alerts = report["alerts"]
    groups = report["alert_groups"]
    groups["current"] = [item for item in alerts if item in _CURRENT_ALERTS]
    groups["unresolved"] = [item for item in alerts if item in _UNRESOLVED_ALERTS]
    for name, members in _ALERT_CATEGORIES.items():
        groups[name] = [item for item in alerts if item in members]


def _backup_status(path: Path) -> dict:
    empty_finished = {"finished_at": None, "age_seconds": None}
    kind = _classify_path(path)
    if kind == "missing":
        return {"status": "missing", "reason": "missing", **empty_finished}
    if kind == "inaccessible":
        return {"status": "inaccessible", "reason": "inaccessible", **empty_finished}
    if kind != "file":
        return {"status": "unreadable", "reason": kind, **empty_finished}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except PermissionError:
        return {"status": "inaccessible", "reason": "inaccessible", **empty_finished}
    except json.JSONDecodeError:
        return {"status": "malformed", "reason": "malformed", **empty_finished}
    except OSError:
        return {"status": "unreadable", "reason": "unreadable", **empty_finished}
    if not isinstance(payload, dict):
        return {"status": "malformed", "reason": "malformed", **empty_finished}
    finished = payload.get("finished_at")
    age = None
    if isinstance(finished, str):
        try:
            moment = datetime.fromisoformat(finished)
            age = int((datetime.now(UTC) - moment).total_seconds())
        except ValueError:
            age = None
    status = payload.get("status")
    if status not in {"ok", "failed"}:
        return {
            "status": "malformed",
            "reason": "status",
            "finished_at": finished if isinstance(finished, str) else None,
            "age_seconds": age,
        }
    return {
        "status": status,
        "reason": status,
        "finished_at": finished if isinstance(finished, str) else None,
        "age_seconds": age,
    }


def _worker_status(path: Path, *, heartbeat_max_age_seconds: int) -> dict:
    report = {
        "worker": "stopped",
        "worker_process": "absent",
        "worker_owner": "unknown",
        "worker_responsive": "not_running",
        "worker_heartbeat_age_seconds": None,
    }
    kind = _classify_path(path)
    if kind == "missing":
        return report
    if kind == "inaccessible":
        report["worker"] = "unreadable"
        report["worker_process"] = "unknown"
        report["worker_responsive"] = "inaccessible"
        return report
    if kind != "file":
        report["worker"] = "unreadable"
        report["worker_process"] = "unknown"
        report["worker_responsive"] = "invalid"
        return report
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise TypeError
        pid = int(payload["pid"])
    except PermissionError:
        report["worker"] = "unreadable"
        report["worker_process"] = "unknown"
        report["worker_responsive"] = "inaccessible"
        return report
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        report["worker"] = "unreadable"
        report["worker_process"] = "unknown"
        report["worker_responsive"] = "invalid"
        return report
    status, process, owner = _process_liveness(pid)
    report["worker"] = status
    report["worker_process"] = process
    report["worker_owner"] = owner
    if status != "running":
        report["worker_responsive"] = "not_running" if status in {"stopped", "stale"} else "not_checked"
        return report
    responsive, age = _heartbeat_age(payload, heartbeat_max_age_seconds)
    report["worker_responsive"] = responsive
    report["worker_heartbeat_age_seconds"] = age
    return report


def _heartbeat_age(payload: dict, max_age_seconds: int) -> tuple[str, int | None]:
    """A live pid is not responsive until this timestamp is fresh."""
    raw = payload.get("heartbeat_at")
    if not isinstance(raw, str):
        return "invalid", None
    try:
        moment = datetime.fromisoformat(raw)
        if moment.tzinfo is None:
            return "invalid", None
        age = int((datetime.now(UTC) - moment).total_seconds())
    except ValueError:
        return "invalid", None
    if age < -5:
        return "invalid", age
    if age > max_age_seconds:
        return "stale", age
    return "responsive", age


def _process_liveness(pid: int) -> tuple[str, str, str]:
    """Existence from kill(pid, 0). Ownership from `ps`. Heartbeat age is separate."""
    try:
        os.kill(pid, 0)
        signal_ok = True
    except ProcessLookupError:
        return "stale", "absent", "unknown"
    except PermissionError:
        signal_ok = False
    except OSError:
        return "unverified", "unknown", "unknown"
    owner = _process_uid(pid)
    if owner is None:
        if signal_ok:
            return "running", "present", "unknown"
        return "unverified", "present", "unknown"
    if owner != os.getuid():
        return "not_owned", "present", "other"
    if signal_ok:
        return "running", "present", "expected"
    return "unverified", "present", "expected"


def _process_uid(pid: int) -> int | None:
    try:
        completed = subprocess.run(
            ["/bin/ps", "-p", str(pid), "-o", "uid="],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    token = completed.stdout.strip()
    if completed.returncode != 0 or not token.isdigit():
        return None
    return int(token)


def _read_json_object(path: Path) -> dict | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None
    if not isinstance(payload, dict):
        return None
    return payload


def _atomic_json(path: Path, payload: dict) -> None:
    if path.is_symlink():
        raise OSError("refusing to write through a symlink")
    temporary = path.with_name(f".{path.name}.partial")
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


class HealthLock:
    """One exclusive lock for a health-check process. The second caller does not run."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._handle = None

    def acquire(self) -> bool:
        handle = self.path.open("a+")
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.close()
            return False
        os.chmod(self.path, 0o600)
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is None:
            return
        fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        self._handle.close()
        self._handle = None


def sync_alert_history(
    serving_dir: Path,
    active: list[str],
    *,
    held: set[str] | None = None,
    now: datetime | None = None,
) -> dict:
    """Append opened and recovered events. Historical lines are not rewritten.

    Job-sourced alerts in ``held`` stay as they were. A database outage does not
    count as recovery of those conditions. The serving directory is not created.
    """
    result = {
        "previous": "missing",
        "status": "missing",
        "open": None,
        "transitions": [],
        "defects": [],
        "error": None,
    }
    held_names = set() if held is None else set(held)
    lock, lock_error = _history_lock(serving_dir)
    if lock_error is not None:
        result["error"] = lock_error
        result["status"] = "unavailable"
        return result
    try:
        path = serving_dir / "health-alerts.jsonl"
        kind = _classify_path(path)
        if kind == "missing":
            data = b""
            result["previous"] = "missing"
        elif kind != "file":
            result["previous"] = kind
            result["status"] = "unavailable"
            result["error"] = kind
            return result
        else:
            try:
                data = path.read_bytes()
            except OSError as exc:
                result["error"] = type(exc).__name__
                result["status"] = "unavailable"
                return result
            result["previous"] = "empty" if data.strip() == b"" else "ok"
        events, defects, truncated, blocking = _parse_history(data)
        result["defects"] = defects
        if blocking:
            result["status"] = "malformed"
            result["open"] = None
            return result
        open_names = _open_alerts(events)
        moment = (now or datetime.now(UTC)).isoformat()
        evaluated = [name for name in active if name in _KNOWN_ALERTS and name not in held_names]
        transitions: list[dict[str, str]] = []
        for name in list(open_names):
            if name in held_names or name in evaluated:
                continue
            open_names.remove(name)
            transitions.append({"event": "recovered", "alert": name, "fingerprint": name, "at": moment})
        for name in evaluated:
            if name in open_names:
                continue
            open_names.append(name)
            transitions.append({"event": "opened", "alert": name, "fingerprint": name, "at": moment})
        if transitions:
            error = _append_history(path, data, transitions, isolate_tail=truncated is not None)
            if error is not None:
                result["error"] = error
                result["status"] = "unavailable"
                result["open"] = None
                return result
        if not data.strip() and not transitions:
            result["status"] = "missing" if kind == "missing" else "empty"
        else:
            result["status"] = "ok"
        result["open"] = open_names
        result["transitions"] = transitions
        return result
    finally:
        _release_history_lock(lock)


def _history_lock(serving_dir: Path) -> tuple[int | None, str | None]:
    path = serving_dir / ".alert-history.lock"
    try:
        if path.is_symlink():
            return None, "symlink"
        descriptor = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    except OSError as exc:
        return None, type(exc).__name__
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        os.chmod(path, 0o600)
    except OSError as exc:
        os.close(descriptor)
        return None, type(exc).__name__
    return descriptor, None


def _release_history_lock(descriptor: int | None) -> None:
    if descriptor is None:
        return
    try:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


def _parse_history(data: bytes) -> tuple[list[dict[str, str]], list[dict[str, object]], str | None, bool]:
    if not data:
        return [], [], None, False
    try:
        text = data.decode("utf-8")
    except UnicodeError:
        return [], [{"line": 1, "reason": "encoding"}], None, True
    truncated = None
    if not text.endswith("\n"):
        if "\n" in text:
            text, truncated = text.rsplit("\n", 1)
            if not text.endswith("\n"):
                text += "\n"
        else:
            return [], [{"line": 1, "reason": "truncated"}], text, False
    defects: list[dict[str, object]] = []
    events: list[dict[str, str]] = []
    blocking = False
    for number, line in enumerate(text.split("\n"), start=1):
        if line == "":
            continue
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            defects.append({"line": number, "reason": "json"})
            blocking = True
            continue
        event = _valid_history_event(payload)
        if event is None:
            defects.append({"line": number, "reason": "shape"})
            blocking = True
            continue
        events.append(event)
    if truncated is not None:
        defects.append({"line": text.count("\n") + 1, "reason": "truncated"})
    return events, defects, truncated, blocking


def _valid_history_event(payload: object) -> dict[str, str] | None:
    if not isinstance(payload, dict):
        return None
    event = payload.get("event")
    alert = payload.get("alert")
    fingerprint = payload.get("fingerprint")
    if event not in {"opened", "recovered"}:
        return None
    if not isinstance(alert, str) or alert not in _KNOWN_ALERTS or fingerprint != alert:
        return None
    return {"event": event, "alert": alert, "fingerprint": fingerprint}


def _open_alerts(events: list[dict[str, str]]) -> list[str]:
    open_names: list[str] = []
    for event in events:
        name = event["alert"]
        if event["event"] == "opened":
            if name not in open_names:
                open_names.append(name)
        elif name in open_names:
            open_names.remove(name)
    return open_names


def _append_history(path: Path, existing: bytes, transitions: list[dict[str, str]], *, isolate_tail: bool) -> str | None:
    if path.is_symlink():
        return "symlink"
    body = "".join(json.dumps(item, sort_keys=True) + "\n" for item in transitions).encode("utf-8")
    if isolate_tail and existing and not existing.endswith(b"\n"):
        body = b"\n" + body
    try:
        descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    except OSError as exc:
        return type(exc).__name__
    try:
        os.write(descriptor, body)
    except OSError as exc:
        return type(exc).__name__
    finally:
        os.close(descriptor)
    try:
        os.chmod(path, 0o600)
    except OSError:
        return None
    return None


def emit_health_timeout(_signum: int, _frame: object) -> None:
    """Stop a check that has exceeded its wall clock. The message has no paths or secrets."""
    print(
        json.dumps(
            {
                "alerts": ["health_check_timeout"],
                "exit_code": EXIT_UNABLE,
                "notification": "not_requested",
                "outcome": "unable",
            },
            sort_keys=True,
        )
    )
    raise SystemExit(EXIT_UNABLE)


def _finish(payload: dict, code: int | None, *, check: bool, serving: Path | None, record_history: bool) -> None:
    if check and record_history and serving is not None and _classify_path(serving) == "directory":
        payload["exit_code"] = code
        held = set(_JOB_ALERTS) if payload.get("database") != "ok" else set()
        history = sync_alert_history(serving, list(payload.get("alerts") or []), held=held)
        payload["alert_history"] = {
            "defects": history["defects"],
            "open": history["open"],
            "previous": history["previous"],
            "status": history["status"],
            "transitions": history["transitions"],
        }
        if history["error"] is not None:
            payload["notification"] = "failed"
            payload["notification_error"] = history["error"]
        elif history["transitions"]:
            payload["notification"] = "written"
        else:
            payload["notification"] = "unchanged"
    elif check:
        payload["exit_code"] = code
        payload["notification"] = "not_requested"
    print(json.dumps(payload, sort_keys=True))
    if check:
        raise SystemExit(code)


def _permission_failures(service_user: str, serving: Path) -> list[str]:
    from contractiq.ops.permissions import ServingPermissionError, assert_service_identity, assert_serving_tree

    found: list[str] = []
    try:
        assert_service_identity(service_user)
    except ServingPermissionError:
        found.append("service_user")
    if _classify_path(serving) == "directory":
        try:
            assert_serving_tree(serving)
        except ServingPermissionError:
            found.append("serving_tree")
    return found


def _outcome(alerts: list[str], permission_failures: list[str]) -> str:
    if alerts:
        return "alerts"
    if permission_failures:
        return "permissions"
    return "healthy"


def main(argv: list[str] | None = None) -> None:
    import argparse

    from pydantic import ValidationError

    from contractiq.config import get_settings

    parser = argparse.ArgumentParser(description="Print local ContractIQ diagnostics.")
    parser.add_argument("--check", action="store_true", help="Exit with a stable code for the scheduler.")

    def _parser_exit(status: int = 0, message: str | None = None) -> None:
        if message:
            import sys

            print(message, file=sys.stderr)
        raise SystemExit(0 if status == 0 else 64)

    parser.exit = _parser_exit
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
    except ValidationError:
        _finish(
            {
                "alerts": [],
                "error_type": "ValidationError",
                "outcome": "permissions",
                "reason": "configuration_invalid",
            },
            EXIT_PERMISSIONS,
            check=args.check,
            serving=None,
            record_history=False,
        )
        return
    serving = settings.data_dir / "serving"
    budget = None if settings.serving_budget_usd is None else str(settings.serving_budget_usd)
    lock = HealthLock(serving / ".health.lock")
    try:
        if args.check and _classify_path(serving) == "directory":
            signal.signal(signal.SIGALRM, emit_health_timeout)
            signal.alarm(HEALTH_TIMEOUT_SECONDS)
            if not lock.acquire():
                _finish(
                    {"alerts": [], "outcome": "skipped", "skipped": "health_check_overlap"},
                    EXIT_SKIPPED,
                    check=True,
                    serving=serving,
                    record_history=False,
                )
        from contractiq.api.backend import require_backend

        backend = require_backend(settings)
        if backend == "postgres":
            report = diagnose_postgres(
                serving,
                settings=settings,
                budget_usd=budget,
                min_free_bytes=settings.min_free_bytes,
                backup_max_age_seconds=settings.backup_max_age_seconds,
                queue_max_age_seconds=settings.queue_max_age_seconds,
                heartbeat_max_age_seconds=int(settings.request_timeout_s) + 120,
            )
        else:
            report = diagnose(
                serving,
                budget_usd=budget,
                min_free_bytes=settings.min_free_bytes,
                backup_max_age_seconds=settings.backup_max_age_seconds,
                queue_max_age_seconds=settings.queue_max_age_seconds,
                heartbeat_max_age_seconds=int(settings.request_timeout_s) + 120,
            )
            report["backend"] = "sqlite"
        failures = _permission_failures(settings.service_user, serving)
        report["permission_failures"] = failures
        _group_alerts(report)
        report["outcome"] = _outcome(report["alerts"], failures)
        code = _ALERT_EXIT[report["outcome"]]
        _finish(report, code, check=args.check, serving=serving if args.check else None, record_history=args.check)
    except (SystemExit, KeyboardInterrupt):
        raise
    except Exception as exc:
        _finish(
            {"alerts": ["health_check_failed"], "error_type": type(exc).__name__, "outcome": "unable"},
            EXIT_UNABLE,
            check=args.check,
            serving=None,
            record_history=False,
        )
    finally:
        signal.alarm(0)
        lock.release()


if __name__ == "__main__":
    main()
