"""Refuse live serving and demo database paths."""

from __future__ import annotations

from pathlib import Path

FORBIDDEN_MARKERS = (
    "contractiq-demo",
    "/data/serving/",
    "\\data\\serving\\",
)


class LiveDataRefused(ValueError):
    """The requested path is live serving or demo data."""


def assert_not_live_path(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    text = str(resolved)
    lowered = text.lower()
    if any(marker in lowered for marker in FORBIDDEN_MARKERS):
        raise LiveDataRefused("live serving or demo database paths are refused")
    if resolved.name in {"serving.sqlite", "documents.sqlite"} and "serving" in resolved.parts:
        raise LiveDataRefused("live serving or demo database paths are refused")
    return resolved
