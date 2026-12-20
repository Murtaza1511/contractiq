# Phase 17.10 consolidated readiness audit

19 December 2026.

This audit inspects the current repository after Phases 17.1 through 17.9. It does not deploy, migrate live data, or claim regulatory compliance. Production readiness remains **NOT READY**.

Finding classes used below:

- Verified implemented
- Implemented but insufficiently tested
- Designed only
- Not implemented
- Blocked by external infrastructure

## 1. Current system

The default serving path is still SQLite plus local PDF files. PostgreSQL, RLS, organization-prefixed object storage, deletion, export, coordinated backup, and optional backup encryption exist as opt-in code paths and disposable tests. Compose still runs one API container, one worker container, a local volume, and loopback Caddy TLS. No managed PostgreSQL, private bucket, secret manager, or public HTTPS ingress exists.

HEAD remains `b707f6ae00eb6b3ff48134d22c1aef422af45126`. The working tree contains the uncommitted Phase 16–17 work. Nothing was committed or pushed in this audit.

## 2. Workflow traces

### Upload

Authenticated `X-API-Key` → `require_tenant` → `accept_upload` → temporary `0600` file → PDF magic and size checks → object put or SQLite blob write → hash verification → ownership row.

| Item | Finding | Class |
| --- | --- | --- |
| API key authentication | Missing key returns 401. PostgreSQL resolves hashed credentials and binds organization context | Verified implemented |
| PostgreSQL object path | Staging key, hash verify, final `org/{org}/sha256/{sha}`, ownership metadata | Verified implemented |
| SQLite path | Still writes `{sha256}.pdf` through `DocumentRepository` | Verified implemented |
| Cross-tenant isolation on default demo | SQLite document index is not organization-prefixed | Implemented but insufficiently tested for cloud use |
| Content-type rejection | Upload does not inspect `UploadFile.content_type` | Not implemented |
| Cloud bucket | No provisioned private encrypted bucket | Blocked by external infrastructure |

Trust boundary: the client never supplies the storage key. Transaction boundary: ownership is recorded after object verification; a failed ownership write deletes the uncommitted object and drains cleanup. Failure: storage errors become 503 or 409. Retry: client retry of the same bytes is treated as a duplicate for that tenant on PostgreSQL.

### Extraction

Authenticated organization → document ownership check → budget precheck → `create_job` → worker `claim_next` → lease fence → `materialized_pdf` ownership and hash check → parser → provider call with `max_retries=0` → response persistence → result.

| Item | Finding | Class |
| --- | --- | --- |
| Job create does not call the provider | API only queues | Verified implemented |
| Lease fencing | Completion and other worker writes require the current unexpired lease | Verified implemented |
| Uncertain provider outcome | Dispatched failure becomes `outcome_unknown` and is not retried automatically | Verified implemented |
| Organization budget on PostgreSQL | Platform and organization caps | Verified implemented |
| SQLite budget | Still global | Verified implemented |
| Idempotency key | Repeated POST creates another job | Not implemented |
| Provider data flow | Parsed contract text leaves the worker | Verified implemented |
| Provider retention controls | Not in this codebase | Blocked by external infrastructure |

Trust boundary: only the worker holds the provider key in Compose. Transaction boundary: dispatch is marked before the provider call; the response is stored before assembly. Failure after dispatch is uncertain, not a free retry.

### Deletion

Tenant key → `request_deletion` → state machine → wait or cancel jobs → clear derived text → tombstone ownership → cleanup outbox → audit.

| Item | Finding | Class |
| --- | --- | --- |
| PostgreSQL deletion states | pending, processing, waiting_jobs, completed, failed | Verified implemented |
| Live lease wait | Queued job with a live lease is waited on | Verified implemented |
| Derived data | Provider content emptied; result JSON cleared; evidence rows deleted | Verified implemented |
| SQLite deletion | Immediate 204 path; jobs can still block | Verified implemented |
| Backup rewrite after deletion | Old backups keep copies until retention | Not implemented |
| Legal hold | Absent | Not implemented |
| Provider-side erasure | Cannot be done from this codebase | Blocked by external infrastructure |

This is not guaranteed erasure.

### Recovery

Dump or SQLite snapshot → object inventory → manifest → optional AES-256-GCM wrap → restore into an empty disposable target → hash checks.

| Item | Finding | Class |
| --- | --- | --- |
| SQLite backup and restore | Hash-checked local copy | Verified implemented |
| Coordinated PostgreSQL plus object backup | `backup_postgres_objects` / `restore_postgres_objects` | Verified implemented |
| Optional backup encryption | Local encrypt, restore, wrong-key, missing-key, corruption, rotation | Verified implemented |
| Default encryption | `CONTRACTIQ_BACKUP_ENCRYPT` defaults false; manifests default `encrypted: false` | Verified implemented |
| Scheduled PostgreSQL backup | Still uses `backup_postgres` and local `blobs/`, not the coordinated object inventory | Implemented but insufficiently tested |
| Consistent recovery point | Manifest records `consistent_recovery_point: false` | Verified implemented |
| PITR and off-host copy | Absent | Not implemented |
| Deployment restore drill | No cloud environment | Blocked by external infrastructure |

### Tenant export

Credential → organization → RLS-scoped lists → hash-checked PDFs → zip response.

| Item | Finding | Class |
| --- | --- | --- |
| PostgreSQL export isolation | Archive contains only the caller organization | Verified implemented |
| SQLite export | 501 | Verified implemented |
| Manifest `expires_at` | Written as one hour ahead | Verified implemented |
| Server-side download expiry | Zip is returned immediately and not stored | Not implemented |
| Encrypted short-lived export object | Absent | Not implemented |

## 3. Documentation inconsistencies

| Document | Stale or incomplete statement | Current code |
| --- | --- | --- |
| `PRODUCTION_GAP_REGISTER.md` GAP-023 | “No export route” | `POST /api/v1/export` exists for PostgreSQL |
| GAP-020 | “Keys have no expiry column” | PostgreSQL `api_credentials.expires_at` is enforced |
| GAP-028 | “PostgreSQL is not implemented”; 374 tests | PostgreSQL serving exists; local suite is 462 |
| GAP-001 | “encrypted backups are not configured” | Optional local backup encryption exists; deployment encryption does not |
| `PHASE_17_8_ENCRYPTION_AND_KEY_MANAGEMENT.md` | Encryption designed and not enabled | Still true for volumes and buckets; backup encryption is now optional and locally tested |
| `PRODUCTION_TARGET_ARCHITECTURE.md` | Describes only the SQLite host diagram as current | Opt-in PostgreSQL and object storage now exist, undeployed |
| Roadmap 17.10 before this audit | Named cloud staging | This phase is the audit and preflight; staging remains the next deployment step |
| Export docs | Expiry recorded | Download expiry is not enforced |

## 4. What is ready enough to keep

Lease fencing, PostgreSQL RLS roles, organization-prefixed objects, deletion state machine, tenant export isolation, fail-closed secret loading, log redaction, and disposable recovery tests are real application controls. They are not a deployed cloud service.

## 5. Verdict input

The application is not genuinely ready for a controlled cloud deployment. The default runtime is still the local SQLite demo. Production controls that exist are opt-in, locally tested, and not bound to managed infrastructure. Customer contracts must not be uploaded to a cloud environment.
