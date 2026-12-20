"""Showcase paths. The authoritative demo directory is never used."""

from __future__ import annotations

from pathlib import Path

from contractiq.persistence.live_guard import LiveDataRefused, assert_not_live_path

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = REPO_ROOT / "data" / "showcase-demo"
SAMPLE_PDF = REPO_ROOT / "demo" / "fixtures" / "lumen_harbor_services_agreement.pdf"
KEY_NAME = ".demo-api-key"
PID_NAME = "showcase.pids"
FORBIDDEN_MARKERS = ("contractiq-demo-14-2", "contractiq-demo")


class ShowcasePathError(RuntimeError):
    """The showcase data directory is missing, live, or unsafe."""


def resolve_data_dir(path: Path | None = None) -> Path:
    target = (path or DEFAULT_DATA_DIR).expanduser().resolve()
    text = str(target).lower()
    if any(marker in text for marker in FORBIDDEN_MARKERS):
        raise ShowcasePathError("the authoritative demo directory is refused")
    try:
        assert_not_live_path(target / "serving")
    except LiveDataRefused as exc:
        raise ShowcasePathError("live serving or demo database paths are refused") from exc
    if target == (REPO_ROOT / "data").resolve():
        raise ShowcasePathError("the default data directory is refused for the showcase runtime")
    return target


def serving_dir(data_dir: Path) -> Path:
    return data_dir / "serving"


def key_path(data_dir: Path) -> Path:
    return data_dir / KEY_NAME


def pid_path(data_dir: Path) -> Path:
    return data_dir / PID_NAME
