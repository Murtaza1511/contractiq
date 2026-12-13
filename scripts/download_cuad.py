"""Download official CUAD files and verify checksums.

Original bytes are stored under data/raw/cuad and are not modified.
The dataset is gitignored. Checksums live in data/manifests so a later
run can prove the files did not change.

Exit code 1 means an integrity check failed. Do not continue past that.
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contractiq.gold.integrity import FileChecksum, load_checksums, sha256_file, verify_checksums, write_checksums

USER_AGENT = "contractiq-dataset/0.1"
CHECKSUM_PATH = ROOT / "data" / "manifests" / "dataset_checksums.json"
RAW_ROOT = ROOT / "data" / "raw" / "cuad"

SOURCES: dict[str, str] = {
    "master_clauses.csv": (
        "https://huggingface.co/datasets/theatticusproject/cuad/resolve/main/"
        "CUAD_v1/master_clauses.csv?download=true"
    ),
    "category_descriptions.csv": (
        "https://raw.githubusercontent.com/The-Atticus-Project/cuad/main/category_descriptions.csv"
    ),
    "data.zip": "https://raw.githubusercontent.com/The-Atticus-Project/cuad/main/data.zip",
}

PDF_SOURCES: dict[str, str] = {
    "pdfs/UnionDentalHoldingsInc_20050204_8-KA_EX-10_3345577_EX-10_Affiliate Agreement.pdf": (
        "https://huggingface.co/datasets/theatticusproject/cuad/resolve/main/"
        "CUAD_v1/full_contract_pdf/Part_I/Affiliate_Agreements/"
        "UnionDentalHoldingsInc_20050204_8-KA_EX-10_3345577_EX-10_Affiliate%20Agreement.pdf"
        "?download=true"
    ),
    "pdfs/TubeMediaCorp_20060310_8-K_EX-10.1_513921_EX-10.1_Affiliate Agreement.pdf": (
        "https://huggingface.co/datasets/theatticusproject/cuad/resolve/main/"
        "CUAD_v1/full_contract_pdf/Part_I/Affiliate_Agreements/"
        "TubeMediaCorp_20060310_8-K_EX-10.1_513921_EX-10.1_Affiliate%20Agreement.pdf"
        "?download=true"
    ),
}

ZIP_MEMBERS = (
    "train_separate_questions.json",
    "test.json",
    "CUADv1.json",
)


def download(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".partial")
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=120) as response, temporary.open("wb") as handle:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            handle.write(chunk)
    temporary.replace(destination)


def extract_zip(zip_path: Path, destination: Path) -> None:
    with zipfile.ZipFile(zip_path) as archive:
        names = set(archive.namelist())
        missing = [name for name in ZIP_MEMBERS if name not in names]
        if missing:
            raise SystemExit(f"data.zip is missing {missing}")
        for name in ZIP_MEMBERS:
            target = destination / name
            data = archive.read(name)
            target.write_bytes(data)


def record(root: Path) -> dict[str, FileChecksum]:
    specs: dict[str, FileChecksum] = {}
    for relative, url in {**SOURCES, **PDF_SOURCES}.items():
        path = root / relative
        specs[relative] = FileChecksum(sha256=sha256_file(path), bytes=path.stat().st_size, url=url)
    for name in ZIP_MEMBERS:
        path = root / name
        specs[name] = FileChecksum(
            sha256=sha256_file(path),
            bytes=path.stat().st_size,
            url=SOURCES["data.zip"] + f"#{name}",
        )
    return specs


def main() -> None:
    parser = argparse.ArgumentParser(description="Download CUAD and verify checksums.")
    parser.add_argument(
        "--record-checksums",
        action="store_true",
        help="Write data/manifests/dataset_checksums.json from the files just downloaded.",
    )
    args = parser.parse_args()
    RAW_ROOT.mkdir(parents=True, exist_ok=True)
    for relative, url in {**SOURCES, **PDF_SOURCES}.items():
        destination = RAW_ROOT / relative
        if not destination.is_file():
            print(f"downloading {relative}")
            download(url, destination)
        else:
            print(f"present {relative}")
    extract_zip(RAW_ROOT / "data.zip", RAW_ROOT)
    if args.record_checksums:
        write_checksums(CHECKSUM_PATH, record(RAW_ROOT))
        print(f"wrote {CHECKSUM_PATH}")
        return
    if not CHECKSUM_PATH.is_file():
        raise SystemExit(
            "checksum file is missing. Run with --record-checksums after a trusted download, "
            "then review and commit data/manifests/dataset_checksums.json."
        )
    problems = verify_checksums(RAW_ROOT, load_checksums(CHECKSUM_PATH))
    if problems:
        print("\n".join(problems), file=sys.stderr)
        raise SystemExit(1)
    print("checksums match")


if __name__ == "__main__":
    main()
