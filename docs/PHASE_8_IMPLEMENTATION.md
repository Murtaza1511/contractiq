# Phase 8 implementation

This phase adds a serving API, API-key tenants, durable extraction jobs, and a SQLite budget ledger. It does not change prompt v001, schema 1.0.0, or evaluation v2.1. No model API was called.

The design is [PHASE_8_ARCHITECTURE.md](PHASE_8_ARCHITECTURE.md).

## What was added

- `contractiq.api` serves documents and extraction jobs. `POST` of an extraction inserts a `queued` row and returns `202`. It does not call a model.
- `python -m contractiq.api.worker` claims leased jobs and runs `ExtractionPipeline`. Research scripts still use the in-memory `BudgetController`. The worker passes `LedgerBudget`, which stores reservations in `serving.sqlite`.
- `python -m contractiq.api.admin` creates and revokes keys, expires leases, and reconciles one uncertain job from a stored provider response.
- Upload uses `DocumentRepository.add_pdf`. That class now serializes access with a lock and allows the connection to be used from the API thread pool. Hashing, blob replacement, and the PDF checks are unchanged.
- The pipeline's budget parameter is the `BudgetPort` protocol. `BudgetController` and `LedgerBudget` both use `settle_reservation`, so a negative provider cost still cannot reduce the hold.

## Job and budget behavior

A worker claim is one `BEGIN IMMEDIATE` update. A second worker does not receive the same queued job. The provider call is marked dispatched in its own commit before `complete()` returns. Recovery requeues a job only when that flag is still clear, and it releases the reservation. If the flag is set and the result row is missing, the job becomes `outcome_unknown`, leftover reservations become `uncertain`, and the worker will not claim the job again. `reconcile` finishes from the stored response locally.

## Files

New package: `src/contractiq/api/` (`main`, `admin`, `worker`, `store`, `executor`, `budget_ledger`, `auth` is `keys.py` plus `dependencies.py`, routes, schemas, services).

Also changed:

- `src/contractiq/extraction/budget.py` (`settle_reservation`, `BudgetPort`)
- `src/contractiq/extraction/pipeline.py` (budget type is `BudgetPort`)
- `src/contractiq/ingestion/store.py` (thread lock)
- `src/contractiq/config.py` (serving budget, lease, upload cap)
- `pyproject.toml` (FastAPI, uvicorn, httpx, python-multipart)
- `tests/test_boundary.py` (the API package is on the gold-import boundary)
- `tests/test_phase8_serving.py`
- `README.md`
- `docs/PRODUCTION_READINESS.md`

Prompt v001, the lexicon, evaluation, gold, historical experiment outputs, and the price table were not edited.

## Tests

`tests/test_phase8_serving.py` uses FastAPI's test client, fake models, and temporary SQLite files. The full suite after this phase is `198 passed`. The previous `184 passed` remain in that total.
