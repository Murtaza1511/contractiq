"""OpenRouter chat-completions adapter.

Structured output is `response_format` with a JSON Schema and
`provider.require_parameters: true`. If no endpoint supports that parameter,
OpenRouter rejects the request. This client does not retry the same call as
ordinary text generation.

`verify_structured_output` reads the models index and refuses to continue
when `response_format` or `structured_outputs` is missing. Unit tests inject
a transport. They do not call the network.
"""

import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from contractiq.extraction.errors import ProviderError
from contractiq.extraction.provider import Completion
from contractiq.security.secrets import redact_secrets as redact_configured_secrets

_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
_SECRET = re.compile(r"sk-or-[A-Za-z0-9_\-\.]+")
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-+/=]+")


class ConnectionFailed(Exception):
    """The transport could not reach the provider. This is not retried."""


@dataclass(frozen=True)
class PreparedRequest:
    method: str
    url: str
    headers: dict[str, str]
    body: bytes | None
    timeout_s: float


@dataclass(frozen=True)
class TransportResponse:
    status: int
    headers: dict[str, str]
    body: bytes


Transport = Callable[[PreparedRequest], TransportResponse]
Sleeper = Callable[[float], None]


def urllib_transport(request: PreparedRequest) -> TransportResponse:
    http_request = urllib.request.Request(
        request.url,
        data=request.body,
        headers=request.headers,
        method=request.method,
    )
    try:
        with urllib.request.urlopen(http_request, timeout=request.timeout_s) as response:
            return TransportResponse(response.status, dict(response.headers), response.read())
    except urllib.error.HTTPError as exc:
        return TransportResponse(exc.code, dict(exc.headers), exc.read())
    except TimeoutError as exc:
        raise TimeoutError(redact_secrets(str(exc))) from exc
    except urllib.error.URLError as exc:
        if _is_timeout(exc):
            raise TimeoutError(redact_secrets(str(exc))) from exc
        raise ConnectionFailed(redact_secrets(str(exc))) from exc
    except OSError as exc:
        raise ConnectionFailed(redact_secrets(str(exc))) from exc


