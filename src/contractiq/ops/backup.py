"""Consistent local copies of one serving directory. Nothing is uploaded."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlparse, urlunparse

from contractiq.persistence.live_guard import LiveDataRefused


class BackupError(Exception):
    """The copy is not safe to keep or restore."""


_REPO_ROOT = Path(__file__).resolve().parents[3]
_LIVE_BACKUP_ROOTS = (
    _REPO_ROOT / "data" / "serving",
)


def backup_serving(serving_dir: Path, destination: Path) -> None:
    """Snapshot both databases, then copy only hash-matched blobs from that snapshot."""
    if destination.exists():
        raise BackupError("backup destination already exists")
    _refuse_live(serving_dir)
    _refuse_live(destination)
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
    _write_manifest(
        destination,
        {
            "backend": "sqlite",
            "created_at": datetime.now(UTC).isoformat(),
            "encrypted": False,
            "pitr": False,
        },
    )


def restore_serving(backup_dir: Path, serving_dir: Path, *, confirm_target: str | None = None) -> None:
    """Restore into an empty directory and point blob paths at the restored files."""
    if serving_dir.exists():
        raise BackupError("restore destination already exists")
    _refuse_live(backup_dir)
    _refuse_live(serving_dir)
    if confirm_target is not None and confirm_target != str(serving_dir):
        raise BackupError("restore target confirmation does not match")
    source, cleanup = _plaintext_backup(backup_dir)
    try:
        _restore_serving_plaintext(source, serving_dir)
    finally:
        if cleanup is not None:
            shutil.rmtree(cleanup, ignore_errors=True)


def _restore_serving_plaintext(backup_dir: Path, serving_dir: Path) -> None:
    manifest = _read_manifest(backup_dir)
    if manifest is not None and manifest.get("backend") != "sqlite":
        raise BackupError("backup backend does not match sqlite restore")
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


def backup_postgres(
    destination: Path,
    *,
    dump_sql: str,
    blob_dir: Path,
    dsn_label: str,
) -> None:
    """Write a PostgreSQL logical dump and hash-checked local blobs."""
    if destination.exists():
        raise BackupError("backup destination already exists")
    _refuse_live(destination)
    if not dump_sql.strip():
        raise BackupError("postgres dump is empty")
    destination.mkdir()
    dump_path = destination / "contractiq.sql"
    dump_path.write_text(dump_sql, encoding="utf-8")
    os.chmod(dump_path, 0o600)
    blob_dest = destination / "blobs"
    blob_dest.mkdir()
    if blob_dir.is_dir():
        for source in sorted(blob_dir.iterdir()):
            if source.is_symlink() or not source.is_file() or source.suffix != ".pdf":
                continue
            data = source.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if source.name != f"{digest}.pdf":
                raise BackupError("a document blob does not match its stored hash")
            (blob_dest / source.name).write_bytes(data)
    _write_manifest(
        destination,
        {
            "backend": "postgres",
            "created_at": datetime.now(UTC).isoformat(),
            "encrypted": False,
            "pitr": False,
            "dsn_label": dsn_label,
        },
    )


def restore_postgres(
    backup_dir: Path,
    *,
    apply_sql,
    blob_dir: Path,
    confirm_target: str,
    expected_target: str,
) -> None:
    """Restore a PostgreSQL dump into an empty disposable database."""
    if confirm_target != expected_target:
        raise BackupError("restore target confirmation does not match")
    _refuse_live(backup_dir)
    source, cleanup = _plaintext_backup(backup_dir)
    try:
        _restore_postgres_plaintext(source, apply_sql=apply_sql, blob_dir=blob_dir)
    finally:
        if cleanup is not None:
            shutil.rmtree(cleanup, ignore_errors=True)


def _restore_postgres_plaintext(backup_dir: Path, *, apply_sql, blob_dir: Path) -> None:
    manifest = _read_manifest(backup_dir)
    if manifest is None or manifest.get("backend") != "postgres":
        raise BackupError("backup backend does not match postgres restore")
    dump_path = backup_dir / "contractiq.sql"
    if not dump_path.is_file():
        raise BackupError("backup database is missing")
    apply_sql(dump_path.read_text(encoding="utf-8"))
    blob_dir.mkdir(parents=True, exist_ok=True)
    blobs = backup_dir / "blobs"
    if blobs.is_dir():
        for source in blobs.iterdir():
            if source.is_symlink() or not source.is_file():
                raise BackupError("backup blob is missing")
            data = source.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if source.name != f"{digest}.pdf":
                raise BackupError("restored blob does not match its stored hash")
            (blob_dir / source.name).write_bytes(data)


def backup_postgres_objects(
    destination: Path,
    *,
    dump_sql: str,
    objects,
    inventory: list[dict],
    dsn_label: str,
) -> dict:
    """Copy a PostgreSQL dump and the inventoried private objects.

    This is not a frozen recovery point. Concurrent uploads or deletions during
    the copy are reported in the manifest. PITR is not claimed.
    """
    if destination.exists():
        raise BackupError("backup destination already exists")
    _refuse_live(destination)
    if not dump_sql.strip():
        raise BackupError("postgres dump is empty")
    destination.mkdir()
    dump_path = destination / "contractiq.sql"
    dump_path.write_text(dump_sql, encoding="utf-8")
    os.chmod(dump_path, 0o600)
    dump_digest = hashlib.sha256(dump_sql.encode("utf-8")).hexdigest()
    object_dir = destination / "objects"
    object_dir.mkdir()
    copied: list[dict] = []
    missing: list[str] = []
    mismatched: list[str] = []
    for item in inventory:
        key = str(item["storage_key"])
        target = object_dir / key
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            stat = objects.download(key, target)
        except Exception:
            missing.append(key)
            continue
        digest, size = _hash_file(target)
        expected_size = int(item["byte_size"])
        expected_hash = str(item["sha256"])
        if digest != expected_hash or size != expected_size or (stat.sha256 and stat.sha256 != expected_hash):
            mismatched.append(key)
            continue
        copied.append({"storage_key": key, "sha256": digest, "byte_size": size})
    present = set()
    if hasattr(objects, "list_keys"):
        organizations = sorted({str(item["organization_id"]) for item in inventory})
        for organization_id in organizations:
            present.update(objects.list_keys(f"org/{organization_id}/"))
    inventoried = {str(item["storage_key"]) for item in inventory}
    unexpected = sorted(key for key in present if key not in inventoried and "/sha256/" in key)
    status = "complete" if not missing and not mismatched else "incomplete"
    manifest = {
        "backend": "postgres",
        "created_at": datetime.now(UTC).isoformat(),
        "encrypted": False,
        "pitr": False,
        "consistent_recovery_point": False,
        "dsn_label": dsn_label,
        "dump_sha256": dump_digest,
        "status": status,
        "objects": copied,
        "missing_objects": missing,
        "mismatched_objects": mismatched,
        "unexpected_objects": unexpected,
    }
    _write_manifest(destination, manifest)
    if status != "complete":
        raise BackupError("backup object inventory is incomplete")
    return manifest


def restore_postgres_objects(
    backup_dir: Path,
    *,
    apply_sql,
    objects,
    confirm_target: str,
    expected_target: str,
) -> dict:
    """Restore a dump and objects into a disposable environment, then verify hashes."""
    if confirm_target != expected_target:
        raise BackupError("restore target confirmation does not match")
    _refuse_live(backup_dir)
    source, cleanup = _plaintext_backup(backup_dir)
    try:
        return _restore_postgres_objects_plaintext(
            source,
            apply_sql=apply_sql,
            objects=objects,
        )
    finally:
        if cleanup is not None:
            shutil.rmtree(cleanup, ignore_errors=True)


def _restore_postgres_objects_plaintext(backup_dir: Path, *, apply_sql, objects) -> dict:
    manifest = _read_manifest(backup_dir)
    if manifest is None or manifest.get("backend") != "postgres":
        raise BackupError("backup backend does not match postgres restore")
    dump_path = backup_dir / "contractiq.sql"
    if not dump_path.is_file():
        raise BackupError("backup database is missing")
    dump_sql = dump_path.read_text(encoding="utf-8")
    expected_dump = manifest.get("dump_sha256")
    if expected_dump and hashlib.sha256(dump_sql.encode("utf-8")).hexdigest() != expected_dump:
        raise BackupError("backup dump failed integrity checks")
    apply_sql(dump_sql)
    missing: list[str] = []
    mismatched: list[str] = []
    restored: list[str] = []
    for item in manifest.get("objects") or []:
        key = str(item["storage_key"])
        source = backup_dir / "objects" / key
        if not source.is_file():
            missing.append(key)
            continue
        digest, size = _hash_file(source)
        if digest != item["sha256"] or size != int(item["byte_size"]):
            mismatched.append(key)
            continue
        objects.put_file(key, source)
        check = backup_dir / "objects" / f".verify-{Path(key).name}"
        objects.download(key, check)
        restored_digest, restored_size = _hash_file(check)
        check.unlink(missing_ok=True)
        if restored_digest != digest or restored_size != size:
            mismatched.append(key)
            continue
        restored.append(key)
    report = {
        "status": "complete" if not missing and not mismatched else "incomplete",
        "restored_objects": restored,
        "missing_objects": missing,
        "mismatched_objects": mismatched,
        "unexpected_objects": list(manifest.get("unexpected_objects") or []),
    }
    if report["status"] != "complete":
        raise BackupError("restored objects failed integrity checks")
    return report


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def dump_postgres(dsn: str) -> str:
    pg_dump = shutil.which("pg_dump")
    if pg_dump is None:
        raise BackupError("pg_dump is required for PostgreSQL backup")
    safe_dsn, env = _pg_dump_connection(dsn)
    result = subprocess.run(
        [pg_dump, "--no-owner", "--no-acl", "--format=plain", safe_dsn],
        capture_output=True,
        text=True,
        env=env,
    )
    if result.returncode != 0:
        raise BackupError("postgres dump failed")
    return result.stdout


def _pg_dump_connection(dsn: str) -> tuple[str, dict[str, str]]:
    """Keep the database password out of process arguments."""
    env = os.environ.copy()
    parsed = urlparse(dsn)
    if parsed.scheme in {"postgres", "postgresql"} and parsed.password:
        env["PGPASSWORD"] = unquote(parsed.password)
        host = parsed.hostname or ""
        if parsed.port:
            host = f"{host}:{parsed.port}"
        user = parsed.username or ""
        netloc = f"{user}@{host}" if user else host
        safe = urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment))
        return safe, env
    parts = []
    for part in dsn.split():
        if part.lower().startswith("password="):
            env["PGPASSWORD"] = part.split("=", 1)[1]
            continue
        parts.append(part)
    return " ".join(parts) if parts else dsn, env


def _plaintext_backup(backup_dir: Path) -> tuple[Path, Path | None]:
    manifest = _read_manifest(backup_dir)
    if manifest is None or manifest.get("encrypted") is not True:
        return backup_dir, None
    from contractiq.ops.backup_crypto import decrypt_backup_directory

    destination = backup_dir.parent / f".{backup_dir.name}.decrypt"
    if destination.exists():
        shutil.rmtree(destination)
    decrypt_backup_directory(backup_dir, destination)
    return destination, destination


def _write_manifest(destination: Path, payload: dict) -> None:
    path = destination / "manifest.json"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def _read_manifest(backup_dir: Path) -> dict | None:
    path = backup_dir / "manifest.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _refuse_live(path: Path) -> None:
    resolved = path.expanduser().resolve()
    lowered = str(resolved).lower()
    if "contractiq-demo" in lowered:
        raise BackupError("live serving or demo database paths are refused")
    for root in _LIVE_BACKUP_ROOTS:
        live = root.expanduser().resolve()
        if resolved == live or live in resolved.parents:
            raise BackupError("live serving or demo database paths are refused")
    try:
        if resolved.name in {"serving.sqlite", "documents.sqlite"} and resolved.parent in {
            item.expanduser().resolve() for item in _LIVE_BACKUP_ROOTS
        }:
            raise LiveDataRefused("live serving or demo database paths are refused")
    except LiveDataRefused as exc:
        raise BackupError("live serving or demo database paths are refused") from exc


def _require_layout(serving_dir: Path) -> None:
    for name in ("serving.sqlite", "documents.sqlite"):
        if not (serving_dir / name).is_file():
            raise BackupError("serving database is missing")
    if not (serving_dir / "blobs").is_dir():
        raise BackupError("document storage is missing")
