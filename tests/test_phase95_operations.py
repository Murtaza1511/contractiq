"""Operational guardrails. No network and no model provider."""

import json
import os
import threading
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from contractiq.api.errors import ApiError
from contractiq.api.main import create_app
from contractiq.api.store import ServingStore, serving_cap
from contractiq.api.worker import main as worker_main
from contractiq.config import ServingBudgetError, Settings, require_serving_budget
from contractiq.extraction.budget import BudgetController
from contractiq.ingestion.store import DocumentRepository
from contractiq.ops.backup import BackupError
from contractiq.ops.health import diagnose
from contractiq.ops.permissions import ServingPermissionError, assert_serving_tree, prepare_serving_tree
from contractiq.ops.schedule import run_scheduled_backup

PDF = b"%PDF-1.4\n%"
SENTINEL = "UNIQUE_CONTRACT_SENTINEL_991"


def _settings(tmp_path: Path, **overrides) -> Settings:
    values = {
        "openrouter_api_key": "",
        "data_dir": tmp_path,
        "serving_budget_usd": Decimal("2"),
    }
    values.update(overrides)
    return Settings(**values)


def test_serving_budget_rejects_missing_empty_invalid_and_non_finite_values() -> None:
    with pytest.raises(ServingBudgetError, match="required"):
        require_serving_budget(None)
    with pytest.raises(ValidationError, match="empty"):
        Settings(openrouter_api_key="", serving_budget_usd="")
    with pytest.raises(ValidationError, match="not a decimal"):
        Settings(openrouter_api_key="", serving_budget_usd="not-a-number")
    for raw in ("NaN", "Infinity", "-Infinity", "0", "-1", "0.0"):
        with pytest.raises(ValidationError):
            Settings(openrouter_api_key="", serving_budget_usd=raw)
    with pytest.raises(ServingBudgetError):
        serving_cap(Decimal("5"), Decimal("15"), None)
    assert require_serving_budget(Decimal("2")) == Decimal("2")


