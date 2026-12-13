# ADR 0007: OpenRouter models, budgets, and evidence coordinates

- Status: Accepted
- Date: 2026-12-11

## Context

Phase 1 left the provider, the model ids, the spend cap, and the development-split method open. Phase 2 also has to say where an evidence offset points, and how a missing quote differs from a quote that does not contain the value.

## Decision

1. The provider is OpenRouter. The future client speaks the OpenAI-compatible API at `https://openrouter.ai/api/v1`.
2. The primary model id is `~openai/gpt-luna-latest`. The comparison id is `~openai/gpt-terra-latest`. Both were present in the OpenRouter models index on 11 December 2026, and both listed `response_format` and `structured_outputs`.
3. These ids are aliases. A run records the concrete model id the provider returns. The adapter is not written yet.
4. The pilot budget is $5. The development-evaluation budget is $15. Cost below the published 272,000-token override band is estimated from the index's base per-token price. Inside that band the estimate is null, because the index does not say whether the override replaces the whole request. Provider usage cost is authoritative when a call exists.
5. The development split is 82 contracts from the official 408, ranked by SHA-256 of `20261211:{contract_id}`. The other 326 are `dev_train`. The official 102 are sealed.
6. Evidence offsets are indexes into the parser's page strings and into the document string assembled with `\\n\\f\\n` between pages. Quote existence is an exact search, then a whitespace-collapsed search with an offset map. Lexical support asks whether the value text occurs in the quote. Semantic support stays `not_evaluated`.
7. Field state is one of `absent`, `present`, `extraction_failed`, `evidence_unsupported`, and `not_evaluated`. Failure categories are a separate list.

## Alternatives

| Alternative | Why it was not taken |
| --- | --- |
| A guessed concrete model id such as a dated snapshot | The approved names are the aliases. Inventing the target they redirect to would go stale |
| Applying the 272k override as a formula | The index does not document the arithmetic |
| Treating lexical support as entailment | An ISO date can be right while being absent from a prose quote |
| Stratified sampling by filename contract type | The approved decision is a deterministic seed. Filename types are messy. The hash rank is reproducible across machines |

## Consequences

- No paid call is possible until the adapter exists, and the adapter is a later review.
- A quote can be `present` as a field and still carry `value_not_in_evidence`.
- Changing the page separator changes every offset. The separator is part of the schema version.

## Revisit when

The adapter records a concrete model id whose structured-output behavior differs from the alias's advertised parameters, or when a semantic-support method is specified without using a model to answer "does this string occur".
