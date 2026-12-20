"""Append-only audit log with a hash chain. Secrets and contract text are rejected."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime

from contractiq.access.models import FORBIDDEN_AUDIT_KEYS, AuditEvent

GENESIS_HASH = "0" * 64


class AuditError(ValueError):
    """The audit event is not safe or the chain is broken."""


def _iso(moment: datetime | None) -> str:
    current = moment or datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    return current.astimezone(UTC).isoformat()


def sanitize_metadata(metadata: dict[str, str] | None) -> dict[str, str]:
    cleaned: dict[str, str] = {}
    for key, value in (metadata or {}).items():
        lowered = key.strip().lower()
        if lowered in FORBIDDEN_AUDIT_KEYS or any(part in lowered for part in ("secret", "password", "token", "plaintext")):
            raise AuditError(f"audit metadata key is not allowed: {key}")
        cleaned[str(key)] = str(value)
    return cleaned


def event_digest(prev_hash: str, event: AuditEvent) -> str:
    payload = {
        "event_id": event.event_id,
        "occurred_at": event.occurred_at,
        "actor_kind": event.actor_kind,
        "actor_id": event.actor_id,
        "organization_id": event.organization_id,
        "action": event.action,
        "target_type": event.target_type,
        "target_id": event.target_id,
        "outcome": event.outcome,
        "metadata": event.metadata,
        "prev_hash": prev_hash,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self) -> None:
        self._events: list[AuditEvent] = []

    def append(
        self,
        *,
        actor_kind: str,
        actor_id: str,
        organization_id: str | None,
        action: str,
        target_type: str,
        target_id: str,
        outcome: str,
        metadata: dict[str, str] | None = None,
        now: datetime | None = None,
    ) -> AuditEvent:
        prev_hash = self._events[-1].event_hash if self._events else GENESIS_HASH
        draft = AuditEvent(
            event_id=uuid.uuid4().hex,
            occurred_at=_iso(now),
            actor_kind=actor_kind,
            actor_id=actor_id,
            organization_id=organization_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            outcome=outcome,
            metadata=sanitize_metadata(metadata),
            prev_hash=prev_hash,
            event_hash="",
        )
        stored = AuditEvent(
            event_id=draft.event_id,
            occurred_at=draft.occurred_at,
            actor_kind=draft.actor_kind,
            actor_id=draft.actor_id,
            organization_id=draft.organization_id,
            action=draft.action,
            target_type=draft.target_type,
            target_id=draft.target_id,
            outcome=draft.outcome,
            metadata=draft.metadata,
            prev_hash=prev_hash,
            event_hash=event_digest(prev_hash, draft),
        )
        self._events.append(stored)
        return stored

    def events(self) -> tuple[AuditEvent, ...]:
        return tuple(self._events)

    def verify(self) -> None:
        prev_hash = GENESIS_HASH
        for event in self._events:
            if event.prev_hash != prev_hash:
                raise AuditError("audit chain previous hash does not match")
            expected = event_digest(prev_hash, event)
            if event.event_hash != expected:
                raise AuditError("audit event hash does not match")
            prev_hash = event.event_hash

    def replace_for_test(self, events: list[AuditEvent]) -> None:
        """Test helper that simulates tampering. Production code must not call this."""
        self._events = list(events)
