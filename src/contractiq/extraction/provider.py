"""Provider-neutral completion types. Adapters return these. They do not score fields."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from contractiq.extraction.errors import ProviderError


@dataclass(frozen=True)
class Completion:
    requested_model: str
    actual_model: str | None
    generation_id: str | None
    provider: str | None
    content: str
    input_tokens: int
    output_tokens: int
    provider_cost_usd: Decimal | None
    finish_reason: str | None = None
    transport_retries: int = 0
    provider_cost_state: str = ""
    provider_cost_raw: str | None = None


class LanguageModel(Protocol):
    """One structured completion. Implementations must not drop `response_format`."""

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
    ) -> Completion: ...


__all__ = ["Completion", "LanguageModel", "ProviderError"]
