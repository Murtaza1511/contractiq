# Phase 17.9 security threat model

19 December 2026.

This document classifies sensitive data from the current code, not from earlier design notes. Production readiness remains **NOT READY**. No regulatory compliance is claimed.

## 1. Inspection findings

The live serving path still defaults to SQLite. PostgreSQL and S3-compatible storage remain opt-in. Encryption at rest for the database volume, host disk, and object store is not enabled by this repository.

Observed storage and secret locations:

| Location | What the code does now |
| --- | --- |
| `.env` | Loaded by `Settings`. Gitignored. File mode on this host was `0644`. Contents were not printed. |
| `docker/staging.env` | Compose API and worker env file. Gitignored. Mode `0644`. |
| `docker/staging.worker.env` | Worker-only provider key file. Gitignored. Mode `0600`. |
| `cutover.env` | Mentioned in Phase 17.0 docs. Not present in this checkout. |
| Process environment | Database URL, S3 credentials, provider key, optional backup key. |
| PostgreSQL | Jobs, results, provider responses, audit events, hashed API credentials. Pool DSN has no `sslmode`. |
| SQLite demo | `serving.sqlite`, `documents.sqlite`, local PDF blobs. Authoritative demo files dated 13 December 2026 were not opened. |
| Object storage | Local files mode `0600`, or S3-compatible PUT with `x-amz-acl: private`. No SSE header unless configured. |
| Backups | Local directories. Manifests default to `encrypted: false`. Optional AES-256-GCM wrap added in this phase. |
| Temporary files | Upload, materialize, and verify files use `mkstemp` and mode `0600`, then delete. |
| Logs | Structured JSON. Worker errors log `error_type` only. This phase added secret redaction. |
| Admin CLI | `create-key` prints a plaintext API key once. Arguments are tenant, label, and ids, not secret values. |
| `pg_dump` | Database password is moved to `PGPASSWORD` and kept off the argument list. |
| CI | Gitleaks and pip-audit. Workflow does not reference repository secrets. |
| Caddy | Loopback HTTPS on 8443 with an internal certificate. Not a public production edge. |

## 2. Data classification

| Data | Confidentiality impact | Encryption requirement | Key ownership | Access boundary | Retention and deletion |
| --- | --- | --- | --- | --- | --- |
| Original contract PDFs | High. Full customer contract | Object-store or volume encryption at rest, plus TLS in transit | Cloud account / KMS for objects; host volume key for local files | Owning organization after authz; API and worker roles | Until tenant deletion and cleanup succeed. Backups keep copies until retention expires |
| Extracted contract values | High. Values and evidence quotes | Database volume encryption | Database service / KMS | Owning organization; operator restore path | Cleared to `[]` on deletion. Remain in backups until expiry |
| Provider request payloads | High. Parsed contract text leaves the service | TLS to the provider. Provider-side controls are contractual | Provider account | Worker process only. API task must not hold the provider key | Not stored as a separate local row. Provider retention is outside this codebase |
| Provider response payloads | High. Model output may quote the contract | Database volume encryption | Database service / KMS | Owning organization | Content replaced with empty string on deletion |
| PostgreSQL records | High. Mix of contracts, hashes, usage, audit | Managed storage encryption or LUKS | Cloud account / KMS | App, worker, and operator roles with RLS | Tenant deletion tombstones documents and clears derived text. Jobs, usage, and audit remain |
| Object storage | High. PDF bytes | SSE-S3 or SSE-KMS, private bucket, TLS-only | Cloud account / KMS | Least-privilege task roles. No public ACL | Delete after ownership is gone. Versioning is a deployment choice |
| Backups | High. Full copies of database and objects | Archive encryption with a key stored off the backup disk | Operator recovery key, separate from runtime secrets | Restore operators | Schedule retention. Live deletion does not rewrite old backups |
| Temporary worker files | High while present | Host disk encryption. Short lifetime and `0600` | Host | Process uid | Deleted after parse or verify |
| Logs and diagnostics | Low if text and secrets are omitted | TLS to the log sink in cloud | Platform | Operators | Host or platform retention. Not rewritten by document deletion |
| API credentials | High. Tenant access | Hash at rest. TLS in transit | Application stores SHA-256 only | Owning organization | Revocation. Plaintext shown once at creation |
| Provider API credentials | High. Shared worker secret | Secret manager at rest. TLS in transit | Operator / secret manager | Worker only | Rotate only with explicit authorization |
| Database credentials | High. Full data access | Secret manager. TLS to PostgreSQL | Operator / secret manager | API, worker, operator as separate roles | Rotate with deployment |
| Audit events | Medium. Actor, action, ids | Database volume encryption | Database service / KMS | Organization-scoped reads; operator | Kept after document deletion. Secrets and contract text are rejected |

## 3. Threats this phase addresses

- Copied backup disk without the backup key
- Secret values in logs, `Settings` repr, or `pg_dump` arguments
- Missing required secrets falling back to empty local defaults
- Cleartext non-loopback database or object-store connections when TLS is required
- Public object GET against the disposable S3-compatible service
- Backup key stored beside the encrypted archive

## 4. Threats that remain open

- FileVault is still unverified and was previously observed off
- No managed PostgreSQL volume encryption
- No provisioned private encrypted bucket
- No AWS KMS, IAM, or bucket-policy enforcement test
- Secrets still live in local files and process environment
- Provider copies of contract text
- Loopback disposable PostgreSQL and S3 still use HTTP or trust auth
- Admin CLI still prints a new API key once to the terminal
- `.env` and `docker/staging.env` were group- or world-readable on this host. Modes were not changed, because those files hold live local secrets and were not authorized for rewrite

## 5. Trust boundaries

The API authenticates tenant keys and must not receive the provider key. The worker may call the provider. Backup recovery keys must not be injected into the API or worker. Object keys are derived from organization id and content hash. Clients do not supply storage keys.
