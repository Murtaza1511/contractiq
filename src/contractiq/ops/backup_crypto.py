"""Encrypt and decrypt a completed backup directory. Keys stay outside the backup."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

from contractiq.ops.backup import BackupError, _read_manifest, _write_manifest
from contractiq.security.crypto import ALGORITHM, CryptoError, decrypt_bytes, encrypt_bytes
from contractiq.security.keys import BackupKey, load_backup_keys
from contractiq.security.secrets import SecretError


def encrypt_backup_directory(backup_dir: Path, *, keys: list[BackupKey] | None = None) -> dict:
    """Replace backup file contents with AES-256-GCM ciphertext. The key is not written."""
    if backup_dir.is_symlink() or not backup_dir.is_dir():
        raise BackupError("backup directory is missing")
    manifest = _read_manifest(backup_dir)
    if manifest is None:
        raise BackupError("backup manifest is missing")
    if manifest.get("encrypted") is True:
        raise BackupError("backup is already encrypted")
    try:
        loaded = keys if keys is not None else load_backup_keys(backup_dir=backup_dir, required=True)
    except SecretError as exc:
        raise BackupError(str(exc)) from exc
    if not loaded:
        raise BackupError("CONTRACTIQ_BACKUP_KEY is required")
    current = loaded[0]
    files: list[dict] = []
    for path in _backup_files(backup_dir):
        relative = path.relative_to(backup_dir).as_posix()
        plaintext = path.read_bytes()
        ciphertext = encrypt_bytes(current.material, plaintext, aad=relative.encode("utf-8"))
        path.write_bytes(ciphertext)
        os.chmod(path, 0o600)
        files.append(
            {
                "path": relative,
                "sha256": hashlib.sha256(ciphertext).hexdigest(),
                "byte_size": len(ciphertext),
            }
        )
    manifest["encrypted"] = True
    manifest["encryption"] = {
        "algorithm": ALGORITHM,
        "key_id": current.key_id,
        "files": files,
    }
    _assert_key_absent(backup_dir, current)
    _write_manifest(backup_dir, manifest)
    return manifest


def decrypt_backup_directory(
    backup_dir: Path,
    destination: Path,
    *,
    keys: list[BackupKey] | None = None,
) -> Path:
    """Decrypt an encrypted backup into an empty directory. Wrong or missing keys fail closed."""
    if destination.exists():
        raise BackupError("decrypt destination already exists")
    manifest = _read_manifest(backup_dir)
    if manifest is None:
        raise BackupError("backup manifest is missing")
    if manifest.get("encrypted") is not True:
        raise BackupError("backup is not encrypted")
    encryption = manifest.get("encryption") or {}
    if encryption.get("algorithm") != ALGORITHM:
        raise BackupError("backup encryption algorithm is not supported")
    try:
        loaded = keys if keys is not None else load_backup_keys(backup_dir=backup_dir, required=True)
    except SecretError as exc:
        raise BackupError(str(exc)) from exc
    if not loaded:
        raise BackupError("CONTRACTIQ_BACKUP_KEY is required")
    expected_id = str(encryption.get("key_id") or "")
    ordered = sorted(loaded, key=lambda item: 0 if item.key_id == expected_id else 1)
    destination.mkdir(parents=True)
    os.chmod(destination, 0o700)
    try:
        recorded = {str(item["path"]): item for item in encryption.get("files") or []}
        for path in _backup_files(backup_dir):
            relative = path.relative_to(backup_dir).as_posix()
            ciphertext = path.read_bytes()
            expected = recorded.get(relative)
            if expected is None:
                raise BackupError("encrypted backup file is not listed in the manifest")
            digest = hashlib.sha256(ciphertext).hexdigest()
            if digest != expected.get("sha256") or len(ciphertext) != int(expected.get("byte_size") or -1):
                raise BackupError("encrypted backup failed integrity checks")
            plaintext = _decrypt_with_keys(ordered, ciphertext, relative)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(plaintext)
            os.chmod(target, 0o600)
        manifest_copy = dict(manifest)
        manifest_copy["encrypted"] = False
        manifest_copy.pop("encryption", None)
        (destination / "manifest.json").write_text(json.dumps(manifest_copy, indent=2) + "\n", encoding="utf-8")
        os.chmod(destination / "manifest.json", 0o600)
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise
    return destination


def _decrypt_with_keys(keys: list[BackupKey], ciphertext: bytes, relative: str) -> bytes:
    last_error: Exception | None = None
    for key in keys:
        try:
            return decrypt_bytes(key.material, ciphertext, aad=relative.encode("utf-8"))
        except CryptoError as exc:
            last_error = exc
    raise BackupError("backup decryption failed") from last_error


def _backup_files(backup_dir: Path) -> list[Path]:
    found: list[Path] = []
    for path in sorted(backup_dir.rglob("*")):
        if path.is_symlink():
            raise BackupError("backup tree contains a symlink")
        if path.is_file() and path.name != "manifest.json":
            found.append(path)
    return found


def _assert_key_absent(backup_dir: Path, key: BackupKey) -> None:
    needle = key.material.hex().encode("ascii")
    for path in backup_dir.rglob("*"):
        if path.is_file() and needle in path.read_bytes():
            raise BackupError("backup key material was written into the backup")
