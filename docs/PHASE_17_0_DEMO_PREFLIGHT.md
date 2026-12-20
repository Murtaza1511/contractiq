# Phase 17.0 — Portfolio demo preflight

Status: historical. This preflight records the earlier external demo directory and port 8000. The current local demo is [DEMO_GUIDE.md](DEMO_GUIDE.md).

Checked on 13 December 2026 against the running demo. No extraction was submitted and no provider call was made.

## Environment

| Item | Verified state |
| --- | --- |
| Data directory | `<external-demo-directory>` |
| API | pid 10610, `127.0.0.1:8000` |
| Worker | pid 10694, heartbeat age 0 seconds at the check |
| `GET /health` | 200 `{"status":"ok"}` |
| `GET /ready` | 200 `{"status":"ready"}` |
| Source file | `demo-agreement.pdf`, 1710 bytes, same bytes as the stored document |
| API document record | `demo-agreement.pdf`, 1710 bytes, read with `GET /api/v1/documents/{document_id}` |

The owning key is the file `.demo-a.key`. The other demo key, `.demo-b.key`, receives 404 for this document's extraction. Key values are not recorded here.

## Completed extraction

These reads used the owning key. The result body contains a generation id and field text. Neither is copied into this note.

| Check | Result |
| --- | --- |
| Job status | `completed`, `error_code` null, `provider_dispatched` 1 |
| `GET /api/v1/extractions/{id}` | 200 |
| `GET /api/v1/extractions/{id}/result` | 200, `status` `completed` |
| Document id | `b62a242c932109ffe47a368baa357b3d227a0992d224b60f510058b31d9a694f` |
| Extraction id | `2554a8eb8dc348b197eb6074ba329456` |
| Requested model | `~openai/gpt-luna-latest` |
| Actual model on this job | `openai/gpt-6-luna` |
| Prompt | v001, SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | 1.0.0 |
| Parser | pypdfium2 5.15.2 |
| Fields | 13: 11 `present`, 2 `absent` |
| Evidence rows | 12, every `existence` value `exact`, every `semantic_support` value `not_evaluated` |
| Lexical support | 7 `supported`, 2 `not_supported`, 3 `not_applicable` |
| Issues | 2, both category `value_not_in_evidence` |
| Tokens on this job | input 1394, output 891 |
| Reservation | one row, `committed`. `dispatched` is 0 because the column was added later with default 0. Recovery does not read that flag on a committed row. |

The 13 field ids are the active catalog: Agreement Date, Anti-Assignment, Audit Rights, Cap On Liability, Document Name, Effective Date, Expiration Date, Governing Law, License Grant, Notice Period To Terminate Renewal, Parties, Renewal Term, Termination For Convenience.

## What can be shown without another provider call

Verified by a read in this preflight:

- `GET /health` and `GET /ready`.
- `GET /api/v1/documents/{document_id}` for the stored file.
- `GET /api/v1/extractions/{extraction_id}` for `completed`.
- `GET /api/v1/extractions/{extraction_id}/result` for the stored fields and evidence labels.
- The same status and result URLs with `.demo-b.key`, which return 404.

Not performed, and not required for the six-minute recording:

- `POST /api/v1/documents` with `demo-agreement.pdf`. A repeat of the same bytes is a duplicate upload, not a model call. It was not sent in this preflight.
- `POST /api/v1/documents/{document_id}/extractions`. That accepts a new job. The running worker would then call the provider. Do not send it in this demo.

## Planned versus verified

| Step | Status |
| --- | --- |
| Health, readiness, stored document, stored result, other-tenant 404 | Verified now |
| Diagrams, README development table, narration | Materials already in the repo; not re-executed |
| A new upload or a new extraction during the recording | Planned only if the presenter accepts a write. A new extraction is a provider call and is out of scope for this preflight |

The 82-contract v2.1 scores in the README are development-set results. They are not scores for `demo-agreement.pdf`.
