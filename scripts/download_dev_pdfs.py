"""Download the 82 frozen development PDFs and verify SHA-256.

The frozen split is read and not rewritten. PDFs are chosen by contract id
from the Hugging Face CUAD tree. The official test JSON is not opened.
Checksums are stored in data/manifests/dev82_pdf_checksums.json. The pilot
checksum file is not rewritten. The ten pilot PDFs must hash to the same
digest already recorded for those contracts.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contractiq.gold.integrity import FileChecksum, load_checksums, sha256_file, verify_checksums, write_checksums
from contractiq.identity import normalize_contract_id

USER_AGENT = "contractiq-dataset/0.1"
TREE_URL = (
    "https://huggingface.co/api/datasets/theatticusproject/cuad/tree/main/"
    "CUAD_v1/full_contract_pdf?recursive=1&expand=false"
)
RESOLVE = "https://huggingface.co/datasets/theatticusproject/cuad/resolve/main/"
MANIFEST = ROOT / "data" / "manifests" / "dev_split.json"
CHECKSUMS = ROOT / "data" / "manifests" / "dev82_pdf_checksums.json"
PILOT_CHECKSUMS = ROOT / "data" / "manifests" / "pilot_pdf_checksums.json"
PDF_ROOT = ROOT / "data" / "raw" / "cuad" / "dev_pdfs"


def download(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".partial")
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=180) as response, temporary.open("wb") as handle:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            handle.write(chunk)
    temporary.replace(destination)


def pdf_index() -> dict[str, str]:
    request = Request(TREE_URL, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=120) as response:
        payload = json.load(response)
    index: dict[str, str] = {}
    for item in payload:
        path = item["path"] if isinstance(item, dict) else item
        if not str(path).lower().endswith(".pdf"):
            continue
        key = normalize_contract_id(str(path).rsplit("/", 1)[-1])
        if key in index:
            raise SystemExit(f"two PDFs normalize to {key}")
        index[key] = str(path)
    return index


def ensure_dev_pdfs() -> dict[str, str]:
    """Download any missing development PDF and return contract id to sha256."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    entries = manifest["dev"]
    if len(entries) != 82:
        raise SystemExit(f"frozen dev list has {len(entries)} contracts")
    index = pdf_index()
    specs: dict[str, FileChecksum] = {}
    digests: dict[str, str] = {}
    for entry in entries:
        remote = index.get(entry["contract_id"])
        if remote is None:
            raise SystemExit(f"no PDF for {entry['contract_id']}")
        relative = Path(remote).name
        destination = PDF_ROOT / relative
        url = RESOLVE + quote(remote) + "?download=true"
        if not destination.is_file():
            print(f"downloading {relative}", flush=True)
            download(url, destination)
        digest = sha256_file(destination)
        digests[entry["contract_id"]] = digest
        specs[relative] = FileChecksum(sha256=digest, bytes=destination.stat().st_size, url=url)
    if not CHECKSUMS.is_file():
        write_checksums(CHECKSUMS, specs)
        print(f"wrote {CHECKSUMS}", flush=True)
    else:
        problems = verify_checksums(PDF_ROOT, load_checksums(CHECKSUMS))
        if problems:
            raise SystemExit("development PDF checksums failed:\n" + "\n".join(problems))
    _match_pilot_digests(digests)
    print(f"verified {len(digests)} development PDFs", flush=True)
    return digests


def _match_pilot_digests(digests: dict[str, str]) -> None:
    pilot = load_checksums(PILOT_CHECKSUMS)
    by_name = {Path(name).name: spec.sha256 for name, spec in pilot.files.items()}
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    checked = 0
    for entry in manifest["dev"]:
        filename = entry["csv_filename"]
        if filename not in by_name and Path(filename).name not in by_name:
            continue
        expected = by_name.get(filename) or by_name[Path(filename).name]
        if digests[entry["contract_id"]] != expected:
            raise SystemExit(f"pilot checksum mismatch for {entry['contract_id']}")
        checked += 1
    if checked != 10:
        raise SystemExit(f"expected 10 pilot PDFs inside the development set, matched {checked}")


if __name__ == "__main__":
    ensure_dev_pdfs()
