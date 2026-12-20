"""Secret loading and redaction. Secret values are never logged."""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

_SECRET_PATTERNS = (
    re.compile(r"sk-or-[A-Za-z0-9_\-\.]+"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-+/=]+"),
    re.compile(r"A(KIA|SIA)[0-9A-Z]{16}"),
    re.compile(r"(?i)(aws_secret_access_key\s*[=:]\s*)\S+"),
    re.compile(r"(?i)(CONTRACTIQ_S3_SECRET_KEY\s*[=:]\s*)\S+"),
    re.compile(r"(?i)(x-amz-security-token\s*[=:]\s*)\S+"),
    re.compile(r"(?i)(CONTRACTIQ_BACKUP_KEY(?:_PREVIOUS)?\s*[=:]\s*)\S+"),
    re.compile(r"(?i)(OPENROUTER_API_KEY\s*[=:]\s*)\S+"),
    re.compile(r"(?i)(password\s*[=:]\s*)\S+"),
    re.compile(r"(postgres(?:ql)?://[^:/?#]+):([^@/]+)@"),
)

_SECRET_FIELD_NAMES = {
    "openrouter_api_key",
    "database_url",
    "s3_access_key",
    "s3_secret_key",
    "session_token",
    "aws_session_token",
    "x-amz-security-token",
    "backup_key",
    "api_key",
    "authorization",
    "password",
    "secret",
    "secret_key",
    "token",
}


class SecretError(RuntimeError):
    """A required secret is missing or unusable. The process must stop."""


def redact_secrets(text: str) -> str:
    """Remove credential material from a string. Contract text is not scanned here."""
    cleaned = text
    cleaned = _SECRET_PATTERNS[0].sub("[redacted]", cleaned)
    cleaned = _SECRET_PATTERNS[1].sub("Bearer [redacted]", cleaned)
    cleaned = _SECRET_PATTERNS[2].sub("[redacted]", cleaned)
    for pattern in _SECRET_PATTERNS[3:9]:
        cleaned = pattern.sub(lambda match: f"{match.group(1)}[redacted]", cleaned)
    cleaned = _SECRET_PATTERNS[9].sub(r"\1:[redacted]@", cleaned)
    return cleaned


def redact_mapping(payload: dict) -> dict:
    """Return a copy with secret-looking fields and values redacted."""
    redacted: dict = {}
    for key, value in payload.items():
        name = str(key).lower()
        if name in _SECRET_FIELD_NAMES or name.endswith("_secret") or name.endswith("_password"):
            redacted[key] = "[redacted]"
            continue
        if isinstance(value, str):
            redacted[key] = redact_secrets(value)
        elif isinstance(value, dict):
            redacted[key] = redact_mapping(value)
        else:
            redacted[key] = value
    return redacted


def require_secret(value: str | None, name: str) -> str:
    """Return a non-empty secret. Empty values fail closed."""
    if value is None or not str(value).strip():
        raise SecretError(f"{name} is required")
    return str(value)


def load_secret_file(path: Path, *, purpose: str) -> str:
    """Read a secret from a private file. The value is not logged."""
    if path.is_symlink() or not path.is_file():
        raise SecretError(f"{purpose} file is missing")
    mode = path.stat().st_mode
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise SecretError(f"{purpose} file must not be group or world accessible")
    value = path.read_text(encoding="utf-8").strip()
    return require_secret(value, purpose)


def env_secret(name: str) -> str:
    return os.environ.get(name, "")
