"""Remove unreferenced blob files. Dry-run unless the operator confirms deletion."""

import os
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

_BLOB_NAME = re.compile(r"^[0-9a-f]{64}\.pdf$")
_ABANDONED_NAME = re.compile(r"^(\.upload-.*\.pdf|\.[0-9a-f]{64}\.pdf\.partial)$")


class BlobGcError(Exception):
    """The blob directory cannot be cleaned safely."""


def collect_orphans(
    blob_dir: Path,
    documents_db: Path,
    *,
    now: datetime | None = None,
    grace_seconds: int = 3600,
) -> dict:
    """List deletable files. This does not remove them and does not read PDF bytes."""
    if grace_seconds < 0:
        raise BlobGcError("blob grace period cannot be negative")
    root = _require_directory(blob_dir)
    referenced = _referenced_hashes(documents_db)
    moment = now or datetime.now(UTC)
    candidates: list[dict] = []
    skipped_recent = 0
    skipped_symlink = 0
    kept_referenced = 0
    for entry in sorted(root.iterdir(), key=lambda path: path.name):
        if entry.is_symlink():
            skipped_symlink += 1
            continue
        if not entry.is_file():
            continue
        kind = _kind(entry.name)
        if kind is None:
            continue
        resolved = entry.resolve()
        if not resolved.is_relative_to(root) or resolved.is_symlink():
            skipped_symlink += 1
            continue
        if kind == "unreferenced" and entry.stem in referenced:
            kept_referenced += 1
            continue
        age = moment.timestamp() - entry.stat().st_mtime
        if age < grace_seconds:
            skipped_recent += 1
            continue
        candidates.append({"name": entry.name, "bytes": entry.stat().st_size, "kind": kind})
    return {
        "dry_run": True,
        "grace_seconds": grace_seconds,
        "candidates": candidates,
        "deleted": [],
        "kept_referenced": kept_referenced,
        "skipped_recent": skipped_recent,
        "skipped_symlink": skipped_symlink,
    }


def delete_orphans(
    blob_dir: Path,
    documents_db: Path,
    *,
    now: datetime | None = None,
    grace_seconds: int = 3600,
    delete: bool = False,
) -> dict:
    """Delete only when `delete` is true. Referenced blobs are never removed."""
    report = collect_orphans(blob_dir, documents_db, now=now, grace_seconds=grace_seconds)
    report["dry_run"] = not delete
    if not delete:
        return report
    root = _require_directory(blob_dir)
    referenced = _referenced_hashes(documents_db)
    deleted: list[dict] = []
    for candidate in report["candidates"]:
        path = root / candidate["name"]
        if path.is_symlink() or not path.is_file():
            continue
        resolved = path.resolve()
        if not resolved.is_relative_to(root):
            continue
        if candidate["kind"] == "unreferenced" and path.stem in referenced:
            continue
        size = path.stat().st_size
        os.remove(path)
        deleted.append({"name": candidate["name"], "bytes": size, "kind": candidate["kind"]})
    report["deleted"] = deleted
    return report


def _kind(name: str) -> str | None:
    if _BLOB_NAME.fullmatch(name):
        return "unreferenced"
    if _ABANDONED_NAME.fullmatch(name):
        return "abandoned_upload"
    return None


def _require_directory(blob_dir: Path) -> Path:
    if blob_dir.is_symlink() or not blob_dir.is_dir():
        raise BlobGcError("blob directory must be a real directory")
    return blob_dir.resolve()


def _referenced_hashes(documents_db: Path) -> set[str]:
    if documents_db.is_symlink() or not documents_db.is_file():
        raise BlobGcError("document index must be a regular file")
    try:
        connection = sqlite3.connect(f"file:{documents_db}?mode=ro", uri=True)
        try:
            rows = connection.execute("SELECT document_id, sha256 FROM documents").fetchall()
        finally:
            connection.close()
    except sqlite3.Error as exc:
        raise BlobGcError("document index could not be read") from exc
    found: set[str] = set()
    for document_id, sha256 in rows:
        found.add(str(document_id))
        found.add(str(sha256))
    return found


def main(argv: list[str] | None = None) -> None:
    import argparse
    import json

    from contractiq.config import get_settings

    parser = argparse.ArgumentParser(description="List or delete unreferenced ContractIQ blobs.")
    parser.add_argument("--delete", action="store_true", help="Delete candidates. Without this flag, nothing is removed.")
    args = parser.parse_args(argv)
    settings = get_settings()
    serving = settings.data_dir / "serving"
    report = delete_orphans(
        serving / "blobs",
        serving / "documents.sqlite",
        grace_seconds=settings.blob_grace_seconds,
        delete=args.delete,
    )
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
