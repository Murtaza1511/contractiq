"""Audit the hashed production lock. Does not upgrade packages."""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "requirements.lock"
BLOCKING = {"CRITICAL", "HIGH"}


def _run_pip_audit() -> dict:
    command = [
        sys.executable,
        "-m",
        "pip_audit",
        "--require-hashes",
        "--disable-pip",
        "--progress-spinner",
        "off",
        "-r",
        str(LOCK),
        "-f",
        "json",
    ]
    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    if completed.returncode not in {0, 1}:
        sys.stderr.write(completed.stderr)
        raise SystemExit(completed.returncode or 2)
    if not completed.stdout.strip():
        sys.stderr.write(completed.stderr)
        raise SystemExit("pip-audit produced no JSON report")
    return json.loads(completed.stdout)


def _osv_severity(vuln_id: str) -> str:
    url = f"https://api.osv.dev/v1/vulns/{vuln_id}"
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return "UNKNOWN"
    database = payload.get("database_specific") or {}
    severity = str(database.get("severity") or "").upper()
    if severity in {"CRITICAL", "HIGH", "MEDIUM", "MODERATE", "LOW"}:
        return "MEDIUM" if severity == "MODERATE" else severity
    for item in payload.get("severity") or []:
        score = str(item.get("score") or "")
        if score.startswith("CVSS:"):
            # Keep the raw vector out of the blocking decision when the
            # numeric base score is absent. Unknown stays blocking.
            continue
    return "UNKNOWN"


def main() -> int:
    report = _run_pip_audit()
    findings: list[tuple[str, str, str, str]] = []
    for dependency in report.get("dependencies") or []:
        name = str(dependency.get("name"))
        version = str(dependency.get("version"))
        for vuln in dependency.get("vulns") or []:
            vuln_id = str(vuln.get("id") or "")
            aliases = [str(alias) for alias in (vuln.get("aliases") or [])]
            severity = _osv_severity(vuln_id)
            if severity == "UNKNOWN":
                for alias in aliases:
                    severity = _osv_severity(alias)
                    if severity != "UNKNOWN":
                        break
            findings.append((name, version, vuln_id, severity))
            print(f"{name}=={version} {vuln_id} severity={severity}")
    if not findings:
        print("No known vulnerabilities found in requirements.lock.")
        print("A clean scan is not proof of complete supply-chain security.")
        return 0
    blocking = [item for item in findings if item[3] in BLOCKING or item[3] == "UNKNOWN"]
    medium = [item for item in findings if item[3] == "MEDIUM"]
    low = [item for item in findings if item[3] == "LOW"]
    print(f"high_or_critical_or_unknown={len(blocking)} medium={len(medium)} low={len(low)}")
    if blocking:
        print("Dependency audit failed: high-risk or unknown-severity findings block CI.")
        return 1
    print("Dependency audit passed the blocking policy. Medium and low findings remain tracked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
