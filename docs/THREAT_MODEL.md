# Threat model

ContractIQ stores other people's contracts and the fields extracted from them. The confidentiality boundary is the tenant. A tenant is the set of API keys that share one `tenant_id`. Phase 9 did not deploy the API and did not call a model.

## Assets

- Original PDF bytes and their SHA-256 ids.
- Extracted field values, quotes, and issue text.
- API keys. The plaintext exists only when `create-key` prints it. The database stores SHA-256.
- The OpenRouter API key in the worker environment.
- The budget ledger: reservations, provider costs, and debits.
- Provider generation ids and stored completion bodies.
- Prompt v001, schema 1.0.0, and the sealed CUAD test files. Those are integrity assets. The test files are not an extraction input.

## Trust boundaries

| Boundary | Who is inside | What crosses it |
| --- | --- | --- |
| Tenant HTTP API | One tenant's keys | Uploads, job ids, results |
| Worker process | The service account | Job rows, PDF blobs, the provider key |
| Local admin CLI | The same service account | Key creation, revocation, reconcile |
| OpenRouter | An external processor | Prompt, contract text, completion, usage cost |
| Research data directory | Offline analysis | Historical predictions and the sealed test set. The API does not open them |

The HTTP process and the worker share SQLite files and the blob directory. They do not share memory. Admin commands are not HTTP routes.

## Threat actors

- Another tenant, or a stolen tenant key, trying to read a contract.
- A caller with no key, probing errors, docs, and ids.
- A local user who can write the blob directory or the SQLite files.
- A compromised worker, which already holds the provider key and the blobs.
- The model provider, which receives contract text on a live extraction. That is inherent to the design. Phase 9 did not send any.

## Attack surfaces

- `POST /api/v1/documents` and the document and extraction reads.
- Worker lease, recovery, and reconcile.
- Blob filenames, partial files, and `blob_path` values stored in SQLite.
- `python -m contractiq.api.admin` on a host where the data directory is writable.
- Environment variables, especially an unset serving cap and the provider key.
- Dependency code that parses PDFs.

## Abuse scenarios

| Scenario | Path | Mitigation | Residual |
| --- | --- | --- | --- |
| Read another tenant's contract by guessing a document or job id | HTTP GET with a different key | Queries require `tenant_id`. Missing and foreign ids both return 404 | Ids are unguessable SHA-256 or UUID values, and the response does not say which case it was |
| Use a revoked key | HTTP with the old key | `revoked_at` is checked after the hash matches | The 401 code says the key was revoked |
| Upload a path as a filename | Multipart filename | The name must be a single safe component. The blob name is the content hash | A valid key can still store many PDFs |
| Plant a symlink where a blob or partial file will be written | Local write in the blob directory | Symlinks are refused. Partial writes use `O_NOFOLLOW` | The service account can still read its own files |
| Point `blob_path` at `.env` | Local write in `documents.sqlite` | Reads must stay inside the blob directory and must be regular files | Full database write access still exposes the blobs themselves |
| Reconcile job B with job A's stored completion | Local SQL update of `job_id` | `document_sha256` must match the job. The generation id must be well formed and, when supplied, must match | A writer who changes both columns is already inside the database |
| Finish the same job twice and debit twice | Second reconcile or second commit | Completed jobs cannot be reconciled. A reservation commits once | Uncertain holds stay until a successful reconcile |
| Omit the provider cost and under-debit | Completion without `usage.cost` | The reserve is debited. The provider cost stays null | The reserve can exceed the eventual bill. That is fail-closed |
| Start the API without a serving cap | Unset `CONTRACTIQ_SERVING_BUDGET_USD` | Operators must set it. Phase 8.5 used `2` | The code default remains the research minimum of $5 |
| Learn a contract from logs | Exception or access log | Logs carry ids, stage, and error type. 500 bodies are fixed strings | The owning tenant's result endpoint returns their own fields |
| Call the provider during health, ready, or an empty worker pass | Startup | Those paths do not construct a completion. An empty worker still refuses to start without a provider key | A queued job will be sent when a worker runs |

## Likely paths

The realistic remote path is a stolen tenant key. That key reads and uploads only that tenant's documents. Revoke it with `revoke-key`. Revocation does not delete blobs.

The realistic local path is a loose data-directory mode. Treat the serving directory as secret. Mode `0700` on the directory and `0600` on new blobs match the write path added in this phase. The provider key belongs in the worker environment, not in the repository and not in SQLite.

## Residual risk

Multi-tenant confidentiality holds at the HTTP layer for the tests in `tests/test_phase9_security.py`. It does not hold against the service account, a database backup, or the model provider once a live extraction is sent. SQLite on one machine is the budget and job lock. There is no production model selection, no TLS termination, and no hosted deployment.
