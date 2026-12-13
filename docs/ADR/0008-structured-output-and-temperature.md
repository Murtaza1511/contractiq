# ADR 0008: Structured output is required, and temperature is not sent

- Status: Accepted
- Date: 2026-12-11

## Context

The aliases list `response_format` and `structured_outputs`. OpenRouter will still route a request to an endpoint that ignores `response_format` unless `provider.require_parameters` is true. ADR 0004 also said scored runs use temperature 0. The models index for these two aliases does not list `temperature`. A live request that included `temperature: 0` together with `require_parameters: true` failed with HTTP 404, "No endpoints found that can handle the requested parameters," at the step "Filter by Parameters." The same request without temperature passed that filter.

## Decision

1. Extraction calls send `response_format.type = json_schema` with `strict: true`, and `provider.require_parameters: true`.
2. If that call fails, there is no second call that drops the schema and asks for prose. One repair call is allowed, and it uses the same schema.
3. Temperature is not sent. Seed and `max_completion_tokens` stay, because the index lists them and a probe without temperature was accepted by routing.
4. The run record stores `temperature: null` and the reason.

## Alternatives

| Alternative | Why it was not taken |
| --- | --- |
| Send temperature 0 anyway and drop `require_parameters` | Routing would succeed by ignoring the schema on endpoints that do not support it. That is the silent text fallback this phase forbids |
| Invent a temperature the index does not list, such as omitting it only after a 404 and retrying | The index already says the parameter is unsupported. A retry would spend a failed round trip to learn a fact we already checked |

## Consequences

- Scored runs are not temperature-locked. The provider's default sampling applies. The comparison between Luna and Terra still uses the same request shape.
- A 404 from parameter routing stops the model run and is stored. It is not converted into empty fields.

## Revisit when

The models index adds `temperature` for these aliases and a routed request with `temperature: 0` passes `require_parameters`.
