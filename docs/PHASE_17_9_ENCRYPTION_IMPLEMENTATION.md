# Phase 17.9 encryption implementation

19 December 2026.

This phase separates four controls that are easy to conflate. Production readiness remains **NOT READY**. No custom cipher was added.

## 1. Four different controls

| Control | What it protects | What this phase did | Enabled in deployment |
| --- | --- | --- | --- |
| Transport encryption | Bytes on the network | `CONTRACTIQ_REQUIRE_TLS` refuses non-loopback HTTP object storage and PostgreSQL DSNs without `sslmode=require`, `verify-ca`, or `verify-full`. Loopback disposable services remain allowed | No. Default remains off for local development |
| Database-volume encryption | PostgreSQL or SQLite files on disk | Documented as a managed-storage or LUKS requirement. Application code does not encrypt database pages | No |
| Storage-provider encryption | Object bytes in the bucket | Optional signed `x-amz-server-side-encryption` header, `AES256` or `aws:kms` | No. Default remains unset. Sending a header is not proof that a bucket policy enforces encryption |
| Application-level encryption | Backup archives | AES-256-GCM from the `cryptography` library, key held outside the backup directory | Optional. Default remains off. Local restore was validated with a test key |

Host FileVault or LUKS remains a separate unverified control. See `docs/ENCRYPTION_AT_REST.md`.

## 2. PostgreSQL

The pool still connects with the configured DSN. When `CONTRACTIQ_REQUIRE_TLS=true`, a non-loopback DSN must request TLS. Disposable tests continue to use `postgresql://…@127.0.0.1`.

No PostgreSQL TDE, encrypted volume, or `sslmode` was enabled on a managed instance. AWS RDS encryption was not tested.

## 3. Object storage

`S3ObjectStore` can sign:

- `x-amz-acl: private`
- `x-amz-server-side-encryption: AES256`
- or `aws:kms` plus `x-amz-server-side-encryption-aws-kms-key-id`

If SSE is configured and the provider rejects the header, the upload fails closed. The client does not retry without encryption.

Disposable Scality S3 Server returned HTTP 501 `NotImplemented` for the SSE header. That is evidence about Scality, not about AWS. Unsigned GET of a private object still returned 401 or 403. Wrong credentials were already refused in Phase 17.7.

A later AWS deployment still needs:

- Block Public Access
- TLS-only bucket policy
- default encryption
- least-privilege task roles
- versioning and retention decisions

None of those AWS controls were created or validated here.

## 4. Backup encryption

When `encrypt_backup_directory` runs:

1. Each backup file except `manifest.json` is encrypted with AES-256-GCM.
2. The relative path is authenticated associated data, so files cannot be swapped.
3. The manifest records `encrypted: true`, algorithm, key id, and ciphertext hashes.
4. The raw key is not written into the backup. Encryption fails if key bytes appear in the tree.
5. Restore decrypts into a sibling temporary directory, then runs the existing hash checks.

Default scheduled backups stay unencrypted unless `CONTRACTIQ_BACKUP_ENCRYPT=true`. That preserves local demo compatibility.

Wrong key, missing key, and truncated or flipped ciphertext fail closed.

## 5. Temporary files

Upload, materialize, and verify paths write `0600` files and delete them. Compose mounts `/tmp` as tmpfs. Temporary files are not application-encrypted. Host or volume encryption remains the control for a stolen disk.

## 6. TLS elsewhere

OpenRouter calls already use HTTPS. Caddy terminates local HTTPS on loopback. That is not a public certificate and not production ingress.

## 7. What remains designed only

- Managed database storage encryption
- Bucket default encryption and deny-unencrypted-uploads policy
- SSE-KMS with a customer managed key
- Encrypted off-host backup copies
- PITR
