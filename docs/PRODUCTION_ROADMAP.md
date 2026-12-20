# Production roadmap

Phase 17.1 investigation, updated through Phase 17.11. 19 December 2026.

This order follows dependencies and risk. Research prompts, schemas, evaluation, and historical results stay frozen unless a later phase explicitly reopens them. Production readiness remains NOT READY.

## Retain, adapt, or replace

| Module | Decision | Reason |
| --- | --- | --- |
| `extraction/pipeline.py`, `assemble.py`, `prompt.py`, `response_schema.py` | Retain | Serving behaviour and frozen versions live here |
| `validation/evidence.py`, `extraction/support.py` | Retain | Existence and lexical checks; semantic support stays `not_evaluated` |
| `parsing/pypdfium_parser.py` | Retain | Pinned parser |
| `extraction/openrouter.py` | Adapt | Keep payload and redaction; production model pin is a later decision |
| `api/executor.py`, `api/budget_ledger.py`, `extraction/budget.py` | Adapt | Keep reservation and uncertain-outcome rules; add tenant caps and lease fencing |
| `api/store.py` | Replace storage, keep rules | SQLite implementation cannot be the cloud store; job and budget semantics should survive |
| `ingestion/store.py` | Adapt | Keep hash, PDF check, and path safety; replace local durable blobs |
| `api/keys.py`, `api/dependencies.py` | Adapt | Keep hashed credentials; bind them to organisations and memberships |
| `api/admin.py` | Adapt | Keep reconcile-without-model-call; add operator auth and audit |
| `ops/backup.py`, `ops/schedule.py` | Replace mechanism, keep checks | Hash verification and restore-into-empty remain useful ideas |
| `ops/health.py` | Adapt | Keep alert meaning; move signals to cloud monitoring |
| `Dockerfile` | Adapt | Keep non-root, pinned base, hashed lockfile; add scan and secret injection |
| `compose.yaml`, `docker/Caddyfile` | Retain for local staging only | Not the cloud topology |
| Research scripts, gold, evaluation, experiment databases | Retain unchanged | Not part of serving |

## Phase sequence

### 17.2 Release gate and safety tests

Depends on: nothing.

- Add CI that runs the existing pytest suite.
- Add secret scanning and dependency scanning.
- Do not weaken current tests.
- Record the suite count on each change.

Phase 17.2 added the workflow and local gate scripts. GitHub branch protection is still a manual repository setting. Hosted CI cannot load the gitignored CUAD corpus, so the full local suite remains required before release. See `docs/PHASE_17_2_CI_SECURITY_FOUNDATION.md`.

Exit: a failing isolation or budget test blocks merge.

### 17.3 Identity minimum

Depends on: 17.2.

- Organisation, user, membership, role, API credential.
- Disable organisation or membership and reject its credentials.
- Keep customer admin actions off the public API.

Phase 17.3 added the isolated identity and authorization foundation and the migration strategy. The live demo still authenticates tenant API keys. Serving integration waits for PostgreSQL. See `docs/PHASE_17_3_IDENTITY_ARCHITECTURE.md`.

Exit: cross-organisation tests fail closed.

### 17.4 PostgreSQL serving store

Depends on: 17.3.

- Versioned migrations.
- Port current tables.
- Add foreign keys from jobs to ownership.
- Add organisation id where missing.
- Enable RLS as a backstop.
- Keep research SQLite files separate.

Phase 17.4 added the PostgreSQL schema, RLS design, and a read-only migration planner. Disposable Docker tests applied the schema. See `docs/PHASE_17_4_POSTGRESQL_ARCHITECTURE.md`.

Exit: current API tests pass against PostgreSQL. Migration is repeatable.

### 17.5 PostgreSQL serving integration

Depends on: 17.4.

- Explicit SQLite or PostgreSQL backend. SQLite remains the default.
- Persistence boundary with transaction-local organization context and pool-safe connections.
- API authentication, documents, jobs, results, and organization budgets on PostgreSQL.
- Worker claim, ownership check, and lease-owner dispatch fencing.
- Isolated disposable-database tests. No live migration.

