# Production target architecture

Phase 17.1. Investigation only. 19 December 2026.

This document separates the architecture that the code implements today from the architecture recommended for a later cloud deployment. Nothing here was deployed.

## Current architecture

Implemented on one host:

```mermaid
flowchart TB
  subgraph host [Single host]
    client[Client]
    caddy[Caddy loopback TLS in Compose]
    api[FastAPI API process]
    worker[Worker process]
    serving[(serving.sqlite)]
    docsdb[(documents.sqlite)]
    blobs[Local blobs]
    backup[Local backups]
    health[Local health command]
  end
  provider[OpenRouter]

  client --> caddy
  caddy --> api
  client -.->|local process without Compose| api
  api --> serving
  api --> docsdb
  api --> blobs
  worker --> serving
  worker --> docsdb
  worker --> blobs
  worker --> provider
  health --> serving
  health --> backup
```

Current component responsibilities:

| Component | Responsibility now |
| --- | --- |
| API | Authenticate API keys, accept uploads, create jobs, return tenant-scoped status and results |
| Worker | Claim jobs, parse PDFs, reserve budget, call the provider, verify evidence, write results |
| `serving.sqlite` | Keys, ownership, jobs, reservations, provider responses, results |
| `documents.sqlite` | Global content-hash index and blob paths |
| Blob directory | Original PDF bytes |
| Admin CLI | Create and revoke keys, recover leases, reconcile uncertain jobs |
| Health command | Local diagnosis, heartbeat check, alert history |
| Backup command | Local consistent copy |
| Caddy | Loopback HTTPS for Compose staging |

Current data flow:

1. Client sends `X-API-Key` and a PDF.
2. API stores bytes by content hash and writes a tenant ownership row.
3. Client requests extraction. API checks ownership and inserts a queued job.
4. Worker claims the job, parses the PDF, and sends parsed text to OpenRouter.
5. Worker stores the response, assembles fields, checks quote existence, and writes the result.
6. Client reads the result with the same tenant key.

Current tenant boundary: API queries filter `tenant_id`. Blob files and the global document index are shared. The worker trusts the job row.

Current trust boundaries: public health; authenticated tenant API; worker with the provider key; local operator with the data directory.

## Proposed production architecture

Recommended lean shape. AWS is the preferred direction. Services below are candidates, not resources created by this phase.

```mermaid
flowchart TB
  user[Tenant client]
  ingress[HTTPS ingress]
  api[API tasks]
  worker[Worker tasks]
  db[(PostgreSQL)]
  objects[Encrypted object storage]
  secrets[Secret manager]
  logs[Logs and alarms]
  provider[Approved AI provider]

  user --> ingress
  ingress --> api
  api --> db
  api --> objects
  worker --> db
  worker --> objects
  worker --> secrets
  worker --> provider
  api --> logs
  worker --> logs
  db --> logs
```

Do not add a queue service until the PostgreSQL job table is the proven bottleneck. If a queue is added later, it carries only a job id. The database remains the source of truth for tenant, lease, dispatch, and budget.

### Component responsibilities

| Component | Responsibility |
| --- | --- |
| Ingress | Public TLS, body size limit, request rate limit, forward to API only |
| API tasks | Authenticate organisation credentials, authorise tenant actions, write metadata and jobs, never hold the provider key |
| Worker tasks | Claim leased jobs, read authorised objects, run the existing extraction pipeline, settle budget |
| PostgreSQL | Organisations, credentials, ownership, jobs, reservations, results, audit events |
| Object storage | PDF bytes and exported archives, encrypted, private |
| Secret manager | Provider key, database secret, signing material |
| Logs and alarms | Operational events without contract text |
| Migration task | Versioned schema changes, run before new app tasks |
| Backup | Database PITR plus object versioning, copied off the primary store |

### Data flows

Upload:

1. Ingress accepts HTTPS and enforces size and rate limits.
2. API authenticates the credential and resolves organisation id.
3. API writes an upload intent, stores the object, verifies the hash, then commits ownership.
4. API returns the document id to that organisation only.

Extraction:

