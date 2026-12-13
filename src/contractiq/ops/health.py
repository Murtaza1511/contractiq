"""Local diagnostics. Public health responses stay in the API module."""

import json
import os
import shutil
import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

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


def write_worker_status(serving_dir: Path) -> None:
    payload = {"pid": os.getpid(), "started_at": datetime.now(UTC).isoformat()}
    _atomic_json(serving_dir / "worker.json", payload)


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
) -> dict:
    """Operator view. Callers must not log contract text into this result."""
    database, jobs = _database_report(serving_dir / "serving.sqlite")
    blobs = serving_dir / "blobs"
    if blobs.is_symlink() or not blobs.is_dir():
        permissions = "unavailable"
    elif blobs.stat().st_mode & 0o077:
        permissions = "open"
    else:
        permissions = "private"
    usage = shutil.disk_usage(blobs if blobs.is_dir() and not blobs.is_symlink() else serving_dir)
    backup = _backup_status(serving_dir / "backups" / "latest.json")
    report = {
        "database": database,
        "blob_permissions": permissions,
        "free_bytes": int(usage.free),
        "disk": "ok" if int(usage.free) >= min_free_bytes else "low",
        "last_backup_status": backup["status"],
        "last_backup_at": backup["finished_at"],
        "backup_age_seconds": backup["age_seconds"],
        "serving_budget_usd": budget_usd,
        "worker": _worker_status(serving_dir / "worker.json"),
        **jobs,
    }
    report["alerts"] = _alerts(
        report,
        backup_max_age_seconds=backup_max_age_seconds,
        queue_max_age_seconds=queue_max_age_seconds,
    )
    return report


def _database_report(path: Path) -> tuple[str, dict]:
    empty = {
        "queued_jobs": None,
        "oldest_queued_age_seconds": None,
        "failed_jobs": None,
        "outcome_unknown_jobs": None,
        "provider_failures": None,
        "budget_debited_usd": None,
        "budget_uncertain_usd": None,
    }
    if path.is_symlink() or not path.is_file():
        return "unavailable", empty
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            row = connection.execute("PRAGMA quick_check").fetchone()
            if row is None or row[0] != "ok":
                return "unavailable", empty
            return "ok", _job_stats(connection)
        finally:
            connection.close()
    except sqlite3.Error:
        return "unavailable", empty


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
    placeholders = ",".join("?" for _ in _LOCAL_FAILURES)
    provider = connection.execute(
        f"""
        SELECT COUNT(*) FROM jobs
        WHERE status = 'failed' AND COALESCE(error_code, '') NOT IN ({placeholders})
        """,
        _LOCAL_FAILURES,
    ).fetchone()
    debited = _decimal_sum(
        connection,
        "SELECT debited_usd FROM budget_reservations WHERE state = 'debited' AND debited_usd IS NOT NULL",
    )
    uncertain = _decimal_sum(
        connection,
        "SELECT reserved_usd FROM budget_reservations WHERE state = 'uncertain'",
    )
    return {
        "queued_jobs": counts.get("queued", 0),
        "oldest_queued_age_seconds": age,
        "failed_jobs": counts.get("failed", 0),
        "outcome_unknown_jobs": counts.get("outcome_unknown", 0),
        "provider_failures": int(provider[0]),
        "budget_debited_usd": str(debited),
        "budget_uncertain_usd": str(uncertain),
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
    if report["worker"] != "running":
        found.append("worker_stopped")
    if report["disk"] != "ok":
        found.append("disk_low")
    status = report["last_backup_status"]
    if status == "failed":
        found.append("backup_failed")
    elif status != "ok":
        found.append("backup_missing")
    age = report["backup_age_seconds"]
    if status == "ok" and (age is None or age > backup_max_age_seconds):
        found.append("backup_stale")
    if report["outcome_unknown_jobs"]:
        found.append("outcome_unknown")
    if report["provider_failures"]:
        found.append("provider_failures")
    queued_age = report["oldest_queued_age_seconds"]
    if queued_age is not None and queued_age > queue_max_age_seconds:
        found.append("queue_stale")
    return found


def _backup_status(path: Path) -> dict:
    empty = {"status": "missing", "finished_at": None, "age_seconds": None}
    if path.is_symlink() or not path.is_file():
        return empty
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"status": "unreadable", "finished_at": None, "age_seconds": None}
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
        status = "unreadable"
    return {"status": status, "finished_at": finished if isinstance(finished, str) else None, "age_seconds": age}


def _worker_status(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        return "stopped"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        pid = int(payload["pid"])
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return "unreadable"
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return "stale"
    except PermissionError:
        return "running"
    return "running"


def _atomic_json(path: Path, payload: dict) -> None:
    if path.is_symlink():
        raise OSError("refusing to write through a symlink")
    temporary = path.with_name(f".{path.name}.partial")
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def main(argv: list[str] | None = None) -> None:
    import argparse
    import sys

    from contractiq.config import get_settings

    parser = argparse.ArgumentParser(description="Print local ContractIQ diagnostics.")
    parser.add_argument("--check", action="store_true", help="Exit 1 when an operator alert is present.")
    args = parser.parse_args(argv)
    settings = get_settings()
    budget = None if settings.serving_budget_usd is None else str(settings.serving_budget_usd)
    report = diagnose(
        settings.data_dir / "serving",
        budget_usd=budget,
        min_free_bytes=settings.min_free_bytes,
        backup_max_age_seconds=settings.backup_max_age_seconds,
        queue_max_age_seconds=settings.queue_max_age_seconds,
    )
    print(json.dumps(report, sort_keys=True))
    if args.check and report["alerts"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
