"""Provider-neutral backup key loading. Keys are never stored beside backups."""

from __future__ import annotations

import base64
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

from contractiq.security.secrets import SecretError, load_secret_file, require_secret

KEY_BYTES = 32


@dataclass(frozen=True)
class BackupKey:
    """One AES-256 key. The raw bytes are not included in repr."""

    key_id: str
    material: bytes

    def __repr__(self) -> str:
        return f"BackupKey(key_id={self.key_id!r})"


def key_id_for(material: bytes) -> str:
    return hashlib.sha256(material).hexdigest()[:16]


def parse_key_material(raw: str) -> bytes:
    text = raw.strip()
    material: bytes
    if len(text) == 64 and all(char in "0123456789abcdefABCDEF" for char in text):
        material = bytes.fromhex(text)
    else:
        padded = text + ("=" * ((4 - len(text) % 4) % 4))
        try:
            material = base64.urlsafe_b64decode(padded.encode("ascii"))
        except (ValueError, UnicodeEncodeError) as exc:
            raise SecretError("backup key is not valid key material") from exc
    if len(material) != KEY_BYTES:
        raise SecretError("backup key must be 32 bytes")
    return material


def _refuse_key_beside_backup(path: Path, backup_dir: Path | None) -> None:
    if backup_dir is None:
        return
    resolved = path.expanduser().resolve()
    backup = backup_dir.expanduser().resolve()
    if resolved == backup or backup in resolved.parents:
        raise SecretError("backup keys must not be stored beside encrypted backups")


def load_backup_key(
    *,
    env_name: str = "CONTRACTIQ_BACKUP_KEY",
    file_env_name: str = "CONTRACTIQ_BACKUP_KEY_FILE",
    backup_dir: Path | None = None,
    required: bool = True,
) -> BackupKey | None:
    """Load the current backup key from the environment or a private file."""
    file_value = os.environ.get(file_env_name, "").strip()
    env_value = os.environ.get(env_name, "").strip()
    if file_value and env_value:
        raise SecretError(f"{env_name} and {file_env_name} cannot both be set")
    raw = ""
    if file_value:
        path = Path(file_value)
        _refuse_key_beside_backup(path, backup_dir)
        raw = load_secret_file(path, purpose=env_name)
    elif env_value:
        raw = env_value
    if not raw:
        if required:
            raise SecretError(f"{env_name} is required")
        return None
    material = parse_key_material(require_secret(raw, env_name))
    return BackupKey(key_id=key_id_for(material), material=material)


def load_backup_keys(*, backup_dir: Path | None = None, required: bool = True) -> list[BackupKey]:
    """Return the current key, then the previous key when rotation is in progress."""
    current = load_backup_key(backup_dir=backup_dir, required=required)
    previous = load_backup_key(
        env_name="CONTRACTIQ_BACKUP_KEY_PREVIOUS",
        file_env_name="CONTRACTIQ_BACKUP_KEY_PREVIOUS_FILE",
        backup_dir=backup_dir,
        required=False,
    )
    keys: list[BackupKey] = []
    if current is not None:
        keys.append(current)
    if previous is not None and (current is None or previous.key_id != current.key_id):
        keys.append(previous)
    if required and not keys:
        raise SecretError("CONTRACTIQ_BACKUP_KEY is required")
    return keys
