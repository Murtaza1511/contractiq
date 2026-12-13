from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CUAD_ROOT = ROOT / "data" / "raw" / "cuad"
MANIFEST_DIR = ROOT / "data" / "manifests"


@pytest.fixture(scope="session")
def cuad_root() -> Path:
    if not (CUAD_ROOT / "master_clauses.csv").is_file():
        pytest.fail("CUAD files are missing. Run python scripts/download_cuad.py")
    return CUAD_ROOT


@pytest.fixture(scope="session")
def manifest_dir() -> Path:
    return MANIFEST_DIR
