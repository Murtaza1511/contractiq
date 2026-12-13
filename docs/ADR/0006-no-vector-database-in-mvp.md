# ADR 0006: No vector database in the MVP

- Status: Accepted
- Date: 2026-12-11

## Context

Contracts in the official JSON run from under a thousand characters to more than 300,000. Some context strategy is required. Embedding search is the usual suggestion, and it adds an embedding model, an index, and a new way to leak evaluation text into retrieval if the index is built carelessly.

The fields are known in advance. The category descriptions are a ready-made query. A reviewer can read a lexical query. They cannot easily read why an embedding retrieved a paragraph.

CUAD's task is closer to "find these known provisions" than to open-domain question answering over a private corpus.

## Decision

1. The MVP context strategies are full document (when it fits), sliding windows, and lexical selection from versioned query terms.
2. No vector index is a dependency.
3. Experiment 4 measures whether the lexical strategy misses gold spans that were present in the parser text. That miss rate is the evidence required before an index is added.

## Alternatives

| Alternative | Why it waits |
| --- | --- |
| Chroma, pgvector, or a hosted vector store from day one | Extra system, extra model, harder error analysis, and no measurement yet that lexical search is the bottleneck |
| Embed the official gold spans to "help" retrieval | Direct leakage into the context the model sees |
| Always send the full document | Impossible or lossy on the longest contracts, and it confounds cost with accuracy |

## Consequences

- Context bugs are inspectable: the package records which snippets were sent.
- Experiment 4 is mandatory before anyone adds an index.
- A later index, if justified, must be built per document from that document's own parse, never from gold spans, and must be cleared between splits.

## Revisit when

On the development split, the context-miss rate for lexical selection is high for fields whose gold spans were present in the parser text, and a small embedding prototype on the same split reduces that miss rate enough to pay for its complexity.
