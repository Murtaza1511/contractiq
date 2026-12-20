"""TLS requirements for non-loopback database and object-storage endpoints."""

from __future__ import annotations

from urllib.parse import parse_qs, unquote, urlparse

_LOOPBACK = {"127.0.0.1", "localhost", "::1"}
_TLS_SSLMODES = {"require", "verify-ca", "verify-full"}


class TlsConfigError(RuntimeError):
    """Transport encryption is required and is not configured."""


def is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    return host.strip("[]").lower() in _LOOPBACK


def require_https_endpoint(url: str, *, require_tls: bool) -> None:
    """Refuse a non-loopback HTTP object-storage endpoint when TLS is required."""
    if not require_tls:
        return
    parsed = urlparse(url)
    if is_loopback_host(parsed.hostname):
        return
    if parsed.scheme != "https":
        raise TlsConfigError("TLS is required for non-loopback object storage")


def postgres_sslmode(dsn: str) -> str | None:
    parsed = urlparse(dsn)
    if parsed.scheme in {"postgres", "postgresql"}:
        values = parse_qs(parsed.query).get("sslmode")
        if values:
            return values[0].strip().lower()
        return None
    for part in dsn.split():
        if part.lower().startswith("sslmode="):
            return part.split("=", 1)[1].strip().lower()
    return None


def postgres_host(dsn: str) -> str | None:
    parsed = urlparse(dsn)
    if parsed.scheme in {"postgres", "postgresql"}:
        return parsed.hostname
    for part in dsn.split():
        if part.lower().startswith("host="):
            return unquote(part.split("=", 1)[1])
    return None


def require_postgres_tls(dsn: str, *, require_tls: bool) -> None:
    """Refuse a non-loopback PostgreSQL DSN that does not request TLS."""
    if not require_tls:
        return
    if is_loopback_host(postgres_host(dsn)):
        return
    mode = postgres_sslmode(dsn)
    if mode not in _TLS_SSLMODES:
        raise TlsConfigError("PostgreSQL TLS is required for non-loopback database connections")
