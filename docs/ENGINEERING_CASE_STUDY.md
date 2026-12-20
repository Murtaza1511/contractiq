# Engineering case study

ContractIQ's serving path is a separate program from the research scorer. The API and the worker share SQLite files on one machine. They do not import gold labels. This note records why the serving design looks the way it does. The readiness limits are in [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md).

Diagrams: [docs/diagrams/](diagrams/).

## Provider-neutral extraction

**Problem.** Model hosts change prices, ids, and request fields. The pipeline should store a completion without baking one vendor's SDK through every module.

**Decision.** `contractiq.extraction` talks to an adapter. The implemented adapter is OpenRouter's OpenAI-compatible HTTP API. Research scripts and the worker both use it. Tests pass a fake transport.

**Alternatives.** A vendor SDK. A local model server. Both were deferred. The adapter is one HTTP client, not a plugin marketplace.

**Tradeoff.** A second host still needs a new adapter. The alias strings hide the concrete model until the response returns it.

**Limit.** The aliases are not a model choice. Observed routes in the research window were `openai/gpt-6-luna` and `openai/gpt-6.1-terra`. A later call can route elsewhere.

## Schema validation

**Problem.** Free-form completions are not an API.

**Decision.** Pydantic models are schema 1.0.0. The worker allows one schema repair, then fails the job. Temperature is not sent. A request that included `temperature: 0` with `require_parameters: true` was rejected before routing, recorded in ADR 0008.

**Alternatives.** A second JSON Schema validator. Trusting the provider's structured-output flag alone.

**Tradeoff.** One repair costs another completion when the first payload is invalid. On the pilot, the 82-contract baseline, and experiments 6A and 6B, schema repair was 0.

**Limit.** Schema-valid JSON can still contain a wrong date.

## Deterministic evidence matching

**Problem.** The model returns quotes. Someone has to decide whether those characters exist.

**Decision.** `verify_quote` searches parser text with a fixed normalization profile. Ambiguous matches store a count and no character offsets.

**Alternatives.** Fuzzy match. Embedding similarity. Asking the model whether its own quote is real.

**Tradeoff.** Exact search misses the two `14t h` spans from the parser benchmark and refuses a quote that appears twice. It does not invent a location.

**Limit.** Occurrence is not entailment. `semantic_support` stays `not_evaluated`.

## Idempotent ingestion

**Problem.** The same PDF uploaded twice should not become two documents or two bills for parsing.

**Decision.** The blob name is the SHA-256 of the bytes. A second upload by the same tenant returns the existing id with `duplicate: true`. Writes use a temporary file and `os.replace`, with `O_NOFOLLOW`, and refuse symlinks.

**Alternatives.** Store the original filename as the key. Overwrite in place.

**Tradeoff.** Two different files can theoretically collide only if SHA-256 collides. A quota rejection after the blob write can leave an unowned file. Blob cleanup, dry-run by default, is how that file is removed after a grace period.

**Limit.** Cleanup never deletes a hash that the document index still names.

## Transaction safety

**Problem.** Two workers must not claim one job, and a quota check must see concurrent inserts.

**Decision.** SQLite `BEGIN IMMEDIATE`, WAL, a busy timeout, and foreign keys on new serving databases. Document counts and byte sums for quotas run inside the same transaction as the insert.

**Alternatives.** An in-memory counter. Redis. A row lock in PostgreSQL.

**Tradeoff.** WAL needs a writable directory for the shared-memory file. Backups therefore seal a copy into DELETE journal mode. The live database stays WAL. A raw read-only copy of a WAL file is not a backup. Phase 10 hit `unable to open database file` for that reason. Phase 11 measured the sealed snapshot opening `mode=ro` from a non-writable directory.

**Limit.** One database file, one host. Old database files are not rebuilt to add the later foreign keys.

## Budget reservation

