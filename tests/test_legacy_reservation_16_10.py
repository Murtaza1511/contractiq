"""Legacy reservation rows after the dispatched-column migration. Temporary data only."""

import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from contractiq.api.store import ServingStore


def test_recover_does_not_rewrite_a_committed_legacy_reservation(tmp_path: Path) -> None:
    root = tmp_path / "serving"
    root.mkdir()
    (root / "blobs").mkdir()
    store = ServingStore(root / "serving.sqlite")
    stamp = "2026-12-13T00:00:00+00:00"
    connection = sqlite3.connect(root / "serving.sqlite")
    connection.execute(
        """
        INSERT INTO jobs (
            job_id, tenant_id, document_id, requested_model, status, error_code,
            provider_dispatched, created_at, updated_at, finished_at
        ) VALUES ('job-legacy', 'tenant', ?, 'model', 'completed', NULL, 1, ?, ?, ?)
        """,
        ("a" * 64, stamp, stamp, stamp),
    )
    connection.execute(
        """
        INSERT INTO budget_reservations (
            reservation_id, job_id, estimated_usd, reserved_usd, provider_usd, debited_usd,
            state, note, dispatched, created_at, updated_at
        ) VALUES ('res-legacy', 'job-legacy', '0.01', '0.01', '0.01', '0.01', 'committed', 'settled', 0, ?, ?)
        """,
        (stamp, stamp),
    )
    connection.commit()
    connection.close()

    actions = store.recover(now=datetime(2026, 12, 14, tzinfo=UTC))

    assert actions == []
    assert store.job("job-legacy").status == "completed"
    assert store.job("job-legacy").provider_dispatched is True
    assert store.holds() == Decimal("0.01")
    connection = sqlite3.connect(root / "serving.sqlite")
    row = connection.execute(
        "SELECT state, debited_usd, dispatched FROM budget_reservations WHERE reservation_id = 'res-legacy'"
    ).fetchone()
    connection.close()
    assert tuple(row) == ("committed", "0.01", 0)
