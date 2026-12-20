# Phase 17.9 secrets security

19 December 2026.

This phase hardens secret loading and logging. It does not print, rotate, or rewrite existing secret files. Production readiness remains **NOT READY**.

## 1. Audit

| Surface | Finding |
| --- | --- |
| `.env` | Present, gitignored, loaded by `Settings`. Mode `0644` on this host. Value not read into this report |
| `docker/staging.env` | Present, gitignored. Mode `0644`. Example file contains no secrets |
| `docker/staging.worker.env` | Present, gitignored. Mode `0600`. Holds the worker provider key |
| `cutover.env` | Absent from this checkout |
| Compose | API reads `docker/staging.env`. Worker also reads `docker/staging.worker.env`. No secret values are baked into the image |
| CI | `contents: read`. No `secrets.` references. Hosted tests set `OPENROUTER_API_KEY` to empty |
| Logs | Previously had no process-wide redaction. OpenRouter errors already redacted `sk-or-` and Bearer tokens |
| Exceptions | API unexpected errors return a generic message and log `error_type` only |
| Admin CLI | Does not take secret values as arguments. `create-key` prints the new API key once |
| Provider configuration | Worker refuses to start without `OPENROUTER_API_KEY` |
| Database dump | Password is no longer passed on the `pg_dump` argument list |
| S3 factory | Missing endpoint, bucket, or credentials fail closed. There is no fallback to local storage |

Existing live secrets were not rotated. File modes on `.env` and `docker/staging.env` were left unchanged.

## 2. Implemented boundaries

- `require_secret` fails closed on empty values
- S3 factory requires endpoint, bucket, access key, and storage credential
- PostgreSQL backend still requires `CONTRACTIQ_DATABASE_URL`
- Worker still requires `OPENROUTER_API_KEY`
- Backup encryption requires a key and refuses a key stored beside the archive
- `Settings.__repr__` redacts secret fields
- Structured logs redact secret field names and credential patterns
- OpenRouter redaction now also covers dotted provider-key suffixes
- TLS requirement checks fail closed for non-loopback endpoints when enabled

Local development remains compatible: TLS and backup encryption default off, SQLite remains the default backend, and unit tests construct `Settings(_env_file=None)`.

## 3. What is still local

Secrets remain files or process environment. There is no secret-manager client. Future cloud injection should:

- Put secret references, not secret values, in the task definition
- Keep the provider key off the API task
- Keep the backup recovery key off API and worker tasks
- Inject database and object credentials at start
- Fail closed if a required secret is absent

## 4. Operator handling

Do not paste keys into tickets, screenshots, or shell history. `create-key` output is a secret. Rotate provider, database, or storage secrets only with explicit authorization.

## 5. Scan

Gitleaks 8.30.1 scanned Git history and the working tree with redaction. History had no leaks. After removing a false-positive source line that placed an environment-variable name next to `s3_secret_key`, the working-tree scan passed. No live secret value was printed.
