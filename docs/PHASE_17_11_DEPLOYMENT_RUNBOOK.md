# Phase 17.11 deployment runbook

19 December 2026.

This runbook is for a later approved provisioning window. Phase 17.11 stops before apply. No customer data is permitted. Use fictional test documents only.

Production readiness remains **NOT READY**.

## 1. Preconditions

1. CI is committed and required on `main`.
2. Legal review is recorded before any customer contract is uploaded. Staging uses fictional PDFs only.
3. An ACM certificate exists for the staging hostname.
4. A container image is built from the current Dockerfile and pushed to the staging ECR repository after the repository exists.
5. `terraform.tfvars` contains no secret values.
6. The operator can reach AWS with a least-privilege deployment role. Do not use root keys.

## 2. Infrastructure plan

Intended later apply order:

1. `terraform init`
2. `terraform plan -out=staging.tfplan`
3. Review the plan for public database, public task IPs, plaintext secrets, and missing encryption
4. Apply only after a separate approval
5. Write secret values
6. Create database roles and passwords
7. Apply schema files `db/postgres/001_schema.sql` through `007_data_lifecycle.sql`
8. Start services
9. Run smoke tests with fictional documents

Phase 17.11 completed steps equivalent to fmt, init, and validate only.

## 3. Secret provisioning

Terraform creates empty secrets. After apply, write values with the AWS CLI or console. Do not print the values.

| Secret | Used by | Contents |
| --- | --- | --- |
| `contractiq-staging/api-database-url` | API | `postgresql://contractiq_app:...@<rds>:5432/postgres?sslmode=require` |
| `contractiq-staging/worker-database-url` | Worker | same shape with `contractiq_worker` |
| `contractiq-staging/operator-database-url` | Operator host | `contractiq_operator` |
| `contractiq-staging/api-s3-access-key` | API | access key id for `contractiq-staging-api-s3` |
| `contractiq-staging/api-s3-secret-key` | API | secret for that user |
| `contractiq-staging/worker-s3-access-key` | Worker | access key id for `contractiq-staging-worker-s3` |
| `contractiq-staging/worker-s3-secret-key` | Worker | secret for that user |
| `contractiq-staging/openrouter-api-key` | Worker | provider key |
| `contractiq-staging/backup-key` | Backup operator | 32-byte backup key, not stored beside backups |

Create IAM access keys out of band. Put them in Secrets Manager. Do not put them in task definitions or Terraform.

RDS master credentials stay in the RDS-managed secret. Application roles must not use the master login.

## 4. Database migration

This is a new empty staging database. Do not migrate the live SQLite demo.

1. Connect as the RDS master over TLS from a private operator path.
2. Apply `001_schema.sql` through `007_data_lifecycle.sql` in order.
3. Set passwords for `contractiq_app`, `contractiq_worker`, `contractiq_operator`, and `contractiq_migrator`. The schema files grant `LOGIN` and do not set passwords.
4. Confirm `contractiq_app` and `contractiq_worker` are `NOBYPASSRLS`.
5. Write the three application database URLs into Secrets Manager.

Do not open or copy the external authoritative demo serving directory.

## 5. Storage validation

After the bucket exists:

1. Confirm Block Public Access is on.
2. Confirm default encryption is SSE-KMS with the staging S3 key.
3. Confirm the bucket policy denies non-TLS requests.
4. Confirm an unsigned GET fails.
5. Upload one fictional PDF through the API and confirm the object key is `org/{organization_id}/sha256/{sha256}`.
6. Confirm the worker can read that object and cannot read another organization's key.

## 6. Smoke-test plan

Use a fictional PDF generated for the test. Do not use CUAD files or customer contracts.

1. `GET /health` returns `{"status":"ok"}` through HTTPS.
2. `GET /ready` returns ready after database and bucket checks.
3. HTTP on port 80 redirects to HTTPS.
4. Create a staging organization and API key with the operator command.
5. Upload the fictional PDF.
6. Create an extraction job.
7. Confirm the worker claims the job. A provider call is a later approved step; this preparation phase does not make one.
8. Confirm a second organization cannot read the first organization's document.
9. Confirm the API task environment does not contain `OPENROUTER_API_KEY`.
10. Confirm CloudWatch log groups receive API and worker logs without secret values.

## 7. Backup and restore drill

1. Set `CONTRACTIQ_BACKUP_ENCRYPT=true` and provide `CONTRACTIQ_BACKUP_KEY` from Secrets Manager on the operator path.
2. Prefer `backup_postgres_objects` so object inventory is included. The scheduled command still uses the older local-blob path and is not sufficient for S3-only storage.
3. Copy the encrypted archive to the backups bucket.
4. Restore into an empty disposable database and bucket prefix.
5. Record RPO and RTO. Staging targets remain proposals: RPO 24 hours, RTO 1 business day.

## 8. Rollback runbook

1. Stop new uploads by setting API desired count to 0 if the release is unsafe.
2. Roll the ECS services back to the previous task definition revision.
3. If the schema change is incompatible, restore the last encrypted backup into a new instance rather than editing live rows by hand.
4. Keep the failed task definition and logs. Do not delete the previous RDS snapshot until the restore drill succeeds.
5. If secrets leaked, rotate the affected Secrets Manager values and IAM access keys, then restart tasks.
6. Do not roll back by pointing staging at the SQLite demo.

## 9. What this phase did not do

- `terraform apply`
- Container deploy
- Live database or bucket creation
- Secret creation
- Document upload
- SQLite migration
- Provider calls
