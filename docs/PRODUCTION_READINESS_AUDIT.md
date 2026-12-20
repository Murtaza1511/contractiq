# Production readiness audit

Phase 17.1. Investigation only. 19 December 2026.

This audit inspects the implemented ContractIQ code, local staging files, and the existing test suite. It does not change application behaviour, schemas, prompts, evaluation, historical results, secrets, or running processes. It does not deploy anything.

**Verdict: NOT PRODUCTION READY.**

The local serving path is a working single-host document service with tenant-scoped API reads, durable jobs, and conservative provider accounting. It is not a cloud multi-tenant SaaS. Several controls that a confidential-document service needs are absent, and the current store cannot be shared safely by more than one host.

Historical phase reports remain the record of earlier behaviour. This document describes the code as it stands now.

## Executive summary

ContractIQ today is a Python FastAPI service plus a separate worker. Clients authenticate with an API key. The key maps to a tenant string. Documents and jobs are stored in SQLite. PDF bytes live on the local filesystem. The worker parses a PDF, sends the parsed contract text to OpenRouter, stores the provider response, checks that evidence quotes exist in the parsed text, and writes a result.

That design is enough for a local demo and for a single trusted operator. It is not enough for a cloud service that holds other organisations' contracts.

The API does enforce tenant checks on document metadata, extraction status, and extraction results. Cross-tenant reads return 404. Those checks are query filters in `ServingStore`, not a database isolation boundary. The blob store and `documents.sqlite` are global. The serving budget is global. Administration is a local CLI with filesystem access, not an authenticated admin API.

Encryption at rest is documented as unverified and was not enabled. Provider calls send the full parsed contract text. There is no document deletion API, no tenant export, no rate limit, no organisation or user model, and no CI workflow in this repository.

The existing extraction pipeline, evidence checks, serving retry rule, reservation ledger, and local backup procedure are reusable. They should be adapted, not rewritten, after the store, object layout, tenant budget, and identity model change.

## Scope and method

Inspected:

- Request path: `src/contractiq/api/`
- Ingestion and blobs: `src/contractiq/ingestion/store.py`
- Extraction and provider: `src/contractiq/extraction/`
- Evidence: `src/contractiq/validation/evidence.py`, `src/contractiq/extraction/assemble.py`, `src/contractiq/extraction/support.py`
- Operations: `src/contractiq/ops/`
- Containers: `Dockerfile`, `compose.yaml`, `docker/Caddyfile`
- Tests under `tests/`
- Current operations docs, including `docs/SECURITY_MODEL.md`, `docs/ENCRYPTION_AT_REST.md`, `docs/TENANT_QUOTAS.md`, and `docs/PRODUCTION_READINESS.md`

Not done, by the phase rules:

- No source, schema, prompt, or evaluation change
- No extraction job and no provider call
- No AWS resource
- No process restart
- No secret values printed
- Staging env files were inspected by key name only

Git at the start of this write-up: branch `main`, HEAD `b707f6ae00eb6b3ff48134d22c1aef422af45126`, with a large uncommitted working tree from earlier phases. That work was left in place.

Safe local tests: `.venv/bin/pytest -o addopts= --tb=line -q` finished with **374 passed**, 1 Starlette deprecation warning, in 13.55s. The suite uses local fixtures and injected transports. It does not call OpenRouter.

## Existing architecture

### Implemented, not planned

The running system is one host, two processes, two SQLite files, and a blob directory.

```mermaid
flowchart LR
  client[Client]
  api[FastAPI API]
  worker[Worker loop]
  serving[(serving.sqlite)]
  docs[(documents.sqlite)]
  blobs[Local PDF blobs]
  provider[OpenRouter]

  client -->|X-API-Key| api
  api --> serving
  api --> docs
  api --> blobs
  worker --> serving
  worker --> docs
  worker --> blobs
  worker -->|parsed contract text| provider
```

Compose adds a loopback Caddy proxy, splits the API onto a proxy network with no provider egress, and puts the worker on an egress network. That container layout is local staging. It is not a cloud deployment.

### Request lifecycle

