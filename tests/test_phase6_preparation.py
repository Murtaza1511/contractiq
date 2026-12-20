"""Phase 6 drafts stay out of production extraction and out of the gold labels."""

import ast
import csv
import hashlib
from pathlib import Path

import pytest

from contractiq.config import PROMPT_VERSION
from contractiq.extraction.prompt import load_prompt

ROOT = Path(__file__).resolve().parents[1]
PHASE = ROOT / "experiments/prompt_improvement/phase_6"
PRODUCTION = ROOT / "prompts/extraction"
V001_SHA1 = "d4383e7256986c65d8e7a6ab9e2406ee1755b113"
REQUIRED = {
    "aura_systems_zanotti_east",
    "multi_party_agreement",
    "missing_additional_entity",
    "incorrect_name_boundary",
    "defined_contractual_alias",
    "substantive_parenthetical",
    "genuine_collective_label",
    "multiple_document_occurrences",
    "signature_related_date",
    "introductory_agreement_date",
    "written_month_date",
    "explicit_date_missed",
    "ambiguous_numeric_date",
    "incomplete_or_uncertain_gold",
    "explicit_effective_date_clause",
    "introductory_paragraph_date",
    "inferred_explicit_date",
    "inferred_from_term",
    "date_present_not_extracted",
    "no_explicit_date",
    "date_absent_or_uncertain",
}


def test_production_prompt_is_still_v001():
    assert PROMPT_VERSION == "v001"
    installed = sorted(path.name for path in PRODUCTION.iterdir() if path.is_file())
    assert installed == ["v001.md", "v001_lexicon.json"]
    digest = hashlib.sha1((PRODUCTION / "v001.md").read_bytes()).hexdigest()
    assert digest == V001_SHA1
    assert load_prompt("v001").version == "v001"


@pytest.mark.skipif(
    not (PHASE / "prompt_v001_baseline.md").is_file(),
    reason="Local research artefact experiments/prompt_improvement/phase_6/prompt_v001_baseline.md is absent. Default CI does not publish experiments/. Production prompt freeze is still checked.",
)
def test_phase6_baseline_matches_production_prompt():
    assert (PHASE / "prompt_v001_baseline.md").read_bytes() == (PRODUCTION / "v001.md").read_bytes()


@pytest.mark.skipif(
    not (PHASE / "prompt_v002_parties_draft.md").is_file()
    or not (PHASE / "prompt_v003_explicit_dates_draft.md").is_file(),
    reason="Local research artefacts experiments/prompt_improvement/phase_6 prompt drafts are absent. Default CI does not publish experiments/.",
)
def test_drafts_are_not_installed_and_do_not_derive_expiration():
    for name in ("prompt_v002_parties_draft.md", "prompt_v003_explicit_dates_draft.md"):
        text = (PHASE / name).read_text(encoding="utf-8")
        assert not (PRODUCTION / name).exists()
        assert "# System" in text and "# User" in text and "# Field" in text
        body = text.split("# System", 1)[1]
        assert "expiration = " not in body.casefold()
        assert "add the term" not in body.casefold()
        assert "add the duration" not in body.casefold()
    parties = (PHASE / "prompt_v002_parties_draft.md").read_text(encoding="utf-8")
    dates = (PHASE / "prompt_v003_explicit_dates_draft.md").read_text(encoding="utf-8")
    assert "Do not collapse a multi-party agreement into a single party." in parties
    assert "substantive information" in parties
    assert "collective label" in parties
    assert "Do not calculate a date from a duration" in dates
    assert "Do not use inferred for a date." in dates
    assert "Agreement date, effective date, and expiration date are different fields." in dates


@pytest.mark.skipif(
    not (PHASE / "failure_examples.csv").is_file()
    or not (PHASE / "prompt_v002_parties_draft.md").is_file()
    or not (PHASE / "prompt_v003_explicit_dates_draft.md").is_file(),
    reason="Local research artefacts experiments/prompt_improvement/phase_6 drafts or failure_examples.csv are absent. Default CI does not publish experiments/.",
)
def test_drafts_do_not_contain_failure_example_labels():
    rows = list(csv.DictReader((PHASE / "failure_examples.csv").open(encoding="utf-8")))
    assert {row["failure_category"] for row in rows} >= REQUIRED
    bodies = []
    for name in ("prompt_v002_parties_draft.md", "prompt_v003_explicit_dates_draft.md"):
        text = (PHASE / name).read_text(encoding="utf-8")
        bodies.append(text.split("# System", 1)[1])
    combined = "\n".join(bodies)
    for row in rows:
        assert row["document_id"] not in combined
        assert row["contract_id"] not in combined
        for column in ("gold_value", "stored_prediction"):
            value = " ".join(row[column].split())
            if len(value) >= 12:
                assert value not in combined


def test_extraction_package_does_not_mention_the_failure_file():
    extraction = ROOT / "src/contractiq/extraction"
    violations = []
    for path in extraction.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "failure_examples" in text or "phase_6" in text:
            violations.append(path.name)
        tree = ast.parse(text)
        for node in ast.walk(tree):
            module = ""
            if isinstance(node, ast.ImportFrom) and node.module:
                module = node.module
            elif isinstance(node, ast.Import):
                module = " ".join(alias.name for alias in node.names)
            if module.startswith(("contractiq.gold", "contractiq.evaluation")):
                violations.append(f"{path.name} imports {module}")
    assert violations == []
