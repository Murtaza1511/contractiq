# ADR 0002: Score evidence spans and normalized values separately

- Status: Accepted
- Date: 2026-12-11

## Context

CUAD stores two different annotations for every category:

- a list of source spans (the clause cell, and the SQuAD `answers` list)
- a normalized answer (the `*-Answer` cell)

The authors' metric scores spans with word-set Jaccard at 0.5. The product this repository is building returns a structured value plus evidence. Those can fail independently:

- the value matches gold and the quote does not overlap the gold span
- the quote overlaps the gold span and the normalized value is wrong
- the CSV has a span and a blank normalized answer (observed for dates and renewal fields)
- warranty duration is Yes/No in the CSV and a duration only inside the span text

Parties are multi-span on 101 of 102 test contracts. One contract in the CSV has 55 party spans. A single string equality check is the wrong model for that field.

The brief also asks for exact match and normalized comparison, and for a rule when several spans are valid answers.

## Decision

1. Every extraction stores a normalized value and a list of evidence quotes.
2. The evaluator reports a field metric and a span metric. Neither replaces the other.
3. Span matching follows the authors' Jaccard rule, including the parties substring exception and one-to-one credit per gold span.
4. Field matching compares normalized values. Party fields compare sets. A correct value may be supported by any one gold span that carries that value; span coverage is still reported.
5. Warranty duration is scored with the span metric until a hand-normalized duration gold exists. A model is not used to create that gold.
6. Documents with a span and no normalized answer are excluded from value F1 and listed under `gold_answer_missing`.

## Alternatives

| Alternative | Why it was rejected |
| --- | --- |
| Span F1 only | Misses the product requirement: dates and parties must be normalized, and a highlighted paragraph is not yet a field |
| Value F1 only | Hides ungrounded answers and cannot be compared to the CUAD task |
| Require the model to emit only values that exactly equal a gold span | Gold spans contain annotator deletions and TXT conversion artifacts. Exact string equality against gold will punish faithful PDF quotes |
| LLM-as-judge for correctness | The brief says a model's confidence is not proof. A second model is the same kind of evidence unless it is itself evaluated. Out of scope for the MVP |

## Consequences

- Reports are wider than a single F1. That is the point.
- Disagreement between the two metrics is a published error class, not a bug in the scorer.
- The official AUPR curve is not the MVP headline, because this pipeline does not emit a calibrated confidence per span. Precision, recall, and F1 at the operating point "accepted by the gates" are the headline. If a provider returns logprobs or a confidence, Experiment 5 may add a curve later.

## Revisit when

A human-normalized duration gold is built for warranty duration, or a future CUAD release fills the blank answer cells.