| Step | What the code does | Modules | Data owner | Trust boundary | Failure handling | Controls | Limitation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1. Authentication | Reads `X-API-Key`. Missing key is 401. | `dependencies.require_tenant`, `store.authenticate`, `keys.py` | Key hash in `api_keys` | Client to API | Unknown key 401 `unauthorized`. Revoked key 401 `revoked`. | SHA-256 lookup, `hmac.compare_digest` | No users, sessions, or key expiry. Revoked and unknown are distinguishable. |
| 2. Tenant identification | Tenant id comes only from the matched key row. | `Tenant` | `api_keys.tenant_id` | API process | Auth failure stops the request | Tenant is not taken from the URL or body | Tenant is a free string created by the local CLI. No organisation record. |
| 3. Document upload | Multipart file, safe filename, size cap, temp file, PDF magic check | `routes/documents.py`, `services/documents.py` | Calling tenant | Client to API | 400/413/503 with fixed messages | Filename must be one path component. Empty and oversized bodies rejected. Disk-low check. | Content-Type is ignored. Only a `%PDF-` prefix is required. |
| 4. Document storage | Content-addressed `{sha256}.pdf`, atomic write, symlink refusal | `DocumentRepository.add_pdf` | Global blob directory | API process and filesystem | Hash mismatch or path escape raises | `O_EXCL`, `O_NOFOLLOW`, mode 0600, path containment | Blobs are not tenant-prefixed. Identical bytes share one file. |
| 5. Metadata persistence | Ownership row in `owned_documents`. Global index row in `documents`. | `store.record_document`, `DocumentRepository` | Tenant row plus global document row | Two databases, no shared transaction | Quota failure after blob write can leave an unowned blob | Tenant quotas counted in the same `BEGIN IMMEDIATE` as the ownership insert | The two SQLite files are not one transaction. |
| 6. Job creation | Checks tenant ownership, model allowlist, then inserts `queued` | `services/extractions.py`, `store.create_job` | Job row with `tenant_id` | API | 404 if the tenant does not own the document. 409 on quota. | Active-job and optional daily quotas | Each POST creates a new job. No client idempotency key. No foreign key from `jobs` to `owned_documents`. |
| 7. Budget reservation | API checks global holds plus a one-token minimum. Worker reserves the real estimate before the call. | `request_extraction._require_budget_room`, `LedgerBudget`, `store.try_reserve` | Global `budget_reservations` | Worker and database | 409 `budget_exhausted` or job `budget_exhausted` | `BEGIN IMMEDIATE`. Serving cap has no fallback to research caps. | Budget is process-global. One tenant can consume the whole cap. |
| 8. Worker dispatch | Single loop claims the oldest queued job, then parses | `worker.run_once`, `store.claim_next`, `executor.execute_job` | Job lease columns | Worker process | Missing blob or bad path fails the job | Claim requires `provider_dispatched = 0`. Serving client forces `max_retries=0`. | Claim is global FIFO. Lease owner is not checked at dispatch. |
| 9. Provider request | Marks dispatched, then POSTs chat completions | `DispatchingModel`, `OpenRouterModel.complete` | Provider account | Worker to OpenRouter | Timeout or connection failure after dispatch becomes `outcome_unknown` | Dispatch is committed before HTTP. Parsed contract text is in the user message. | `X-Request-Id` is not a verified idempotency key. Provider retention is outside this code. |
| 10. Response persistence | Stores content, tokens, cost, generation id, document hash | `store.save_provider_response` | `provider_responses` | Worker database | Save failure interrupts the job | Response is bound to job and reservation | Raw model content, including contract-derived text, stays in SQLite. |
| 11. Evidence verification | Schema assemble, quote existence, lexical support | `assemble_output`, `validation/evidence.py` | Result JSON | Worker | Schema failure can trigger one repair call with its own reservation | Quote search is deterministic | `semantic_support` is always `not_evaluated`. |
| 12. Result retrieval | Tenant-scoped job and result join | `routes/extractions.py`, `job_for`, `result_for` | Owning tenant | Client to API | Other tenant 404. Unfinished 409. `outcome_unknown` 409. | Result query joins `jobs.tenant_id` | Result includes extracted values, evidence quotes, and `generation_id`. |
| 13. Backup and recovery | Online SQLite copy, blob hash check, restore only into an empty directory | `ops/backup.py`, `ops/schedule.py` | Local backup directory | Operator host | Failed publish leaves the previous copy | Integrity check, retention keeps at least one copy | Backups are local, unencrypted by the application, and not tenant-separated. |

