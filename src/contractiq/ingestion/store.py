"""Filesystem blobs plus a SQLite document index."""

import errno
import hashlib
import os
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

from contractiq.identity import normalize_contract_id
from contractiq.schema.models import DocumentMetadata

MAX_PDF_BYTES = 64 * 1024 * 1024

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL UNIQUE,
    filename TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    blob_path TEXT NOT NULL,
    cuad_contract_id TEXT,
    created_at TEXT NOT NULL
)
"""


class DocumentRepository:
    """One writer. The document id is the SHA-256 of the original bytes."""

    def __init__(self, db_path: Path, blob_dir: Path) -> None:
        blob_dir.mkdir(parents=True, exist_ok=True)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.blob_dir = blob_dir
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, timeout=5.0, isolation_level=None, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def add_pdf(self, source: Path, *, cuad_contract_id: str | None = None) -> DocumentMetadata:
        with self._lock:
            return self._add_pdf(source, cuad_contract_id=cuad_contract_id)

    def _add_pdf(self, source: Path, *, cuad_contract_id: str | None = None) -> DocumentMetadata:
        if not source.is_file():
            raise FileNotFoundError(source)
        filename = safe_pdf_filename(source.name)
        size = source.stat().st_size
        if size == 0:
            raise ValueError(f"{filename} is empty")
        if size > MAX_PDF_BYTES:
            raise ValueError(f"{filename} exceeds {MAX_PDF_BYTES} bytes")
        data = source.read_bytes()
        if len(data) != size:
            raise ValueError(f"{filename} changed while it was being read")
        if not data.startswith(b"%PDF-"):
            raise ValueError(f"{filename} is not a PDF")
        digest = hashlib.sha256(data).hexdigest()
        existing = self._conn.execute(
            "SELECT * FROM documents WHERE sha256 = ?",
            (digest,),
        ).fetchone()
        blob_path = self._blob_path(digest)
        if existing is not None:
            self._ensure_blob(blob_path, data)
            return _row_to_metadata(existing)
        self._atomic_write(blob_path, data)
        created_at = datetime.now(UTC)
        try:
            self._conn.execute("BEGIN IMMEDIATE")
            self._conn.execute(
                """
                INSERT INTO documents (
                    document_id, sha256, filename, byte_size, blob_path, cuad_contract_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    digest,
                    digest,
                    filename,
                    len(data),
                    str(blob_path),
                    cuad_contract_id,
                    created_at.isoformat(),
                ),
            )
            self._conn.commit()
        except Exception:
            _rollback(self._conn)
            current = self._conn.execute(
                "SELECT * FROM documents WHERE sha256 = ?",
                (digest,),
            ).fetchone()
            if current is not None:
                return _row_to_metadata(current)
            blob_path.unlink(missing_ok=True)
            raise
        return DocumentMetadata(
            document_id=digest,
            sha256=digest,
            filename=filename,
            byte_size=len(data),
            blob_path=str(blob_path),
            cuad_contract_id=cuad_contract_id,
            created_at=created_at,
        )

    def _blob_path(self, digest: str) -> Path:
        blob_path = self.blob_dir / f"{digest}.pdf"
        if _is_symlink(blob_path):
            raise ValueError("refusing to follow a symlink in the blob directory")
        resolved = blob_path.resolve()
        root = self.blob_dir.resolve()
        if not resolved.is_relative_to(root):
            raise ValueError("blob path escaped the document store")
        return resolved

    def contained_blob(self, blob_path: str) -> Path:
        """Return a regular file inside the blob directory. Symlinks are refused."""
        candidate = Path(blob_path)
        if _is_symlink(candidate):
            raise ValueError("refusing to follow a symlink in the blob directory")
        resolved = candidate.resolve()
        root = self.blob_dir.resolve()
        if not resolved.is_relative_to(root) or not resolved.is_file():
            raise ValueError("blob path escaped the document store")
        return resolved

    def _ensure_blob(self, blob_path: Path, data: bytes) -> None:
        if _is_symlink(blob_path):
            raise ValueError("refusing to follow a symlink in the blob directory")
        if blob_path.is_file() and blob_path.read_bytes() == data:
            return
        self._atomic_write(blob_path, data)

    def _atomic_write(self, blob_path: Path, data: bytes) -> None:
        if _is_symlink(blob_path):
            raise ValueError("refusing to follow a symlink in the blob directory")
        partial = blob_path.with_name(f".{blob_path.name}.partial")
        if _is_symlink(partial):
            raise ValueError("refusing to follow a symlink in the blob directory")
        if partial.exists():
            partial.unlink()
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        try:
            descriptor = os.open(partial, flags, 0o600)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise ValueError("refusing to follow a symlink in the blob directory") from exc
            raise
        try:
            remaining = data
            while remaining:
                written = os.write(descriptor, remaining)
                if written <= 0:
                    raise ValueError("blob write was incomplete")
                remaining = remaining[written:]
            os.fsync(descriptor)
        except Exception:
            os.close(descriptor)
            partial.unlink(missing_ok=True)
            raise
        os.close(descriptor)
        os.replace(partial, blob_path)

    def get(self, document_id: str) -> DocumentMetadata | None:
        with self._lock:
            return self._get(document_id)

    def _get(self, document_id: str) -> DocumentMetadata | None:
        row = self._conn.execute(
            "SELECT * FROM documents WHERE document_id = ?",
            (document_id,),
        ).fetchone()
        if row is None:
            return None
        return _row_to_metadata(row)


def _is_symlink(path: Path) -> bool:
    try:
        return path.lstat().st_mode & 0o170000 == 0o120000
    except FileNotFoundError:
        return False


def _rollback(connection: sqlite3.Connection) -> None:
    try:
        connection.rollback()
    except sqlite3.OperationalError:
        return


def safe_pdf_filename(name: str) -> str:
    """Reject a name that is not a single path component."""
    if not name or name in {".", ".."} or name != Path(name).name or "\x00" in name or "\\" in name:
        raise ValueError("unsafe PDF filename")
    return name


def identify_contract(filename: str, known_contract_ids: set[str]) -> str | None:
    """Attach a CUAD id when the filename normalizes to a known contract.

    `known_contract_ids` is an injected set of ids. This function does not
    open gold files, so extraction code never reads labels in order to name
    a document.
    """
    contract_id = normalize_contract_id(filename)
    if contract_id in known_contract_ids:
        return contract_id
    return None


def _row_to_metadata(row: sqlite3.Row) -> DocumentMetadata:
    return DocumentMetadata(
        document_id=row["document_id"],
        sha256=row["sha256"],
        filename=row["filename"],
        byte_size=row["byte_size"],
        blob_path=row["blob_path"],
        cuad_contract_id=row["cuad_contract_id"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )
