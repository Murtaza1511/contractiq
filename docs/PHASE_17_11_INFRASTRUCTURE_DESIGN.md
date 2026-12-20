# Phase 17.11 infrastructure design

19 December 2026.

Terraform is the IaC tool. The repository had no existing IaC convention. Definitions live under `infrastructure/terraform/`. This phase ran `terraform fmt`, `terraform init -backend=false`, and `terraform validate`. It did not run `terraform apply`.

## 1. Module layout

| Module | Responsibility |
| --- | --- |
| `network` | VPC, public/private/database subnets, IGW, one NAT, S3 gateway endpoint |
| `security_groups` | ALB, API, worker, RDS |
| `kms` | Separate keys for RDS, S3, secrets, and logs |
| `secrets` | Secret shells only; no secret versions |
| `storage` | Private object and backup buckets |
| `database` | Private encrypted RDS PostgreSQL |
| `ingress` | ALB, HTTP to HTTPS redirect, `/ready` target group |
| `iam` | Separate API and worker execution and task roles; S3 IAM users without keys |
| `ecs` | Cluster, task definitions, private services, ECR repository |
| `monitoring` | Log groups, SNS topic, CPU/5xx/unhealthy/storage alarms |

Root files: `versions.tf`, `providers.tf`, `variables.tf`, `locals.tf`, `main.tf`, `outputs.tf`, `terraform.tfvars.example`.

## 2. Least privilege and privacy controls in the definitions

- RDS `publicly_accessible = false`
- API and worker `assign_public_ip = false`
- S3 Block Public Access on both buckets
- S3 default encryption with the S3 KMS key
- Bucket policy denies `aws:SecureTransport = false`
- Object bucket policy denies `PutObject` unless SSE-KMS is requested
- RDS storage encryption and `rds.force_ssl = 1`
- Secrets Manager secrets encrypted with the secrets KMS key
- Task definitions reference secret ARNs
- API task definition has no `OPENROUTER_API_KEY`
- Worker task definition is the only task that receives the provider key
- API execution role can read only API secrets
- Worker execution role can read only worker secrets
- ALB deletion protection and RDS deletion protection are on

## 3. Application wiring

Task environment uses existing names:

- `CONTRACTIQ_DATABASE_BACKEND=postgres`
- `CONTRACTIQ_OBJECT_STORAGE_BACKEND=s3`
- `CONTRACTIQ_S3_ENDPOINT=https://s3.<region>.amazonaws.com`
- `CONTRACTIQ_S3_BUCKET`
- `CONTRACTIQ_S3_REGION`
- `CONTRACTIQ_S3_SSE=aws:kms`
- `CONTRACTIQ_S3_KMS_KEY_ID`
- `CONTRACTIQ_REQUIRE_TLS=true`
- `CONTRACTIQ_BACKUP_ENCRYPT=true`
- `CONTRACTIQ_SERVING_BUDGET_USD`
- `CONTRACTIQ_DATA_DIR=/var/lib/contractiq`

Injected secrets:

- API: `CONTRACTIQ_DATABASE_URL`, `CONTRACTIQ_S3_ACCESS_KEY`, `CONTRACTIQ_S3_SECRET_KEY`
- Worker: the same three names plus `OPENROUTER_API_KEY`

Database URLs must include `sslmode=require` or stricter. The API URL must log in as `contractiq_app`. The worker URL must log in as `contractiq_worker`.

The current S3 client uses path-style URLs `{endpoint}/{bucket}/{key}`. Staging therefore sets `CONTRACTIQ_S3_ENDPOINT` to the regional path-style endpoint. Virtual-hosted signing is not implemented.

## 4. Secrets and Terraform state

Terraform creates empty Secrets Manager secrets. It does not create secret versions, RDS application passwords, or IAM access keys. RDS master password uses `manage_master_user_password = true`, so the master secret is created by RDS rather than by a Terraform password variable.

Operators write secret values after apply, following `docs/PHASE_17_11_DEPLOYMENT_RUNBOOK.md`. Those values must not be placed in `tfvars`.

## 5. Variables that must be supplied before a later apply

- `acm_certificate_arn`
- `container_image`

`terraform.tfvars.example` uses placeholder account and certificate values. It is not a live configuration.

## 6. Validation performed

```
terraform fmt -recursive
terraform init -backend=false
terraform validate
```

Result: configuration is valid. Provider: `hashicorp/aws` 5.100.0. No AWS credentials were present in the environment. `terraform plan` was not run because it would contact AWS.

## 7. Known design gaps that remain after this phase

- S3 access still uses static keys because the application has no task-role credential provider
- Worker security-group egress is open to `0.0.0.0/0` so the task can reach OpenRouter, ECR, logs, and Secrets Manager through NAT
- Scheduled backup still uses the older PostgreSQL local-blob path
- PostgreSQL `diagnose_postgres` still does not measure queue depth
- Alarm topic has no email or pager subscription in Terraform
- Image scanning is enabled on ECR; CI does not yet fail the release on findings