### Trust boundaries that exist today

1. Unauthenticated client versus API. Health and readiness are public and return only a status string.
2. Authenticated tenant versus another tenant, enforced on selected API queries.
3. API process versus worker process. Compose keeps the provider key off the API env file.
4. Worker versus OpenRouter.
5. Local operator with filesystem access versus everyone else. The admin CLI trusts that operator completely.

### Planned architecture that is not implemented

`docs/SYSTEM_ARCHITECTURE.md` is a Phase 1 design note. It still describes a simpler in-process flow and says OCR is a design. The implemented serving split is API plus worker, OCR is detection only, and glyph recovery is not enabled. Cloud hosting, PostgreSQL, object storage, organisations, and tenant budgets are not implemented.

## Implemented capabilities

These exist in code and tests:

- API-key authentication and revocation
- Tenant-scoped document metadata, job status, and result reads
- PDF upload limits, filename checks, symlink and path containment
- Per-tenant document, storage, active-job, and optional daily-job quotas
- Durable job rows, leases, and startup recovery
- Serving provider retries forced off after the client is built
- Budget reservation before the call, dispatch mark before HTTP, response stored before return
- Uncertain provider outcomes held rather than retried
- Reconciliation from a stored response, with no second model call
- Evidence quote existence and lexical support
- Prompt SHA-1, schema version, parser name, and parser version stored on the result
- Local backup, restore into an empty directory, and blob garbage collection
- Local health command, worker heartbeat, and alert history
- Docker image pinned by digest, non-root API and worker, read-only root, dropped capabilities
- Loopback TLS via Caddy in Compose

These do not exist:

- Organisations, users, memberships, roles
- Tenant-specific spend caps
- Rate limiting
- Document deletion or tenant export
- Encryption at rest enabled by this project
- PostgreSQL, object storage, or a cloud queue
- CI configuration in the repository
- Load tests
- Public production TLS

## Security findings

Authentication is a high-entropy API key. The plaintext is printed once by `create-key` and stored only as SHA-256. Comparison uses `hmac.compare_digest`. There is no pepper. A stolen database does not reveal the key, but the hash is still an offline verifier.

Authorization on the public API is tenant equality on `owned_documents` and `jobs`. Phase 9 tests show that tenant B receives 404 for tenant A's document, extraction, and result. The same tests show there is no HTTP admin route.

The worker loads a blob by `job.document_id` after the job was created from a tenant-owned document. It does not re-check `owned_documents`. That is acceptable only while job rows can be written solely by the API. There is no foreign key tying `jobs(tenant_id, document_id)` to `owned_documents`.

Admin commands `create-key`, `revoke-key`, `recover`, and `reconcile` take no tenant credential. Anyone who can run the CLI against the data directory can mint a key for any tenant string or reconcile any job id.

Other API findings:

- No rate limit. A valid key can upload and enqueue until quotas or the global budget stop it.
- No CORS middleware. Browser cross-origin reads do not receive CORS headers. The API is a header-key API, not a cookie session, so classic CSRF is not the current browser threat. A future cookie login would need CSRF controls.
- `OPENROUTER_BASE_URL` is operator configuration. Tenants cannot set the provider URL. SSRF from tenant input was not found.
- Path traversal is rejected for filenames and blob paths. Phase 9 covers traversal, oversized bodies, and symlink destinations.
- Unexpected errors return a fixed 500 body. The log records `error_type` only.
- OpenAPI is off unless `CONTRACTIQ_EXPOSE_API_DOCS` is set.
- PDF parsing uses pypdfium2 on untrusted bytes inside the worker. The container limits CPU, memory, and pids. There is no separate parser sandbox.
- Compose publishes Caddy only on loopback. The API port is not published.
- `docker/staging.env` is mode 0644 and holds non-secret budget settings. `docker/staging.worker.env` is mode 0600 and holds the provider key name. Values were not printed.

## Multi-tenancy findings

Tenant isolation is enforced on the public read and create paths. It is not enforced at every storage boundary.

