"""Phase 16.5 operational checks. Temporary directories only. No provider calls."""

import json
import os
import sqlite3
import stat
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import study_parser_recovery_14_6 as study
from contractiq.api.executor import _maybe_shadow
from contractiq.api.store import ServingStore
from contractiq.config import Settings
from contractiq.extraction.errors import ProviderError
from contractiq.ingestion.store import DocumentRepository
from contractiq.logging import configure_logging, get_logger
from contractiq.ops.backup import BackupError
from contractiq.ops.health import (
    HEALTH_TIMEOUT_SECONDS,
    HealthLock,
    diagnose,
    emit_health_timeout,
    write_worker_status,
)
from contractiq.ops.permissions import (
    ServingPermissionError,
    assert_service_identity,
    assert_serving_tree,
    prepare_serving_tree,
)
from contractiq.ops.schedule import run_scheduled_backup
from contractiq.parsing.document import assemble_document
import contractiq.parsing.glyph_shadow as glyph_shadow
from contractiq.parsing.glyph_shadow import PageShadow, inspect_document, log_shadow
from contractiq.parsing.pypdfium_parser import PdfiumParser

TEXT_MARKER = "PHASE16_5_PAGE_TEXT"
GLYPH_MARKER = "PHASE16_5_GLYPH\u2620"
QUOTE_MARKER = "PHASE16_5_EVIDENCE_QUOTE"
VALUE_MARKER = "PHASE16_5_EXTRACTED_VALUE"
FILENAME_MARKER = "PHASE16_5_SECRET_FILENAME"
PARSER_MARKER = "PHASE16_5_PARSER_EXCEPTION"
PLUMBER_MARKER = "PHASE16_5_PDFPLUMBER_EXCEPTION"
PROVIDER_MARKER = "PHASE16_5_PROVIDER_ERROR"
KEY_MARKER = "sk-or-v1-phase165-do-not-log"
NOTE_MARKER = "PHASE16_5_RESERVATION_NOTE"
OLD = "2020-01-01T00:00:00+00:00"
DOCUMENT_ID = "a" * 64


def _diagnose(serving: Path, **overrides: object) -> dict:
    values: dict[str, object] = {
        "budget_usd": None,
        "min_free_bytes": 1,
        "backup_max_age_seconds": 172800,
        "queue_max_age_seconds": 900,
    }
    values.update(overrides)
    return diagnose(serving, **values)


def _tree(tmp_path: Path) -> Path:
    parent = tmp_path / "data"
    parent.mkdir()
    serving = parent / "serving"
    serving.mkdir()
    ServingStore(serving / "serving.sqlite")
    DocumentRepository(serving / "documents.sqlite", serving / "blobs").close()
    (serving / "backups").mkdir()
    prepare_serving_tree(serving)
    return serving


def _connect(serving: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(serving / "serving.sqlite")
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _job(
    serving: Path,
    job_id: str,
    status: str,
    created_at: str,
    error_code: str | None = None,
) -> None:
    connection = _connect(serving)
    try:
        connection.execute(
            """
            INSERT INTO jobs (
                job_id, tenant_id, document_id, requested_model, status, error_code,
                provider_dispatched, created_at, updated_at
            ) VALUES (?, 'tenant', ?, 'model', ?, ?, 0, ?, ?)
            """,
            (job_id, DOCUMENT_ID, status, error_code, created_at, created_at),
        )
        connection.commit()
    finally:
        connection.close()


def _reservation(
    serving: Path,
    reservation_id: str,
    job_id: str,
    state: str,
    reserved: str,
    debited: str | None,
    note: str | None = None,
) -> None:
    connection = _connect(serving)
    try:
        connection.execute(
            """
            INSERT INTO budget_reservations (
                reservation_id, job_id, estimated_usd, reserved_usd, provider_usd,
                debited_usd, state, note, created_at, updated_at
            ) VALUES (?, ?, '0.01', ?, NULL, ?, ?, ?, ?, ?)
            """,
            (reservation_id, job_id, reserved, debited, state, note, OLD, OLD),
        )
        connection.commit()
    finally:
        connection.close()


def _backup(serving: Path, status: str, finished_at: str | None) -> None:
    payload = {"status": status, "backup_id": "fixture", "finished_at": finished_at, "error_type": None}
    (serving / "backups" / "latest.json").write_text(json.dumps(payload), encoding="utf-8")


def _fresh(serving: Path) -> None:
    write_worker_status(serving)
    _backup(serving, "ok", datetime.now(UTC).isoformat())


def _env(data_dir: Path) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key != "OPENROUTER_API_KEY"}
    src = str(ROOT / "src")
    current = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = src if not current else src + os.pathsep + current
    env["CONTRACTIQ_DATA_DIR"] = str(data_dir)
    env["CONTRACTIQ_MIN_FREE_BYTES"] = "1"
    env.pop("CONTRACTIQ_SERVING_BUDGET_USD", None)
    return env


