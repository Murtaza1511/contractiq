"""Checksums for the untouched CUAD files."""

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel


class FileChecksum(BaseModel):
    sha256: str
    bytes: int
    url: str


class DatasetChecksums(BaseModel):
    files: dict[str, FileChecksum]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_checksums(path: Path) -> DatasetChecksums:
    return DatasetChecksums.model_validate_json(path.read_text(encoding="utf-8"))


def verify_checksums(root: Path, expected: DatasetChecksums) -> list[str]:
    """Return a list of problems. An empty list means every file matches."""
    problems: list[str] = []
    for relative, spec in expected.files.items():
        file_path = root / relative
        if not file_path.is_file():
            problems.append(f"missing {relative}")
            continue
        actual_bytes = file_path.stat().st_size
        actual_hash = sha256_file(file_path)
        if actual_bytes != spec.bytes or actual_hash != spec.sha256:
            problems.append(
                f"{relative} hash {actual_hash} bytes {actual_bytes} "
                f"!= expected {spec.sha256} bytes {spec.bytes}"
            )
    return problems


def write_checksums(path: Path, specs: dict[str, FileChecksum]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = DatasetChecksums(files=specs).model_dump()
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