| Attack | Current result |
| --- | --- |
| Tenant A reads tenant B's document metadata | Blocked. `document_for` requires both ids. Tested. |
| Tenant A requests extraction of tenant B's document | Blocked. `request_extraction` calls `document_for`. |
| Tenant A reads tenant B's result | Blocked. `job_for` and `result_for` require the tenant. Tested. |
| Tenant A guesses a document id | The id is the SHA-256 of the PDF. Guessing a random digest is impractical. If A already has the same bytes, A can address that digest only after A uploads it and receives an ownership row. A still cannot read B's filename, job, or result. |
| Tenant A uses tenant B's API key | A then acts as B. Key theft is account takeover. There is no second factor, IP bind, or key expiry. |
| Background job associated with the wrong tenant | Job tenant is copied from the authenticated key at creation. The worker does not re-validate ownership. A corrupted job row would be executed. |
| Object path manipulated to another tenant's document | Blob names are hashes, and reads require path containment. There is no tenant directory, so path isolation is not the tenant control. Ownership is the API check. |
| Retry or recovery under the wrong tenant | Recovery updates jobs by lease expiry, not by tenant. It preserves the stored `tenant_id`. It does not re-bind a job to the caller, because recovery is an operator or worker action. |
| One tenant consumes the shared budget | Possible. Quotas limit documents and jobs. `holds()` sums every reservation. |
| Administrative operation bypasses tenant authorization | Yes, by design of the local CLI. There is no SaaS admin role. |

Shared blobs mean two tenants who upload the same PDF share bytes. `docs/SECURITY_MODEL.md` already states this. It is a confidentiality and deletion problem: deleting one tenant's copy cannot remove the bytes while another ownership row or the global document row remains, and there is no deletion API at all.

Recommended isolation model for a lean SaaS: **shared PostgreSQL database with `tenant_id` on every tenant-owned row, plus PostgreSQL Row-Level Security as a second check**. Schema-per-tenant and database-per-tenant raise migration, backup, and connection cost faster than this team size can operate. Application query filters remain necessary. RLS is the backstop when a query forgets the tenant predicate.

## Data protection findings

Data classes observed in the code:

| Class | Examples | Where it lives |
| --- | --- | --- |
| Confidential document | Original PDF bytes | `blobs/{sha256}.pdf` |
| Confidential derived text | Parsed page text sent to the provider; evidence quotes; extracted values; raw provider `content` | Provider request, `provider_responses.content`, `job_results.fields_json` |
| Tenant metadata | Filename, byte size, job status | `owned_documents`, `jobs` |
| Security material | API key hash, provider key in worker environment | `api_keys`, process environment or `docker/staging.worker.env` |
| Operational | Job ids, error codes, heartbeat, alert names | Logs, `worker.json`, `health-alerts.jsonl` |

Lifecycle gaps:

- Upload temp files are unlinked in a `finally` block. Abandoned `.upload-*.pdf` files are GC candidates after a grace period.
- Parsed text is not stored as its own table. It is reconstructed by parsing the PDF again, and it is sent to the provider.
- Failed and uncertain jobs keep provider response content when a response was stored.
- There is no retention job and no tenant deletion.
- Backups copy both databases and hash-matched blobs. Application code does not encrypt the backup.
- `docs/ENCRYPTION_AT_REST.md` records FileVault off on the audited Mac as of 13 December 2026, and states that SQLCipher and backup encryption were not enabled. This phase did not re-check the live host disk.
- Local Compose TLS is real TLS on loopback with a local CA. It is not a public certificate.
- Info logs are specified not to include document text. Job logs include `job_id` and `document_id`. The document id is the content hash.
- Health alert events store alert names, not contract text.

Provider exposure: `OpenRouterModel.complete` sends the system prompt, the rendered user message containing the contract text, the JSON schema, model id, seed, and completion cap. The worker authenticates with the shared provider key. A provider-neutral interface does not change that disclosure. Provider retention, training use, subprocessors, and region need contractual review. This audit makes no compliance claim.

Practical classification for the next design:

- Restricted: PDF bytes, parsed text, evidence quotes, extracted values, provider payloads and responses
- Confidential: filenames, tenant identifiers, job results metadata
- Internal: operational logs without contract text
- Secret: API keys in transit, provider keys, database credentials

