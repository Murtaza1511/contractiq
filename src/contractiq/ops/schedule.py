"""Scheduled local backups. Completion is a directory rename plus a status file."""

import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

from contractiq.ops.backup import BackupError, backup_serving

_COMPLETED = "%Y%m%dT%H%M%S%fZ"


def run_scheduled_backup(
    serving_dir: Path,
    backup_root: Path,
    retention: int,
    *,
    before_publish=None,
    now: datetime | None = None,
) -> dict:
    """Publish one backup or leave the previous completed copy untouched."""
    if retention < 1:
        raise BackupError("retention must keep at least one completed backup")
    if backup_root.is_symlink() or serving_dir.is_symlink():
        raise BackupError("backup paths must not be symlinks")
    backup_root.mkdir(mode=0o700, exist_ok=True)
    os.chmod(backup_root, 0o700)
    moment = now or datetime.now(UTC)
    stamp = moment.strftime(_COMPLETED)
    final = backup_root / stamp
    partial = backup_root / f".{stamp}.partial"
    if final.exists():
        raise BackupError("backup destination already exists")
    report = {"status": "failed", "backup_id": stamp, "finished_at": datetime.now(UTC).isoformat(), "error_type": "BackupError"}
    try:
        if partial.exists():
            shutil.rmtree(partial)
        backup_serving(serving_dir, partial)
        _restrict(partial)
        if before_publish is not None:
            before_publish()
        os.replace(partial, final)
        report = {"status": "ok", "backup_id": stamp, "finished_at": datetime.now(UTC).isoformat(), "error_type": None}
        _write_status(backup_root, report)
        _retain(backup_root, retention)
        return report
    except Exception as exc:
        report = {
            "status": "failed",
            "backup_id": stamp,
            "finished_at": datetime.now(UTC).isoformat(),
            "error_type": type(exc).__name__,
        }
        _write_status(backup_root, report)
        raise


def _retain(backup_root: Path, retention: int) -> None:
    completed = sorted(
        path
        for path in backup_root.iterdir()
        if path.is_dir() and not path.name.startswith(".") and not path.is_symlink()
    )
    while len(completed) > retention and len(completed) > 1:
        oldest = completed.pop(0)
        shutil.rmtree(oldest)


def _restrict(root: Path) -> None:
    for path in [root, *root.rglob("*")]:
        if path.is_symlink():
            raise BackupError("backup tree contains a symlink")
        if path.is_dir():
            os.chmod(path, 0o700)
        elif path.is_file():
            os.chmod(path, 0o600)


def _write_status(backup_root: Path, report: dict) -> None:
    target = backup_root / "latest.json"
    if target.is_symlink():
        raise BackupError("backup status path is a symlink")
    temporary = backup_root / ".latest.json.partial"
    temporary.write_text(json.dumps(report), encoding="utf-8")
    os.chmod(temporary, 0o600)
    os.replace(temporary, target)


def main(argv: list[str] | None = None) -> None:
    import argparse
    import sys

    from contractiq.config import get_settings

    argparse.ArgumentParser(description="Run one local ContractIQ backup.").parse_args(argv)
    settings = get_settings()
    serving = settings.data_dir / "serving"
    try:
        report = run_scheduled_backup(serving, serving / "backups", settings.backup_retention)
    except BackupError:
        print("backup_status=failed")
        sys.exit(1)
    print(f"backup_status={report['status']}")


if __name__ == "__main__":
    main()
