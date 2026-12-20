# Phase 17.7 object storage architecture

19 December 2026.

This phase adds a provider-neutral object storage interface, keeps SQLite on its current local blob path, and lets PostgreSQL use an explicitly configured local or S3-compatible backend. No AWS resources were created. Live demo data was not migrated. Nothing was committed or pushed.

Production readiness remains **NOT READY**.

## 1. Behaviour at the start of this phase

| Topic | SQLite demo | PostgreSQL serving before 17.7 |
| --- | --- | --- |
| Durable bytes | `DocumentRepository` writes `{sha256}.pdf` under `documents.blob_dir` | Same local directory |
| Document index | Global `documents.sqlite` keyed by SHA-256 | `blob_objects` keyed globally by SHA-256, `storage_key` `local/{sha256}` |
| Tenant boundary | `owned_documents` | `owned_documents` plus RLS |
| Deduplication | Two tenants sharing bytes share one local file | Same global blob row |
| Worker read | Ownership check, then `documents.get` and `contained_blob` | Same local path |
| Deletion | No document delete route | No document delete route |
| Backup | Copies hash-matched local blobs | Logical dump plus hash-matched local blobs |

Phase 17.4 already recommended organization-prefixed keys and disabling cross-organization physical deduplication for the first SaaS version. Phase 17.6 left blobs on the local filesystem.

## 2. Compatibility boundaries

- SQLite remains the default serving backend.
- SQLite continues to use `DocumentRepository` local files. `open_object_store` returns `None` for SQLite.
- Configuring `CONTRACTIQ_OBJECT_STORAGE_BACKEND=s3` with SQLite is refused.
- PostgreSQL may use `local` object files or an S3-compatible endpoint.
- A configured S3 backend that cannot be reached raises. There is no silent fallback to local files.
- Parser, prompt, schema, evaluation, OCR, semantic support, and worker retry behaviour were not changed.
- Injected test stores keep the previous local path unless the test also injects an object store.

## 3. Storage interface

`contractiq.storage.base.ObjectStore` is independent of API routes and extraction:

- `put_file`
- `get_bytes`
- `download`
- `head`
- `delete`
- `exists`
- `ping`

Implementations:

- `LocalObjectStore` writes organization-prefixed files under a private root, using a partial file, `fsync`, and `os.replace`.
- `S3ObjectStore` uses signed HTTP requests through `httpx`. `boto3` is not a dependency. Puts and downloads stream in 1 MiB chunks. Puts set `x-amz-acl: private`.

`open_object_store` selects the backend from settings. PostgreSQL local storage pings the root directory. PostgreSQL S3 storage pings the bucket and fails closed if the bucket is unavailable.

## 4. Tenant-safe keys

Permanent keys:

```text
org/{organization_id}/sha256/{sha256}
```

Staging keys:

```text
org/{organization_id}/staging/{token}
```

Rules:

- The organization id comes from the authenticated API key or the stored job. Client-supplied organization ids are not accepted for storage paths.
- Keys are validated before any local path or S3 URL is built.
- `blob_objects` is now keyed by `(organization_id, sha256)` and stores the private `storage_key`.
- Every object read resolves the key from trusted database metadata after an ownership check.
- API responses do not include `storage_key`.
- Cross-organization physical deduplication is disabled. Two organizations uploading the same PDF store two objects.

Disabling cross-organization deduplication is the simpler design. A shared object would leak existence through timing or deletion, and one tenant's delete could remove another tenant's bytes. Same-organization duplicate uploads still reuse that organization's object.

## 5. Configuration

| Setting | Default | Meaning |
| --- | --- | --- |
| `CONTRACTIQ_OBJECT_STORAGE_BACKEND` | `local` | `local` or `s3` |
| `CONTRACTIQ_S3_ENDPOINT` | empty | S3-compatible endpoint |
| `CONTRACTIQ_S3_BUCKET` | empty | Private bucket name |
| `CONTRACTIQ_S3_ACCESS_KEY` | empty | Access key |
| `CONTRACTIQ_S3_SECRET_KEY` | empty | Secret key |
| `CONTRACTIQ_S3_REGION` | `us-east-1` | Signing region |

SQLite ignores the local object-store setting and keeps `DocumentRepository`. PostgreSQL with `s3` requires a reachable endpoint and credentials.

## 6. What this does not provide

- AWS bucket creation, IAM roles, or public-access-block configuration
- Encryption at rest
- Signed download URLs for clients
- Object backup or versioning
- Live migration of demo blobs
- Proof that every AWS S3 authorization property holds

The disposable S3-compatible service used in tests is Scality S3 Server. MinIO image pulls were denied. LocalStack community accepted unsigned GET and invalid credentials, so it was not used as evidence of private-bucket enforcement.
