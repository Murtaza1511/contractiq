"""Staging backups, blob cleanup, and operator status. No provider call."""

import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from contractiq.api.errors import ApiError
from contractiq.api.services.documents import _require_free_space
from contractiq.api.store import ServingStore
from contractiq.ingestion.store import DocumentRepository
from contractiq.ops.backup import backup_serving, restore_serving
from contractiq.ops.blobs import delete_orphans
from contractiq.ops.health import diagnose
from contractiq.ops.permissions import prepare_serving_tree

PDF = b"%PDF-1.4\n%"
SENTINEL = "phase11-sentinel-not-a-secret"


def test_backup_snapshot_is_readable_without_wal_sidecars(tmp_path: Path) -> None:
    serving = _serving_with_pdf(tmp_path)
    _insert_uncertain_job(serving / "serving.sqlite")
    live = sqlite3.connect(serving / "serving.sqlite")
    assert live.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    live.close()

    backup = tmp_path / "backup"
    backup_serving(serving, backup)
    snapshot = backup / "serving.sqlite"
    assert not Path(f"{snapshot}-wal").exists()
    assert not Path(f"{snapshot}-shm").exists()
    sealed = sqlite3.connect(f"file:{snapshot}?mode=ro", uri=True)
    assert sealed.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert sealed.execute("SELECT state FROM budget_reservations").fetchone()[0] == "uncertain"
    sealed.close()

    for path in [backup, *backup.rglob("*")]:
        os.chmod(path, 0o555 if path.is_dir() else 0o444)
    try:
        restored = tmp_path / "restored"
        restore_serving(backup, restored)
    finally:
        for path in sorted([backup, *backup.rglob("*")], reverse=True):
            os.chmod(path, 0o755 if path.is_dir() else 0o644)

    connection = sqlite3.connect(restored / "serving.sqlite")
    assert connection.execute("SELECT status FROM jobs").fetchone()[0] == "completed"
    assert connection.execute("SELECT state FROM budget_reservations").fetchone()[0] == "uncertain"
    assert connection.execute("SELECT prompt_sha1 FROM job_results").fetchone()[0] == "d4383e7256986c65d8e7a6ab9e2406ee1755b113"
    connection.close()
    documents = sqlite3.connect(restored / "documents.sqlite")
    digest = documents.execute("SELECT sha256 FROM documents").fetchone()[0]
    documents.close()
    blob = (restored / "blobs" / f"{digest}.pdf").read_bytes()
    assert blob.startswith(b"%PDF-")
    assert hashlib_matches(blob, digest)
    assert SENTINEL.encode() in blob


def test_orphan_cleanup_is_dry_by_default_and_keeps_referenced_blobs(tmp_path: Path) -> None:
    serving = _serving_with_pdf(tmp_path)
    blobs = serving / "blobs"
    referenced = next(blobs.glob("*.pdf"))
    orphan = blobs / ("ab" * 32 + ".pdf")
    orphan.write_bytes(b"%PDF-orphan")
    os.utime(orphan, (1, 1))
    recent = blobs / ("cd" * 32 + ".pdf")
    recent.write_bytes(b"%PDF-recent")
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"outside")
    link = blobs / ("ef" * 32 + ".pdf")
    link.symlink_to(outside)
    partial = blobs / f".{'12' * 32}.pdf.partial"
    partial.write_bytes(b"partial-bytes")
    os.utime(partial, (1, 1))

    preview = delete_orphans(blobs, serving / "documents.sqlite", grace_seconds=3600, delete=False)
    rendered = json.dumps(preview)
    assert preview["dry_run"] is True
    assert preview["deleted"] == []
    assert orphan.is_file()
    assert "phase11-sentinel" not in rendered
    assert "partial-bytes" not in rendered
    names = {item["name"] for item in preview["candidates"]}
    assert orphan.name in names
    assert partial.name in names
    assert referenced.name not in names
    assert recent.name not in names
    assert preview["skipped_symlink"] == 1

    removed = delete_orphans(blobs, serving / "documents.sqlite", grace_seconds=3600, delete=True)
    assert orphan.is_file() is False
    assert partial.is_file() is False
    assert referenced.is_file()
    assert recent.is_file()
    assert link.is_symlink()
    assert outside.read_bytes() == b"outside"
    assert {item["name"] for item in removed["deleted"]} == {orphan.name, partial.name}
    assert all(item["bytes"] > 0 for item in removed["deleted"])


