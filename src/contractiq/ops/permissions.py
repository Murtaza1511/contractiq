"""Permissions for the serving tree only. This does not chown other directories."""

import os
import stat
from pathlib import Path

DIR_MODE = 0o700
FILE_MODE = 0o600
_PRIVATE_BITS = 0o077


class ServingPermissionError(OSError):
    """The serving tree is not private to the current process."""


def prepare_serving_tree(serving_dir: Path) -> None:
    """Create the serving, blob, and backup directories and restrict their mode.

    The parent directory must already exist. Its mode is left unchanged.
    Ownership is not changed. Run this process as the service account.
    """
    parent = serving_dir.parent
    if parent.is_symlink() or not parent.is_dir():
        raise ServingPermissionError("The parent of the serving directory must already exist")
    if serving_dir.is_symlink():
        raise ServingPermissionError("The serving directory must not be a symlink")
    serving_dir.mkdir(mode=DIR_MODE, exist_ok=True)
    os.chmod(serving_dir, DIR_MODE)
    for name in ("blobs", "backups"):
        child = serving_dir / name
        if child.is_symlink():
            raise ServingPermissionError(f"{name} must not be a symlink")
        child.mkdir(mode=DIR_MODE, exist_ok=True)
        os.chmod(child, DIR_MODE)
    for name in (
        "serving.sqlite",
        "serving.sqlite-wal",
        "serving.sqlite-shm",
        "documents.sqlite",
        "documents.sqlite-wal",
        "documents.sqlite-shm",
    ):
        candidate = serving_dir / name
        if not candidate.exists():
            continue
        if candidate.is_symlink() or not candidate.is_file():
            raise ServingPermissionError(f"{name} must be a regular file")
        os.chmod(candidate, FILE_MODE)


def assert_serving_tree(serving_dir: Path) -> None:
    """Fail when the serving tree is missing, shared, or reached through a symlink."""
    _assert_directory(serving_dir, "serving")
    _assert_directory(serving_dir / "blobs", "blobs")
    backups = serving_dir / "backups"
    if backups.exists() or backups.is_symlink():
        _assert_directory(backups, "backups")
    for name in ("serving.sqlite", "documents.sqlite"):
        candidate = serving_dir / name
        if candidate.exists() or candidate.is_symlink():
            _assert_file(candidate, name)


def assert_service_identity(expected_user: str) -> None:
    """When an account name is configured, the process must already be that user."""
    if not expected_user:
        return
    current = _current_user()
    if current != expected_user:
        raise ServingPermissionError("The serving process is not running as the configured service account")


def _assert_directory(path: Path, label: str) -> None:
    if path.is_symlink() or not path.is_dir():
        raise ServingPermissionError(f"{label} must be a real directory")
    _assert_owner(path, label)
    if stat.S_IMODE(path.stat().st_mode) & _PRIVATE_BITS:
        raise ServingPermissionError(f"{label} is accessible to other users")


def _assert_file(path: Path, label: str) -> None:
    if path.is_symlink() or not path.is_file():
        raise ServingPermissionError(f"{label} must be a regular file")
    _assert_owner(path, label)
    if stat.S_IMODE(path.stat().st_mode) & _PRIVATE_BITS:
        raise ServingPermissionError(f"{label} is accessible to other users")


def _assert_owner(path: Path, label: str) -> None:
    if path.stat().st_uid != os.getuid():
        raise ServingPermissionError(f"{label} is not owned by this process")


def _current_user() -> str:
    import getpass

    return getpass.getuser()


def main(argv: list[str] | None = None) -> None:
    import argparse

    from contractiq.config import get_settings

    parser = argparse.ArgumentParser(description="Restrict the ContractIQ serving directory.")
    parser.add_argument("command", choices=("prepare", "check"))
    args = parser.parse_args(argv)
    settings = get_settings()
    serving = settings.data_dir / "serving"
    if args.command == "prepare":
        prepare_serving_tree(serving)
        print("serving_permissions=prepared")
        return
    assert_service_identity(settings.service_user)
    assert_serving_tree(serving)
    print("serving_permissions=ok")


if __name__ == "__main__":
    main()