def test_worker_stops_when_the_serving_budget_is_missing(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(
        "contractiq.api.worker.get_settings",
        lambda: Settings(openrouter_api_key="present", serving_budget_usd=None),
    )

    def refuse(*_args, **_kwargs):
        raise AssertionError("provider client must not be constructed")

    monkeypatch.setattr("contractiq.extraction.openrouter.OpenRouterModel", refuse)
    with pytest.raises(SystemExit, match="required"):
        worker_main(["--once"])
    captured = capsys.readouterr().out
    assert "present" not in captured
    assert "sk-or-" not in captured


def test_research_budget_controller_still_uses_its_own_cap() -> None:
    controller = BudgetController(
        pilot_cap_usd=Decimal("5"),
        dev_cap_usd=Decimal("15"),
        safety_multiplier=Decimal("2"),
        output_token_reserve=10,
    )
    assert controller.cap_usd == Decimal("5")
    with pytest.raises(ServingBudgetError):
        require_serving_budget(None)


def test_loose_serving_permissions_are_rejected_without_changing_the_parent(tmp_path: Path) -> None:
    parent = tmp_path / "data"
    parent.mkdir(mode=0o755)
    parent_mode = parent.stat().st_mode & 0o777
    serving = parent / "serving"
    serving.mkdir(mode=0o755)
    (serving / "blobs").mkdir(mode=0o755)
    with pytest.raises(ServingPermissionError, match="other users"):
        assert_serving_tree(serving)
    prepare_serving_tree(serving)
    assert_serving_tree(serving)
    assert parent.stat().st_mode & 0o777 == parent_mode
    assert serving.stat().st_mode & 0o777 == 0o700
    assert (serving / "blobs").stat().st_mode & 0o777 == 0o700
    linked = tmp_path / "linked"
    linked.symlink_to(serving)
    with pytest.raises(ServingPermissionError, match="symlink"):
        prepare_serving_tree(linked)


def test_scheduled_backup_is_atomic_and_keeps_the_last_good_copy(tmp_path: Path) -> None:
    serving = _serving_with_pdf(tmp_path)
    prepare_serving_tree(serving)
    root = serving / "backups"
    first = run_scheduled_backup(serving, root, 2, now=datetime(2026, 12, 1, tzinfo=UTC))
    assert first["status"] == "ok"
    published = root / first["backup_id"]
    assert (published / "blobs").is_dir()
    blob = next((published / "blobs").glob("*.pdf"))
    assert blob.read_bytes().startswith(b"%PDF-")
    assert SENTINEL.encode() in blob.read_bytes()
    status = json.loads((root / "latest.json").read_text(encoding="utf-8"))
    assert status["status"] == "ok"
    assert SENTINEL not in (root / "latest.json").read_text(encoding="utf-8")

    def interrupt() -> None:
        raise BackupError("interrupted")

    with pytest.raises(BackupError, match="interrupted"):
        run_scheduled_backup(serving, root, 2, before_publish=interrupt, now=datetime(2026, 12, 2, tzinfo=UTC))
    assert published.is_dir()
    assert not (root / datetime(2026, 12, 2, tzinfo=UTC).strftime("%Y%m%dT%H%M%S%fZ")).exists()
    failed = json.loads((root / "latest.json").read_text(encoding="utf-8"))
    assert failed["status"] == "failed"
    assert failed["error_type"] == "BackupError"
    assert SENTINEL not in json.dumps(failed)

    third = run_scheduled_backup(serving, root, 1, now=datetime(2026, 12, 3, tzinfo=UTC))
    completed = [path for path in root.iterdir() if path.is_dir() and not path.name.startswith(".")]
    assert len(completed) == 1
    assert completed[0].name == third["backup_id"]
    assert published.exists() is False


def test_tenant_quotas_are_atomic_and_isolated(tmp_path: Path) -> None:
    store = ServingStore(tmp_path / "serving.sqlite")
    first = store.record_document(
        tenant_id="tenant-a",
        document_id="a" * 64,
        filename="a.pdf",
        sha256="a" * 64,
        byte_size=10,
        max_documents=1,
        max_stored_bytes=15,
    )
    assert first[1] is False
    with pytest.raises(ApiError) as documents:
        store.record_document(
            tenant_id="tenant-a",
            document_id="b" * 64,
            filename="b.pdf",
            sha256="b" * 64,
            byte_size=4,
            max_documents=1,
            max_stored_bytes=100,
        )
    assert documents.value.code == "quota_documents"
    assert "c" * 64 not in str(documents.value)
    other = store.record_document(
        tenant_id="tenant-b",
        document_id="c" * 64,
        filename="c.pdf",
        sha256="c" * 64,
        byte_size=4,
        max_documents=1,
        max_stored_bytes=100,
    )
    assert other[1] is False
    with pytest.raises(ApiError) as storage:
        store.record_document(
            tenant_id="tenant-b",
            document_id="d" * 64,
            filename="d.pdf",
            sha256="d" * 64,
            byte_size=20,
            max_documents=10,
            max_stored_bytes=10,
        )
    assert storage.value.code == "quota_storage"

    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def reserve(document_id: str) -> None:
        barrier.wait()
        try:
            store.record_document(
                tenant_id="tenant-c",
                document_id=document_id,
                filename="c.pdf",
                sha256=document_id,
                byte_size=5,
                max_documents=1,
                max_stored_bytes=100,
            )
            outcomes.append("ok")
        except ApiError as exc:
            outcomes.append(exc.code)

    threads = [threading.Thread(target=reserve, args=(suffix * 64,)) for suffix in ("e", "f")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes) == ["ok", "quota_documents"]

    moment = datetime(2026, 12, 13, tzinfo=UTC)
    store.create_job(
        tenant_id="tenant-a",
        document_id="a" * 64,
        requested_model="~openai/gpt-luna-latest",
        now=moment,
        max_active_jobs=1,
        max_daily_jobs=1,
    )
    with pytest.raises(ApiError) as jobs:
        store.create_job(
            tenant_id="tenant-a",
            document_id="a" * 64,
            requested_model="~openai/gpt-luna-latest",
            now=moment,
            max_active_jobs=1,
        )
    assert jobs.value.code == "quota_jobs"
    with pytest.raises(ApiError) as daily:
        store.create_job(
            tenant_id="tenant-a",
            document_id="a" * 64,
            requested_model="~openai/gpt-luna-latest",
            now=moment + timedelta(hours=1),
            max_active_jobs=10,
            max_daily_jobs=1,
        )
    assert daily.value.code == "quota_daily"
    later = store.create_job(
        tenant_id="tenant-b",
        document_id="c" * 64,
        requested_model="~openai/gpt-luna-latest",
        now=moment,
        max_active_jobs=1,
        max_daily_jobs=1,
    )
    assert later.tenant_id == "tenant-b"


def test_disk_diagnostic_and_public_health_stay_separate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serving = tmp_path / "serving"
    prepare_serving_tree(serving)
    ServingStore(serving / "serving.sqlite")

    class Usage:
        total = 100
        used = 95
        free = 5

    monkeypatch.setattr("contractiq.ops.health.shutil.disk_usage", lambda _path: Usage())
    report = diagnose(serving, budget_usd="2", min_free_bytes=10)
    assert report["disk"] == "low"
    assert report["free_bytes"] == 5
    assert report["database"] == "ok"
    assert report["last_backup_status"] == "missing"
    assert report["worker"] == "stopped"
    rendered = json.dumps(report)
    assert SENTINEL not in rendered
    assert "sk-or-" not in rendered

    settings = _settings(tmp_path)
    documents = DocumentRepository(serving / "documents.sqlite", serving / "blobs")
    app = create_app(settings, store=ServingStore(serving / "serving.sqlite"), documents=documents)
    client = TestClient(app)
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert set(ready.json()) == {"status"}
    assert "free_bytes" not in ready.text
    health = client.get("/health")
    assert health.json() == {"status": "ok"}


def _serving_with_pdf(tmp_path: Path) -> Path:
    serving = tmp_path / "serving"
    serving.mkdir()
    (serving / "blobs").mkdir()
    store = ServingStore(serving / "serving.sqlite")
    documents = DocumentRepository(serving / "documents.sqlite", serving / "blobs")
    source = tmp_path / "contract.pdf"
    source.write_bytes(PDF + SENTINEL.encode())
    stored = documents.add_pdf(source)
    store.record_document(
        tenant_id="tenant-a",
        document_id=stored.document_id,
        filename="contract.pdf",
        sha256=stored.sha256,
        byte_size=stored.byte_size,
    )
    documents.close()
    return serving
