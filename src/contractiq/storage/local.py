"""Local filesystem object store. Used when PostgreSQL is configured with local objects."""

from __future__ import annotations

import os
from pathlib import Path

from contractiq.storage.base import ObjectStat, StorageError, sha256_file, validate_object_key


class LocalObjectStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def put_file(self, key: str, source: Path) -> ObjectStat:
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(f".{target.name}.partial")
        data_hash, size = sha256_file(source)
        with source.open("rb") as incoming, partial.open("wb") as outgoing:
            while True:
                block = incoming.read(1024 * 1024)
                if not block:
                    break
                outgoing.write(block)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        os.replace(partial, target)
        os.chmod(target, 0o600)
        return ObjectStat(key=key, byte_size=size, sha256=data_hash)

    def get_bytes(self, key: str) -> bytes:
        path = self._path(key)
        if not path.is_file():
            raise StorageError("object is missing")
        return path.read_bytes()

    def download(self, key: str, destination: Path) -> ObjectStat:
        path = self._path(key)
        if not path.is_file():
            raise StorageError("object is missing")
        destination.write_bytes(path.read_bytes())
        digest, size = sha256_file(destination)
        return ObjectStat(key=key, byte_size=size, sha256=digest)

    def head(self, key: str) -> ObjectStat | None:
        path = self._path(key)
        if not path.is_file():
            return None
        digest, size = sha256_file(path)
        return ObjectStat(key=key, byte_size=size, sha256=digest)

    def delete(self, key: str) -> None:
        path = self._path(key)
        path.unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def ping(self) -> None:
        if self.root.is_symlink() or not self.root.is_dir():
            raise StorageError("local object storage is not available")

    def list_keys(self, prefix: str) -> list[str]:
        validate_object_key(prefix.rstrip("/") or prefix)
        root = self.root.resolve()
        found: list[str] = []
        if not root.is_dir():
            return found
        for path in sorted(root.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            key = path.relative_to(root).as_posix()
            if key.startswith(prefix):
                found.append(key)
        return found

    def _path(self, key: str) -> Path:
        validate_object_key(key)
        candidate = (self.root / key).resolve()
        root = self.root.resolve()
        if not candidate.is_relative_to(root):
            raise StorageError("object key escaped local storage")
        return candidate
