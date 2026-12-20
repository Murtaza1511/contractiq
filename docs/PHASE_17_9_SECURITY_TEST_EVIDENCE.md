# Phase 17.9 security test evidence

19 December 2026.

This records what was actually run. Production readiness remains **NOT READY**. No production key or live customer data was used.

## 1. Counts

| Suite | Result |
| --- | --- |
| Full local suite after disk space recovered | 462 passed, 1 Starlette deprecation warning |
| New Phase 17.9 tests in `tests/test_security_17_9.py` | 12 passed |
| Earlier full suite before the disk-full interruption | 462 passed |
| Interrupted full suite while the disk was full | Failed with `no space left on device`. Not used as evidence |
| Static checks | compile, import, lock, YAML, Compose, scripts passed |
| Gitleaks 8.30.1 | Git history and working tree passed with redaction |
| pip-audit of `requirements.lock` | No known vulnerabilities found. A clean scan is not complete supply-chain proof |

The 12 new tests cover secret redaction, `Settings` repr, log redaction, missing-secret fail-closed behaviour, TLS requirements, signed SSE headers, SQLite backup encryption and restore, wrong-key and missing-key failures, corruption detection, key rotation, private key files, PostgreSQL encrypted object backup restore, disposable S3 SSE rejection plus private GET denial, and SQLite default compatibility.

## 2. Encryption enabled versus designed

| Control | Evidence | Status |
| --- | --- | --- |
| Backup AES-256-GCM | SQLite and disposable PostgreSQL archives encrypted and restored with a generated test key | Implemented and locally validated. Default remains off |
| Wrong key | Restore failed closed | Validated |
| Missing key | Encrypt and restore failed closed | Validated |
| Corrupted ciphertext | Integrity or decryption failure | Validated |
| Key rotation | Restore succeeded with the previous key loaded | Validated |
| Key stored beside backup | Loader refused the key file | Validated |
| S3 SSE request header | Unit test showed the header is signed when `CONTRACTIQ_S3_SSE=AES256` | Implemented as optional configuration |
| S3 SSE on disposable Scality | PUT with SSE returned upload failure. Probe earlier in this phase recorded HTTP 501 `NotImplemented` | Not enabled on that service |
| Bucket policy enforcing encryption | Not tested | Not claimed |
| PostgreSQL volume encryption | Not enabled | Designed only |
| TLS requirement | Non-loopback HTTP and DSN without `sslmode` refused when `CONTRACTIQ_REQUIRE_TLS=true` | Configuration check only. No managed TLS endpoint was deployed |
| FileVault / LUKS | Not enabled by this phase | Unverified |

Sending an SSE header is not evidence that a bucket policy requires encryption.

## 3. Key management validated

Locally validated:

- 32-byte key load from environment
- Private key-file mode
- Refusal of a key file inside the backup directory
- Manifest key id without key bytes
- Previous-key restore during rotation

Not validated:

- AWS KMS create, rotate, revoke, grant, or audit
- SSE-KMS object reads
- IAM denial for a role without decrypt permission

## 4. Object-storage security evidence

Disposable Scality S3 Server:

- Unsigned GET of a stored object returned 401 or 403
- SSE PUT failed closed
- After a non-SSE PUT, no `x-amz-server-side-encryption` header was returned

No AWS bucket, public-access block, TLS-only policy, or IAM role was created or tested.

## 5. Secret leakage scan

- Gitleaks history scan: no leaks
- Gitleaks working-tree scan: no leaks after a false-positive source line was rewritten
- Tests assert that dummy provider keys, database passwords, and storage credentials do not appear in `Settings` repr or structured logs
- Live `.env` and staging env files were not printed

## 6. Compatibility

- SQLite remains the default backend and still opens without object storage
- Unencrypted SQLite backup and restore still work
- Disposable PostgreSQL encrypted object backup restored inventoried objects
- Existing Phase 17.7 and 17.8 tests remained in the full suite

## 7. Out of scope confirmations

- Live demo databases remained dated 13 December 2026 and were not opened
- Authoritative demo directory was not modified
- No provider call was made
- No AWS resource was created
- No infrastructure was deployed
- Existing API or provider secrets were not rotated
- Prompts, schemas, parser, evaluation, and historical CUAD results were not changed
- Nothing was committed or pushed