def test_low_disk_rejects_upload_before_the_body_is_read(tmp_path: Path) -> None:
    with pytest.raises(ApiError) as caught:
        _require_free_space(tmp_path, shutil_free(tmp_path) + 1)
    assert caught.value.status_code == 503
    assert caught.value.code == "disk_low"
    assert str(tmp_path) not in caught.value.message


def test_operator_status_reports_queue_and_backup_alerts_without_contract_text(tmp_path: Path) -> None:
    serving = tmp_path / "serving"
    prepare_serving_tree(serving)
    ServingStore(serving / "serving.sqlite")
    report = diagnose(serving, budget_usd="1", min_free_bytes=1, backup_max_age_seconds=10, queue_max_age_seconds=10)
    assert report["database"] == "ok"
    assert report["queued_jobs"] == 0
    assert report["budget_uncertain_usd"] == "0"
    assert "worker_stopped" in report["alerts"]
    assert "backup_missing" in report["alerts"]
    rendered = json.dumps(report)
    assert SENTINEL not in rendered
    assert "sk-or-" not in rendered


def _serving_with_pdf(tmp_path: Path) -> Path:
    serving = tmp_path / "serving"
    serving.mkdir()
    (serving / "blobs").mkdir()
    ServingStore(serving / "serving.sqlite")
    documents = DocumentRepository(serving / "documents.sqlite", serving / "blobs")
    source = tmp_path / "contract.pdf"
    source.write_bytes(PDF + SENTINEL.encode())
    documents.add_pdf(source)
    documents.close()
    return serving


def _insert_uncertain_job(path: Path) -> None:
    connection = sqlite3.connect(path)
    moment = datetime(2026, 12, 13, tzinfo=UTC).isoformat()
    connection.execute(
        """
        INSERT INTO jobs (
            job_id, tenant_id, document_id, requested_model, status, error_code,
            lease_owner, lease_expires_at, provider_dispatched, created_at, updated_at,
            started_at, finished_at
        ) VALUES ('job-1', 'tenant-a', 'doc-1', '~openai/gpt-luna-latest', 'completed', NULL,
                  NULL, NULL, 1, ?, ?, ?, ?)
        """,
        (moment, moment, moment, moment),
    )
    connection.execute(
        """
        INSERT INTO budget_reservations (
            reservation_id, job_id, estimated_usd, reserved_usd, provider_usd, debited_usd,
            state, note, created_at, updated_at
        ) VALUES ('res-1', 'job-1', '0.01', '0.02', '0.01', '0.01', 'uncertain', 'held', ?, ?)
        """,
        (moment, moment),
    )
    connection.execute(
        """
        INSERT INTO job_results (
            job_id, prompt_sha1, schema_version, parser_name, parser_version, requested_model,
            actual_model, generation_id, input_tokens, output_tokens, estimated_usd, provider_usd,
            debited_usd, fields_json, issues_json
        ) VALUES (
            'job-1', 'd4383e7256986c65d8e7a6ab9e2406ee1755b113', '1.0.0', 'pypdfium2', '5.15.2',
            '~openai/gpt-luna-latest', 'openai/gpt-6-luna', 'gen-1', 10, 4, '0.01', '0.01', '0.01',
            '[]', '[]'
        )
        """
    )
    connection.commit()
    connection.close()


def hashlib_matches(data: bytes, digest: str) -> bool:
    import hashlib

    return hashlib.sha256(data).hexdigest() == digest


def shutil_free(path: Path) -> int:
    import shutil

    return int(shutil.disk_usage(path).free)
