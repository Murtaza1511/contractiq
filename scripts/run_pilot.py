"""Run the 10-contract pilot on Luna, Terra, and the always-no baseline.

This script is the only entry point that calls a model. It reads the frozen
development manifest and does not rewrite it. It does not open test.json.
Pass --run to spend budget. Without that flag it prints the cost projection
and exits.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contractiq.catalog.fields import load_catalog
from contractiq.config import OUTPUT_TOKEN_RESERVE, get_settings
from contractiq.cost import estimate_cost
from contractiq.evaluation.context_recall import context_recall
from contractiq.evaluation.dev_gold import load_development_gold
from contractiq.evaluation.metrics import GoldAnswer, ScoreAttempt, ScoreDocument, score_experiment
from contractiq.evaluation.report import score_payload, write_model_comparison, write_report
from contractiq.extraction.budget import BudgetController
from contractiq.extraction.context import FullDocumentContext, LexicalContext, SlidingWindowContext, load_lexicon
from contractiq.extraction.errors import ProviderError
from contractiq.extraction.openrouter import OpenRouterModel
from contractiq.extraction.pipeline import HALT_CLASSIFICATIONS, ExtractionPipeline
from contractiq.extraction.prompt import load_prompt, render_user
from contractiq.extraction.store import ExperimentStore
from contractiq.extraction.tokens import estimate_tokens
from contractiq.gold.integrity import load_checksums, sha256_file, verify_checksums
from contractiq.gold.manifest import pilot_contract_ids
from contractiq.ingestion.store import DocumentRepository, identify_contract
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.parsing.quality import needs_ocr
from contractiq.schema.models import ExtractedField
from contractiq.schema.states import FieldState

MANIFEST = ROOT / "data" / "manifests" / "dev_split.json"
PILOT = ROOT / "data" / "manifests" / "pilot_10.json"
PDF_CHECKSUMS = ROOT / "data" / "manifests" / "pilot_pdf_checksums.json"
CUAD = ROOT / "data" / "raw" / "cuad"
REPORT_DIR = ROOT / "experiments" / "pilot_10"
COMPARISON_DIR = ROOT / "experiments" / "model_comparison"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the 10-contract OpenRouter pilot.")
    parser.add_argument("--run", action="store_true", help="Send paid extraction requests.")
    args = parser.parse_args()
    settings = get_settings()
    if not settings.openrouter_api_key:
        raise SystemExit("OPENROUTER_API_KEY is empty")
    contracts = _pilot_contracts()
    _verify_pdfs()
    catalog = load_catalog()
    prompt = load_prompt(settings.prompt_version)
    if prompt.version != settings.prompt_version:
        raise SystemExit("prompt version mismatch")
    client = OpenRouterModel(
        api_key=settings.openrouter_api_key,
        base_url=settings.openrouter_base_url,
        max_retries=settings.max_retries,
        max_completion_tokens=OUTPUT_TOKEN_RESERVE,
    )
    try:
        support = client.verify_structured_output(
            [settings.primary_model, settings.comparison_model],
            timeout_s=settings.request_timeout_s,
        )
    except ProviderError as exc:
        raise SystemExit(f"structured output check failed: {exc}") from exc
    print("structured output parameters verified for both aliases")
    for model_id, params in support.items():
        print(f"  {model_id}: response_format={ 'response_format' in params } structured_outputs={ 'structured_outputs' in params }")

    prepared = _prepare(contracts, settings, prompt.version)
    gold = load_development_gold(
        CUAD / "master_clauses.csv",
        CUAD / "train_separate_questions.json",
        [item["contract_id"] for item in contracts],
        {item["contract_id"] for item in json.loads(MANIFEST.read_text(encoding="utf-8"))["dev"]},
    )
    gold_by_contract = {
        item.contract_id: _gold_answers(item, catalog) for item in gold
    }
    projection = _project(prepared, [settings.primary_model, settings.comparison_model], prompt, settings)
    print(f"conservative projection for both models: ${projection['reserved_usd']}")
    print(f"snapshot projection without the safety multiplier: ${projection['snapshot_usd']}")
    if not args.run:
        print("dry run only. Pass --run to send requests.")
        return
    if Decimal(projection["snapshot_usd"]) > settings.pilot_budget_usd:
        raise SystemExit("snapshot projection exceeds the $5 pilot cap; no extraction request was sent")

    batch = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    work = ROOT / "data" / "processed" / "pilot10" / batch
    store = ExperimentStore(work / "experiments.sqlite")
    budget = BudgetController(
        pilot_cap_usd=settings.pilot_budget_usd,
        dev_cap_usd=settings.dev_eval_budget_usd,
        safety_multiplier=settings.cost_safety_multiplier,
        output_token_reserve=OUTPUT_TOKEN_RESERVE,
    )
    experiments = []
    request_rows = []
    skipped_models = []
    experiments.append(
        _score_baseline(prepared, gold_by_contract, catalog, store, batch, settings, prompt.version)
    )
    stop_all = False
    for name, model_id in (
        ("luna", settings.primary_model),
        ("terra", settings.comparison_model),
    ):
        if stop_all:
            reason = "an earlier request halted the pilot before this model was called"
            print(f"skipped {name}; {reason}")
            skipped_models.append({"name": name, "requested_model": model_id, "reason": reason})
            continue
        print(f"starting {name} {model_id}")
        run_id = f"{batch}-{name}"
        pipeline = ExtractionPipeline(
            model=client,
            catalog=catalog,
            prompt=prompt,
            budget=budget,
            requested_model=model_id,
            timeout_s=settings.request_timeout_s,
            ocr_min_alnum_chars=settings.ocr_min_alnum_chars,
            schema_version=settings.schema_version,
            store=store,
            run_id=run_id,
        )
        store.create_run(
            _run_row(
                run_id,
                model_id,
                settings,
                prompt.version,
                prepared[0].parser_name,
                prepared[0].parser_version,
                prompt.content_sha1,
            )
        )
        documents = []
        for index, item in enumerate(prepared, start=1):
            print(f"  {name} {index}/{len(prepared)} {item.contract_id}")
            if item.skip_status is not None:
                documents.append(_skipped_score_document(item, catalog))
                continue
            extraction = pipeline.extract_document(
                document_id=item.document_id,
                contract_id=item.contract_id,
                parsed=item.parsed,
                context=item.bundle,
            )
            _write_raw(work / "raw", extraction.attempts)
            scored = _score_document(item, extraction)
            scored.context_recall = _recall(item, gold_by_contract)
            documents.append(scored)
            request_rows.extend(_request_rows(name, extraction.attempts))
            if extraction.halt and any(attempt.error_class in HALT_CLASSIFICATIONS for attempt in extraction.attempts):
                stop_all = True
                print(f"  halted on {extraction.attempts[-1].error_class}")
                break
            if extraction.status == "budget_exhausted":
                print("  budget exhausted; no further requests for this model")
                break
        store.finish_run(
            run_id,
            status="halted" if stop_all else "finished",
            spent_usd=str(budget.spent_usd),
            finished_at=datetime.now(UTC).isoformat(),
        )
        # A request rejected before any completion is not an extraction.
        # Scoring it would treat a payment or routing failure as the model's answer.
        scored_documents = [
            document
            for document in documents
            if document.status in {"needs_ocr", "context_exceeded", "completed"}
            or any(attempt.status == "success" for attempt in document.attempts)
        ]
        experiments.append(
            score_experiment(
                name=name,
                requested_model=model_id,
                documents=scored_documents,
                gold_by_contract=gold_by_contract,
                field_ids=[spec.field_id for spec in catalog.active_fields],
            )
        )
    paired_ids = None
    model_experiments = [item for item in experiments if item.name != "always-no"]
    if len(model_experiments) == 2:
        paired_ids = _paired_contract_ids(prepared, model_experiments)
    payload = {
        "batch_id": batch,
        "contracts_requested": [item["contract_id"] for item in contracts],
        "prompt_version": prompt.version,
        "schema_version": settings.schema_version,
        "context_strategy": settings.context_strategy,
        "temperature": None,
        "temperature_note": (
            "Temperature is not sent. The models index does not list it for these aliases, "
            "and require_parameters returns 404 when it is included."
        ),
        "parser": prepared[0].parser_name if prepared else None,
        "pilot_budget_usd": str(settings.pilot_budget_usd),
        "spent_usd": str(budget.spent_usd),
        "projection": projection,
        "models_verified": {model_id: params for model_id, params in support.items()},
        "experiments": [score_payload(item) for item in experiments],
        "paired_contract_count": None if paired_ids is None else len(paired_ids),
        "requests": request_rows,
        "skipped_models": skipped_models,
        "sealed_test_accessed": False,
        "cost_note": (
            "provider_usd is the sum of costs returned by the provider. "
            "estimated_usd and debited_usd are budget-control figures and are not API expenditure."
        ),
    }
    write_report(REPORT_DIR, payload)
    write_report(REPORT_DIR / batch, payload)
    write_model_comparison(COMPARISON_DIR, payload)
    store.close()
    print(f"wrote {REPORT_DIR / 'report.json'}")
    print(f"spent ${budget.spent_usd} of pilot cap ${settings.pilot_budget_usd}")
    for item in experiments:
        print(
            f"{item.name}: contracts={item.contracts_scored} macro_f1={item.macro_f1} "
            f"micro_f1={item.micro_f1} provider_usd={item.provider_usd} actual={item.actual_model_ids}"
        )


class Prepared:
    def __init__(self, contract_id, document_id, filename, parsed, bundle, skip_status, parser_name, parser_version, shown_text):
        self.contract_id = contract_id
        self.document_id = document_id
        self.filename = filename
        self.parsed = parsed
        self.bundle = bundle
        self.skip_status = skip_status
        self.parser_name = parser_name
        self.parser_version = parser_version
        self.shown_text = shown_text


def _pilot_contracts() -> list[dict]:
    if not PILOT.is_file():
        raise SystemExit("pilot_10.json is missing. Run python scripts/download_pilot_pdfs.py")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    pilot = json.loads(PILOT.read_text(encoding="utf-8"))
    if pilot.get("source_manifest_sha256") != sha256_file(MANIFEST):
        raise SystemExit("dev_split.json hash does not match pilot_10.json; the frozen manifest changed")
    expected = pilot_contract_ids([item["contract_id"] for item in manifest["dev"]])
    found = [item["contract_id"] for item in pilot["contracts"]]
    if found != expected:
        raise SystemExit("pilot_10.json is not the first 10 frozen development contracts")
    dev_train = {item["contract_id"] for item in manifest["dev_train"]}
    if set(found) & dev_train:
        raise SystemExit("pilot contracts overlap dev_train")
    return pilot["contracts"]


def _verify_pdfs() -> None:
    problems = verify_checksums(CUAD, load_checksums(PDF_CHECKSUMS))
    if problems:
        raise SystemExit("pilot PDF checksums failed:\n" + "\n".join(problems))


def _prepare(contracts, settings, prompt_version) -> list[Prepared]:
    parser = PdfiumParser()
    repository = DocumentRepository(
        ROOT / "data" / "processed" / "pilot10" / "documents.sqlite",
        ROOT / "data" / "processed" / "pilot10" / "blobs",
    )
    known = {item["contract_id"] for item in contracts}
    strategy = _strategy(settings.context_strategy, prompt_version)
    catalog = load_catalog()
    prepared: list[Prepared] = []
    try:
        for entry in contracts:
            path = _pdf_path(entry)
            contract_id = identify_contract(path.name, known)
            if contract_id != entry["contract_id"]:
                raise SystemExit(f"PDF {path.name} did not identify as {entry['contract_id']}")
            metadata = repository.add_pdf(path, cuad_contract_id=contract_id)
            parsed = parser.parse(path)
            if needs_ocr(parsed, min_alnum_chars=settings.ocr_min_alnum_chars):
                prepared.append(
                    Prepared(contract_id, metadata.document_id, path.name, parsed, None, "needs_ocr", parser.name, parser.version, "")
                )
                continue
            bundle = strategy.build(parsed, catalog.active_fields, settings.context_token_budget)
            if not bundle.fits:
                prepared.append(
                    Prepared(
                        contract_id,
                        metadata.document_id,
                        path.name,
                        parsed,
                        bundle,
                        "context_exceeded",
                        parser.name,
                        parser.version,
                        "",
                    )
                )
                continue
            shown = "\n".join(window.shown_text for window in bundle.windows)
            prepared.append(
                Prepared(contract_id, metadata.document_id, path.name, parsed, bundle, None, parser.name, parser.version, shown)
            )
    finally:
        repository.close()
    return prepared


def _strategy(name: str, prompt_version: str):
    if name == "full":
        return FullDocumentContext()
    if name == "sliding":
        return SlidingWindowContext()
    if name == "lexical":
        return LexicalContext(load_lexicon(prompt_version))
    raise SystemExit(f"unknown context strategy {name}")


def _pdf_path(entry: dict) -> Path:
    checksums = load_checksums(PDF_CHECKSUMS)
    for relative, spec in checksums.files.items():
        if normalize_name(relative) == entry["contract_id"] or entry["csv_filename"] in relative:
            return CUAD / relative
        if Path(relative).name == Path(entry["csv_filename"]).name:
            return CUAD / relative
    raise SystemExit(f"no downloaded PDF for {entry['csv_filename']}")


def normalize_name(relative: str) -> str:
    from contractiq.identity import normalize_contract_id

    return normalize_contract_id(Path(relative).name)


def _project(prepared, model_ids, prompt, settings) -> dict:
    snapshot = Decimal("0")
    reserved = Decimal("0")
    fields = load_catalog().active_fields
    for model_id in model_ids:
        for item in prepared:
            if item.skip_status is not None or item.bundle is None:
                continue
            for window in item.bundle.windows:
                user = render_user(prompt, fields, window.shown_text)
                tokens = estimate_tokens(prompt.system) + estimate_tokens(user)
                estimate = estimate_cost(model_id, tokens, OUTPUT_TOKEN_RESERVE)
                if estimate.estimated_usd is None:
                    raise SystemExit(f"no snapshot price for {model_id} at {tokens} input tokens")
                snapshot += estimate.estimated_usd
                reserved += estimate.estimated_usd * settings.cost_safety_multiplier
    return {"snapshot_usd": str(snapshot), "reserved_usd": str(reserved), "calls": "one per window per model"}


def _gold_answers(gold, catalog) -> list[GoldAnswer]:
    answers = []
    for spec in catalog.active_fields:
        csv_field = gold.csv_document.fields[spec.field_id]
        answers.append(
            GoldAnswer(
                field_id=spec.field_id,
                task=spec.task,
                answer=csv_field.answer,
                spans=[span.text for span in csv_field.spans],
                train_spans=gold.train_spans.get(spec.field_id, []),
            )
        )
    return answers


def _score_baseline(prepared, gold_by_contract, catalog, store, batch, settings, prompt_version):
    run_id = f"{batch}-always-no"
    store.create_run(
        _run_row(run_id, "baseline:always-no", settings, prompt_version, prepared[0].parser_name, prepared[0].parser_version)
    )
    documents = []
    for item in prepared:
        fields = [
            ExtractedField(field_id=spec.field_id, state=FieldState.ABSENT) for spec in catalog.active_fields
        ]
        recall = _recall(item, gold_by_contract)
        documents.append(
            ScoreDocument(
                contract_id=item.contract_id,
                fields=fields,
                issues=[],
                attempts=[],
                context_recall=recall,
                duration_ms=0,
                status="baseline",
            )
        )
        store.save_document(
            {
                "run_id": run_id,
                "document_id": item.document_id,
                "contract_id": item.contract_id,
                "status": "baseline",
                "context_strategy": settings.context_strategy,
                "context_token_estimate": None if item.bundle is None else item.bundle.estimated_tokens,
                "context_coverage": None if item.bundle is None else item.bundle.coverage,
                "duration_ms": 0,
                "validation_json": "[]",
            }
        )
    store.finish_run(run_id, status="finished", spent_usd="0", finished_at=datetime.now(UTC).isoformat())
    return score_experiment(
        name="always-no",
        requested_model="baseline:always-no",
        documents=documents,
        gold_by_contract=gold_by_contract,
        field_ids=[spec.field_id for spec in catalog.active_fields],
    )


def _skipped_score_document(item, catalog) -> ScoreDocument:
    detail = item.skip_status or "skipped"
    return ScoreDocument(
        contract_id=item.contract_id,
        fields=[
            ExtractedField(field_id=spec.field_id, state=FieldState.EXTRACTION_FAILED, failure_detail=detail)
            for spec in catalog.active_fields
        ],
        issues=[],
        attempts=[],
        context_recall=None,
        duration_ms=0,
        status=detail,
    )


def _score_document(item, extraction) -> ScoreDocument:
    return ScoreDocument(
        contract_id=item.contract_id,
        fields=extraction.fields,
        issues=extraction.issues,
        attempts=[
            ScoreAttempt(
                repair=attempt.repair,
                status=attempt.status,
                error_class=attempt.error_class,
                schema_valid=attempt.schema_valid,
                input_tokens=attempt.input_tokens,
                output_tokens=attempt.output_tokens,
                provider_usd=attempt.provider_usd,
                estimated_usd=attempt.estimated_usd,
                debited_usd=attempt.debited_usd,
                duration_ms=attempt.duration_ms,
                requested_model=attempt.requested_model,
                actual_model=attempt.actual_model,
                generation_id=attempt.generation_id,
                provider=attempt.provider,
                document_id=attempt.document_id,
                request_id=attempt.request_id,
            )
            for attempt in extraction.attempts
        ],
        context_recall=None,
        duration_ms=extraction.duration_ms,
        status=extraction.status,
    )


def _recall(item, gold_by_contract) -> float | None:
    if not item.shown_text:
        return None
    spans = [span for answer in gold_by_contract[item.contract_id] for span in answer.train_spans]
    measured = context_recall(spans, item.shown_text)
    return measured.recall


def _run_row(run_id, model_id, settings, prompt_version, parser_name, parser_version, prompt_sha1: str = "") -> dict:
    row = {
        "run_id": run_id,
        "requested_model": model_id,
        "prompt_version": prompt_version,
        "schema_version": settings.schema_version,
        "parser_name": parser_name,
        "parser_version": parser_version,
        "context_strategy": settings.context_strategy,
        "pilot_budget_usd": str(settings.pilot_budget_usd),
        "dev_budget_usd": str(settings.dev_eval_budget_usd),
        "status": "running",
        "spent_usd": None,
        "started_at": datetime.now(UTC).isoformat(),
        "finished_at": None,
    }
    if prompt_sha1:
        row["prompt_sha1"] = prompt_sha1
    return row


def _request_rows(experiment: str, attempts) -> list[dict]:
    rows = []
    for attempt in attempts:
        rows.append(
            {
                "experiment": experiment,
                "request_id": attempt.request_id,
                "document_id": attempt.document_id,
                "generation_id": attempt.generation_id,
                "requested_model": attempt.requested_model,
                "actual_model": attempt.actual_model,
                "provider": attempt.provider,
                "status": attempt.status,
                "error_class": attempt.error_class,
                "repair": attempt.repair,
                "input_tokens": attempt.input_tokens,
                "output_tokens": attempt.output_tokens,
                "estimated_usd": attempt.estimated_usd,
                "provider_usd": attempt.provider_usd,
                "debited_usd": attempt.debited_usd,
                "duration_ms": attempt.duration_ms,
                "schema_valid": attempt.schema_valid,
                "error_detail": attempt.error_detail,
                "reconciliation_note": attempt.reconciliation_note,
            }
        )
    return rows


def _write_raw(directory: Path, attempts) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for attempt in attempts:
        if not attempt.content:
            continue
        (directory / f"{attempt.request_id}.json").write_text(attempt.content, encoding="utf-8")


def _paired_contract_ids(prepared, experiments) -> list[str]:
    del prepared, experiments
    return []


if __name__ == "__main__":
    main()
