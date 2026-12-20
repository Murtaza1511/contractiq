# Phase 17.8 encryption and key management

19 December 2026.

Encryption at rest is designed here and is **not enabled**. Provider support for encryption is not evidence that ContractIQ has turned it on. No homemade cryptography was added. Production readiness remains **NOT READY**.

## 1. Current state

| Store | Current protection | Enabled by this phase |
| --- | --- | --- |
| PostgreSQL disposable tests | Local Docker volume, no application encryption | No |
| SQLite demo | Host files | No |
| Local object files | Directory mode `0700`, file mode `0600` | No encryption |
| S3-compatible objects | Private ACL request on put | No SSE |
| Backups | Manifest records `encrypted: false` | No |
| Temporary worker files | `0600` files, deleted after parse | No extra encryption |

`docs/ENCRYPTION_AT_REST.md` remains unverified. FileVault was not enabled by this phase.

## 2. Target design

Use managed encryption. Do not invent a cipher.

- PostgreSQL: managed storage encryption, or LUKS on a self-hosted volume
- Objects: SSE-S3 or SSE-KMS on a private bucket
- Backups: encrypt the completed archive with a managed key or `age` using a key stored off the backup disk
- Temporary files: keep `0600` and short lifetime. Disk encryption covers the host

Envelope encryption is appropriate for objects and backups: a data key encrypts the bytes, and a managed key encrypts the data key. The application should store only the key id, which `blob_objects.encryption_key_id` already allows and currently leaves empty.

## 3. Key ownership and access

| Key | Owner | Who may use it |
| --- | --- | --- |
| Database storage key | Cloud account / KMS | Database service |
| Object data keys | Cloud account / KMS | API and worker roles only |
| Backup key | Operator, offline recovery copy | Restore operators |
| Application secrets | Secret manager | The process that needs that secret |

The API task should not receive the provider key. The worker should not receive backup recovery keys.

## 4. Rotation, revocation, and recovery

- Rotate managed keys on the provider schedule. Re-encrypt objects or rely on provider re-encryption.
- Revoking a key makes ciphertext unreadable. Keep a recovery copy of backup keys offline.
- Losing every copy of a backup key loses those backups.
- Audit key use in the provider audit log. Application logs must not contain key material.

## 5. What must be tested later

- Encrypted backup restore
- Object read after key rotation
- Restore when the previous key is revoked
- Access denial for a role without decrypt permission

Until those drills exist, encryption remains a design.
