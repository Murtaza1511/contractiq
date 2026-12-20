"""Development-only offline demonstration provider.

This adapter returns a fixed schema-compatible payload for the fictional
showcase PDF. It does not call OpenRouter. Results are simulated.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from contractiq.catalog.fields import ACTIVE_FIELD_IDS
from contractiq.extraction.provider import Completion

OFFLINE_PROVIDER_NAME = "offline-demo"
OFFLINE_MODEL_NAME = "contractiq-offline-demo"
SAMPLE_MARKERS = (
    "LUMEN HARBOR SOFTWARE SERVICES AGREEMENT",
    "fictional demonstration data created solely for ContractIQ",
)
def fixture_path() -> Path:
    candidates = (
        Path(__file__).resolve().parents[3] / "demo" / "fixtures" / "offline_extraction.json",
        Path.cwd() / "demo" / "fixtures" / "offline_extraction.json",
    )
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError("offline demonstration fixture is missing")


class OfflineDemoModel:
    """Return deterministic simulated extraction JSON. Never contacts a provider."""

    max_retries = 0

    def complete(
        self,
        *,
        model: str,
        system: str,
        user: str,
        json_schema: dict,
        schema_name: str,
        timeout_s: float,
        request_id: str,
    ) -> Completion:
        del system, json_schema, schema_name, timeout_s, request_id
        payload = _payload_for(user)
        content = json.dumps(payload, separators=(",", ":"))
        return Completion(
            requested_model=model,
            actual_model=OFFLINE_MODEL_NAME,
            generation_id="simulated-offline-demo",
            provider=OFFLINE_PROVIDER_NAME,
            content=content,
            input_tokens=0,
            output_tokens=0,
            provider_cost_usd=Decimal("0"),
            finish_reason="stop",
            provider_cost_state="simulated",
        )


def _payload_for(user: str) -> dict:
    if all(marker in user for marker in SAMPLE_MARKERS):
        payload = json.loads(fixture_path().read_text(encoding="utf-8"))
        payload.pop("label", None)
        return payload
    return {
        "fields": [
            {
                "field_id": field_id,
                "status": "absent",
                "values": [],
                "evidence": [],
                "confidence": None,
                "support": "direct",
            }
            for field_id in ACTIVE_FIELD_IDS
        ]
    }
