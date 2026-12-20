# Phase 17.8 tenant export

19 December 2026.

PostgreSQL tenants can export their own documents and extraction records. SQLite export is not implemented. Production readiness remains **NOT READY**.

## 1. Scope

`POST /api/v1/export` requires a valid API key. The archive contains only that key's organization:

- Active owned documents and original PDF bytes
- Job status rows
- Completed extraction fields and issues, if still present
- `manifest.json` with organization id, hashes, sizes, created time, and expiry time

The archive does not include another tenant's documents, API key hashes, provider secrets, or CUAD research files.

Deleted or pending documents are omitted because they are no longer active ownership rows.

## 2. Format and integrity

The response is a zip file:

- `documents/{document_id}.pdf`
- `manifest.json`

Each PDF hash must match the ownership SHA-256. A mismatch fails the export.

The manifest expiry is one hour after creation. The current implementation returns the zip immediately and does not store a download token.

## 3. Access and audit

- Missing or invalid key: 401
- Another tenant cannot request this organization's archive
- A successful export writes `tenant_export` without contract text

## 4. Remaining gaps

- Stored export artifacts with server-side expiry
- Human user authorization beyond API keys
- Inclusion of usage statements
- Legal review of export contents
