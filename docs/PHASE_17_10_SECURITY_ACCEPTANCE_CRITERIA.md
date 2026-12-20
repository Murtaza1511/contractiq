# Phase 17.10 security acceptance criteria

19 December 2026.

These criteria are the bar for a later controlled cloud staging environment. Meeting a local test is not the same as meeting the deployment criterion. Production readiness remains **NOT READY**. No compliance claim is made.

## 1. Configuration defaults

| Control | Local development | Production / staging | Current class |
| --- | --- | --- | --- |
| SQLite default | Allowed | Must not be the cloud system of record | Verified implemented as default |
| `CONTRACTIQ_REQUIRE_TLS` | Optional | Mandatory | Implemented but insufficiently tested |
| S3 SSE header | Optional | Mandatory, plus bucket default encryption | Implemented but insufficiently tested |
| Backup encryption | Optional | Mandatory | Implemented but insufficiently tested |
| API docs | Default off | Remain off | Verified implemented |
| Secret files | Local only, mode `0600` | Secret manager injection | `.env` and `docker/staging.env` are `0644` |
| Provider key on API | Must stay absent | Must stay absent | Verified implemented in Compose and container validation |

## 2. Authentication and authorization

Acceptance:

- Every customer route requires a valid organization credential
- Revoked, expired, or disabled-organization credentials fail
- Cross-organization reads return 404
- RLS with missing organization context returns no tenant rows
- App, worker, and operator roles remain `NOBYPASSRLS`
- Migrator `BYPASSRLS` is unused by serving processes
- Admin actions are not on the customer API

Current class: PostgreSQL path Verified implemented in disposable tests. Live demo remains SQLite. Human login Not implemented. Cloud IAM Blocked by external infrastructure.

## 3. Object storage

Acceptance:

- Bucket is private
- Unsigned GET fails
- TLS-only access
- Default encryption enforced by bucket policy, not only by a client header
- Least-privilege task roles
- Organization-prefixed keys
- Delete only after ownership is gone

Current class: application private-key and unsigned-GET checks Verified implemented on disposable Scality. AWS bucket policy Blocked by external infrastructure. Scality SSE returned `NotImplemented`. A signed SSE header is not proof of bucket-policy enforcement.

## 4. Secrets and logging

Acceptance:

- Required secrets fail closed
- Secret values never appear in logs or `Settings` repr
- API task has no provider key
- Backup key is not stored beside the archive
- Task definition contains secret references, not values

Current class: fail-closed loading and redaction Verified implemented. Secret manager Not implemented. Local secret-file modes insufficient.

## 5. Data protection

Acceptance:

- Database storage encrypted
- Objects encrypted at rest
- Backups encrypted with a recoverable key
- Restore drill succeeds with the correct key and fails with a wrong or missing key
- Tenant deletion removes live ownership and derived text
- Backup retention and provider retention are documented
- Legal hold rules exist if the business requires them

Current class: local backup encryption Verified implemented. Volume and bucket encryption Designed only / Blocked by external infrastructure. Deletion Verified implemented for live PostgreSQL rows. Backup and provider copies remain. Legal hold Not implemented.

## 6. What must be true before customer data is uploaded

1. Cloud staging uses PostgreSQL and a private encrypted bucket
2. TLS is mandatory on non-loopback database and object connections
3. Secrets come from a manager; API has no provider key
4. Backups are encrypted and stored off the task disk
5. Restore drill has succeeded in that environment
6. Legal owner has recorded provider and retention review
7. No customer contract is uploaded before those six items

## 7. What can wait until after private staging

- Public self-serve signup and OIDC, if staging uses operator-issued machine keys
- Per-tenant usage API
- Extraction idempotency, if staging clients are controlled
- Multi-AZ and PITR, if staging RPO/RTO are explicitly accepted as weaker
- Rate limits at public-internet scale, if staging access is private and small

These waits are not permission to upload customer contracts.