def _check(data_dir: Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "contractiq.ops.health", "--check"],
        cwd=cwd,
        env=_env(data_dir),
        capture_output=True,
        text=True,
        check=False,
    )


def _file_bytes(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def test_healthy_system_exits_zero(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    report = _diagnose(serving)
    assert report["database"] == "ok"
    assert report["worker"] == "running"
    assert report["disk"] == "ok"
    assert report["blob_permissions"] == "private"
    assert report["last_backup_status"] == "ok"
    assert report["queued_jobs"] == 0
    assert report["failed_jobs"] == 0
    assert report["outcome_unknown_jobs"] == 0
    assert report["provider_failures"] == 0
    assert report["budget_debited_usd"] == "0"
    assert report["budget_uncertain_usd"] == "0"
    assert report["alerts"] == []
    assert "serving.sqlite" not in json.dumps(report)
    completed = _check(tmp_path / "data", tmp_path)
    assert completed.returncode == 0
    assert json.loads(completed.stdout)["alerts"] == []
    assert KEY_MARKER not in completed.stdout
    assert "OPENROUTER" not in completed.stdout


def test_worker_stopped_and_stale_pid(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _backup(serving, "ok", datetime.now(UTC).isoformat())
    stopped = _diagnose(serving)
    assert stopped["worker"] == "stopped"
    assert stopped["alerts"] == ["worker_stopped"]
    (serving / "worker.json").write_text(json.dumps({"pid": 2_000_000_000, "started_at": OLD}), encoding="utf-8")
    stale = _diagnose(serving)
    assert stale["worker"] == "stale"
    assert stale["alerts"] == ["worker_stopped"]
    (serving / "worker.json").write_text("{", encoding="utf-8")
    assert _diagnose(serving)["worker"] == "unreadable"


def test_permission_error_on_pid_is_not_a_healthy_worker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)

    def denied(_pid: int, _signal: int) -> None:
        raise PermissionError

    monkeypatch.setattr("contractiq.ops.health.os.kill", denied)
    report = _diagnose(serving)
    assert report["worker"] == "unverified"
    assert report["worker_process"] == "present"
    assert report["worker_responsive"] == "not_checked"
    assert report["alerts"] == ["worker_unverified"]


def test_stale_backup(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    write_worker_status(serving)
    _backup(serving, "ok", OLD)
    report = _diagnose(serving, backup_max_age_seconds=10)
    assert report["last_backup_status"] == "ok"
    assert report["backup_age_seconds"] > 10
    assert report["alerts"] == ["backup_stale"]


def test_missing_backup(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    write_worker_status(serving)
    report = _diagnose(serving)
    assert report["last_backup_status"] == "missing"
    assert report["alerts"] == ["backup_missing"]


def test_failed_backup_status(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    write_worker_status(serving)
    _backup(serving, "failed", datetime.now(UTC).isoformat())
    report = _diagnose(serving)
    assert report["alerts"] == ["backup_failed"]


def test_low_disk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    monkeypatch.setattr(
        "contractiq.ops.health.shutil.disk_usage",
        lambda _path: type("Usage", (), {"total": 100, "used": 95, "free": 5})(),
    )
    report = _diagnose(serving, min_free_bytes=10)
    assert report["disk"] == "low"
    assert report["free_bytes"] == 5
    assert report["alerts"] == ["disk_low"]


def test_uncertain_reservation_and_committed_debit(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    _job(serving, "unknown-job", "outcome_unknown", datetime.now(UTC).isoformat())
    _job(serving, "committed-job", "completed", datetime.now(UTC).isoformat())
    _job(serving, "legacy-job", "completed", datetime.now(UTC).isoformat())
    _reservation(serving, "res-uncertain", "unknown-job", "uncertain", "0.02", None, NOTE_MARKER)
    _reservation(serving, "res-committed", "committed-job", "committed", "0.01", "0.01")
    _reservation(serving, "res-legacy", "legacy-job", "debited", "9.99", "9.99")
    report = _diagnose(serving)
    assert report["outcome_unknown_jobs"] == 1
    assert report["budget_uncertain_usd"] == "0.02"
    assert report["budget_debited_usd"] == "0.01"
    assert report["alerts"] == ["outcome_unknown"]
    assert NOTE_MARKER not in json.dumps(report)


def test_old_queued_job(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    _job(serving, "queued-job", "queued", OLD)
    report = _diagnose(serving, queue_max_age_seconds=10)
    assert report["queued_jobs"] == 1
    assert report["oldest_queued_age_seconds"] > 10
    assert report["alerts"] == ["queue_stale"]


def test_provider_failure_is_separate_from_budget_and_local_input(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    moment = datetime.now(UTC).isoformat()
    _job(serving, "local-job", "failed", moment, "invalid_pdf")
    _job(serving, "provider-job", "failed", moment, "provider_error")
    _job(serving, "budget-job", "failed", moment, "budget_exhausted")
    report = _diagnose(serving)
    assert report["failed_jobs"] == 3
    assert report["local_failures"] == 1
    assert report["provider_failures"] == 1
    assert report["budget_exhausted_jobs"] == 1
    assert report["alerts"] == ["provider_failures", "budget_exhausted"]
    assert report["alert_groups"]["provider"] == ["provider_failures"]
    assert report["alert_groups"]["budget"] == ["budget_exhausted"]


def test_database_inaccessible_still_reports_worker_and_backup(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    (serving / "serving.sqlite").write_text("not a database", encoding="utf-8")
    _backup(serving, "failed", datetime.now(UTC).isoformat())
    report = _diagnose(serving)
    assert report["database"] == "unavailable"
    assert report["database_reason"] == "not_a_database"
    assert report["queued_jobs"] is None
    assert report["budget_debited_usd"] is None
    assert report["alerts"] == ["database_unavailable", "worker_stopped", "backup_failed"]
    absent = tmp_path / "absent"
    missing = _diagnose(absent)
    assert absent.exists() is False
    assert missing["database_reason"] == "missing"
    assert missing["disk"] == "unavailable"


def test_one_readable_database_collects_every_other_alert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    serving = _tree(tmp_path)
    _backup(serving, "failed", OLD)
    _job(serving, "old-queue", "queued", OLD)
    _job(serving, "unknown-job", "outcome_unknown", OLD)
    _job(serving, "provider-job", "failed", OLD, "provider_error")
    monkeypatch.setattr(
        "contractiq.ops.health.shutil.disk_usage",
        lambda _path: type("Usage", (), {"total": 100, "used": 95, "free": 5})(),
    )
    report = _diagnose(serving, min_free_bytes=10, queue_max_age_seconds=10)
    assert report["alerts"] == [
        "worker_stopped",
        "disk_low",
        "backup_failed",
        "outcome_unknown",
        "provider_failures",
        "queue_stale",
    ]


def test_broad_database_mode_fails_the_permission_gate_and_not_the_health_alert(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    os.chmod(serving / "serving.sqlite", 0o644)
    with pytest.raises(ServingPermissionError, match="other users"):
        assert_serving_tree(serving)
    report = _diagnose(serving)
    assert report["database"] == "ok"
    assert report["alerts"] == []


def test_inaccessible_backup_directory_is_not_reported_as_missing(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    write_worker_status(serving)
    backups = serving / "backups"
    _backup(serving, "ok", datetime.now(UTC).isoformat())
    os.chmod(backups, 0)
    try:
        report = _diagnose(serving)
    finally:
        os.chmod(backups, 0o700)
    assert report["last_backup_status"] == "inaccessible"
    assert report["backup_reason"] == "inaccessible"
    assert report["alerts"] == ["backup_inaccessible"]


def test_missing_child_directories_are_alerts_and_a_missing_root_is_a_report(tmp_path: Path) -> None:
    serving = tmp_path / "serving"
    serving.mkdir()
    report = _diagnose(serving)
    assert report["blob_permissions"] == "unavailable"
    assert "database_unavailable" in report["alerts"]
    assert "worker_stopped" in report["alerts"]
    assert "backup_missing" in report["alerts"]
    absent = tmp_path / "does-not-exist"
    missing = _diagnose(absent)
    assert absent.exists() is False
    assert missing["database_reason"] == "missing"
    assert "disk_unavailable" in missing["alerts"]


def test_wrong_service_user_is_rejected_by_the_permission_gate() -> None:
    assert_service_identity("")
    with pytest.raises(ServingPermissionError, match="configured service account"):
        assert_service_identity("not-the-current-user")


def test_health_lock_is_exclusive_and_private(tmp_path: Path) -> None:
    serving = tmp_path / "serving"
    serving.mkdir()
    first = HealthLock(serving / ".health.lock")
    second = HealthLock(serving / ".health.lock")
    assert first.acquire() is True
    assert stat.S_IMODE((serving / ".health.lock").stat().st_mode) == 0o600
    assert second.acquire() is False
    first.release()
    assert second.acquire() is True
    second.release()


def test_overlapping_check_exits_zero_without_a_second_report(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    _fresh(serving)
    held = HealthLock(serving / ".health.lock")
    assert held.acquire() is True
    try:
        completed = _check(tmp_path / "data", tmp_path)
    finally:
        held.release()
    assert completed.returncode == 2
    payload = json.loads(completed.stdout)
    assert payload["outcome"] == "skipped"
    assert payload["skipped"] == "health_check_overlap"
    assert payload["alerts"] == []
    assert payload["exit_code"] == 2
    assert KEY_MARKER not in completed.stdout + completed.stderr


def test_unhealthy_check_exits_one(tmp_path: Path) -> None:
    data = tmp_path / "data"
    (data / "serving").mkdir(parents=True)
    completed = _check(data, tmp_path)
    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert "database_unavailable" in payload["alerts"]
    assert "worker_stopped" in payload["alerts"]
    assert "backup_missing" in payload["alerts"]
    assert KEY_MARKER not in completed.stdout + completed.stderr


def test_timeout_constant_and_handler(capsys: pytest.CaptureFixture[str]) -> None:
    assert HEALTH_TIMEOUT_SECONDS == 60
    with pytest.raises(SystemExit) as caught:
        emit_health_timeout(0, None)
    assert caught.value.code == 3
    payload = json.loads(capsys.readouterr().out)
    assert payload["outcome"] == "unable"
    assert payload["alerts"] == ["health_check_timeout"]
    assert payload["exit_code"] == 3


def test_interrupted_backup_keeps_the_previous_copy_and_health_checks_do_not_change_it(tmp_path: Path) -> None:
    serving = _tree(tmp_path)
    root = serving / "backups"
    first = run_scheduled_backup(serving, root, 2, now=datetime(2026, 1, 1, tzinfo=UTC))
    completed = root / str(first["backup_id"])
    before = _file_bytes(root)

    def interrupted() -> None:
        raise BackupError(f"stopped {NOTE_MARKER}")

    with pytest.raises(BackupError):
        run_scheduled_backup(
            serving,
            root,
            2,
            before_publish=interrupted,
            now=datetime(2026, 1, 2, tzinfo=UTC),
        )
    latest = json.loads((root / "latest.json").read_text(encoding="utf-8"))
    assert latest["status"] == "failed"
    assert latest["error_type"] == "BackupError"
    assert NOTE_MARKER not in (root / "latest.json").read_text(encoding="utf-8")
    partials = [path for path in root.iterdir() if path.is_dir() and path.name.startswith(".") and path.name.endswith(".partial")]
    assert len(partials) == 1
    assert completed.is_dir()
    assert (completed / "serving.sqlite").read_bytes() == before[f"{first['backup_id']}/serving.sqlite"]
    write_worker_status(serving)
    report = _diagnose(serving)
    assert "backup_failed" in report["alerts"]
    after_first = _file_bytes(root)
    _diagnose(serving)
    _diagnose(serving)
    assert _file_bytes(root) == after_first


def _markers() -> tuple[str, ...]:
    return (
        TEXT_MARKER,
        GLYPH_MARKER,
        QUOTE_MARKER,
        VALUE_MARKER,
        FILENAME_MARKER,
        PARSER_MARKER,
        PLUMBER_MARKER,
        PROVIDER_MARKER,
        KEY_MARKER,
        "\\u2620",
        "blew up",
        "could not open",
    )


def _assert_private(captured: str) -> None:
    for marker in _markers():
        assert marker not in captured


def _secret_pdf(tmp_path: Path):
    path = tmp_path / f"{FILENAME_MARKER}.pdf"
    study.write_fixture_pdf(
        path,
        [[{"text": f"{TEXT_MARKER} {QUOTE_MARKER} {VALUE_MARKER} {KEY_MARKER}", "x": 72, "y": 720, "size": 12}]],
    )
    path.write_bytes(path.read_bytes() + GLYPH_MARKER.encode("utf-8"))
    parsed = PdfiumParser().parse(path)
    planted = assemble_document(parsed.parser_name, parsed.parser_version, [f"{parsed.pages[0].text} {GLYPH_MARKER}"])
    return path, planted


def test_shadow_log_omits_pdf_text_filenames_and_swallowed_exceptions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    glyph_shadow._log = get_logger(component="glyph_shadow")
    path, parsed = _secret_pdf(tmp_path)
    assert TEXT_MARKER in parsed.text
    log_shadow(inspect_document(path, parsed), job_id="job-16-5", document_id=DOCUMENT_ID)
    clean = capsys.readouterr().out
    _assert_private(clean)
    payload = json.loads(clean)
    assert payload["event"] == "glyph_shadow"
    assert payload["job_id"] == "job-16-5"
    assert payload["document_id"] == DOCUMENT_ID
    assert payload["pages_inspected"] == 1
    assert "rejected_pages" in payload

    def parser_failed(*_args, **_kwargs):
        raise RuntimeError(f"parser blew up {PARSER_MARKER} {path}")

    monkeypatch.setattr("contractiq.parsing.glyph_shadow._inspect_pdfium_page", parser_failed)
    log_shadow(inspect_document(path, parsed), job_id="job-16-5", document_id=DOCUMENT_ID)
    parser_log = capsys.readouterr().out
    _assert_private(parser_log)
    assert json.loads(parser_log)["rejected_pages"]["confirmation_unavailable"] == 1

    def pending(*_args, **_kwargs):
        return PageShadow(status="pending", candidate_glyphs=1), True

    def plumber_failed(*_args, **_kwargs):
        raise RuntimeError(f"pdfplumber could not open {PLUMBER_MARKER} {KEY_MARKER}")

    monkeypatch.setattr("contractiq.parsing.glyph_shadow._inspect_pdfium_page", pending)
    monkeypatch.setattr("pdfplumber.open", plumber_failed)
    log_shadow(inspect_document(path, parsed), job_id="job-16-5", document_id=DOCUMENT_ID)
    plumber_log = capsys.readouterr().out
    _assert_private(plumber_log)
    assert json.loads(plumber_log)["pages_with_candidates"] == 1
    assert FILENAME_MARKER not in plumber_log


def test_shadow_failure_logs_the_exception_type_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    path, parsed = _secret_pdf(tmp_path)

    def provider_failed(*_args, **_kwargs):
        raise ProviderError("auth", f"{PROVIDER_MARKER} {KEY_MARKER} {path}", retryable=False, status_code=401)

    monkeypatch.setattr("contractiq.parsing.glyph_shadow.inspect_document", provider_failed)
    returned = _maybe_shadow(
        Settings(openrouter_api_key="", glyph_recovery="shadow", _env_file=None),
        path,
        parsed,
        job_id="job-16-5",
        document_id=DOCUMENT_ID,
    )
    assert returned is parsed
    assert parsed.text == returned.text
    captured = capsys.readouterr().out
    _assert_private(captured)
    assert "glyph_shadow_failed" in captured
    assert "ProviderError" in captured
    assert "error_type" in captured
    assert FILENAME_MARKER not in captured
