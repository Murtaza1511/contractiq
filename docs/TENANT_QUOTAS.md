# Tenant quotas

Quotas limit one tenant. The serving budget limits provider spend for the whole process. Neither replaces the other.

## Limits

| Setting | Default | Error code | Meaning |
| --- | --- | --- | --- |
| `CONTRACTIQ_UPLOAD_MAX_BYTES` | 64 MiB, and never above the hard PDF cap | `payload_too_large` | One request body |
| `CONTRACTIQ_TENANT_MAX_DOCUMENTS` | 1000 | `quota_documents` | Ownership rows for that tenant |
| `CONTRACTIQ_TENANT_MAX_STORED_BYTES` | 1 GiB | `quota_storage` | Sum of `byte_size` on those rows |
| `CONTRACTIQ_TENANT_MAX_ACTIVE_JOBS` | 100 | `quota_jobs` | Jobs in `queued`, `reserved`, or `running` |
| `CONTRACTIQ_TENANT_MAX_DAILY_JOBS` | unset | `quota_daily` | Jobs whose `created_at` falls on the current UTC date |

An unset daily limit does not enforce a daily count. Set it to a positive integer to turn it on. `outcome_unknown`, `completed`, and `failed` do not count as active. They do count toward the daily total when they were created that UTC day.

Uploading the same bytes again is a duplicate. It does not add a document or any bytes.

Responses are 409 with a fixed sentence. They do not include another tenant's counts, filenames, or document ids.

## Accounting

There is no quota counter table and no in-memory counter. `record_document` and `create_job` take `BEGIN IMMEDIATE`, count that tenant's rows, and insert in the same transaction. A second connection blocks until the first commits, so two concurrent uploads cannot both pass a limit of one.

The count reads only `WHERE tenant_id = ?`. A full tenant does not stop a different tenant.

No schema migration is required. `owned_documents` and `jobs` already store the bytes, the count, the status, and `created_at`. A counter table would need a backfill and would drift if a writer forgot to update it. That migration is not proposed.

## Blob leftover

The PDF is stored under its content hash before the ownership insert. If the quota then rejects the row, the blob file can remain and the tenant does not own it. It does not increase that tenant's byte total. The same hash can still be attached later if the quota allows, or shared with another tenant who uploads the same bytes. This is not a way to exceed the counted quota.

## Budget

`budget_exhausted` means the process cap cannot reserve the next model call. `budget_not_configured` means the serving cap is missing. Quota errors are independent. A tenant under quota can still be refused by the global cap, and a process under the cap can still refuse a tenant who is over quota.
