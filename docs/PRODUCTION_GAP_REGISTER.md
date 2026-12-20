# Production gap register

Phase 17.1 investigation, updated through Phase 17.11. 19 December 2026. Production readiness remains NOT READY.

Phase 17.10 is a consolidated audit. Phase 17.11 prepared AWS staging definitions and fail-closed cloud configuration. Neither phase closed the production blockers below. Finding classes from the audit are recorded in `docs/PHASE_17_10_CONSOLIDATED_READINESS_AUDIT.md`. Staging design is recorded in `docs/PHASE_17_11_AWS_ARCHITECTURE.md`.

Each gap is taken from the current code or from the absence of a required control. Severity is the production risk, not the local-demo risk. "Blocks production" means the service should not hold customer contracts in a cloud multi-tenant deployment until the acceptance criteria are met.

## GAP-001

- Category: Database and storage
- Severity: Critical
- Evidence: Phase 17.5 added `PostgresServingStore`, a connection pool, and `CONTRACTIQ_DATABASE_BACKEND`. Phase 17.6 added disposable PostgreSQL logical backup and restore, backend-aware admin and health, and lease fencing on completion. Phase 17.9 added optional local backup encryption. Phase 17.11 added Terraform for private RDS PostgreSQL and fail-closed staging checks when `CONTRACTIQ_REQUIRE_TLS=true`. The default demo still opens SQLite. Live data was not migrated. No RDS instance was created. Point-in-time recovery is not configured. Managed encrypted backups are not configured.
- Current behaviour: PostgreSQL serving, operator commands, and a disposable dump/restore drill work in isolated tests. The local demo remains a single-host SQLite process.
- Risk: Two cloud hosts still cannot share the live demo file. Live cutover, managed backup, and cloud recovery are unfinished.
- Recommended solution: Keep SQLite as the demo default until a validated live copy, managed PostgreSQL backup, and restore drill exist. Do not migrate live data in place.
- Dependencies: Live migration, managed backup, cloud deployment.
- Acceptance criteria: Two API tasks and two worker tasks share one database; concurrent claims and reservations remain correct in tests; a restore drill recovers that database in the deployment environment.
- Blocks production: Yes

## GAP-002

- Category: Database and storage
- Severity: Critical
- Evidence: Phase 17.7 added a provider-neutral object store. Phase 17.8 added coordinated dump-and-object backup for disposable PostgreSQL and S3-compatible storage. Phase 17.9 can sign an SSE request header and refuses public unsigned GET on disposable Scality. Scality returned `NotImplemented` for SSE. Phase 17.11 defined a private encrypted S3 bucket in Terraform. SQLite still writes `{sha256}.pdf`. No AWS bucket was created. The scheduled PostgreSQL backup still uses the older local blob copy unless a caller uses the coordinated path. The application still signs S3 requests with static keys.
- Current behaviour: Disposable tests restored inventoried objects and detected missing objects. A cloud deployment still has no provisioned private encrypted bucket.
- Risk: Multiple hosts cannot share the SQLite demo directory. Cloud object backup is not yet the scheduled production path.
- Recommended solution: Provision a private encrypted bucket, block public access, give the API and worker least-privilege roles, and make the scheduled backup use the coordinated object inventory. Keep SQLite on local demo files until live migration.
- Dependencies: GAP-001 ownership records; IAM task roles; GAP-003; GAP-015.
- Acceptance criteria: Upload, worker read, backup, and restore succeed against the deployment bucket with no local durable blob directory.
- Blocks production: Yes

## GAP-003

- Category: Data protection
- Severity: Critical
- Evidence: `docs/ENCRYPTION_AT_REST.md` status is unverified. Phase 17.9 added optional AES-256-GCM backup encryption with local restore, wrong-key, missing-key, corruption, and rotation tests. Default manifests still record `encrypted: false` unless encryption is requested. Phase 17.11 defined KMS keys, RDS storage encryption, and bucket default encryption in Terraform. Those keys and encrypted stores were not created. Scality did not implement SSE.
- Current behaviour: Local backups can be encrypted with a key stored outside the archive. Database files, object stores, and default scheduled backups remain unencrypted by the application. FileVault remains unverified.
- Risk: A copied disk, volume, or default backup still exposes contracts, results, and key hashes.
- Recommended solution: Use managed encryption at rest for the database, objects, and backups. Keep keys in a managed key service. Turn on backup encryption in deployment and keep the recovery key off the backup disk.
- Dependencies: Cloud storage choice; key management.
- Acceptance criteria: Database storage, object storage, and backups are encrypted at rest; a restore drill uses the encrypted copies in the deployment environment; key access is limited to the service roles.
- Blocks production: Yes

