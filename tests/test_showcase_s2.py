"""Phase S2 local showcase foundation."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from contractiq.api.main import create_app
from contractiq.api.store import ServingStore
from contractiq.api.worker import run_once, serving_client
from contractiq.catalog.fields import load_catalog
from contractiq.config import Settings
from contractiq.extraction.assemble import assemble_output
from contractiq.extraction.offline import OFFLINE_MODEL_NAME, OfflineDemoModel
from contractiq.ingestion.store import DocumentRepository
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.security.staging import CloudStagingError, require_cloud_runtime
from contractiq.showcase.paths import SAMPLE_PDF, ShowcasePathError, resolve_data_dir
from contractiq.showcase.runtime import already_running, initialize, start, stop
from contractiq.validation.evidence import verify_quote

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "demo" / "fixtures" / "offline_extraction.json"


def _settings(tmp_path: Path, **overrides) -> Settings:
    values = {
        "_env_file": None,
        "openrouter_api_key": "",
        "data_dir": tmp_path,
        "serving_budget_usd": Decimal("1"),
        "extraction_provider": "offline",
        "min_free_bytes": 1_000_000,
    }
    values.update(overrides)
    return Settings(**values)


def test_sample_pdf_is_fictional_and_readable() -> None:
    parsed = PdfiumParser().parse(SAMPLE_PDF)
    assert "fictional demonstration data" in parsed.text
    assert "LUMEN HARBOR SOFTWARE SERVICES AGREEMENT" in parsed.text
    assert sum(ch.isalnum() for ch in parsed.text) > 40
    assert len(parsed.pages) >= 2


def test_offline_quotes_exist_in_the_sample_pdf() -> None:
    parsed = PdfiumParser().parse(SAMPLE_PDF)
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for field in payload["fields"]:
        for evidence in field["evidence"]:
            quote = evidence["quote"]
            assert quote in parsed.text
            checked = verify_quote(parsed, quote)
            assert checked.existence.value in {"exact", "whitespace_normalized", "normalized"}


def test_offline_provider_returns_schema_compatible_simulated_output() -> None:
    parsed = PdfiumParser().parse(SAMPLE_PDF)
    completion = OfflineDemoModel().complete(
        model="~openai/gpt-luna-latest",
        system="",
        user=parsed.text,
        json_schema={},
        schema_name="contract_extraction",
        timeout_s=1,
        request_id="showcase",
    )
    assert completion.provider == "offline-demo"
    assert completion.actual_model == OFFLINE_MODEL_NAME
    fields, _issues, valid = assemble_output(
        completion.content,
        document=parsed,
        active_fields=load_catalog().active_fields,
    )
    assert valid is True
    by_id = {field.field_id: field for field in fields}
    assert by_id["License Grant"].state.value == "absent"
    assert by_id["Governing Law"].state.value == "present"
    assert by_id["Governing Law"].evidence[0].existence.value == "exact"


def test_offline_provider_does_not_invent_fields_for_other_documents() -> None:
    completion = OfflineDemoModel().complete(
        model="~openai/gpt-luna-latest",
        system="",
        user="Unrelated fictional text with no showcase markers.",
        json_schema={},
        schema_name="contract_extraction",
        timeout_s=1,
        request_id="other",
    )
    payload = json.loads(completion.content)
    assert all(field["status"] == "absent" for field in payload["fields"])


def test_tls_required_refuses_offline_provider(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        database_backend="postgres",
        database_url="postgresql://app@db.example.invalid/contractiq?sslmode=require",
        object_storage_backend="s3",
        s3_endpoint="https://s3.us-east-1.amazonaws.com",
        s3_bucket="contractiq-staging-objects",
        s3_sse="aws:kms",
        s3_kms_key_id="alias/contractiq-staging-s3",
        require_tls=True,
        backup_encrypt=True,
        extraction_provider="offline",
        openrouter_api_key="worker-key",
    )
    with pytest.raises(CloudStagingError, match="offline demonstration provider"):
        require_cloud_runtime(settings, process="worker")


def test_serving_client_keeps_openrouter_as_default(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path, openrouter_api_key="local-placeholder")
    assert settings.extraction_provider == "openrouter"
    client = serving_client(settings)
    assert client.__class__.__name__ == "OpenRouterModel"


def test_authoritative_demo_directory_is_refused() -> None:
    with pytest.raises(ShowcasePathError):
        resolve_data_dir(Path("/tmp/contractiq-demo-14-2"))
    with pytest.raises(ShowcasePathError):
        resolve_data_dir(ROOT / "data")


def test_fresh_sqlite_upload_offline_job_and_repeat(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = ServingStore(tmp_path / "serving" / "serving.sqlite")
    documents = DocumentRepository(tmp_path / "serving" / "documents.sqlite", tmp_path / "serving" / "blobs")
    app = create_app(settings, store=store, documents=documents)
    _key_id, key = store.create_key("showcase", "test")
    client = TestClient(app)
    headers = {"X-API-Key": key}
    with SAMPLE_PDF.open("rb") as handle:
        first = client.post("/api/v1/documents", headers=headers, files={"file": (SAMPLE_PDF.name, handle, "application/pdf")})
    assert first.status_code == 201
    document_id = first.json()["document_id"]
    with SAMPLE_PDF.open("rb") as handle:
        second = client.post("/api/v1/documents", headers=headers, files={"file": (SAMPLE_PDF.name, handle, "application/pdf")})
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    created = client.post(
        f"/api/v1/documents/{document_id}/extractions",
        headers=headers,
        json={"model": "~openai/gpt-luna-latest"},
    )
    assert created.status_code == 202
    extraction_id = created.json()["extraction_id"]
    finished = run_once(
        store=store,
        documents=documents,
        settings=settings,
        model=serving_client(settings),
        parser=PdfiumParser(),
    )
    assert finished is not None
    status = client.get(f"/api/v1/extractions/{extraction_id}", headers=headers)
    assert status.json()["status"] == "completed"
    result = client.get(f"/api/v1/extractions/{extraction_id}/result", headers=headers)
    assert result.status_code == 200
    payload = result.json()
    assert payload["actual_model"] == OFFLINE_MODEL_NAME
    fields = {item["field_id"]: item for item in payload["fields"]}
    assert fields["License Grant"]["state"] == "absent"
    assert fields["Governing Law"]["evidence"][0]["existence"] == "exact"
    store.close() if hasattr(store, "close") else None


def test_showcase_runtime_starts_api_and_worker(tmp_path: Path) -> None:
    data_dir = tmp_path / "showcase-demo"
    port = 8877
    initialize(data_dir)
    info = start(data_dir=data_dir, provider="offline", port=port, detach=True)
    try:
        assert already_running(data_dir) is True
        import httpx

        ready = httpx.get(f"http://127.0.0.1:{port}/ready", timeout=2.0)
        assert ready.status_code == 200
        assert Path(info["api_key_file"]).is_file()
        from contractiq.showcase.demo import run_demo

        report = run_demo(data_dir=data_dir, port=port)
        assert report["status"] == "completed"
        assert report["result"]["actual_model"] == OFFLINE_MODEL_NAME
        again = run_demo(data_dir=data_dir, port=port)
        assert again["duplicate"] is True
        assert again["status"] == "completed"
    finally:
        stop(data_dir)
    assert already_running(data_dir) is False