Retention proposal, pending legal review: keep restricted data only while the tenant contract and the customer's instruction require it; delete blobs when the last ownership reference is gone and no legal hold applies; expire backups on a stated schedule; do not keep provider payloads longer than reconciliation needs.

## Database and storage findings

SQLite is used as a single-writer database. `ServingStore` opens a connection per transaction, sets WAL, `busy_timeout` 5000, and `BEGIN IMMEDIATE`. That can support several processes on one machine with contention. It cannot support API and worker processes on different hosts.

`DocumentRepository` keeps one connection open, uses a process lock, and does not set WAL in the constructor reviewed here.

Schema management is `CREATE TABLE IF NOT EXISTS` plus two additive `ALTER TABLE` checks. There is no version table.

`budget_reservations.job_id`, `provider_responses.job_id`, and `job_results.job_id` reference `jobs`. `jobs` does not reference `owned_documents`. `documents` has no `tenant_id`.

PostgreSQL is the appropriate production database. The current logical schema can migrate: copy tables, add `tenant_id` where missing, add foreign keys, then add RLS. Backfill is required for any new tenant budget tables and for object keys. Research experiment databases must stay separate from serving data.

Local blobs already hash-check on backup. S3-compatible storage should keep content hashes, add tenant-scoped keys or an ownership table that is always consulted before a signed read, enable default encryption, and block public access. The extraction pipeline can keep reading a local temp file after download. It does not need a rewrite.

## Job reliability findings

The queue is the `jobs` table. That is durable on one SQLite file. It is not a multi-host queue.

Current useful properties:

- Claim uses a conditional update
- Dispatched jobs are not claimed again
- Expired dispatched leases become `outcome_unknown`
- Expired undispatched reserved or running jobs are requeued and the open reservation is released
- Serving `max_retries` is 0
- Schema repair is a second request with its own reservation
- Reconciliation refuses a missing stored response

Current gaps:

- A claimed job stays `queued` until dispatch. If its lease expires while the first worker is still parsing, recovery clears the lease and another worker can claim the same job. `mark_dispatched` does not check `lease_owner`.
- `fail_job` does not release an open reservation. Recovery releases undispatched reservations only when a lease expires.
- SIGTERM sets a stop flag. It does not abort an in-flight provider read. Compose gives the worker 190 seconds to stop.
- Client retries of `POST .../extractions` create additional jobs.
- One worker loop processes one job at a time.
- Adding SQS would deliver job ids at least once. The database lease, dispatch mark, and idempotent completion would still be required.

For a lean AWS deployment, the first production queue can remain the PostgreSQL job table with `FOR UPDATE SKIP LOCKED`, because the job row is already the source of truth. SQS is useful later if worker fleets need independent buffering. SQS alone does not settle budget or prevent a duplicate provider call.

## AI provider and financial safety

Reusable safeguards:

- Shared provider key stays on the worker
- Model must be one of the two configured aliases
- Structured JSON schema with `provider.require_parameters`
- Serving retries off
- Reservation before the call
- Missing or malformed cost debits the reserve
- Cost above the reserve is debited in full
- Negative cost does not reduce spend
- Global serving cap is required and does not fall back to research caps
- Prompt version and schema version are recorded
- Actual model id returned by the provider is stored

Insufficient for multi-tenant service:

- One global cap
- One shared provider account and key
- No tenant usage report
- No per-tenant concurrency limit beyond active jobs
- Provider data handling is not encoded in the application
- `semantic_support` remains `not_evaluated`. Lexical support is not semantic verification.
- Research scripts still use the configurable retry default. Serving does not.

Do not change prompt v001, schema 1.0.0, or the frozen evaluation results as part of production hosting.

## Cloud deployment findings

The Docker image pins `python:3.12.16-slim-bookworm` by digest, installs hashed lockfile dependencies, runs as uid 10001, and removes write permission from application code. Compose drops capabilities, sets memory and pid limits, and separates networks.

Gaps for cloud:

- Secrets are files on disk
- No image scan or CI gate in the repository
- Worker healthcheck only checks that the recorded pid exists
- No infrastructure as code
- No environment split beyond local staging files
- Caddy uses a local CA and loopback binds
- Proxy container runs as root with capabilities dropped
- No private database network, because the database is a file

