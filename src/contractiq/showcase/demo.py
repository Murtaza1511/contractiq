"""Repeatable showcase workflow against the local API."""

from __future__ import annotations

import time
from pathlib import Path

import httpx

from contractiq.showcase.paths import SAMPLE_PDF, key_path, resolve_data_dir
from contractiq.showcase.runtime import DEFAULT_PORT, HOST, ShowcaseRuntimeError


def run_demo(*, data_dir: Path | None = None, port: int = DEFAULT_PORT, timeout_s: float = 60.0) -> dict:
    data_dir = resolve_data_dir(data_dir)
    key_file = key_path(data_dir)
    if not key_file.is_file():
        raise ShowcaseRuntimeError("showcase API key file is missing; start the showcase first")
    api_key = key_file.read_text(encoding="utf-8").strip()
    headers = {"X-API-Key": api_key}
    base = f"http://{HOST}:{port}"
    with httpx.Client(timeout=10.0) as client:
        health = client.get(f"{base}/health")
        health.raise_for_status()
        with SAMPLE_PDF.open("rb") as handle:
            uploaded = client.post(
                f"{base}/api/v1/documents",
                headers=headers,
                files={"file": (SAMPLE_PDF.name, handle, "application/pdf")},
            )
        if uploaded.status_code not in {200, 201}:
            raise ShowcaseRuntimeError(f"upload failed with status {uploaded.status_code}")
        document_id = uploaded.json()["document_id"]
        created = client.post(
            f"{base}/api/v1/documents/{document_id}/extractions",
            headers=headers,
            json={"model": "~openai/gpt-luna-latest"},
        )
        if created.status_code != 202:
            raise ShowcaseRuntimeError(f"extraction request failed with status {created.status_code}")
        extraction_id = created.json()["extraction_id"]
        deadline = time.time() + timeout_s
        status = created.json()["status"]
        while time.time() < deadline:
            current = client.get(f"{base}/api/v1/extractions/{extraction_id}", headers=headers)
            current.raise_for_status()
            status = current.json()["status"]
            if status in {"completed", "failed", "outcome_unknown"}:
                break
            time.sleep(0.4)
        if status != "completed":
            raise ShowcaseRuntimeError(f"extraction ended with status {status}")
        result = client.get(f"{base}/api/v1/extractions/{extraction_id}/result", headers=headers)
        result.raise_for_status()
        payload = result.json()
    return {
        "document_id": document_id,
        "duplicate": uploaded.json().get("duplicate"),
        "extraction_id": extraction_id,
        "status": status,
        "result": payload,
    }


def print_demo(report: dict) -> None:
    result = report["result"]
    simulated = result.get("actual_model") == "contractiq-offline-demo"
    print("SIMULATED offline extraction" if simulated else "Live provider extraction")
    print(f"document_id={report['document_id']} duplicate={report['duplicate']}")
    print(f"extraction_id={report['extraction_id']} status={report['status']}")
    print(f"parser={result['parser_name']} {result['parser_version']} schema={result['schema_version']}")
    print(f"requested_model={result['requested_model']} actual_model={result['actual_model']}")
    if simulated:
        print("These field values are simulated. They are not model performance.")
    for field in result["fields"]:
        print(f"- {field['field_id']}: {field['state']} value={field['value']}")
        for evidence in field.get("evidence") or []:
            print(
                "    quote="
                f"{evidence['quote']!r} page={evidence['page_number']} "
                f"existence={evidence['existence']} lexical={evidence['lexical_support']} "
                f"semantic={evidence['semantic_support']}"
            )
    if result.get("issues"):
        print("issues:")
        for issue in result["issues"]:
            print(f"- {issue['category']} field={issue.get('field_id')}")