## GAP-004

- Category: Data protection
- Severity: Critical
- Evidence: `OpenRouterModel.complete` sends system and user messages. `render_user` inserts contract text. `FullDocumentContext` builds that text from parsed pages.
- Current behaviour: The worker sends parsed contract text to OpenRouter with the shared provider key.
- Risk: Confidential contract text leaves the service boundary. Provider retention and training use are not controlled by this codebase.
- Recommended solution: Record the provider data flow, complete contractual and legal review, disclose the transfer to customers, and disable provider training or retention where the contract allows. Keep the payload limited to what extraction needs.
- Dependencies: Legal review; provider account settings.
- Acceptance criteria: A written data-flow record exists; customer terms describe the provider transfer; provider settings match that record. No claim of legal compliance is made by engineering alone.
- Blocks production: Yes

## GAP-005

- Category: Multi-tenancy
- Severity: Critical
- Evidence: SQLite `ServingStore.holds` still sums all reservations. PostgreSQL `try_reserve` locks `platform_budget` and `organization_budgets` and checks both caps. Disposable tests showed one organization at its cap while another organization could still reserve, and concurrent reservations could not both take the last organization capacity.
- Current behaviour: The default demo spend cap is still global. PostgreSQL serving enforces organization caps under the platform cap.
- Risk: Until the live service uses PostgreSQL, one tenant can still consume the demo serving budget.
- Recommended solution: Keep the PostgreSQL organization and platform caps. Cut over only after migration and recovery are validated. Do not change the SQLite demo budget.
- Dependencies: GAP-001 live cutover; tenant identity.
- Acceptance criteria: A tenant at its cap receives `budget_exhausted` while another tenant can still reserve; the global cap still stops all tenants; the live service uses those checks.
- Blocks production: Yes

## GAP-006

- Category: Identity
- Severity: Critical
- Evidence: The default demo still authenticates SQLite `api_keys`. PostgreSQL serving resolves `api_credentials` bound to organizations, rejects revoked or expired keys, and rejects a suspended organization. New PostgreSQL keys receive `LEGACY_SERVICE_SCOPES` only. Human OIDC login is unimplemented. Admin key creation can open PostgreSQL when that backend is configured, and still uses SQLite by default.
- Current behaviour: Machine credentials can be organization-scoped on PostgreSQL. Human membership administration and managed login are not on the serving path.
- Risk: No human account lifecycle, no membership-gated key creation, and no managed login for a cloud service.
- Recommended solution: Keep the Phase 17.3 model. Add managed OIDC for humans. Require an authorised member before creating organization credentials. Do not grant admin scopes to legacy keys.
- Dependencies: GAP-001; managed identity provider.
- Acceptance criteria: Disabling a membership or organisation rejects its credentials; key creation requires an authorised member; tests cover cross-organisation denial on the live API; human login does not use custom passwords.
- Blocks production: Yes

## GAP-007

- Category: Data protection
- Severity: High
- Evidence: Phase 17.8 added a PostgreSQL deletion state machine. Queued jobs can be cancelled. Running or dispatched jobs are waited on without provider retry. Result JSON and provider response content are cleared. Jobs, usage, and audit rows remain. Backup copies are not rewritten. Legal hold is absent. SQLite still refuses deletion while jobs exist.
- Current behaviour: PostgreSQL deletion is recoverable and tenant-scoped. Backups and provider-side copies can still retain contract text.
- Risk: A deletion request does not expire backup copies or provider-held text.
- Recommended solution: Add legal hold, backup expiry after deletion, and a recorded provider data-flow review. Do not claim compliance from the application workflow alone.
- Dependencies: GAP-002; GAP-008; legal hold rules from review.
- Acceptance criteria: After deletion, the owning tenant receives 404, the other tenant's copy remains if it still owns the same bytes, and the object is removed only when unreferenced. Backup expiry is documented and tested.
- Blocks production: Yes

## GAP-008