Lean AWS shape to investigate, not to create in this phase:

- ECS Fargate for API and worker tasks
- RDS PostgreSQL, private subnets
- S3 for blobs and backups
- Secrets Manager for the provider key and database secret
- CloudWatch logs and alarms
- An HTTPS load balancer or equivalent managed ingress
- SQS only if the database queue becomes the bottleneck

A NAT gateway is optional if workers use private subnets to reach OpenRouter. VPC endpoints can keep S3 traffic off the NAT path. Do not add every service by default.

## Monitoring and disaster recovery

Implemented locally:

- Public `/health` and `/ready`
- Operator `python -m contractiq.ops.health --check` with distinct exit codes
- Worker heartbeat file
- Append-only alert history
- Backup age and integrity checks
- Queue age, uncertain jobs, budget exhaustion, provider failures

These need to change for cloud: heartbeat must be visible across tasks, alerts must leave the host, log retention must be configured, backups must be copied off the database volume, and restore must be rehearsed against RDS and S3.

Proposed initial objectives, not measured commitments:

- Private beta RPO: 1 hour. RDS automated backups with point-in-time recovery can support a tighter RPO if enabled; 1 hour is the operational target until restore drills exist.
- Private beta RTO: 4 hours for a small team restoring database and objects.
- Initial production RPO: 15 minutes, using PITR.
- Initial production RTO: 1 hour, which implies Multi-AZ database and a rehearsed task replacement.

Tighter objectives cost more: Multi-AZ roughly doubles the RDS instance charge, and cross-region copies add storage and transfer. This audit does not invent an acceptable loss for customer contracts. The business owner must accept the numbers before production.

## Testing and release engineering

Present:

- Unit and integration tests across parsing, extraction, evaluation, serving, security, backup, and monitoring
- Tenant isolation tests in `tests/test_phase9_security.py`
- Fake provider and interruption tests from phases 16.1 to 16.4
- Legacy reservation test from phase 16.10
- This audit's full suite: 374 passed

Missing before production:

- CI workflow
- Migration tests from SQLite serving data to PostgreSQL
- Multi-worker lease fencing tests
- Tenant budget isolation tests
- Authorization tests for any future admin API
- Dependency vulnerability scanning
- Container image scan
- Restore drill in the target environment
- Load test for upload and queue depth
- Secret-scan in CI

Release gate recommendation: every change runs the existing pytest suite, a secret scan, a dependency scan, and tenant-isolation tests. A production deploy additionally requires a migration dry run, a backup restore check, and no skipped security tests. Existing tests must not be weakened to make the gate pass.

## Recommended architecture

Keep the API and worker split, the extraction pipeline, evidence checks, and the serving reservation rules.

Replace SQLite and local blobs with PostgreSQL and encrypted object storage. Put `tenant_id` on every tenant-owned row and enforce it in queries and RLS. Give each tenant a spend cap under the global cap. Add a minimal identity model: organisation, user, membership, role, and API credential. Store objects under keys that cannot be fetched without an ownership check. Terminate public TLS at managed ingress. Inject secrets at task start. Ship logs and alerts off the host.

Details are in `docs/PRODUCTION_TARGET_ARCHITECTURE.md`. Gaps are in `docs/PRODUCTION_GAP_REGISTER.md`. Order of work is in `docs/PRODUCTION_ROADMAP.md`.

## Critical blockers

1. SQLite and local disk cannot be the multi-host system of record.
2. No verified encryption at rest for databases, blobs, or backups.
3. Full parsed contract text is sent to an external provider, with no recorded contractual control in this repository.
4. Serving budget is global, so one tenant can exhaust spend for everyone.
5. No organisation, user, or role model. Tenant identity is an API-key string.
6. No document deletion, retention, or tenant export.
7. Blob and document index storage are not tenant-partitioned.
8. No CI, dependency scanning, or release gate.
9. No public TLS, secret manager, or cloud network boundary.
10. Worker lease is not fenced at dispatch, so a second worker can overlap a still-running claim after lease expiry.

The system remains a local application with a staging Compose file. It is not ready for production deployment.