class OpenRouterModel:
    """OpenAI-compatible client for one OpenRouter account."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://openrouter.ai/api/v1",
        max_retries: int = 2,
        seed: int = 20261211,
        max_completion_tokens: int = 4096,
        transport: Transport | None = None,
        sleeper: Sleeper | None = None,
    ) -> None:
        if not api_key:
            raise ProviderError("auth", "OPENROUTER_API_KEY is empty", retryable=False)
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._max_retries = max_retries
        self._seed = seed
        self._max_completion_tokens = max_completion_tokens
        self._transport = transport or urllib_transport
        self._sleep = sleeper or time.sleep
        self.last_transport_retries = 0

    def verify_structured_output(self, model_ids: list[str], *, timeout_s: float) -> dict[str, list[str]]:
        """Return supported parameters for each id. Raise if structured output is absent."""
        payload = self._get_json("/models", timeout_s=timeout_s)
        found: dict[str, list[str]] = {}
        for record in payload.get("data") or []:
            model_id = record.get("id")
            if model_id in model_ids:
                found[str(model_id)] = list(record.get("supported_parameters") or [])
        missing = [model_id for model_id in model_ids if model_id not in found]
        if missing:
            raise ProviderError(
                "structured_output_unavailable",
                f"models index has no record for {missing}",
                retryable=False,
            )
        unsupported = [
            model_id
            for model_id, params in found.items()
            if "response_format" not in params or "structured_outputs" not in params
        ]
        if unsupported:
            raise ProviderError(
                "structured_output_unavailable",
                f"{unsupported} do not list response_format and structured_outputs",
                retryable=False,
            )
        return found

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
        # Temperature is omitted on purpose. The verified models index does not
        # list it for these aliases, and require_parameters rejects the request
        # when it is sent. Seed and max_completion_tokens are listed and stay.
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "seed": self._seed,
            "max_completion_tokens": self._max_completion_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": json_schema},
            },
            "provider": {"require_parameters": True},
        }
        payload = json.dumps(body).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "X-Request-Id": request_id,
            "X-Title": "ContractIQ",
        }
        response = self._send(
            PreparedRequest("POST", f"{self._base_url}/chat/completions", headers, payload, timeout_s)
        )
        completion = _completion(model, response)
        return Completion(
            requested_model=completion.requested_model,
            actual_model=completion.actual_model,
            generation_id=completion.generation_id,
            provider=completion.provider,
            content=completion.content,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            provider_cost_usd=completion.provider_cost_usd,
            finish_reason=completion.finish_reason,
            transport_retries=self.last_transport_retries,
            provider_cost_state=completion.provider_cost_state,
            provider_cost_raw=completion.provider_cost_raw,
        )

    def reported_cost(self, generation_id: str, *, timeout_s: float) -> Decimal | None:
        """Provider billing record for one generation. This is not a new completion."""
        if not generation_id:
            return None
        from urllib.parse import urlencode

        headers = {"Authorization": f"Bearer {self._api_key}", "Accept": "application/json"}
        url = f"{self._base_url}/generation?{urlencode({'id': generation_id})}"
        response = self._send(PreparedRequest("GET", url, headers, None, timeout_s))
        try:
            payload = json.loads(response.body.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ProviderError("provider_error", "generation record was not JSON", retryable=False) from exc
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict) or data.get("total_cost") is None:
            return None
        return Decimal(str(data["total_cost"]))

    def _get_json(self, path: str, *, timeout_s: float) -> dict:
        headers = {"Authorization": f"Bearer {self._api_key}", "Accept": "application/json"}
        response = self._send(PreparedRequest("GET", f"{self._base_url}{path}", headers, None, timeout_s))
        try:
            payload = json.loads(response.body.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ProviderError("provider_error", "models index was not JSON", retryable=False) from exc
        if not isinstance(payload, dict):
            raise ProviderError("provider_error", "models index was not an object", retryable=False)
        return payload

    def _send(self, request: PreparedRequest) -> TransportResponse:
        attempt = 0
        while True:
            try:
                response = self._transport(request)
            except ConnectionFailed as exc:
                self.last_transport_retries = attempt
                raise ProviderError("connection", redact_secrets(str(exc)), retryable=False) from exc
            except TimeoutError as exc:
                if attempt >= self._max_retries:
                    self.last_transport_retries = attempt
                    raise ProviderError("timeout", redact_secrets(str(exc)), retryable=True) from exc
                self._sleep(_backoff(attempt, None))
                attempt += 1
                continue
            if response.status == 200:
                self.last_transport_retries = attempt
                return response
            if response.status in _RETRYABLE_STATUS and attempt < self._max_retries:
                self._sleep(_backoff(attempt, response.headers.get("Retry-After")))
                attempt += 1
                continue
            self.last_transport_retries = attempt
            raise _http_error(response)


def _completion(requested_model: str, response: TransportResponse) -> Completion:
    try:
        payload = json.loads(response.body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ProviderError("provider_error", "completion body was not JSON", retryable=False) from exc
    if not isinstance(payload, dict):
        raise ProviderError("provider_error", "completion body was not an object", retryable=False)
    choices = payload.get("choices") or []
    if not choices:
        raise ProviderError(
            "empty_content",
            "completion returned no choices",
            retryable=False,
            generation_id=_optional_str(payload.get("id")),
        )
    message = (choices[0] or {}).get("message") or {}
    content = _message_text(message.get("content"))
    usage = payload.get("usage") or {}
    provider_cost, cost_state, cost_raw = _cost(usage)
    return Completion(
        requested_model=requested_model,
        actual_model=_optional_str(payload.get("model")),
        generation_id=_optional_str(payload.get("id")),
        provider=_optional_str(payload.get("provider")),
        content=content,
        input_tokens=int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0),
        output_tokens=int(usage.get("completion_tokens") or usage.get("output_tokens") or 0),
        provider_cost_usd=provider_cost,
        finish_reason=_optional_str((choices[0] or {}).get("finish_reason")),
        provider_cost_state=cost_state,
        provider_cost_raw=cost_raw,
    )


def _message_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    raise ProviderError("empty_content", "completion content was not text", retryable=False)


def _cost(usage: dict) -> tuple[Decimal | None, str, str | None]:
    raw = usage.get("cost")
    if raw is None:
        details = usage.get("cost_details") or {}
        raw = details.get("upstream_inference_cost")
    if raw is None:
        return None, "", None
    try:
        return Decimal(str(raw)), "", None
    except InvalidOperation:
        from contractiq.extraction.budget import diagnostic_provider_cost

        return None, "malformed", diagnostic_provider_cost(raw)


def _http_error(response: TransportResponse) -> ProviderError:
    detail = redact_secrets(response.body.decode("utf-8", errors="replace"))[:2000]
    classification = _classify(response.status, detail)
    return ProviderError(
        classification,
        f"HTTP {response.status}: {detail}",
        retryable=response.status in _RETRYABLE_STATUS,
        status_code=response.status,
    )


def _classify(status: int, detail: str) -> str:
    folded = detail.casefold()
    if status == 429:
        return "rate_limit"
    if status in {408, 504}:
        return "timeout"
    if status in {401, 403}:
        return "auth"
    if status == 402:
        return "payment"
    if status == 404 and ("parameter" in folded or "provider" in folded or "model" in folded):
        return "structured_output_unavailable"
    if status == 400:
        return "bad_request"
    if status >= 500:
        return "provider_error"
    return "provider_error"


def _backoff(attempt: int, retry_after: str | None) -> float:
    if retry_after:
        try:
            return min(max(float(retry_after), 0), 30)
        except ValueError:
            pass
    return float(min(2**attempt, 8))


def redact_secrets(text: str) -> str:
    """Remove provider key material from an error string. The contract text is not scanned here."""
    return redact_configured_secrets(_BEARER.sub("Bearer [redacted]", _SECRET.sub("[redacted]", text)))


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _is_timeout(exc: urllib.error.URLError) -> bool:
    reason = exc.reason
    return isinstance(reason, TimeoutError) or "timed out" in str(reason).casefold()
