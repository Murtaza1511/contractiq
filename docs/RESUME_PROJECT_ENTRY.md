# Resume project entry

Three lengths for the same project. Do not merge them into a claim the measurements do not support. There is no production deployment, no customer count, and no selected model.

## Short

Built ContractIQ, a Python pipeline that extracts structured fields from contract PDFs, checks evidence quotes against the parsed text, and scores the result on a frozen 82-contract development split. Served the extractor through an authenticated API and a separate worker with durable jobs and a SQLite budget ledger. The system is a research and local-staging project, not a production release.

## AI engineering

- Designed a contract-extraction pipeline on CUAD v1: page-aware PDF parsing, a frozen prompt and Pydantic schema, and deterministic quote verification that separates a unique match, an ambiguous match, and a missing quote.
- Kept gold labels out of the extraction path and scored two rulers on purpose. On the 82-contract development set, v2.1 micro-F1 was 0.696875 and 0.6965572457966372 for the two research aliases. Strict v1 was lower. Neither alias was selected.
- Rejected two prompt revisions after paired runs: a party prompt raised quote grounding and collapsed party-set F1; a date prompt removed inferred dates and failed its pre-registered retain rule.
- Ran parser and evidence studies before spending model budget, including a 10-contract parser benchmark where pypdfium2 matched pdfplumber's span coverage and was much faster.
- Measured an optional edge-glyph recovery path on the frozen 82-contract split, 1,665 pages, and left the parser unchanged after 0 eligible pages.

## Backend and AI infrastructure

- Split a FastAPI upload API from a worker. Jobs move through an explicit state machine. A provider call that might have succeeded and was not finalized becomes `outcome_unknown` and is not retried. The budget reservation stays.
- Authenticated tenants with hashed API keys. Cross-tenant reads return 404. Quotas for documents, bytes, active jobs, and a daily cap are enforced in the same SQLite transaction as the write.
- Confined blob paths, refused symlinks, and shipped WAL-aware backups that seal a consistent snapshot. Packaged API, worker, and a loopback TLS proxy as separate containers. Encryption at rest and a public deployment were not completed.

The 10-contract pilot is a different sample from the 82-contract baseline. One-field and two-field prompt experiments are not overall F1.
