"""Download the 10 development PDFs used by the pilot.

The frozen development manifest is read and not rewritten. Selection is the
first 10 ids in that file's dev list. Checksums for these PDFs live in
data/manifests/pilot_pdf_checksums.json, separate from the annotation checksums.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contractiq.gold.integrity import FileChecksum, load_checksums, sha256_file, verify_checksums, write_checksums
from contractiq.gold.manifest import pilot_contract_ids
from contractiq.identity import normalize_contract_id

USER_AGENT = "contractiq-dataset/0.1"
TREE_URL = (
    "https://huggingface.co/api/datasets/theatticusproject/cuad/tree/main/"
    "CUAD_v1/full_contract_pdf?recursive=1&expand=false"
)
RESOLVE = "https://huggingface.co/datasets/theatticusproject/cuad/resolve/main/"
MANIFEST = ROOT / "data" / "manifests" / "dev_split.json"
PILOT_MANIFEST = ROOT / "data" / "manifests" / "pilot_10.json"
CHECKSUMS = ROOT / "data" / "manifests" / "pilot_pdf_checksums.json"
PDF_ROOT = ROOT / "data" / "raw" / "cuad"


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


def pilot_entries() -> list[dict]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    ids = pilot_contract_ids([item["contract_id"] for item in manifest["dev"]])
    by_id = {item["contract_id"]: item for item in manifest["dev"]}
    entries = [by_id[contract_id] for contract_id in ids]
    source_hash = sha256_file(MANIFEST)
    record = {
        "source_manifest": "data/manifests/dev_split.json",
        "source_manifest_sha256": source_hash,
        "rule": "First 10 contract ids in the frozen dev list. That list is already in SHA-256 rank order. This file does not re-roll the split.",
        "contracts": entries,
    }
    if PILOT_MANIFEST.is_file():
        existing = json.loads(PILOT_MANIFEST.read_text(encoding="utf-8"))
        existing_ids = [item["contract_id"] for item in existing["contracts"]]
        if existing_ids != ids or existing.get("source_manifest_sha256") != source_hash:
            raise SystemExit("pilot_10.json does not match the frozen development manifest")
    else:
        PILOT_MANIFEST.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {PILOT_MANIFEST}")
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description="Download the 10 pilot CUAD PDFs.")
    parser.add_argument("--record-checksums", action="store_true")
    args = parser.parse_args()
    entries = pilot_entries()
    index = pdf_index()
    specs: dict[str, FileChecksum] = {}
    for entry in entries:
        remote = index.get(entry["contract_id"])
        if remote is None:
            raise SystemExit(f"no PDF for {entry['contract_id']}")
        relative = Path("pilot_pdfs") / Path(remote).name
        destination = PDF_ROOT / relative
        url = RESOLVE + quote(remote) + "?download=true"
        if not destination.is_file():
            print(f"downloading {relative.name}")
            download(url, destination)
        else:
            print(f"present {relative.name}")
        specs[relative.as_posix()] = FileChecksum(
            sha256=sha256_file(destination),
            bytes=destination.stat().st_size,
            url=url,
        )
    if args.record_checksums or not CHECKSUMS.is_file():
        write_checksums(CHECKSUMS, specs)
        print(f"wrote {CHECKSUMS}")
        return
    problems = verify_checksums(PDF_ROOT, load_checksums(CHECKSUMS))
    if problems:
        print("\n".join(problems), file=sys.stderr)
        raise SystemExit(1)
    print("pilot pdf checksums match")


if __name__ == "__main__":
    main()
