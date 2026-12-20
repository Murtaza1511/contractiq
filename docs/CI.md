# Continuous integration

Hosted CI runs from a clean checkout of this repository. It does not use local `experiments/`, raw CUAD files, developer SQLite databases, provider credentials, or AWS credentials.

The workflow is [`.github/workflows/ci.yml`](../.github/workflows/ci.yml). Secret scanning, static checks, tests, dependency audit, and the container build are separate jobs.

## Package installation

Runtime dependencies are installed from the hashed lock:

```bash
python -m pip install --require-hashes --no-deps -r requirements.lock
python -m pip install --require-hashes --no-deps -r requirements-ci.lock
python -m pip install --no-deps --no-build-isolation .
```

`requirements-ci.lock` includes pytest, PyYAML, and a hashed setuptools pin. The project install uses `--no-deps` so it does not replace the locked runtime packages. `--no-build-isolation` uses the already installed setuptools instead of fetching an unpinned build dependency.

pytest can import `contractiq` through `pythonpath = ["src"]` in `pyproject.toml`. Child processes started by tests do not inherit that setting. Hosted CI therefore installs the project into the same interpreter. `scripts/ci/run_tests.sh` also sets `PYTHONPATH` to `src` so subprocess checks can import `contractiq` when the CI script is used.

The production image still uses `PYTHONPATH=/app/src`. It does not install the package into the image virtualenv.

## Default hosted test suite

`scripts/ci/run_tests.sh` runs pytest with an empty provider key.

When `data/raw/cuad/master_clauses.csv` is absent, the script deselects these seven CUAD corpus tests:

- `tests/test_gold.py::test_checksums_match_the_downloaded_files`
- `tests/test_gold.py::test_contract_ids_join_csv_to_both_json_splits`
- `tests/test_gold.py::test_empty_clauses_multiple_answers_and_presence_consistency`
- `tests/test_gold.py::test_dev_manifest_is_82_and_sealed_from_test`
- `tests/test_parsing_and_ingestion.py::test_pdfium_reads_real_cuad_pdfs_with_stable_offsets`
- `tests/test_parsing_and_ingestion.py::test_pdfplumber_also_reads_the_same_files`
- `tests/test_parsing_and_ingestion.py::test_ingestion_hashes_and_identifies_without_labels`

Those tests remain part of the local full suite when the corpus is present. Hosted CI does not download CUAD.

Docker-dependent PostgreSQL and S3-compatible tests skip when Docker is unavailable. That skip is existing behaviour. It is not a substitute for running those tests on a machine with Docker.

## Historical research artefacts

`experiments/` stays gitignored. It can contain generation ids and stored predictions. Default CI does not publish that directory.

These tests read local research artefacts. When the files are absent they skip with an explicit reason:

| Test | Required local artefact |
| --- | --- |
| `tests/test_evaluation_audit.py::test_audit_published_scores_still_reconcile` | `experiments/model_comparison/v2/report.json` and related v1/v2 files |
| `tests/test_evaluation_v21.py::test_v21_stored_pilot_keeps_v2_party_counts` | `experiments/model_comparison/v2_1/model_metrics.json` |
| `tests/test_evaluation_v21.py::test_v1_and_v2_artifact_hashes_are_unchanged` | Historical files listed in `HISTORICAL_SHA1` |
| `tests/test_experiment_6a_metrics.py::test_party_draft_keeps_the_v001_field_template` | `experiments/prompt_improvement/phase_6/prompt_v002_parties_draft.md` |
| `tests/test_experiment_6b_metrics.py::test_date_draft_keeps_v001_fields_and_does_not_add_party_rules` | `experiments/prompt_improvement/phase_6/prompt_v003_explicit_dates_draft.md` |
| `tests/test_phase6_preparation.py::test_phase6_baseline_matches_production_prompt` | `experiments/prompt_improvement/phase_6/prompt_v001_baseline.md` |
| `tests/test_phase6_preparation.py::test_drafts_are_not_installed_and_do_not_derive_expiration` | Phase 6 prompt drafts |
| `tests/test_phase6_preparation.py::test_drafts_do_not_contain_failure_example_labels` | Phase 6 drafts and `failure_examples.csv` |

Coverage implications:

- Evaluation comparison logic, v2.1 rules, party-set scoring, and date scoring still run in default CI.
- Production prompt v001 freeze still runs in default CI.
- Reconciliation against stored research reports, historical artifact hashes, and rejected prompt drafts runs only on a research machine that still has `experiments/`.
- Published figures in the research reports are not recomputed by hosted CI.

A skip is not a pass of the historical audit. The full local suite remains required before a research claim that depends on those artefacts.

## What hosted CI does not prove

A green hosted run does not mean the system is production-ready. It does not score the sealed CUAD test split, call a model provider, or deploy AWS.
