# ADR 0004: One model port, and deterministic checks after the model

- Status: Accepted
- Date: 2026-12-11

## Context

The brief requires provider changes without a rewrite of extraction. The laptop can run a small local model and cannot host the GPU training setup from the CUAD paper. Quality experiments will use external APIs. Which vendor is available depends on keys and budget that are not chosen yet.

Schema-valid JSON can still invent a governing law. The datasheet's own examples show dates that must be normalized (`May 8, 2014` to `5/8/2014`) and values that must stay unknown (`[]/[]/2020`). That logic belongs in code so it is tested the same way for every model.

Provider confidence is explicitly excluded as proof of correctness.

## Decision

1. Extraction calls a `LanguageModel` protocol. The first adapter speaks the OpenAI-compatible HTTPS API, which also covers a local server.
2. A vendor SDK is added only when that API cannot express the provider's schema mode.
3. Prompts are versioned files. Callers do not submit prompt text.
4. Temperature 0 for scored runs. A seed is passed when the server accepts one.
5. After the response: Pydantic validation, deterministic normalization, then evidence grounding against the text the model was shown.
6. One repair call is allowed on schema failure. The next failure is stored as `invalid_schema`.
7. API keys come from the environment.
8. Dollar cost is token counts times a checked-in price table. Unknown models store a null cost.

## Alternatives

| Alternative | Why it was rejected |
| --- | --- |
| A framework that hides prompts, retrieval, and the model behind one agent loop | The experiments need to see the prompt, the context, and the raw payload. A loop that retries tools obscures Experiment 5 |
| Fine-tuning a DeBERTa extractive model first | The published setup used 8 A100s. It also does not produce normalized, schema-checked fields by itself |
| Trust the provider's JSON mode as the only validator | JSON mode enforces shape. It does not enforce that the quote exists |
| Free-text answers parsed with regular expressions as the primary path | Worse schema failures, and it removes the distinction Experiment 5 is designed to measure |

## Consequences

- Local and remote models are configurations of the same run, which is what Experiment 7 needs.
- Provider outages are `provider_error`, not empty fields.
- The repair call is included in cost and latency so a model that needs it does not look cheaper than it is.

## Revisit when

The chosen provider's best structured-output feature cannot be reached through the compatible API, or when a measured run shows the repair call dominating cost.