Phase 17.5 wired PostgreSQL into the API and worker behind `CONTRACTIQ_DATABASE_BACKEND`. The SQLite demo remains the default. Human OIDC login, live migration, and cloud deployment were not started. See `docs/PHASE_17_5_POSTGRES_SERVING_INTEGRATION.md`.

Exit: isolated PostgreSQL serving tests pass. The SQLite demo still authenticates and isolates tenants.

### 17.6 Worker lifecycle fencing and PostgreSQL operational tooling

Depends on: 17.5.

- Fence every worker-owned state transition on lease owner.
- Keep uncertain provider outcomes. Do not retry after dispatch.
- Make admin, backup, restore, reconcile, and health backend-aware.
- Add disposable PostgreSQL backup and restore.
- Keep SQLite as the default demo backend.

Phase 17.6 fenced completion and the other worker-owned writes, made operator commands select the configured backend, and validated disposable PostgreSQL dump and restore. Blobs remain local. PITR and backup encryption were not enabled. Live SQLite data was not migrated. See `docs/PHASE_17_6_WORKER_FENCING.md`, `docs/PHASE_17_6_OPERATIONAL_TOOLING.md`, and `docs/PHASE_17_6_BACKUP_RESTORE_EVIDENCE.md`.

Exit: a stale worker cannot complete or settle another worker's job. PostgreSQL operator commands do not open the SQLite demo. A disposable restore recovers a PostgreSQL job.

### 17.7 Object storage

Depends on: 17.5.

- Private encrypted bucket.
- Ownership check before every read.
- Hash verification after write.
- Upload intent so failed ownership does not leak permanent orphans.
- Tenant deletion rules for objects.

Phase 17.7 added a provider-neutral object store, organization-prefixed keys, staging upload with hash verification, a cleanup outbox, worker download to a temporary file, and tenant-scoped deletion. SQLite remains on local `DocumentRepository` files. PostgreSQL can use local object files or an explicit S3-compatible backend. Disposable tests used Scality S3 Server. No AWS bucket was created. Encryption, object backup, and live migration were not done. See `docs/PHASE_17_7_OBJECT_STORAGE_ARCHITECTURE.md`, `docs/PHASE_17_7_DOCUMENT_LIFECYCLE.md`, `docs/PHASE_17_7_STORAGE_SECURITY_TESTS.md`, and `docs/PHASE_17_7_BACKUP_CONSISTENCY.md`.

Exit: upload, worker parse, and deletion tests pass with no durable local blob directory. The application path exists. The deployment bucket, encryption, and object backup do not.

### 17.8 Data lifecycle, privacy, and backup recovery

Depends on: 17.7.

- Inventory customer data separately from CUAD research artifacts.
- Recoverable tenant deletion, including derived extraction data.
- Cleanup leases, retries, orphan reconciliation, and missing-object detection.
- Coordinated PostgreSQL and object backup.
- Tenant export isolation.
- Encryption design without claiming it is enabled.

Phase 17.8 implemented the PostgreSQL deletion state machine, cleanup leases, disposable coordinated backup and restore, and tenant export. Encryption remains designed and unverified. Extraction idempotency and live migration remain open from the earlier roadmap. See `docs/PHASE_17_8_DATA_LIFECYCLE.md`, `docs/PHASE_17_8_DELETION_WORKFLOW.md`, `docs/PHASE_17_8_OBJECT_RECOVERY.md`, `docs/PHASE_17_8_ENCRYPTION_AND_KEY_MANAGEMENT.md`, and `docs/PHASE_17_8_TENANT_EXPORT.md`.

Exit: deletion, cleanup, backup, and export tests pass on disposable infrastructure. Encryption, legal hold, backup expiry, and live migration are unfinished.

### 17.8a Remaining tenant controls

Depends on: 17.5.

- Idempotency key for extraction create.
- Live migration only after a validated copy.

Exit: duplicate client POST creates one job. Live migration happens only after a validated copy.

### 17.9 Data protection controls

Depends on: 17.7 and legal review start.

- Encryption at rest for database, objects, and backups.
- Deletion, retention, and export.
- Provider data-flow record.
- Confirm logs still omit contract text.

