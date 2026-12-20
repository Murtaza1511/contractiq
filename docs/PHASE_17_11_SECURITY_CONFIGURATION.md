# Phase 17.11 security configuration

19 December 2026.

This records the staging security configuration prepared in code and Terraform. Nothing was deployed. Production readiness remains **NOT READY**. No compliance claim is made.

## 1. Application fail-closed rules

Local demo defaults are unchanged:

- `CONTRACTIQ_DATABASE_BACKEND` default `sqlite`
- `CONTRACTIQ_OBJECT_STORAGE_BACKEND` default `local`
- `CONTRACTIQ_REQUIRE_TLS` default false
- `CONTRACTIQ_BACKUP_ENCRYPT` default false
- `CONTRACTIQ_S3_SSE` default empty

When `CONTRACTIQ_REQUIRE_TLS=true`, the process refuses to start unless:

- `CONTRACTIQ_DATABASE_BACKEND=postgres`
- `CONTRACTIQ_DATABASE_URL` is set
- `CONTRACTIQ_OBJECT_STORAGE_BACKEND=s3`
- `CONTRACTIQ_S3_SSE` is `AES256` or `aws:kms`
- `CONTRACTIQ_S3_KMS_KEY_ID` is set when SSE is `aws:kms`
- `CONTRACTIQ_BACKUP_ENCRYPT=true`
- non-loopback PostgreSQL uses `sslmode=require`, `verify-ca`, or `verify-full`
- non-loopback object storage uses HTTPS
- the API process has an empty `OPENROUTER_API_KEY`
- the worker process has `OPENROUTER_API_KEY`

There is no silent SQLite fallback on that path. `.env.example`, `compose.yaml`, and `docker/staging.env.example` were not changed.

Cloud staging template: `deploy/cloud-staging.env.example`.

## 2. Role separation

| Process | Database role | Provider key | Object credentials |
| --- | --- | --- | --- |
| API | `contractiq_app` | absent | API S3 user keys |
| Worker | `contractiq_worker` | present | Worker S3 user keys |
| Operator | `contractiq_operator` | absent | as required for backup |

Compose already kept the provider key off the API. Cloud task definitions keep that split. The API execution role cannot read the provider secret.

## 3. Controls implemented in IaC

- Private RDS, no public accessibility
- Private API and worker tasks, no public IP
- HTTPS listener and HTTP redirect
- S3 public access blocked
- S3 and RDS encryption with customer managed KMS keys
- TLS-only bucket policy
- Secrets referenced by ARN
- Separate API and worker IAM roles
- Log groups encrypted with the logs KMS key
- Alarms for ALB 5xx, unhealthy hosts, ECS CPU, RDS CPU, and RDS free storage

## 4. Controls that still require deployment verification

- ACM certificate and DNS
- RDS `rds.force_ssl` on a live instance
- Bucket policy denial of HTTP and public ACL
- Task start with missing secrets fails closed
- API task cannot call the provider
- Worker can reach OpenRouter only through NAT
- Restore of an encrypted backup from the backups bucket
- Alarm delivery to a human
- Image scan findings
- S3 path-style access against the real regional endpoint
- Static S3 key rotation

## 5. Residual risks

- Static S3 keys remain in the application until a task-role signer exists
- Worker egress is broad
- Scheduled backup is not yet the coordinated object backup
- PostgreSQL operator diagnostics still omit queue metrics
- Legal review of provider transfer is still open
- Local secret files `.env` and `docker/staging.env` remain mode `0644` on this host and were not rewritten

## 6. Data rule for staging

No customer data. No CUAD upload to cloud storage. Fictional PDFs only. The authoritative demo directory was not accessed.