**Problem.** A crash after the provider accepts a call can hide spend. A retry can spend again. Reconstructing a missing cost from token prices can under-charge.

**Decision.** The serving budget is an explicit positive decimal, `CONTRACTIQ_SERVING_BUDGET_USD`. Research pilot and development caps do not fill it. Each job reserves an estimate times the safety factor before the call. A returned non-negative cost is what gets debited. A missing or negative cost debits the reserve. A second commit is rejected. Uncertain reservations stay.

**Alternatives.** Debit only when the provider's usage API agrees. Release the hold if the process dies.

**Tradeoff.** The account usage endpoint can lag, as it did on the Phase 8.5 and Phase 11 checks. The ledger is the local source of truth until a later usage read matches. Holding uncertain spend can block later jobs. That is preferred to a silent free retry.

**Limit.** The ledger does not survive a second computer. There is no customer billing system.

## API authentication and tenant isolation

**Problem.** A local demo still needs one tenant to be unable to read another's contracts.

**Decision.** Keys are `ciq_` plus 256 bits, stored as SHA-256, compared with `hmac.compare_digest`. The header is `X-API-Key`. Cross-tenant reads return 404. Health and readiness do not require a key and return only `status`.

**Alternatives.** A shared local token. OAuth. A pepper or HSM on the hash.

**Tradeoff.** Unsalted SHA-256 of a 256-bit random key is not a password hash. A pepper would invalidate existing keys, so it was not added in the middle of the project. Admin commands trust the operating-system user who can open the database.

**Limit.** Revocation is local. There is no user directory.

## Durable job state machine

**Problem.** Extraction takes longer than an HTTP request should block, and two processes must agree on the job.

**Decision.** `POST /extractions` inserts `queued` and returns 202. The worker moves `queued` to `reserved` to `running`, then `completed` or `failed`. Legal transitions are listed in `contractiq.api.lifecycle`. The API process does not construct the provider client. A test checks that import boundary.

**Alternatives.** Run extraction inside the request. Celery. A thread pool inside the API process.

**Tradeoff.** The operator must run a worker. A queue with no worker sits until `queue_stale` on the local health command. Compose starts the worker as a separate container with no listening port.

**Limit.** Lease recovery is correct only if `provider_dispatched` is written before the call is treated as returned. That flag is the line between "safe to requeue" and "do not requeue."

## Uncertain provider outcomes

**Problem.** The process can die after the provider has the request and before the result row is committed. Retrying may double-charge. Releasing the reservation hides the charge.

**Decision.** That job becomes `outcome_unknown`. The reservation state becomes `uncertain` and stays on the cap. The result route returns 409. Recovery will not claim the job again.

**Alternatives.** Automatic retry with the same idempotency key. Mark the job failed and release the hold.

**Tradeoff.** A human has to look at the row. If a response body was stored, `reconcile` can finish it locally after checking the generation id, the document hash, and schema assembly. Reconcile does not call the model. If assembly fails, the hold stays.

**Limit.** A kill during the socket read, before any body is stored, cannot be reconciled from local data. That case was not executed against a live call.

## Filesystem confinement

**Problem.** A blob path stored in SQLite is an attacker's path if the file is opened as written.

**Decision.** Blob opens must stay inside the blob directory. Symlinks are refused. Partial files are created with `O_NOFOLLOW`. Upload names must be a single PDF filename.

**Alternatives.** Trust the database. `chroot` the worker.

**Tradeoff.** A compromised process running as the service user can still read the blobs it is allowed to read. The checks stop path escape and symlink tricks, not a stolen uid.

**Limit.** Host root and the Docker daemon can read the volume.

## Backup and restore

**Problem.** Copying a WAL database without its shared-memory file fails, and copying it mid-write can drop commits that exist only in the WAL.

**Decision.** `backup_serving` uses the SQLite backup API, checks blob hashes, runs `integrity_check`, and seals the copy to DELETE journal mode. The scheduler publishes by rename and does not overwrite a completed directory. Retention keeps at least one completed backup. `latest.json` is the status a schedule can alert on.

