# Showcase roadmap

Phase S1. 20 December 2026. AWS deployment is paused. The goal is a polished local portfolio demonstration.

ContractIQ should be presented as a substantial production-oriented AI engineering project. It should not be presented as production-ready, legally compliant, or as a finished public SaaS.

## Positioning

**One line:** ContractIQ extracts a fixed set of fields from contract PDFs and checks every evidence quote against the parsed document.

**Technical positioning:** An applied AI system with a measured extraction pipeline, deterministic evidence checks, a sealed evaluation protocol, and a durable local serving path.

**Audience:** Senior AI engineers, AI engineering recruiters, founders, and applied-AI teams.

## Differentiators

1. Quote verification is deterministic and separate from model fluency.
2. Evaluation is sealed: frozen development split, official test set unscored.
3. Negative prompt results were kept.
4. Serving is a real API and worker, with budget reservation and an uncertain-provider state that is not retried.
5. The repository already contains research reports, tests, and operational controls rather than a single notebook.

## Five strongest engineering achievements

1. Page-aware PDF parsing plus schema-validated extraction on a frozen 13-field catalog.
2. Evidence checks that distinguish exact, normalized, ambiguous, and missing quotes, while leaving semantic support unevaluated.
3. An 82-contract development evaluation with two scoring views and no declared model winner.
4. Rejection of Party v002 and Date v003 after paired measurement.
5. Durable jobs, tenant keys, budget reservation, crash recovery, and `outcome_unknown` handling.

## Stories to tell

**Architecture:** PDF upload and job creation stay in the API. The worker parses, calls the provider, validates, and stores evidence. Gold labels never enter that path.

**Evaluation:** v1 is strict. v2.1 scores normalized values and reports evidence beside F1. Development-set numbers are not official CUAD test scores.

**Reliability and security:** Hashed API keys, tenant 404s, no provider key on the API process, redacted logs, loopback TLS in Compose, and explicit non-production limits.

## What to show visually

- Local app open
- Fictional PDF upload
- Job status
- Structured fields
- Evidence quotes with existence and support labels
- One uncertain or unsupported result
- The frozen evaluation table
- A short architecture diagram

## What the README should explain

- The problem: fluent JSON is not evidence
- How to run the local demo on macOS Apple Silicon
- Offline demo versus optional live extraction
- The 13 fields
- Evaluation method and frozen scores
- Limits: no OCR extraction, no semantic entailment, not production-ready
- License split: MIT code, CC BY 4.0 CUAD

## What to exclude from the main narrative

- AWS provisioning, cost tables, and Terraform apply instructions
- Production gap registers as the homepage
- Sealed test-set files
- Live keys, generation ids, and personal filesystem paths
- Claims of customer use, compliance, or a selected production model
- Phase-by-phase implementation diaries

PostgreSQL, tenancy, backups, and security tests can appear as depth after the demo path is obvious.

## Phase sequence

### S1. Audit and strategy

Status: complete.

Delivered the audit, demo plan, cleanup plan, GitHub readiness, and this roadmap. No application code changed in S1.

### S2. Local demo foundation

Status: complete.

- Isolated runtime directory: `data/showcase-demo`
- Fictional sample PDF and source text under `demo/fixtures/`
- Start, stop, and demo commands: `python -m contractiq.showcase`
- Offline simulator behind `CONTRACTIQ_EXTRACTION_PROVIDER=offline`
- Live OpenRouter mode remains optional
- Prompt v001, schema 1.0.0, parser, and historical scores unchanged

See `docs/SHOWCASE_LOCAL_SETUP.md`, `docs/SHOWCASE_DEMO_WALKTHROUGH.md`, `docs/SHOWCASE_OFFLINE_MODE.md`, and `docs/SHOWCASE_SAMPLE_CONTRACT.md`.

### S3. Demonstration UI

Status: complete, with S3.1 product refinement.

- Local workspace at `http://127.0.0.1:8765/`
- Loopback gateway keeps the API key off the browser
- Upload, sample agreement, job status, 13 fields, and evidence checks
- Demo-run and live-model metadata kept in Run details
- Unsupported lexical quotes and unevaluated semantic support shown as returned

See `docs/SHOWCASE_UI.md`.

### S4. Offline repeatability

Status: walkthrough is repeatable. Recorded video fallback is still later work.

- Restart keeps showcase data
- Sample upload is idempotent
- `python -m contractiq.showcase reset` clears only the showcase workspace after stop
- Remaining S4 work is a recorded fallback result for video if a live call is unavailable

### S5. Evaluation and README

Status: complete.

- Public README rewritten around the demo and the measured research
- Evaluation methodology page quotes the frozen 82-contract v2.1 figures only
- Architecture overview matches the actual serving path, including the local workspace
- Documentation index: `docs/README.md`

### S6. Repository cleanup

Status: complete.

- Inventory: `docs/REPOSITORY_CLEANUP_AUDIT.md`
- Current demo guide rewritten around the showcase and the fictional sample PDF
- Historical diaries indexed from `docs/archive/README.md` and left at their current paths
- `data/manifests/` un-ignored; raw CUAD files remain ignored
- Personal path removed from `backup.py`; remaining historical path rewrites stay a public-release blocker
- Terraform retained as paused infrastructure design

### S7. Test and public GitHub readiness

Status: audit complete. The repository is not ready for public release.

- Secret scan, permission correction, personal-path remediation, and public-tree manifest: `docs/PUBLIC_RELEASE_SECURITY_AUDIT.md`, `docs/PUBLIC_REPOSITORY_MANIFEST.md`
- Commit only when asked
- Make the repository public only after the readiness checklist passes

### S8. Private GitHub release candidate

Status: staged for commit review. Nothing was committed or pushed. The repository remains private.

- Exact allowlist, staging, scans, and validation: `docs/PRIVATE_RELEASE_CANDIDATE.md`
- Commit only when asked
- Recording and portfolio video remain later work

### Later. Recording and portfolio material

- Automated or carefully scripted screen recording of the local demo
- 3–5 minute product video
- LinkedIn and resume text that keeps the measured limits
- No fabricated metrics

## Constraints that stay in force

- Do not score or publish the official CUAD test set.
- Do not rewrite historical evaluation results.
- Do not change prompt v001 or schema 1.0.0 unless a concrete defect is found.
- Do not retry `outcome_unknown` jobs.
- Do not put provider keys in the frontend, README, screenshots, or recordings.
- Do not touch the authoritative demo directory.
- Do not resume AWS provisioning as part of this showcase track.

## Exit for the showcase track

A reviewer can clone the public repository, start the local demo on Apple Silicon, upload the fictional contract, and see fields plus evidence checks. The README tells the evaluation story with frozen numbers. The video shows the same path. The project remains honestly labeled as a production-oriented portfolio system, not a production deployment.