1. API checks ownership and tenant budget, then inserts a queued job in one transaction.
2. Worker claims the job with a lease owner.
3. Worker downloads the object only after confirming the job's organisation still owns the document.
4. Existing parser, prompt, schema, reservation, and evidence code run unchanged in behaviour.
5. Worker stores the provider response and result under the job's organisation.
6. Client polls status and reads the result through organisation-scoped queries and RLS.

Deletion:

1. Authorised member requests deletion.
2. API removes or tombstones ownership, results, and provider payloads for that organisation.
3. Object deletion happens only when no ownership row and no legal hold remain.
4. Backups expire on the retention schedule. They are not rewritten in place.

### Tenant isolation boundaries

| Boundary | Rule |
| --- | --- |
| Credential | Maps to one organisation and one membership |
| API query | Every customer read and write includes organisation id |
| Database | `tenant_id` or `organisation_id` on tenant rows, foreign keys, RLS |
| Object read | Hash or key is not sufficient; ownership row is required |
| Budget | Tenant cap and global cap |
| Queue claim | Worker may claim any queued job, then must execute it under the job's stored organisation |
| Admin | Separate operator path, audited, not available to customer credentials |
| Logs | Organisation id allowed; contract text, quotes, and keys forbidden |

Shared database with organisation id is the recommended isolation model. RLS is the backstop. Schema-per-tenant and database-per-tenant are rejected for the first production version because migrations, backups, and connection management would dominate a small team.

### Trust boundaries

1. Internet to ingress. Only TLS.
2. Ingress to API. API tasks are private.
3. API to database and object storage. API cannot call the provider.
4. Worker to provider. Worker holds the provider secret.
5. Worker to database. Worker can update job execution state. Result reads for customers still go through the API.
6. Operator to admin tooling. Strong authentication and audit.
7. Provider. Outside the service boundary. Contract text crosses here.

### Failure flows

| Failure | Required behaviour |
| --- | --- |
| API task crash | Ingress sends traffic to another API task. No job is lost because the job row is committed before 202. |
| Worker crash before dispatch | Lease expires. Reservation is released. Job returns to queued. |
| Worker crash after dispatch | Job becomes `outcome_unknown`. Reservation stays held. No automatic second provider call. |
| Provider timeout | Same as crash after dispatch. |
| Stored response present | Operator or controlled reconciler finishes the job without a model call. |
| Database failover | API returns 503 until the database is ready. Workers stop claiming. |
| Object missing | Job fails `not_found` or `storage_rejected`. No provider call. |
| Tenant budget exhausted | That organisation receives 409. Other organisations continue. |
| Global budget exhausted | All organisations receive 409. |
| Backup failure | Alarm. Previous successful backup remains. |
| Poison job | Repeated local failure marks the job failed and releases undispatched holds. It does not block the queue forever. |

### Deployment topology

Private beta, one region:

- Public ingress in public subnets
- API tasks and worker tasks in private subnets
- PostgreSQL private, Single-AZ acceptable only for staging; Multi-AZ for production
- Object storage private, versioned, encrypted
- Worker egress to the provider through NAT or a controlled egress path
- S3 access through a VPC endpoint where practical, to avoid NAT data charges
- Separate staging and production accounts or at least separate databases, buckets, and secrets
- No research CUAD files in the serving account

Staging can use one API task, one worker task, and Single-AZ PostgreSQL. Production needs at least two API tasks and a rehearsed restore.

### What stays the same

- Prompt v001 and schema 1.0.0 until a separate approved experiment changes them
- Parser pin and OCR detection without OCR execution
- Evidence existence and lexical checks
- `semantic_support = not_evaluated`
- Serving `max_retries = 0`
- Dispatch before HTTP, store response before return
- Uncertain outcomes are not retried automatically
- Gold and evaluation stay outside the API
- Historical experiment results stay untouched

### What is replaced

- SQLite serving files
- Local blob directory as the durable store
- Local backup directory as the only recovery copy
- Loopback Caddy as the public entry
- Env files as the secret store
- Tenant-as-string API keys with no organisation record
- Global-only serving budget