Phase 17.9 classified sensitive data, added secret redaction and fail-closed loading, optional TLS requirements, optional S3 SSE request headers, and locally validated AES-256-GCM backup encryption. Database-volume encryption, bucket default encryption, AWS KMS, and secret-manager injection remain unimplemented. Deletion and export were completed in 17.8. Legal review and the provider data-flow record remain open. See `docs/PHASE_17_9_SECURITY_THREAT_MODEL.md`, `docs/PHASE_17_9_ENCRYPTION_IMPLEMENTATION.md`, `docs/PHASE_17_9_KEY_MANAGEMENT.md`, `docs/PHASE_17_9_SECRETS_SECURITY.md`, and `docs/PHASE_17_9_SECURITY_TEST_EVIDENCE.md`.

Exit: deletion and export tests pass. Legal owner has the provider and retention review. Engineering does not declare compliance.

### 17.10 Consolidated production readiness audit and deployment preflight

Depends on: 17.1 through 17.9.

Phase 17.10 inspected the current code and traced upload, extraction, deletion, recovery, and export. The application is **NOT READY** for controlled cloud staging. Default serving is still SQLite. TLS, object SSE, and backup encryption remain optional. Secret files `.env` and `docker/staging.env` were mode `0644`. `diagnose_postgres` does not measure queue depth. The scheduled PostgreSQL backup still copies local blobs. CI is uncommitted. See `docs/PHASE_17_10_CONSOLIDATED_READINESS_AUDIT.md`, `docs/PHASE_17_10_DEPLOYMENT_PREFLIGHT.md`, `docs/PHASE_17_10_SECURITY_ACCEPTANCE_CRITERIA.md`, and `docs/PHASE_17_10_OPERATIONAL_READINESS.md`.

Exit: the audit records verified, insufficient, designed, missing, and externally blocked controls. It does not declare readiness.

### 17.11 Cloud staging

Depends on: 17.10, and GAP-013, GAP-014, GAP-032.

- Private network, HTTPS ingress, secret injection.
- API tasks without provider key.
- Worker tasks with provider egress only.
- Healthchecks use heartbeat freshness.
- Alarms leave the task filesystem.
- Mandatory TLS, bucket encryption, and encrypted off-host backups.
- Scheduled backup uses the coordinated object inventory.

Phase 17.11 prepared the AWS staging foundation only. It added modular Terraform under `infrastructure/terraform/`, fail-closed cloud configuration when `CONTRACTIQ_REQUIRE_TLS=true`, and the Phase 17.11 architecture, cost, security, and runbook documents. Local demo defaults were not changed. No AWS resource was created. The restore drill, live alarms, and coordinated scheduled backup remain unfinished. See `docs/PHASE_17_11_AWS_ARCHITECTURE.md`, `docs/PHASE_17_11_INFRASTRUCTURE_DESIGN.md`, `docs/PHASE_17_11_COST_ESTIMATE.md`, `docs/PHASE_17_11_DEPLOYMENT_RUNBOOK.md`, and `docs/PHASE_17_11_SECURITY_CONFIGURATION.md`.

Exit: staging restore drill meets the agreed RPO and RTO. No customer contracts yet if legal review is unfinished. This exit is not met.

### 17.12 Private beta

Depends on: 17.11, tenant budgets, deletion, and accepted RPO/RTO.

- Small number of organisations.
- Manual operator reconcile remains available and audited.
- Model pin decision if the beta promises stable extraction.
- Load test at beta volume.

Exit: isolation, budget, backup, and alarm drills succeed on staging-shaped production.

### 17.13 Initial production

Depends on: 17.12 and completed legal review.

- Multi-AZ database.
- Rehearsed failover and restore.
- On-call alarm path.
- Documented subprocessors and retention.

Exit: production checklist signed by the owner. This roadmap does not itself declare readiness.

## Dependency notes

- Do not put customer contracts in cloud storage before encryption, tenant isolation, and deletion exist.
- Do not add SQS before lease fencing and idempotent job completion exist.
- Do not build enterprise SSO before the minimum organisation model works.
- Do not change prompt, schema, parser, or evaluator to make hosting easier.
- Do not rescore the sealed test set as part of this migration.