**Alternatives.** `VACUUM INTO` only. A read-only bind mount of the live directory. Shipping WAL files as the backup.

**Tradeoff.** The live database stays WAL, so writers are not forced into DELETE mode. Restore targets an empty directory and rewrites blob paths. An interrupted publish leaves a dot-partial directory and a failed status. The previous completed directory remains.

**Limit.** The operating-system schedule is documented and is not installed by the application. Encryption of the archive is unverified.

## Docker separation and TLS

**Problem.** "It ran in a venv" is not a staging layout. Publishing the API on a host port also publishes it to anything that can reach that interface.

**Decision.** Compose runs init, API, worker, and Caddy. Init has no network. The API and Caddy share one network. The worker uses another network and has no listener. Ports `8080` and `8443` bind to `127.0.0.1`. The certificate is Caddy's local CA. Secrets are env files that are gitignored, not image layers.

**Alternatives.** Kubernetes. A public certificate. Baking the key into the image.

**Tradeoff.** The official Caddy binary has a file capability, so the proxy container runs as root with every capability dropped and executes a copy of the binary from a tmpfs. The API and worker stay uid 10001. The host trust store is not modified. Clients pass `--cacert`.

**Limit.** Loopback TLS is not a production edge. FileVault was off. The volume was not encrypted.

Phase 11 sent two development contracts through this stack, alias `~openai/gpt-luna-latest` only, serving budget USD 1. Both jobs completed. Provider cost and ledger debit were `$0.0022806`. Account usage matched that debit on the second credits read. That run is a staging check. It is not a model selection. Phase 8.5 had earlier completed eight jobs for `$0.03687945` on the process layout, before containers. Those two cost figures are different exercises.

## Monitoring

**Problem.** Public health checks are useful to an orchestrator and useless, or harmful, if they leak queue and budget detail.

**Decision.** `/health` and `/ready` return `status` only. `python -m contractiq.ops.health --check` is the operator view: database, worker pid, disk, backup age, queue age, uncertain jobs, and provider-classified failures. It exits 1 when an alert is present. A local invalid PDF increments the failed-job count and does not raise the provider alert.

**Alternatives.** Prometheus on a public port. Logging field values.

**Tradeoff.** Nothing pages a human unless the operator wires `--check` to a scheduler. The pid check only works inside the worker's pid namespace.

**Limit.** There is no external pager in this repository.

## Glyph recovery was not shipped

**Problem.** A fictional page lost two periods because `get_text_bounded` stops at the page box. pdfplumber still returned them. Shipping that difference would move quotes and offsets.

**Decision.** The production parser stays `get_text_bounded`. `CONTRACTIQ_GLYPH_RECOVERY` defaults to `off`. `shadow` may count eligible insertions and must not change the document. `on` fails startup. After a checksum-verified pass over the frozen 82-contract split, 0 of 1,665 pages were eligible and 0 glyphs were accepted, so the diagnostic was not promoted.

**Alternatives.** Replace every thin page with pdfplumber. Splice any dropped glyph. Guess an alignment when more than one index set fits.

**Tradeoff.** The shadow code and the negative study remain in the repository. They cost a pdfium re-read when an operator turns `shadow` on, and they do not improve the published F1.

**Limit.** Zero eligible pages on this split does not prove every PDF text layer is complete. The conclusion is [GLYPH_RECOVERY_RESEARCH_CONCLUSION.md](GLYPH_RECOVERY_RESEARCH_CONCLUSION.md).

## What the tests do and do not show

The suite at the end of Phase 11 was 223 tests. They cover auth, tenant isolation, quotas, the budget gate, symlink refusal, backup sealing, worker shutdown, and the import boundary. They do not show a public deployment, encryption, a selected model, or a kill during a live provider read. [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md) keeps that list.
