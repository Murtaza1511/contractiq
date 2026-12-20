"""Phase S3 local showcase frontend and loopback gateway."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from contractiq.api.main import create_app
from contractiq.api.store import ServingStore
from contractiq.api.worker import run_once, serving_client
from contractiq.config import Settings
from contractiq.extraction.offline import OFFLINE_MODEL_NAME
from contractiq.ingestion.store import DocumentRepository
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.showcase.gateway import client_is_local, showcase_ui_enabled
from contractiq.showcase.paths import SAMPLE_PDF
from contractiq.showcase.paths import ShowcasePathError
from contractiq.showcase.runtime import already_running, initialize, reset, start, stop

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "contractiq" / "showcase" / "static"
SHOWCASE_HEADERS = {"X-ContractIQ-Showcase": "1"}


def _settings(tmp_path: Path, **overrides) -> Settings:
    values = {
        "_env_file": None,
        "openrouter_api_key": "",
        "data_dir": tmp_path,
        "serving_budget_usd": Decimal("1"),
        "extraction_provider": "offline",
        "min_free_bytes": 1_000_000,
        "showcase_ui": True,
    }
    values.update(overrides)
    return Settings(**values)


def _world(tmp_path: Path, **overrides):
    settings = _settings(tmp_path, **overrides)
    store = ServingStore(tmp_path / "serving" / "serving.sqlite")
    documents = DocumentRepository(tmp_path / "serving" / "documents.sqlite", tmp_path / "serving" / "blobs")
    _key_id, key = store.create_key("showcase", "local-demo")
    (tmp_path / ".demo-api-key").write_text(key + "\n", encoding="utf-8")
    app = create_app(settings, store=store, documents=documents)
    return settings, store, documents, app, key


def test_default_app_does_not_serve_the_showcase_ui(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path, serving_budget_usd=Decimal("1"))
    store = ServingStore(tmp_path / "serving.sqlite")
    documents = DocumentRepository(tmp_path / "documents.sqlite", tmp_path / "blobs")
    client = TestClient(create_app(settings, store=store, documents=documents))
    assert client.get("/").status_code == 404
    denied = client.post("/api/v1/documents")
    assert denied.status_code == 401
    assert showcase_ui_enabled(settings) is False


def test_showcase_ui_serves_assets_without_exposing_the_key(tmp_path: Path) -> None:
    _settings_obj, _store, _documents, app, key = _world(tmp_path)
    client = TestClient(app)
    index = client.get("/")
    css = client.get("/showcase/assets/app.css")
    script = client.get("/showcase/assets/app.js")
    assert index.status_code == 200
    assert "ContractIQ" in index.text
    assert css.status_code == 200
    assert script.status_code == 200
    combined = index.text + css.text + script.text
    assert key not in combined
    assert "X-API-Key" not in combined
    assert ".demo-api-key" not in combined
    assert "Bring a contract into your workspace" in script.text
    assert "Local demonstration" not in combined
    assert "Simulated offline extraction" not in combined
    assert "Run details" in script.text
    assert "Demo run" in script.text
    assert "Live model run" in script.text
    session = client.get("/showcase/session")
    assert session.status_code == 200
    payload = session.json()
    assert payload["simulated"] is True
    assert payload["mode"] == "offline"
    assert key not in session.text


def test_direct_api_still_requires_the_key_when_ui_is_enabled(tmp_path: Path) -> None:
    _settings_obj, _store, _documents, app, key = _world(tmp_path)
    client = TestClient(app)
    denied = client.get("/api/v1/documents/" + "a" * 64)
    assert denied.status_code == 401
    allowed = client.get("/api/v1/documents/" + "a" * 64, headers={"X-API-Key": key})
    assert allowed.status_code == 404


def test_showcase_upload_requires_the_local_header(tmp_path: Path) -> None:
    _settings_obj, _store, _documents, app, _key = _world(tmp_path)
    client = TestClient(app)
    with SAMPLE_PDF.open("rb") as handle:
        denied = client.post("/showcase/documents", files={"file": (SAMPLE_PDF.name, handle, "application/pdf")})
    assert denied.status_code == 403


def test_showcase_sample_upload_extract_poll_and_result(tmp_path: Path) -> None:
    settings, store, documents, app, key = _world(tmp_path)
    client = TestClient(app)
    empty = client.get("/showcase/documents")
    assert empty.status_code == 200
    assert empty.json()["documents"] == []
    uploaded = client.post("/showcase/sample", headers=SHOWCASE_HEADERS)
    assert uploaded.status_code == 201
    document_id = uploaded.json()["document_id"]
    created = client.post(f"/showcase/documents/{document_id}/extractions", headers=SHOWCASE_HEADERS)
    assert created.status_code == 202
    extraction_id = created.json()["extraction_id"]
    pending = client.get(f"/showcase/extractions/{extraction_id}/result")
    assert pending.status_code == 409
    finished = run_once(
        store=store,
        documents=documents,
        settings=settings,
        model=serving_client(settings),
        parser=PdfiumParser(),
    )
    assert finished is not None
    status = client.get(f"/showcase/extractions/{extraction_id}")
    assert status.json()["status"] == "completed"
    result = client.get(f"/showcase/extractions/{extraction_id}/result")
    assert result.status_code == 200
    payload = result.json()
    assert payload["simulated"] is True
    assert payload["actual_model"] == OFFLINE_MODEL_NAME
    assert payload["generation_id"] is None
    assert key not in result.text
    assert len(payload["fields"]) == 13
    fields = {item["field_id"]: item for item in payload["fields"]}
    assert fields["License Grant"]["state"] == "absent"
    renewal = fields["Renewal Term"]["evidence"][0]
    notice = fields["Notice Period To Terminate Renewal"]["evidence"][0]
    assert renewal["existence"] == "exact"
    assert renewal["lexical_support"] == "not_supported"
    assert notice["lexical_support"] == "not_supported"
    assert renewal["semantic_support"] == "not_evaluated"
    listed = client.get("/showcase/documents").json()["documents"]
    assert listed[0]["document_id"] == document_id
    assert listed[0]["extraction"]["status"] == "completed"
    again = client.post("/showcase/sample", headers=SHOWCASE_HEADERS)
    assert again.status_code == 200
    assert again.json()["duplicate"] is True


def test_live_session_is_labeled_without_calling_a_provider(tmp_path: Path) -> None:
    _settings_obj, _store, _documents, app, _key = _world(
        tmp_path,
        extraction_provider="openrouter",
        openrouter_api_key="local-placeholder",
    )
    client = TestClient(app)
    session = client.get("/showcase/session")
    assert session.status_code == 200
    assert session.json()["simulated"] is False
    assert session.json()["mode"] == "live"
    assert session.json()["extraction_provider"] == "openrouter"


def test_tls_required_does_not_enable_the_showcase_ui(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        showcase_ui=True,
        require_tls=True,
        database_backend="postgres",
        database_url="postgresql://app@db.example.invalid/contractiq?sslmode=require",
        object_storage_backend="s3",
        s3_endpoint="https://s3.us-east-1.amazonaws.com",
        s3_bucket="contractiq-staging-objects",
        s3_sse="aws:kms",
        s3_kms_key_id="alias/contractiq-staging-s3",
        backup_encrypt=True,
        openrouter_api_key="",
    )
    assert showcase_ui_enabled(settings) is False


def test_non_local_clients_are_rejected() -> None:
    assert client_is_local("127.0.0.1") is True
    assert client_is_local("testclient") is True
    assert client_is_local("8.8.8.8") is False


def test_static_files_exist() -> None:
    assert (STATIC / "index.html").is_file()
    assert (STATIC / "app.css").is_file()
    assert (STATIC / "app.js").is_file()


def test_showcase_runtime_serves_the_ui(tmp_path: Path) -> None:
    data_dir = tmp_path / "showcase-demo"
    port = 8878
    initialize(data_dir)
    start(data_dir=data_dir, provider="offline", port=port, detach=True)
    try:
        assert already_running(data_dir) is True
        import httpx

        page = httpx.get(f"http://127.0.0.1:{port}/", timeout=2.0)
        assert page.status_code == 200
        assert "ContractIQ" in page.text
        session = httpx.get(f"http://127.0.0.1:{port}/showcase/session", timeout=2.0)
        assert session.status_code == 200
        assert session.json()["simulated"] is True
        key = (data_dir / ".demo-api-key").read_text(encoding="utf-8").strip()
        assert key not in page.text
        assert key not in session.text
        uploaded = httpx.post(
            f"http://127.0.0.1:{port}/showcase/sample",
            headers=SHOWCASE_HEADERS,
            timeout=5.0,
        )
        assert uploaded.status_code in {200, 201}
        document_id = uploaded.json()["document_id"]
        created = httpx.post(
            f"http://127.0.0.1:{port}/showcase/documents/{document_id}/extractions",
            headers=SHOWCASE_HEADERS,
            timeout=5.0,
        )
        assert created.status_code == 202
        extraction_id = created.json()["extraction_id"]
        status = "queued"
        for _ in range(40):
            current = httpx.get(f"http://127.0.0.1:{port}/showcase/extractions/{extraction_id}", timeout=2.0)
            status = current.json()["status"]
            if status in {"completed", "failed", "outcome_unknown"}:
                break
            import time

            time.sleep(0.25)
        assert status == "completed"
        result = httpx.get(
            f"http://127.0.0.1:{port}/showcase/extractions/{extraction_id}/result",
            timeout=2.0,
        )
        assert result.status_code == 200
        assert result.json()["actual_model"] == OFFLINE_MODEL_NAME
        denied = httpx.get(f"http://127.0.0.1:{port}/api/v1/documents/{document_id}", timeout=2.0)
        assert denied.status_code == 401
    finally:
        stop(data_dir)


def test_showcase_reset_is_isolated_and_repeatable(tmp_path: Path) -> None:
    data_dir = tmp_path / "showcase-demo"
    initialize(data_dir)
    serving = data_dir / "serving"
    (serving / "marker.txt").write_text("keep-until-reset", encoding="utf-8")
    (data_dir / ".demo-api-key").write_text("placeholder\n", encoding="utf-8")
    reset(data_dir)
    assert not (serving / "marker.txt").exists()
    assert not (data_dir / ".demo-api-key").exists()
    assert (serving / "blobs").is_dir()
    with pytest.raises(ShowcasePathError):
        reset(ROOT / "data")
    with pytest.raises(ShowcasePathError):
        reset(Path("/tmp/contractiq-demo-14-2"))
    port = 8879
    start(data_dir=data_dir, provider="offline", port=port, detach=True)
    try:
        with pytest.raises(Exception, match="stop the showcase"):
            reset(data_dir)
    finally:
        stop(data_dir)