- Category: Multi-tenancy
- Severity: High
- Evidence: SQLite still stores `{sha256}.pdf` and a global `documents` index. Phase 17.7 PostgreSQL writes disable cross-organization deduplication and store `org/{organization_id}/sha256/{sha256}`. Reads resolve the key from ownership metadata.
- Current behaviour: PostgreSQL object reads fail without a matching ownership row. SQLite demo bytes remain shared across tenants.
- Risk: The live demo still cannot treat a blob as belonging to one tenant. Cloud isolation depends on the PostgreSQL object path remaining in force.
- Recommended solution: Keep content hashing for integrity. Keep organization-prefixed keys. Do not re-enable cross-organization deduplication without tenant-scoped data keys. Migrate demo blobs only after a validated copy.
- Dependencies: GAP-002; GAP-007.
- Acceptance criteria: An object read without a matching ownership row fails even if the hash is known. Tests cover two tenants uploading the same PDF. Live demo migration uses organization prefixes.
- Blocks production: Yes

## GAP-009

- Category: Multi-tenancy
- Severity: High
- Evidence: PostgreSQL serving sets transaction-local organization context and uses RLS. Missing context returns no tenant rows. The worker checks ownership before reading a blob. Operator reconcile uses the operator role and ownership checks. The default demo still uses SQLite tenant filters.
- Current behaviour: RLS is in the optional PostgreSQL serving path. The live demo remains SQLite.
- Risk: A missed predicate can still cross tenants on the SQLite demo. Cloud serving is not deployed.
- Recommended solution: Keep application predicates and RLS. Cut over only after migration, backup, and operational validation.
- Dependencies: GAP-001; GAP-006.
- Acceptance criteria: A query that omits organization context returns no foreign rows on the live serving role. Worker role can process jobs without reading other tenants' result payloads except as required to execute the claimed job.
- Blocks production: Yes

## GAP-010

- Category: Job reliability
- Severity: High
- Evidence: Worker-owned transitions now require the current unexpired `lease_owner` on SQLite and PostgreSQL, including dispatch, response storage, completion, failure, reserve, and commit. Disposable tests show a stale worker cannot mutate a job after expiry and reclaim, and the current owner can complete.
- Current behaviour: Lease fencing is in the store. Multiple cloud workers are not deployed.
- Risk: A future multi-worker deployment still depends on this fencing remaining in force, and on recovery remaining the only path after lease expiry.
- Recommended solution: Keep the lease checks. Do not add a second queue until this fencing stays covered by tests.
- Dependencies: GAP-001 if multiple workers are deployed.
- Acceptance criteria: A test with two workers and an expired lease shows only the current owner can dispatch and complete. That test now exists for disposable PostgreSQL. Cloud deployment is still absent.
- Blocks production: No for the fencing control itself. Yes until GAP-001 deploys more than one worker against a shared database.

## GAP-011

- Category: API security
- Severity: High
- Evidence: No rate-limit middleware in `create_app`. Quotas are the only abuse controls.
- Current behaviour: A valid key can send requests as fast as the process accepts them, until quotas or disk checks fail.
- Risk: Upload and job floods exhaust disk, database writes, and worker time.
- Recommended solution: Per-credential and per-organisation rate limits at ingress and in the API. Keep existing quotas.
- Dependencies: GAP-006 for organisation identity; ingress choice.
- Acceptance criteria: Excess requests receive 429. Limits are tested. Health checks are not blocked by tenant limits.
- Blocks production: Yes

## GAP-012

- Category: Infrastructure
- Severity: High
- Evidence: Phase 17.1 found no `.github` workflows. Phase 17.2 added `.github/workflows/ci.yml` and local gate scripts. GitHub branch protection is still unset.
- Current behaviour: Workflow files exist locally and are uncommitted. GitHub has no required checks until the workflow is committed and branch protection is enabled.
- Risk: A release can still ship without the isolation, budget, or recovery tests until the remote gate is enforced.
- Recommended solution: Commit the CI workflow, require its checks on `main`, and keep the existing pytest suite unchanged.
- Dependencies: Manual GitHub branch protection after the workflow is on the default branch.
- Acceptance criteria: A failing isolation or budget test blocks merge. The suite count is recorded.
- Blocks production: Yes

## GAP-013

