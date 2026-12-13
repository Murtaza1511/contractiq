"""Consistent local copies of one serving directory. Nothing is uploaded."""

import hashlib
import sqlite3
from pathlib import Path


class BackupError(Exception):
    """The copy is not safe to keep or restore."""


def backup_serving(serving_dir: Path, destination: Path) -> None:
    """Snapshot both databases, then copy only hash-matched blobs from that snapshot."""
    if destination.exists():
        raise BackupError("backup destination already exists")
    _require_layout(serving_dir)
    destination.mkdir()
    _copy_db(serving_dir / "serving.sqlite", destination / "serving.sqlite")
    _copy_db(serving_dir / "documents.sqlite", destination / "documents.sqlite")
    blob_dest = destination / "blobs"
    blob_dest.mkdir()
    root = (serving_dir / "blobs").resolve()
    connection = sqlite3.connect(destination / "documents.sqlite")
    try:
        rows = connection.execute("SELECT document_id, sha256, blob_path FROM documents").fetchall()
    finally:
        connection.close()
    for document_id, sha256, blob_path in rows:
        source = Path(str(blob_path))
        if source.is_symlink():
            raise BackupError("a document blob is a symlink")
        resolved = source.resolve()
        if not resolved.is_file() or not resolved.is_relative_to(root):
            raise BackupError("a document blob is outside document storage")
        data = resolved.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != sha256 or digest != document_id:
            raise BackupError("a document blob does not match its stored hash")
        (blob_dest / f"{digest}.pdf").write_bytes(data)
    _integrity(destination / "serving.sqlite")
    _integrity(destination / "documents.sqlite")


def restore_serving(backup_dir: Path, serving_dir: Path) -> None:
    """Restore into an empty directory and point blob paths at the restored files."""
    if serving_dir.exists():
        raise BackupError("restore destination already exists")
    for name in ("serving.sqlite", "documents.sqlite"):
        if not (backup_dir / name).is_file():
            raise BackupError("backup database is missing")
    serving_dir.mkdir(parents=True)
    _copy_db(backup_dir / "serving.sqlite", serving_dir / "serving.sqlite")
    _copy_db(backup_dir / "documents.sqlite", serving_dir / "documents.sqlite")
    blob_dest = serving_dir / "blobs"
    blob_dest.mkdir()
    connection = sqlite3.connect(serving_dir / "documents.sqlite")
    try:
        rows = connection.execute("SELECT document_id, sha256 FROM documents").fetchall()
        for document_id, sha256 in rows:
            source = backup_dir / "blobs" / f"{sha256}.pdf"
            if not source.is_file() or source.is_symlink():
                raise BackupError("backup blob is missing")
            data = source.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest != sha256 or digest != document_id:
                raise BackupError("restored blob does not match its stored hash")
            target = (blob_dest / f"{digest}.pdf").resolve()
            target.write_bytes(data)
            connection.execute(
                "UPDATE documents SET blob_path = ? WHERE document_id = ?",
                (str(target), document_id),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    _integrity(serving_dir / "serving.sqlite")
    _integrity(serving_dir / "documents.sqlite")


def _copy_db(source: Path, destination: Path) -> None:
    if not source.is_file():
        raise BackupError("serving database is missing")
    origin = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    copied = sqlite3.connect(destination)
    try:
        origin.backup(copied)
    finally:
        copied.close()
        origin.close()
    _seal_snapshot(destination)
    _integrity(destination)


def _seal_snapshot(path: Path) -> None:
    """Leave a single consistent file. The live database is not opened here."""
    connection = sqlite3.connect(path)
    try:
        row = connection.execute("PRAGMA journal_mode=DELETE").fetchone()
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        connection.close()
    if row is None or str(row[0]).lower() != "delete":
        raise BackupError("backup snapshot stayed in WAL mode")
    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{path}{suffix}")
        if sidecar.is_symlink():
            raise BackupError("backup snapshot sidecar is a symlink")
        if sidecar.exists():
            sidecar.unlink()


def _integrity(path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        row = connection.execute("PRAGMA integrity_check").fetchone()
    finally:
        connection.close()
    if row is None or row[0] != "ok":
        raise BackupError("sqlite integrity check failed")


def _require_layout(serving_dir: Path) -> None:
    for name in ("serving.sqlite", "documents.sqlite"):
        if not (serving_dir / name).is_file():
            raise BackupError("serving database is missing")
    if not (serving_dir / "blobs").is_dir():
        raise BackupError("document storage is missing")
