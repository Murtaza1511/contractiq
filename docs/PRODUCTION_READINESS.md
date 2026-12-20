Generation identifiers in this copy are placeholders. The operational identifiers are stored outside this repository.

# Production readiness

Phase 11 hardens the single-host staging stack. The system is not production-ready. TLS on loopback, a sealed backup, and two container completions do not close encryption, host-root access, single-node SQLite, or the absence of a selected production model.

Prompt v001 remains the frozen extraction prompt. Luna and Terra remain research candidates. The Phase 11 calls routed `~openai/gpt-luna-latest` to `openai/gpt-6-luna`. That route is an observation, not a selection.

## Implemented

- Loopback Caddy proxy, local CA, HTTP to HTTPS redirect, security headers, body limit, and timeouts. Config: `docker/Caddyfile` and the `proxy` service in `compose.yaml`.
- API unpublished on the host. Worker on a separate network with no listener. `storage-init` has no network.
- Explicit staging quotas in Compose, including `CONTRACTIQ_TENANT_MAX_DAILY_JOBS=200`.
- Upload rejection when free space is below `CONTRACTIQ_MIN_FREE_BYTES`.
- Backup snapshots sealed out of WAL so a read-only directory can open them. The live database stays WAL.
- Blob garbage collection, dry-run by default, with a grace period and symlink refusal.
- Operator health JSON and `--check` alerts for database, worker, disk, backup, queue age, uncertain jobs, and provider failures.
- Runbooks: `docs/STAGING_DEPLOYMENT.md`, `docs/ROLLBACK_PROCEDURE.md`, `docs/INCIDENT_RESPONSE.md`.

## Automated-test verified

- `tests/test_phase11_operations.py`: sealed snapshot opens `mode=ro` without WAL sidecars, uncertain reservations survive restore, blob dry-run and confirmed delete, disk rejection before the body is stored, operator alerts without contract text.
- `tests/test_phase95_operations.py`: serving-budget gate, backup interrupt and retention, quotas, public health shape.
- `tests/test_phase9_security.py` and `tests/test_phase10_operations.py`: auth, path containment, signal shutdown, API process without the provider client.
- `tests/test_boundary.py`: `api`, `ops`, extraction, and ingestion do not import gold or evaluation.
- Full suite result is recorded at the bottom of this file after Phase 11.
- Prompt SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113`.
- Schema `1.0.0`. Evaluation `v2.1`. Parser pin `pypdfium2==5.15.2`.
- All 41 Phase 6B historical hashes match `historical_sha1_after`.
- Sealed `test.json` and `CUADv1.json` SHA-256 values match `data/manifests/dev_split.json`. The files were hashed, not scored.

## Container verified

On this machine, 13 December 2026:

- API and proxy reached healthy. `GET /health` and `GET /ready` through `https://contractiq.localhost:8443` returned only `status`, using the local Caddy CA.
- HTTP on port 8080 returned `301` to the HTTPS URL without a `Server` header.
- HTTPS responses carried HSTS, `nosniff`, `DENY`, `no-referrer`, and `default-src 'none'`.
- An authenticated 70,000,000-byte upload returned `413` with an empty body.
- `127.0.0.1:8000` was refused while the stack was up. The worker had no published ports.
- API and worker both mounted `contractiq_contractiq-data`.
- With the API and worker stopped, `python -m contractiq.ops.schedule` wrote backup `20261213T045549125549Z`, journal mode `delete`, integrity `ok`.
- The same live WAL file without `-shm`, in a non-writable directory, failed with `unable to open database file`.
- An interrupted schedule left the previous completed directory and wrote `latest.json` status `failed`.
- Restore into an empty directory recovered both jobs, both debits, both blob hashes, and the frozen prompt hash.

## Live-provider verified

Phase 11, through the containers, cap USD 1.00, two development documents, alias `~openai/gpt-luna-latest` only:

