"""Object storage contract. Keys are private and never taken from a client."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

_SAFE_KEY = re.compile(r"^[A-Za-z0-9._/-]+$")
_ORG = re.compile(r"^[A-Za-z0-9._-]+$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class StorageError(Exception):
    """The object store could not complete the requested operation."""


@dataclass(frozen=True)
class ObjectStat:
    key: str
    byte_size: int
    sha256: str | None = None


class ObjectStore(Protocol):
    def put_file(self, key: str, source: Path) -> ObjectStat: ...

    def get_bytes(self, key: str) -> bytes: ...

    def download(self, key: str, destination: Path) -> ObjectStat: ...

    def head(self, key: str) -> ObjectStat | None: ...

    def delete(self, key: str) -> None: ...

    def exists(self, key: str) -> bool: ...

    def ping(self) -> None: ...

    def list_keys(self, prefix: str) -> list[str]: ...


def validate_object_key(key: str) -> str:
    if not key or key.startswith("/") or ".." in key.split("/") or "\\" in key or not _SAFE_KEY.fullmatch(key):
        raise StorageError("object key is not a safe private key")
    return key


def organization_object_key(organization_id: str, sha256: str) -> str:
    if not _ORG.fullmatch(organization_id):
        raise StorageError("organization id is not safe for an object key")
    if not _SHA256.fullmatch(sha256):
        raise StorageError("object hash is not a SHA-256 digest")
    return f"org/{organization_id}/sha256/{sha256}"


def staging_object_key(organization_id: str, token: str) -> str:
    if not _ORG.fullmatch(organization_id) or not _ORG.fullmatch(token):
        raise StorageError("staging key components are not safe")
    return f"org/{organization_id}/staging/{token}"


def sha256_file(path: Path) -> tuple[str, int]:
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
