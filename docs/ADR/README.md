# Architecture decision records

Records 0001–0006 were accepted with the Phase 1 review. Record 0007 records the Phase 2 decisions. Date for all of them: 2026-12-11.

| Record | Decision |
| --- | --- |
| [0001](0001-seal-the-official-cuad-split.md) | Use the authors' 408/102 contract split and seal the test set |
| [0002](0002-score-spans-and-values-separately.md) | Treat evidence spans and normalized values as two scored outputs |
| [0003](0003-pdf-parser-interface.md) | Hide PDF libraries behind a parser interface; default to a permissive license |
| [0004](0004-llm-provider-port.md) | Call models through one port; trust code, not the model, to validate |
| [0005](0005-sqlite-and-filesystem.md) | Store blobs on disk and metadata in SQLite for the MVP |
| [0006](0006-no-vector-database-in-mvp.md) | Select context with lexical methods until measurement says otherwise |
| [0007](0007-openrouter-models-budgets-and-evidence.md) | OpenRouter aliases, $5 / $15 budgets, evidence offsets |
| [0008](0008-structured-output-and-temperature.md) | Require JSON-schema routing, and do not send temperature |

Format: context, decision, alternatives, consequences, and the condition that would reverse the decision.
