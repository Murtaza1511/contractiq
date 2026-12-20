# Phase 17.9 key management

19 December 2026.

This phase adds a provider-neutral backup-key boundary that can be tested without creating cloud resources. AWS KMS was evaluated and not called. Production readiness remains **NOT READY**.

## 1. Key hierarchy

| Key | Purpose | Where it should live | What this phase stores |
| --- | --- | --- | --- |
| Database storage key | Volume or managed PostgreSQL encryption | Cloud KMS or host LUKS | Nothing. Not enabled |
| Object data keys | SSE-S3 or SSE-KMS envelope encryption | Provider KMS | Optional KMS key id in configuration only |
| Backup wrapping key | AES-256-GCM archive encryption | Operator secret, offline recovery copy | Loaded from `CONTRACTIQ_BACKUP_KEY` or a `0600` file. Never written into the backup |
| Application secrets | Provider, database, S3, tenant API keys | Secret manager in cloud; local files in development | Existing local loading. Values are not logged |

The backup key id in the manifest is the first 16 hex characters of SHA-256 of the key material. It is an identifier, not the key.

## 2. Provider evaluation

**AWS KMS.** Appropriate for database storage, SSE-KMS, and optionally wrapping backup data keys. Requires IAM separation: API and worker may use object keys; restore operators use backup keys; no role should read every key. Not validated. No AWS resource was created.

**S3-compatible KMS.** Some providers accept `aws:kms` headers or their own KMS. Scality S3 Server rejected SSE entirely with `NotImplemented`. Other S3-compatible KMS behaviour is unvalidated.

**Local development.** A 32-byte key in hex or URL-safe base64 is enough to test encrypt and restore. The key file must not be group- or world-accessible and must not sit inside the backup directory.

**Backup recovery.** Losing every copy of the backup key loses those archives. Keep an offline recovery copy that is not on the backup disk.

## 3. Loading rules

- Current key: `CONTRACTIQ_BACKUP_KEY` or `CONTRACTIQ_BACKUP_KEY_FILE`
- Previous key during rotation: `CONTRACTIQ_BACKUP_KEY_PREVIOUS` or `CONTRACTIQ_BACKUP_KEY_PREVIOUS_FILE`
- Both env and file for the same generation are refused
- Missing current key fails closed when encryption or encrypted restore is requested
- A key file inside the backup directory is refused

## 4. Rotation

1. Publish the new key as current and the old key as previous.
2. New backups encrypt with the current key and record its key id.
3. Restore tries the key id recorded in the manifest first, then the other loaded key.
4. After every retained backup has been rewritten or expired, retire the previous key.

This rotation path was tested locally with two generated test keys. No live secret was rotated.

## 5. Revocation and key loss

Revoking or deleting the only copy of a backup key makes those archives unreadable. Object or database keys revoked in KMS make provider ciphertext unreadable. Application logs must not contain key material.

## 6. Access separation

- API: tenant data, no provider key, no backup recovery key
- Worker: provider key, object credentials, no backup recovery key
- Backup job: database dump rights and backup key
- Restore operator: backup key and empty target environment

Local Compose still injects file-based secrets. Cloud secret injection remains GAP-014.

## 7. Audit

Provider KMS audit logs are the source of truth for managed key use. Application manifests record key id, algorithm, and ciphertext hashes. They do not record key bytes.

## 8. Tenant isolation

Backup encryption uses one operator key for the archive, not a per-tenant key. Tenant isolation remains an authorization and RLS property of the live system. A restored backup is a full environment copy and must be restored only into a controlled target. Per-tenant object keys remain organization-prefixed. Cross-organization physical deduplication stays disabled.

## 9. Validated versus not validated

Validated locally:

- Key load from environment
- Private key file
- Refusal to read a key stored beside the backup
- Encrypt, restore, wrong key, missing key, corruption, and previous-key rotation

Not validated:

- AWS KMS create, rotate, revoke, or grant
- SSE-KMS object read after rotation
- IAM denial for a role without decrypt permission