- Jobs `93a390837bd04dfaa6cb9507ba643aea` and `173d7f52452746929f1058e11b35c3dc`, both `completed`.
- Routed model `openai/gpt-6-luna`. Generation ids `gen-phase11-01` and `gen-phase11-02`.
- Provider cost and ledger debit USD `0.0022806`.
- Account usage moved from `7.53250672` to `7.53478732`. The delta matches the debit. The first credits read after completion still showed the old usage.

Phase 8.5 remains the eight-job record (USD `0.03687945`, both aliases). It is not a model winner either.

## Operationally configured

An operator still has to do these on any machine that runs the stack:

- Write a finite `CONTRACTIQ_SERVING_BUDGET_USD` into gitignored `docker/staging.env`.
- Write the provider key only into gitignored `docker/staging.worker.env`, and put `replace-me` back when the controlled run is over.
- Copy the Caddy local root and pass it to clients. The host trust store is not updated by Compose.
- Install the backup schedule from `docs/SCHEDULED_BACKUPS.md` and alert on `python -m contractiq.ops.health --check`.
- Enable FileVault or LUKS using `docs/ENCRYPTION_AT_REST.md`. That procedure was not executed here. FileVault on this Mac is off.
- Encrypt backup archives that leave the host disk. That command was not executed here.

## Not implemented

- Public deployment, a public certificate, or a hostname other than `contractiq.localhost`.
- Encryption at rest. No SQLCipher and no encrypted volume.
- A non-root proxy process. The Caddy image's file capability forces a root process with no capabilities.
- Multi-host SQLite, Kubernetes, Redis, or Celery.
- A selected production model. Party v002 and Date v003 stay uninstalled.
- Automatic retry or automatic release of `outcome_unknown`.
- A pepper or HSM for API-key hashes.
- A parser sandbox.
- An external pager. `--check` is a local exit code.
- OCR execution and `semantic_support` evaluation.
- `CONTRACTIQ_GLYPH_RECOVERY=on`. The default is `off`. `shadow` is a diagnostic and does not change extracted text. See `docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md`.

## Not verified

- FileVault or LUKS actually enabled, and an encrypted backup round trip.
- A process kill during a live provider `complete()`.
- Provider timeouts and connection failures through this proxy.
- `GET /generation` as an immediate source of truth. Credits lagged one read in this phase.
- Concurrent writers on a second host or a network filesystem.
- The official 102-contract test set as an evaluation input.
- A real 64 MiB PDF accepted under the cap. The observed upload was an oversized rejection.
- Restore onto a different machine.

## Frozen configuration

| Item | Value |
| --- | --- |
| Prompt | `prompts/extraction/v001.md` |
| Prompt SHA-1 | `d4383e7256986c65d8e7a6ab9e2406ee1755b113` |
| Schema | `1.0.0` |
| Parser | pypdfium2 5.15.2 |
| Evidence normalization | zero-width, Greek question mark, NFC, curly quotes, dashes, whitespace |
| Evaluator | v2.1 |
| Model aliases | `~openai/gpt-luna-latest`, `~openai/gpt-terra-latest` |

## Release recommendation

Do not release. Staging on this host can run a controlled loopback trial inside the USD 1 serving budget. Production still needs encryption at rest tested on the host, a proxy that is not root, a backup schedule that has fired on its own, and an explicit model decision that this phase was forbidden to make.

## Suite

`.venv/bin/pytest -o addopts= --tb=line -q` on 13 December 2026: `223 passed, 1 warning` in 5.35s. The warning is Starlette's deprecation notice about `httpx` and `TestClient`. Historical integrity: 41 of 41 hashes match `historical_sha1_after`. Sealed `test.json` and `CUADv1.json` SHA-256 values match the manifest. Prompt SHA-1 is unchanged. Evaluation is `v2.1`.

That 223 count is this Phase 11 run. Later tests were added for glyph-recovery shadow mode. This paragraph is not a claim that the tree still contains 223 tests. The shadow implementation note records the suite after those tests. This phase did not re-run pytest.

The validation containers and the volume `contractiq_contractiq-data` were removed with `docker compose down -v` after the job metadata, backup id, and restore checks were recorded. Loopback ports 8080 and 8443 are not left published.