- Category: Infrastructure
- Severity: High
- Evidence: `docker/Caddyfile` uses `tls internal` and host `contractiq.localhost`. Compose binds `127.0.0.1:8080` and `127.0.0.1:8443`. Phase 17.11 defined an ALB HTTPS listener in Terraform. No certificate or load balancer was created.
- Current behaviour: TLS exists only for local staging on loopback.
- Risk: A cloud deployment copied from this Compose file would have no public certificate and no managed ingress.
- Recommended solution: Terminate public HTTPS on managed ingress with a real certificate. Keep the API unpublished.
- Dependencies: Cloud account and DNS, which this phase does not create.
- Acceptance criteria: External clients reach only HTTPS ingress. The API task has no public address.
- Blocks production: Yes

## GAP-014

- Category: Infrastructure
- Severity: High
- Evidence: Worker secret is read from `docker/staging.worker.env`. Settings load `.env`. Phase 17.9 added fail-closed loading, log redaction, and `pg_dump` password handling. Phase 17.11 defined Secrets Manager secret shells and ECS secret references. `.env` and `docker/staging.env` were mode `0644` on this host and were not rewritten. No secret manager client exists in the application. No secret was created in AWS.
- Current behaviour: Secrets are files or process environment on the host. Missing required secrets fail closed. Logs redact credential patterns.
- Risk: File copies, backups of the host, and overly broad file modes leak the provider key.
- Recommended solution: Inject secrets at task start from a secret manager. Do not bake them into images or task definitions in plaintext.
- Dependencies: Cloud deployment.
- Acceptance criteria: Task definition contains secret references, not secret values. API task still has no provider key.
- Blocks production: Yes

## GAP-015

- Category: Monitoring and recovery
- Severity: High
- Evidence: Phase 17.8 added `backup_postgres_objects` and `restore_postgres_objects` with dump hashes, object hashes, and missing-object reports. Phase 17.9 can wrap that archive with AES-256-GCM and restore it with a key stored outside the backup. Phase 17.11 defined a versioned encrypted backups bucket and requires `CONTRACTIQ_BACKUP_ENCRYPT=true` when TLS is required. The backup does not pause writers and records `consistent_recovery_point: false`. Off-host copy and PITR are still absent in a live environment. The scheduled backup command still uses the older PostgreSQL blob copy.
- Current behaviour: A disposable coordinated restore recovered inventoried objects, including one encrypted local archive. Concurrent uploads or deletions during backup are reported, not frozen.
- Risk: Host loss can lose both the live volume and the backup if they share the disk.
- Recommended solution: Copy database backups and objects to a separate account or bucket with retention and encryption. Rehearse restore. Configure and test PITR before claiming it.
- Dependencies: GAP-001; GAP-002; GAP-003.
- Acceptance criteria: A restore into a clean environment recovers documents, jobs, and reservations. RPO and RTO are measured in the drill.
- Blocks production: Yes

## GAP-016

- Category: API security
- Severity: Medium
- Evidence: `DocumentRepository._add_pdf` checks `data.startswith(b"%PDF-")`. Upload code does not inspect `UploadFile.content_type`.
- Current behaviour: Any body with a PDF prefix and a safe `.pdf` name can be stored, subject to size limits. Parsing happens later in the worker.
- Risk: Malformed or hostile PDFs reach the parser. A non-PDF content type is not rejected at the edge.
- Recommended solution: Keep the magic-byte check. Reject unexpected content types. Keep parser resource limits. Consider a parser timeout.
- Dependencies: None.
- Acceptance criteria: A non-PDF content type and a body without the PDF prefix are rejected. Parser crash fails the job without taking down the worker loop.
- Blocks production: No, if parser limits and job failure already contain the blast radius. Still required before a public beta.

## GAP-017

- Category: Job reliability
- Severity: Medium
- Evidence: `create_extraction` always calls `create_job`, which inserts a new UUID. No idempotency header is read.
- Current behaviour: A client retry creates another extraction job and another provider call.
- Risk: Duplicate spend and duplicate results after network retries.
- Recommended solution: Accept an idempotency key scoped to tenant and document, and return the original job on replay.
- Dependencies: GAP-001.
- Acceptance criteria: Two identical POSTs with the same key create one job.
- Blocks production: No for a controlled beta with documented client behaviour. Yes before public production.

## GAP-018

- Category: Job reliability
- Severity: Medium
- Evidence: `fail_job` updates job status only. `_hold_or_release_open_reservations` runs from `mark_outcome_unknown` and dispatched recovery, not from `fail_job`.
- Current behaviour: An unexpected failure before dispatch can mark the job failed while a reservation stays `reserved`.
- Risk: Held budget is not released until an operator intervenes. Recovery releases it only if a lease later expires.
- Recommended solution: On terminal failure before dispatch, release open undispatched reservations in the same transaction.
- Dependencies: None.
- Acceptance criteria: A forced failure after reserve and before dispatch leaves no `reserved` hold.
- Blocks production: Yes, because stuck holds can exhaust the global cap.