## Indicative infrastructure cost

Prices below are us-east-1 on-demand list figures gathered on 19 December 2026. They are not a quote. Data transfer, support, tax, and model spend are extra. Confirm in the AWS Pricing Calculator before any purchase.

Published unit prices used:

| Item | List price used |
| --- | --- |
| Fargate Linux x86 | $0.04048 per vCPU-hour and $0.004445 per GB-hour |
| RDS PostgreSQL `db.t4g.micro` Single-AZ | $0.016 per hour, about $11.68 for 730 hours |
| RDS PostgreSQL `db.t4g.micro` Multi-AZ | $0.032 per hour, about $23.36 for 730 hours |
| RDS gp3 storage | $0.115 per GB-month Single-AZ on the price-list family; confirm the PostgreSQL row before budgeting |
| ALB | $0.0225 per hour, about $16.43 for 730 hours, plus $0.008 per LCU-hour |
| S3 Standard | $0.023 per GB-month for the first 50 TB |
| SQS standard | $0.40 per million requests after 1 million free |
| Secrets Manager | $0.40 per secret-month |
| NAT gateway | VPC pricing example $0.045 per hour and $0.045 per GB processed |

Fargate monthly estimate uses 730 hours. A 0.5 vCPU / 1 GB task is about $18.02. A 1 vCPU / 2 GB task is about $36.04.

### Development and staging

Assumptions: one API task at 0.5 vCPU / 1 GB, one worker task of the same size, Single-AZ `db.t4g.micro`, 20 GB gp3, one ALB with little traffic, a few GB of S3, three secrets, no SQS required, one NAT gateway if the worker is private.

Phase 17.11 itemized a minimum staging stack at about **$127** per month, including public IPv4, one NAT, ALB, two small Fargate tasks, Single-AZ `db.t4g.micro`, KMS, secrets, and low CloudWatch volume. The earlier **$70 to $120** range omitted public IPv4. See `docs/PHASE_17_11_COST_ESTIMATE.md`. Staging can drop the ALB and NAT if access is private and temporary, which lowers cost and also lowers realism.

### Small private beta

Assumptions: two API tasks at 0.5 vCPU / 1 GB, one or two worker tasks, Multi-AZ `db.t4g.micro` or the next size if memory requires it, 20 to 50 GB storage, one ALB, one NAT gateway, encrypted backups inside the free backup allowance where possible, CloudWatch logs at low volume.

Phase 17.11 itemized a small-beta shape at about **$235** per month before model spend, with two API tasks, two worker tasks, Multi-AZ `db.t4g.micro`, and two NAT gateways. The earlier **$150 to $300** range still covers that band. Multi-AZ doubles the database instance charge. `db.t4g.micro` has 1 GiB memory and may be too small.

### Initial production

Assumptions: two API tasks at 1 vCPU / 2 GB, two worker tasks at 1 vCPU / 2 GB, Multi-AZ database larger than micro, ALB, NAT, backups, secrets, logs, and object storage for customer PDFs.

Fargate alone for four 1 vCPU / 2 GB tasks is about $144. Database, Multi-AZ storage, ALB, NAT, and logs sit on top. A planning range of **a few hundred dollars per month** of infrastructure is reasonable, and model spend can exceed that as volume grows. This is an order-of-magnitude range, not a bill.

Cost controls that matter more than instance choice:

- Keep API and worker small until CPU or memory is measured.
- Avoid one NAT gateway per AZ until availability requires it.
- Use an S3 VPC endpoint.
- Keep tenant and global budget caps.
- Do not run idle staging stacks at production size.

## Recovery targets to agree before beta

These are proposals, not measured results:

- Staging RPO 24 hours, RTO 1 business day
- Private beta RPO 1 hour, RTO 4 hours
- Initial production RPO 15 minutes, RTO 1 hour

The owner must accept or replace these numbers. Shorter RPO and RTO require PITR, Multi-AZ, and restore drills, which raise database and operating cost.
