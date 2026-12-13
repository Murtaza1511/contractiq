# Security model

This is the first serving boundary. It is an API-key tenant check, not a user directory and not OAuth.

## Keys

`python -m contractiq.api.admin create-key` draws `ciq_` plus 32 bytes from `secrets.token_urlsafe`. The command prints the plaintext once. The database stores `key_id`, `tenant_id`, a label, and the SHA-256 of the key. Lookup hashes the presented header and compares the digests with `hmac.compare_digest`. Revocation sets `revoked_at`. A revoked key is rejected even when the hash matches.

The plaintext is not written to the database and is not a log field. Request logs do not include the `X-API-Key` header.

## Tenants

Every document and extraction read includes the tenant id on the key. A missing id and another tenant's id both return `404`. Document ids are SHA-256 digests of the file bytes. Job ids are random. The same file uploaded by two tenants shares the content-addressed blob and has two ownership rows. Each row keeps the filename that tenant sent.

## What the API returns

Completed results include extracted values and evidence quotes for the owning tenant. That is the product of the request. Those values are not written to logs. Logs carry document id, job id, stage, status, and error code.

Error bodies use a stable code and a fixed sentence. Provider exception text is not copied into the response.

## Threats this version does not close

- The hash lookup is not a defense against a stolen database plus a weak key. Keys are high entropy. SHA-256 of that secret is the stored form. There is no separate pepper.
- Anyone who can read the process environment can read `OPENROUTER_API_KEY`.
- Health and readiness are unauthenticated. They report process and storage availability, not tenant data.
- Two tenants who possess the same PDF can both address it by digest. They cannot read each other's jobs or filenames.
- The serving database and the blob directory are local files. `python -m contractiq.ops.permissions prepare` sets `0700` and `0600` on the serving tree only. The worker refuses a tree that another local user can access, a symlink, or a directory owned by a different uid. The process does not chown files. There is still no encryption at rest and no deployment.
- Tenant quotas are counted inside the serving database for that tenant only. A rejected upload does not reveal another tenant's totals. The global spend cap is independent of those quotas.
- SQLite on one machine is the authorization and budget store. A second host with a copy of the file is not a supported deployment and would split the budget.
- `outcome_unknown` jobs keep a stored provider response so an operator can reconcile without a second model call. That response is not an API field. An operator with database access can read it.

## Extraction boundary

`contractiq.api` does not import `contractiq.gold` or `contractiq.evaluation`. The sealed test set is not an API input.