## GAP-019

- Category: Job reliability
- Severity: Medium
- Evidence: Worker SIGTERM handler sets `stop` and logs. It does not cancel `complete()`. Compose `stop_grace_period` is 190s. Phase 16 notes record that SIGTERM does not abort an in-flight read.
- Current behaviour: Shutdown waits for the current call or the grace period.
- Risk: Forced kill during a provider call leaves `outcome_unknown`, which is safe for spend and incomplete for the customer.
- Recommended solution: Keep the uncertain-outcome rule. On shutdown, stop claiming new jobs, wait up to the lease, and rely on recovery if the process is killed.
- Dependencies: GAP-010.
- Acceptance criteria: A shutdown test shows no new claim after SIGTERM, and a killed dispatched job becomes `outcome_unknown` rather than a second provider call.
- Blocks production: No if recovery is monitored. Yes if operators retry uncertain jobs automatically.

## GAP-020

- Category: Identity
- Severity: Medium
- Evidence: SQLite `authenticate` returns `revoked` when `revoked_at` is set, and `unauthorized` otherwise. PostgreSQL credentials have `expires_at` and reject expired keys. Revoked PostgreSQL keys still return a distinct `revoked` error.
- Current behaviour: Revocation is immediate. Stolen keys work until revoked or, on PostgreSQL, until expiry. Revocation status is visible to the caller.
- Risk: A leaked key remains valid indefinitely. The distinct error confirms that a key id once existed if the attacker has the plaintext.
- Recommended solution: Add key expiry, last-used time, and rotation. Return one unauthorized response for unknown and revoked keys.
- Dependencies: GAP-006.
- Acceptance criteria: Expired and revoked keys fail. Rotation can overlap two active keys for one organisation.
- Blocks production: No for a private beta with manual revocation. Yes before public production.

## GAP-021

- Category: Administration
- Severity: High
- Evidence: `admin.py` opens the serving database from settings and can create a key for any tenant, recover all leases, or reconcile any job id.
- Current behaviour: Local filesystem access is the admin control.
- Risk: In a shared cloud environment, a copied CLI credential or a broad task role becomes a full tenant bypass.
- Recommended solution: Keep break-glass operator access off the public API. Require strong operator authentication, audit logs, and tenant-scoped support actions. Do not expose reconcile on the customer API.
- Dependencies: GAP-006; GAP-014.
- Acceptance criteria: Customer credentials cannot call admin actions. Every admin action records actor, tenant, and job id without contract text.
- Blocks production: Yes

## GAP-022

- Category: Data protection
- Severity: High
- Evidence: `provider_responses.content` stores the model body. `job_results.fields_json` stores values and evidence quotes. No retention or purge job exists.
- Current behaviour: Restricted derived text remains in the serving database indefinitely.
- Risk: Database copies, backups, and operator access retain contract content after the customer no longer expects it.
- Recommended solution: Classify these columns as restricted, encrypt the database, limit operator reads, and include them in deletion and retention.
- Dependencies: GAP-003; GAP-007.
- Acceptance criteria: Deletion removes result and response content. Backups expire. Logs still omit quote text.
- Blocks production: Yes

## GAP-023

- Category: Data protection
- Severity: Medium
- Evidence: Phase 17.8 added `POST /api/v1/export` for PostgreSQL. The zip contains only the caller organization. SQLite export returns 501. The manifest records `expires_at` one hour ahead, but the response is returned immediately and is not stored as a short-lived object.
- Current behaviour: A PostgreSQL tenant can download an immediate archive. Server-side download expiry is not enforced.
- Risk: An exported zip remains usable after the recorded expiry. SQLite tenants still have no export package.
- Recommended solution: Keep tenant isolation. Store export artifacts as short-lived encrypted objects if offboarding requires expiry.
- Dependencies: GAP-006; GAP-007.
- Acceptance criteria: Export contains only the calling tenant's records. If a stored download is offered, it expires.
- Blocks production: No for a private beta. Yes before general availability if contracts require export.

## GAP-024

