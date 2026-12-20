# Project overview

ContractIQ extracts a fixed set of contractual fields from PDFs and checks every evidence quote against the parsed document. The system is a document intelligence pipeline with a local serving path and a sealed research protocol.

This page is the short engineering story. Scores, diagrams, and runbooks stay in the linked documents.

## What the system does

A caller uploads a PDF. The API stores the bytes and a job. A worker parses pages with pypdfium2, builds extraction context, calls a configured provider, validates schema 1.0.0, normalizes values, and verifies quotes. The local workspace at `http://127.0.0.1:8765/` is a browser over that same path.

Thirteen CUAD categories are active:

Document Name, Parties, Agreement Date, Effective Date, Expiration Date, Renewal Term, Notice Period To Terminate Renewal, Governing Law, Anti-Assignment, Cap On Liability, Termination For Convenience, License Grant, Audit Rights.

The catalog is `src/contractiq/catalog/fields.json`. The other 28 CUAD categories stay inactive.

## Why evidence is a separate problem

The model returns a value and one or more quotes. Those are proposals.

ContractIQ then records:

1. The extracted value after normalization.
2. Whether each quote exists in the parsed text.
3. Whether the value is lexically supported by the quote.
4. Semantic support, which production leaves `not_evaluated`.

On the fictional sample agreement, Renewal Term is stored as `successive 12 month periods` with quote `renews automatically for successive twelve`. Notice Period To Terminate Renewal is stored as `60 days` with quote `sixty (60) days`. Both quotes occur in the PDF. Neither extracted value is written in the quoted passage. The review page reports that as a lexical warning.

That is a correctness principle. A citation can be real and still fail to support the stored value. Semantic entailment would be a further check. It is not implemented.

See [EVIDENCE_VERIFICATION.md](EVIDENCE_VERIFICATION.md) and [SHOWCASE_SAMPLE_CONTRACT.md](SHOWCASE_SAMPLE_CONTRACT.md).

## Evaluation stance

The published quality figures are v2.1 micro-F1 on the frozen 82-contract development split:

| Model route | Micro-F1 |
| --- | ---: |
| Luna | 0.696875 |
| Terra | 0.6965572457966372 |

Those numbers are close. They do not select a model. The official 102-contract test split remains sealed and unscored. It was not used for tuning or model selection.

v1 and v2.1 measure different things. The 10-contract pilot is a different sample. Mixing those tables invents a ranking the artifacts do not support.

See [EVALUATION_METHODOLOGY.md](EVALUATION_METHODOLOGY.md) and [RESEARCH_FINAL_REPORT.md](RESEARCH_FINAL_REPORT.md).

## Decisions that still govern the code

- pypdfium2 stayed the parser after a measured comparison with pdfplumber and a later glyph-recovery shadow study that accepted 0 glyphs.
- OCR is a detection stop (`needs_ocr`), not an extraction stage.
- Models are reached through a provider port. The live adapter is OpenRouter. The showcase can use an offline demonstration provider.
- Deterministic checks run after the model returns.
- Prompt v001 was retained. Party v002 and Date v003 were measured and rejected.
- Gold labels stay out of extraction, the API, and `ops`.
- An uncertain provider call becomes `outcome_unknown` and is not retried.

Decision records: [ADR/README.md](ADR/README.md). Serving narrative: [ENGINEERING_CASE_STUDY.md](ENGINEERING_CASE_STUDY.md).

## Limits

OCR extraction is not implemented. Semantic entailment is not implemented. The offline provider is demonstration behaviour, not a model score. PostgreSQL and S3-compatible storage have been developed and tested in limited contexts. No cloud deployment is claimed. The latest full test run skipped Docker-dependent integration tests because Docker was unavailable.

ContractIQ is a production-oriented portfolio system. It is not a production deployment.
