#!/bin/sh
# Run the test suite. Does not call a provider.
# The CUAD corpus is gitignored and must not be uploaded to hosted CI.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
PYTHON=${PYTHON:-python}
# Child processes do not inherit pytest's pythonpath setting.
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:${PYTHONPATH}}"

CORPUS_TESTS="
tests/test_gold.py::test_checksums_match_the_downloaded_files
tests/test_gold.py::test_contract_ids_join_csv_to_both_json_splits
tests/test_gold.py::test_empty_clauses_multiple_answers_and_presence_consistency
tests/test_gold.py::test_dev_manifest_is_82_and_sealed_from_test
tests/test_parsing_and_ingestion.py::test_pdfium_reads_real_cuad_pdfs_with_stable_offsets
tests/test_parsing_and_ingestion.py::test_pdfplumber_also_reads_the_same_files
tests/test_parsing_and_ingestion.py::test_ingestion_hashes_and_identifies_without_labels
"

if [ ! -d experiments ]; then
  echo "Local experiments/ artefacts are absent. Historical research-artifact tests will skip with an explicit reason."
fi

if [ -f data/raw/cuad/master_clauses.csv ] && [ -f data/manifests/dev_split.json ]; then
  echo "CUAD corpus is present. Running the full suite."
  "$PYTHON" -m pytest -o addopts= --tb=short -q
  exit $?
fi

echo "CUAD corpus is absent. Hosted CI cannot load gitignored contract files."
echo "Running every test that does not require the corpus. The full local suite remains required before release."
# shellcheck disable=SC2086
"$PYTHON" -m pytest -o addopts= --tb=short -q \
  --deselect tests/test_gold.py::test_checksums_match_the_downloaded_files \
  --deselect tests/test_gold.py::test_contract_ids_join_csv_to_both_json_splits \
  --deselect tests/test_gold.py::test_empty_clauses_multiple_answers_and_presence_consistency \
  --deselect tests/test_gold.py::test_dev_manifest_is_82_and_sealed_from_test \
  --deselect tests/test_parsing_and_ingestion.py::test_pdfium_reads_real_cuad_pdfs_with_stable_offsets \
  --deselect tests/test_parsing_and_ingestion.py::test_pdfplumber_also_reads_the_same_files \
  --deselect tests/test_parsing_and_ingestion.py::test_ingestion_hashes_and_identifies_without_labels