- Category: AI safety
- Severity: Medium
- Evidence: `validation/evidence.py` sets semantic support to `not_evaluated`. `schema/models.py` rejects any other semantic value. Phase 16.0 recommended against production semantic support.
- Current behaviour: Quote existence and lexical support are checked. Semantic support is not evaluated.
- Risk: A quote can exist in the document and still fail to support the extracted value. Callers may over-trust the result.
- Recommended solution: Keep `semantic_support` as `not_evaluated`. Document that limit in the API contract. Do not add a model judge in the hosting migration.
- Dependencies: None.
- Acceptance criteria: Production results still return `not_evaluated`. Docs and client guidance say so.
- Blocks production: No, provided the limitation stays explicit.

## GAP-025

- Category: AI safety
- Severity: Medium
- Evidence: `PRIMARY_MODEL_ID` and `COMPARISON_MODEL_ID` are aliases ending in `-latest`. Results store `actual_model`.
- Current behaviour: The requested alias can route to a provider model that changes over time. The observed route is stored after the call.
- Risk: Extraction behaviour can change without a prompt or schema change.
- Recommended solution: For production, pin an approved model id after evaluation. Keep storing the actual model. Do not change the frozen research aliases in historical results.
- Dependencies: A separate model-selection decision. This phase does not select a production model.
- Acceptance criteria: Serving refuses an unapproved model. Each result records requested and actual ids.
- Blocks production: Yes for a paid service that promises stable extraction behaviour.

## GAP-026

- Category: Monitoring
- Severity: Medium
- Evidence: Compose worker healthcheck reads `worker.json` and runs `os.kill(pid, 0)`. `ops/health.py` separately checks heartbeat age.
- Current behaviour: Container health can stay healthy while the worker heartbeat is stale, if the pid still exists.
- Risk: Orchestration will not replace a stuck worker.
- Recommended solution: Make the worker healthcheck use the same heartbeat freshness rule as the health command.
- Dependencies: None for local Compose. Cloud task health needs the same rule.
- Acceptance criteria: A live pid with a stale heartbeat fails the healthcheck.
- Blocks production: Yes

## GAP-027

- Category: Monitoring
- Severity: Medium
- Evidence: Health alerts append to `serving/health-alerts.jsonl`. The LaunchAgent template is not a cloud notifier. Public health returns only status. Phase 17.10 found that `diagnose_postgres` pings the database and then fills job fields with `_empty_jobs()`, so queue, budget, and `outcome_unknown` alerts are not measured on the PostgreSQL operator path. Phase 17.11 defined CloudWatch alarms and an SNS topic. No alarm was created, and the topic has no subscription. Cleanup failure is not a health alert.
- Current behaviour: SQLite diagnostics cover queue and job alerts. PostgreSQL diagnostics cover connectivity, disk, backup freshness, and worker heartbeat, not queue depth. Alerts stay on the local disk unless an operator reads them.
- Risk: Queue stalls, backup failure, and uncertain jobs can go unnoticed.
- Recommended solution: Emit metrics and alarms to the cloud monitor. Keep public health minimal. Page on worker unresponsive, backup failure, and `outcome_unknown` growth.
- Dependencies: Cloud deployment.
- Acceptance criteria: A stopped worker and a failed backup produce an alarm outside the task filesystem.
- Blocks production: Yes

## GAP-028

- Category: Testing
- Severity: High
- Evidence: The local suite on 19 December 2026 was 462 passed. PostgreSQL and S3-compatible tests exist and skip when Docker is unavailable. Hosted CI deselects seven CUAD tests when the gitignored corpus is absent. No load-test files were found. No live SQLite-to-PostgreSQL migration test exists. The CI workflow is still uncommitted.
- Current behaviour: Functional tests pass locally. Cloud migration, load, and enforced remote CI are unfinished.
- Risk: Concurrency, migration, and restore failures appear only in production.
- Recommended solution: Add migration, multi-worker, tenant-budget, and restore tests before cutover. Add a small load test for upload and queueing.
- Dependencies: Implementation of the target store.
- Acceptance criteria: Those tests run in CI and fail the release gate.
- Blocks production: Yes

## GAP-029

- Category: Database and storage
- Severity: Medium
- Evidence: `_SCHEMA` uses `CREATE TABLE IF NOT EXISTS`. `_migrate` adds two columns if missing. There is no schema version table.
- Current behaviour: Process start mutates schema in place.
- Risk: Two versions of the app can race migrations. Rollback is undefined.
- Recommended solution: Versioned migrations applied as a release step, not as a side effect of API start.
- Dependencies: GAP-001.
- Acceptance criteria: Migration is repeatable, recorded, and tested on a copy of production-shaped data.
- Blocks production: Yes

