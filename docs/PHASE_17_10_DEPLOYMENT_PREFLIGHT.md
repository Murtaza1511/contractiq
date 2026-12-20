# Phase 17.10 deployment preflight

19 December 2026.

This is a preflight review of a lean cloud target. No AWS resource was created and nothing was deployed. Production readiness remains **NOT READY**.

## 1. Lean target

Avoid Kubernetes and extra microservices.

| Component | Role | Public? | Class |
| --- | --- | --- | --- |
| HTTPS ingress | Terminate TLS, forward to API only | Yes | Designed only |
| API process | Authenticated tenant API | No public address | Implemented but insufficiently tested for cloud |
| Worker process | Claim jobs, call provider | No inbound port | Implemented but insufficiently tested for cloud |
| Managed PostgreSQL | System of record | Private | Blocked by external infrastructure |
| Private object storage | PDF bytes | Private | Blocked by external infrastructure |
| Managed secrets | Inject credentials at start | Private | Designed only |
| Key management | Volume, object, and backup keys | Private | Designed only |
| Cloud logs and alarms | Off-host monitoring | Private | Designed only |
| Backup storage | Encrypted off-host copies | Private | Designed only |

Compose today is a local rehearsal: API on `proxy`, worker on `egress`, Caddy on `127.0.0.1:8080` and `8443`, data on a Docker volume. That is not the cloud target.

## 2. Network boundaries

Required before staging:

- Database port not public
- API reachable only from ingress
- Worker has provider egress and required cloud APIs only
- Object storage private, TLS-only, no public ACL
- API task has no provider key

Current Compose implements a local network split. Cloud security groups and private subnets are absent. Class: Blocked by external infrastructure.

## 3. Secrets and identity

Production must inject secrets at task start. Local `.env` loading can remain for development.

Observed on this host, values not printed:

| File | Mode | Class |
| --- | --- | --- |
| `.env` | `0644` | Verified implemented as a local file; insufficient for production |
| `docker/staging.env` | `0644` | Verified implemented as a local file; insufficient for production |
| `docker/staging.worker.env` | `0600` | Verified implemented |

These modes were not changed. Live secrets were not rotated.

Human OIDC login is not implemented. Admin CLI remains filesystem break-glass. Class: Not implemented for cloud administration.

## 4. Data stores

Production configuration must use PostgreSQL and private object storage. SQLite and local blobs can remain the local demo default.

Scheduled PostgreSQL backup still copies local `blobs/` and does not call `backup_postgres_objects`. A cloud worker that stores objects only in S3 would not be fully backed up by the scheduled command. Class: Implemented but insufficiently tested.

## 5. Encryption and TLS defaults

| Setting | Current default | Production requirement | Local development |
| --- | --- | --- | --- |
| `CONTRACTIQ_REQUIRE_TLS` | false | Must be true | May stay false on loopback |
| `CONTRACTIQ_S3_SSE` | empty | Must request SSE-S3 or SSE-KMS, plus bucket default encryption | May stay empty |
| `CONTRACTIQ_BACKUP_ENCRYPT` | false | Must be true, key off the backup disk | May stay false |
| Database `sslmode` | unset | `require` or stricter for non-loopback | Loopback disposable may omit |
| FileVault / volume encryption | unverified | Managed storage encryption | Host control |

Class: optional controls are Implemented but insufficiently tested. Managed encryption is Blocked by external infrastructure.

## 6. AWS evaluation without creating resources

A lean AWS shape that matches the current two-process design:

- ALB with ACM certificate
- ECS Fargate or equivalent for API and worker
- RDS PostgreSQL, private, encrypted storage, automated backups
- S3 private bucket, Block Public Access, default encryption, TLS-only policy
- Secrets Manager or SSM Parameter Store
- KMS keys with separate grants
- CloudWatch logs and alarms
- S3 VPC endpoint; one NAT gateway only if the worker is private

This audit did not price a live quote. Using the existing roadmap planning figures:

- Staging: about **$70 to $120** per month before model spend, logs, and transfer
- Small private beta: about **$150 to $300** per month before model spend
- Initial production: a few hundred dollars per month of infrastructure, with model spend able to exceed that

Assumptions: small Fargate tasks, `db.t4g.micro` or the next size if memory requires it, one ALB, one NAT if used, a few secrets, low log volume. These are planning ranges, not a bill.

## 7. Preflight checklist before any cloud deploy

1. Commit and protect CI. Currently uncommitted and unpushed.
2. Provision private PostgreSQL, bucket, secrets, ingress, and alarms.
3. Make TLS, SSE, and backup encryption mandatory in the staging task definition.
4. Point scheduled backup at the coordinated object inventory and an off-host encrypted destination.
5. Confirm API task has no provider key.
6. Run a restore drill in that environment.
7. Do not upload customer contracts until legal review is recorded.

Until those exist, controlled cloud staging is not ready.
