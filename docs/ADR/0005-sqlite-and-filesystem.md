# ADR 0005: Filesystem blobs and SQLite metadata

- Status: Accepted
- Date: 2026-12-11

## Context

The MVP is a single operator on one machine. Artifacts include original PDFs, parse JSON, extraction JSON, and metric reports. They need to be inspectable. Metadata needs to be queryable by document, configuration, and split.

The corpus is about 159 MB of upstream files plus derived JSON. That fits on local disk. There is one writer during a batch run.

## Decision

1. PDFs and large JSON artifacts live under `data/`, gitignored, addressed by content hash or extraction id.
2. SQLite stores document rows, parse revisions, field results, and experiment runs.
3. A JSONL mirror of experiment rows is written beside the database so a report can be read without SQL.
4. The gold cache, if materialized, lives in tables that the prompt package is forbidden to import.
5. PostgreSQL is a replacement of the repository implementation, not a feature of the MVP.

## Alternatives

| Alternative | Why it was rejected for the MVP |
| --- | --- |
| PostgreSQL now | Operational cost with one writer and no remote clients |
| Store everything in SQLite blobs | Harder to open a parse in an editor while debugging grounding |
| Store everything as files, no database | Field-level queries for the evaluation report become a pile of scans |
| A hosted experiment tracker as the system of record | Extra account and a network dependency before there are results to track. Can be layered on the JSONL later |

## Consequences

- Backup is copying `data/`.
- Concurrent API requests that write the same rows are not a supported load. The API is a local interface.
- Tests use a temporary SQLite file.

## Revisit when

A second process must commit job status, or the API is deployed for more than one user.