## GAP-030

- Category: Database and storage
- Severity: Medium
- Evidence: SQLite `accept_upload` still writes the blob through `DocumentRepository`, then inserts `owned_documents`. PostgreSQL object upload now records `object_cleanup` before putting staging and final keys, then drains that outbox.
- Current behaviour: SQLite can still leave an unowned local blob until GC. PostgreSQL compensation and drain tests removed uncommitted objects after database failure, upload interruption, and a simulated crash.
- Risk: SQLite storage growth and incomplete deletion. PostgreSQL orphans remain possible if cleanup drain never runs.
- Recommended solution: Keep the PostgreSQL cleanup outbox and drain it from the worker. Retire the SQLite two-file write with GAP-001. GC unowned SQLite blobs after the grace period until then.
- Dependencies: GAP-002.
- Acceptance criteria: A failed ownership insert leaves no permanently billed orphan after GC or drain.
- Blocks production: No

## GAP-031

- Category: Infrastructure
- Severity: Medium
- Evidence: `Dockerfile` pins the base image and hashed requirements. No scan step is defined in the repository.
- Current behaviour: Image build is local. Vulnerability status is not gated.
- Risk: A known vulnerable dependency or base layer can ship.
- Recommended solution: Scan the lockfile and the built image in CI. Rebuild on base-image updates.
- Dependencies: GAP-012.
- Acceptance criteria: Critical image findings block release unless an accepted exception is recorded.
- Blocks production: Yes

## GAP-032

- Category: Network
- Severity: Medium
- Evidence: Compose places the API on `proxy` only and the worker on `egress`. Phase 17.11 defined private subnets and security groups in Terraform. No VPC was created. Worker egress in the definition is still broad so the task can reach the provider through NAT.
- Current behaviour: Local network split is implemented for Compose.
- Risk: A cloud copy that puts database, API, and worker on a public network exposes the store and the provider key path.
- Recommended solution: Private database, API reachable only from ingress, worker egress limited to the provider and required AWS APIs.
- Dependencies: GAP-013; GAP-014.
- Acceptance criteria: Database port is not public. API task cannot open the provider URL. Worker has no inbound public port.
- Blocks production: Yes

## GAP-033

- Category: Financial safety
- Severity: Medium
- Evidence: Result payload includes `estimated_usd`, `provider_usd`, and `debited_usd`. There is no usage endpoint. `holds()` is global.
- Current behaviour: Operators can inspect the database. Tenants see cost on a completed result only.
- Risk: A tenant cannot see remaining budget, and an operator cannot bill or cap by tenant from the API.
- Recommended solution: Tenant usage report: reserved, debited, and remaining cap. No other tenant's figures.
- Dependencies: GAP-005.
- Acceptance criteria: Usage totals match the ledger for that tenant only.
- Blocks production: No for a private beta with operator reporting. Yes before paid multi-tenant use.

## GAP-034

- Category: Operations
- Severity: Low
- Evidence: `DocumentRepository` constructor does not set WAL or `foreign_keys`. Serving store does.
- Current behaviour: The document index uses SQLite defaults and a process lock.
- Risk: Less relevant after the move to PostgreSQL. Until then, concurrent readers depend on the process lock.
- Recommended solution: Retire this store with GAP-001. Do not invest in SQLite tuning as the production path.
- Dependencies: GAP-001.
- Acceptance criteria: Production document metadata lives in PostgreSQL with the serving schema.
- Blocks production: Yes, as part of GAP-001.

## GAP-035

- Category: Legal review
- Severity: High
- Evidence: The product stores contracts, sends text to a provider, and has no retention, deletion, subprocessors list, or region control in code.
- Current behaviour: Engineering controls are local and incomplete. No legal review is recorded in this repository for cloud hosting.
- Risk: Hosting customer contracts without reviewed terms, subprocessors, and retention rules.
- Recommended solution: Legal and contractual review of provider terms, customer terms, retention, deletion, breach notice, and data region. Engineering must not claim compliance.
- Dependencies: GAP-004; GAP-007.
- Acceptance criteria: Review is recorded by the responsible owner before customer contracts are uploaded to the cloud service.
- Blocks production: Yes
