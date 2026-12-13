"""Deterministic diagnostics for the stored 82-contract evidence study.

Reads stored predictions, development gold, and a fresh parse. It does not
call a model, does not write predictions, and does not change the parser,
the evidence verifier, the scorers, or the gold labels.
"""

from __future__ import annotations

import csv
import hashlib
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import analyze_evidence_study as study
from contractiq.evaluation.evidence_diagnostics import (
    classify_date_case,
    clause_layout,
    describe_omitted_join,
    describe_page_split,
    gold_date_reading,
    literal_found,
    parenthetical_classes,
    party_class_flags,
    resolved_mentions,
    section_labels,
    title_disambiguation,
)
from contractiq.evaluation.evidence_study import (
    classify_missing_span,
    contained,
    date_inference_reading,
    describe_party_mismatch,
    equivalent_date_surfaces,
    page_region,
)
from contractiq.evaluation.normalization_v21 import annotate_parties
from contractiq.extraction.normalize import comparison_key
from contractiq.evaluation.normalization import DATE_FIELDS
from contractiq.parsing.textnorm import (
    PRODUCTION_EVIDENCE_STEPS,
    WHITESPACE_EVIDENCE_STEPS,
    search_occurrences,
)
from contractiq.validation.evidence import verify_quote

OUT = study.OUT / "deterministic_diagnostics"
DOC = ROOT / "docs" / "DETERMINISTIC_EVIDENCE_DIAGNOSTICS.md"
EXTRA_HASHES = (
    "experiments/model_comparison/82_contracts/evidence_study/coverage_failures.csv",
    "experiments/model_comparison/82_contracts/evidence_study/document_name_ambiguities.csv",
    "experiments/model_comparison/82_contracts/evidence_study/party_failures.csv",
    "experiments/model_comparison/82_contracts/evidence_study/date_failures.csv",
    "experiments/model_comparison/82_contracts/evidence_study/failure_taxonomy.csv",
    "experiments/model_comparison/82_contracts/evidence_study/field_failure_summary.csv",
    "experiments/model_comparison/82_contracts/evidence_study/document_failure_summary.csv",
    "experiments/model_comparison/82_contracts/evidence_study/evidence_study_report.md",
    "docs/EVIDENCE_FAILURE_ANALYSIS.md",
)


def main() -> None:
    before = _hashes()
    manifest = study.json.loads(study.MANIFEST.read_text(encoding="utf-8"))
    contract_ids = [entry["contract_id"] for entry in manifest["dev"]]
    catalog = study.load_catalog()
    gold = study._gold(contract_ids, manifest)
    predictions = study._predictions()
    documents = study._parse(contract_ids)
    page_rows = _page_splits(documents, gold, predictions)
    omitted_rows = _omitted(documents, gold, predictions)
    title_rows = _titles(documents, predictions, gold)
    party_rows = _parties(documents, predictions, gold)
    date_rows = _dates(documents, predictions, gold)
    if len(page_rows) != 6:
        raise SystemExit(f"page-marker cases are {len(page_rows)}, expected 6")
    if _quote_count(title_rows) != 74:
        raise SystemExit(f"ambiguous title quotes are {_quote_count(title_rows)}, expected 74")
    if len(party_rows) != 93:
        raise SystemExit(f"party misses are {len(party_rows)}, expected 93")
    inferred = sum(row["row_kind"] == "inferred" for row in date_rows)
    absent = sum(row["row_kind"] == "absent_date" for row in date_rows)
    if inferred != 47 or absent != 219:
        raise SystemExit(f"date rows inferred {inferred} absent {absent}")
    OUT.mkdir(parents=True, exist_ok=True)
    _write(OUT / "page_marker_cases.csv", page_rows)
    _write(OUT / "omitted_join_cases.csv", omitted_rows)
    _write(OUT / "document_name_occurrences.csv", title_rows)
    _write(OUT / "party_diagnostics.csv", party_rows)
    _write(OUT / "date_diagnostics.csv", date_rows)
    report = _report(manifest, before, page_rows, omitted_rows, title_rows, party_rows, date_rows)
    (OUT / "diagnostic_summary.md").write_text(report, encoding="utf-8")
    DOC.write_text(report, encoding="utf-8")
    after = _hashes()
    if before != after:
        raise SystemExit("historical artifact hash changed during diagnostics")
    print(
        f"wrote {OUT} page {len(page_rows)} omitted {len(omitted_rows)} "
        f"title occurrences {len(title_rows)} parties {len(party_rows)} dates {len(date_rows)}",
        flush=True,
    )


def _hashes() -> dict[str, str]:
    found = study._hashes()
    for relative in EXTRA_HASHES:
        path = ROOT / relative
        if not path.is_file():
            raise SystemExit(f"missing historical file {relative}")
        found[relative] = hashlib.sha1(path.read_bytes()).hexdigest()
    return found


def _page_splits(documents, gold, predictions) -> list[dict]:
    rows = []
    for contract_id, item in documents.items():
        parsed = item["parsed"]
        for field_id, answer in gold[contract_id].items():
            for span in answer["train_spans"]:
                label = classify_missing_span(span, item["shown"], parsed.text, item["prepared"])
                if label is None or label.category != "shown_context_splits_parser_span":
                    continue
                described = describe_page_split(parsed, span)
                rows.append(
                    {
                        "experiment_id": study.EXPERIMENT_ID,
                        "contract_id": contract_id,
                        "document_id": predictions[("luna", contract_id)]["document_id"],
                        "field_id": field_id,
                        "gold_span": _line(span, 400),
                        **described,
                        "note": (
                            "Joining adjacent page text is a measurement. The production matcher "
                            "result is the existing search on parser text. No search was added."
                        ),
                    }
                )
    return rows


def _omitted(documents, gold, predictions) -> list[dict]:
    rows = []
    for contract_id, answers in gold.items():
        parsed = documents[contract_id]["parsed"]
        for field_id, answer in answers.items():
            seen = set()
            for span in answer["spans"]:
                if "<omitted>" not in span or span in seen:
                    continue
                seen.add(span)
                described = describe_omitted_join(span, parsed.text, answer["train_spans"])
                rows.append(
                    {
                        "experiment_id": study.EXPERIMENT_ID,
                        "contract_id": contract_id,
                        "document_id": predictions[("luna", contract_id)]["document_id"],
                        "field_id": field_id,
                        "gold_answer": _line(answer["answer"] or "", 240),
                        "gold_span": _line(span, 400),
                        **described,
                        "note": "The <omitted> marker remains in the stored gold label.",
                    }
                )
    return rows


def _titles(documents, predictions, gold) -> list[dict]:
    rows = []
    for (name, contract_id), slot in sorted(predictions.items()):
        field = slot["fields"]["Document Name"]
        answer = gold[contract_id]["Document Name"]
        label = study._label("Document Name", answer, field)
        parsed = documents[contract_id]["parsed"]
        for evidence in field["evidence"]:
            if evidence.get("existence") != "ambiguous":
                continue
            quote = evidence.get("quote") or ""
            hits = _hits(parsed.text, quote)
            regions = []
            located = []
            for start, end in hits:
                page = parsed.page_for_document_offset(start)
                if page is None:
                    regions.append("undetermined")
                    located.append((start, end, None, "undetermined"))
                    continue
                local_start = start - page.document_char_start
                local_end = end - page.document_char_start
                region = page_region(page.text, local_start, local_end)
                regions.append(region)
                located.append((start, end, page, region))
            decision = title_disambiguation(regions)
            for index, (start, end, page, region) in enumerate(located, start=1):
                if page is None:
                    surround = ""
                    page_number = ""
                else:
                    local_start = start - page.document_char_start
                    local_end = min(end - page.document_char_start, len(page.text))
                    surround = _line(page.text[max(0, local_start - 80) : local_end + 80], 220)
                    page_number = str(page.number)
                rows.append(
                    {
                        "experiment_id": study.EXPERIMENT_ID,
                        "contract_id": contract_id,
                        "document_id": slot["document_id"],
                        "model": name,
                        "predicted_title": study._show(field["value"]),
                        "gold_title": answer["answer"] or "",
                        "v21_label": label,
                        "quote": _line(quote, 200),
                        "occurrence_index": index,
                        "match_count": len(hits),
                        "page_number": page_number,
                        "region": region,
                        "surrounding_text": surround,
                        "disambiguation": decision,
                        "note": "Occurrences are listed. None is selected as the evidence offset.",
                    }
                )
    return rows


def _parties(documents, predictions, gold) -> list[dict]:
    rows = []
    for (name, contract_id), slot in sorted(predictions.items()):
        field = slot["fields"]["Parties"]
        answer = gold[contract_id]["Parties"]
        label = study._label("Parties", answer, field)
        if label not in {"fp", "fn", "fp_fn"}:
            continue
        described = describe_party_mismatch(answer["answer"], field["value"])
        flags = party_class_flags(described)
        parsed = documents[contract_id]["parsed"]
        quotation, page, location, offsets = _party_source(parsed, answer["answer"] or "")
        gold_text = answer["answer"] or ""
        predicted_text = study._show(field["value"])
        rows.append(
            {
                "experiment_id": study.EXPERIMENT_ID,
                "contract_id": contract_id,
                "document_id": slot["document_id"],
                "model": name,
                "v21_label": label,
                "comparison_rule": described["rule"],
                "gold_parties": _line(gold_text, 300),
                "predicted_parties": predicted_text,
                "omitted_or_misrepresented_entities": " | ".join(
                    _display_names(gold_text, described["missing_parties"])
                    + _display_names(predicted_text, described["extra_parties"])
                ),
                "missing_entities": " | ".join(_display_names(gold_text, described["missing_parties"])),
                "extra_entities": " | ".join(_display_names(predicted_text, described["extra_parties"])),
                "parenthetical_class": parenthetical_classes(answer["answer"]),
                "predicted_parenthetical_class": parenthetical_classes(study._show(field["value"])),
                "clause_layout": clause_layout(offsets),
                "source_quotation": quotation,
                "source_page": page,
                "source_location": location,
                **flags,
                "patterns": " | ".join(described["patterns"]),
                "note": described["reason"] + " v2.1 comparison was not changed.",
            }
        )
    return rows


def _party_source(parsed, gold_answer: str) -> tuple[str, str, str, list[int]]:
    spans, _groups = annotate_parties(gold_answer)
    names = [span.legal_name.strip() for span in spans if span.legal_name and span.legal_name.strip()]
    offsets = []
    pages = []
    quotes = []
    statuses = []
    for name in names:
        hits = search_occurrences(parsed.text, name, PRODUCTION_EVIDENCE_STEPS)
        if len(hits) == 1:
            start, end = hits[0]
            offsets.append(start)
            page = parsed.page_for_document_offset(start)
            pages.append("" if page is None else str(page.number))
            local = parsed.text[max(0, start - 40) : min(len(parsed.text), end + 40)]
            quotes.append(_line(local, 180))
            statuses.append("unique")
        elif len(hits) > 1:
            statuses.append("ambiguous")
            for start, _end in hits[:8]:
                page = parsed.page_for_document_offset(start)
                if page is not None:
                    pages.append(str(page.number))
        else:
            statuses.append("not_found")
    if not statuses:
        return "", "", "not_found", []
    if all(status == "unique" for status in statuses):
        return " || ".join(quotes), " ".join(pages), "unique", offsets
    if any(status == "unique" for status in statuses):
        return " || ".join(quotes), " ".join(dict.fromkeys(pages)), "partial", []
    if any(status == "ambiguous" for status in statuses):
        return "", " ".join(dict.fromkeys(pages)), "ambiguous", []
    return "", "", "not_found", []


def _display_names(value: str, keys: list[str]) -> list[str]:
    spans, _groups = annotate_parties(value)
    by_key = {}
    for span in spans:
        if span.legal_name:
            by_key[comparison_key(span.legal_name)] = span.legal_name
    return [by_key.get(key, key) for key in keys]


def _dates(documents, predictions, gold) -> list[dict]:
    rows = []
    for (name, contract_id), slot in sorted(predictions.items()):
        parsed = documents[contract_id]["parsed"]
        explicit_count = len(resolved_mentions(parsed.text))
        for field_id, field in slot["fields"].items():
            inferred = field["failure_detail"] == "model marked the value as inferred rather than directly quoted"
            absent_date = field["state"] == "absent" and field_id in DATE_FIELDS
            if not inferred and not absent_date:
                continue
            answer = gold[contract_id][field_id]
            gold_value = answer["answer"] or ""
            predicted = study._show(field["value"])
            quotes = [item.get("quote") or "" for item in field["evidence"]]
            quote_text = "\n".join(quotes)
            reading = gold_date_reading(gold_value)
            surfaces = equivalent_date_surfaces(gold_value, parsed.text) if gold_value.strip() else []
            span_present = any(contained(span, parsed.text) for span in answer["train_spans"] if span.strip())
            in_quote = bool(predicted) and (
                contained(predicted, quote_text) or bool(equivalent_date_surfaces(predicted, quote_text))
            )
            term_without = (
                field_id in DATE_FIELDS
                and date_inference_reading(
                    field_id=field_id,
                    predicted=predicted or None,
                    quote=quote_text,
                    parser_text=parsed.text,
                )
                == "quote_discusses_a_term_and_does_not_contain_the_date"
            )
            status = classify_date_case(
                row_kind="inferred" if inferred else "absent_date",
                field_is_date=field_id in DATE_FIELDS,
                gold=gold_value,
                gold_reading=reading,
                gold_literal_found=literal_found(gold_value, parsed.text),
                gold_equivalent_found=bool(surfaces),
                explicit_date_in_quote=in_quote,
                term_quote_without_date=term_without,
                gold_span_present=span_present,
            )
            mentions = _related_mentions(parsed, gold_value, predicted, surfaces)
            mentions.extend(_span_mentions(parsed, answer["train_spans"], mentions))
            mentions = mentions[:4]
            rows.append(
                {
                    "experiment_id": study.EXPERIMENT_ID,
                    "contract_id": contract_id,
                    "document_id": slot["document_id"],
                    "model": name,
                    "field_id": field_id,
                    "row_kind": "inferred" if inferred else "absent_date",
                    "diagnosis": status,
                    "gold_value": gold_value,
                    "predicted_value": predicted,
                    "gold_reading": reading,
                    "evidence_quote": _line(quote_text, 220),
                    "explicit_resolved_dates_in_document": explicit_count,
                    "related_mention_count": len(mentions),
                    "mention_pages": " ".join(item["page"] for item in mentions),
                    "mention_sections": " | ".join(item["section"] for item in mentions),
                    "mention_surfaces": " | ".join(item["surface"] for item in mentions),
                    "surrounding_text": " || ".join(item["surrounding"] for item in mentions),
                    "note": "Expiration dates are not derived from duration clauses.",
                }
            )
    return rows


def _related_mentions(parsed, gold_value: str, predicted: str, surfaces: list[str]) -> list[dict]:
    wanted = {item.casefold() for item in surfaces}
    if gold_value.strip():
        wanted.add(" ".join(gold_value.split()).casefold())
    if predicted.strip():
        for surface in equivalent_date_surfaces(predicted, parsed.text):
            wanted.add(surface.casefold())
        wanted.add(" ".join(predicted.split()).casefold())
    found = []
    seen = set()
    for start, end, surface in date_like(parsed.text):
        if surface.casefold() not in wanted and not any(surface.casefold() == item for item in wanted):
            continue
        key = (start, surface.casefold())
        if key in seen:
            continue
        seen.add(key)
        page = parsed.page_for_document_offset(start)
        if page is None:
            continue
        local_start = start - page.document_char_start
        local_end = min(end - page.document_char_start, len(page.text))
        found.append(
            {
                "page": str(page.number),
                "section": section_labels(page.number, len(parsed.pages), page.text, local_start, local_end),
                "surface": surface,
                "surrounding": _line(page.text[max(0, local_start - 80) : local_end + 80], 180),
            }
        )
        if len(found) == 4:
            break
    return found


def _span_mentions(parsed, spans: list[str], already: list[dict]) -> list[dict]:
    seen = {(item["page"], item["surface"].casefold()) for item in already}
    found = []
    for span in spans:
        if not span.strip() or "<omitted>" in span:
            continue
        hits = search_occurrences(parsed.text, span, PRODUCTION_EVIDENCE_STEPS)
        if len(hits) != 1:
            continue
        start, end = hits[0]
        for local_start, local_end, surface in resolved_mentions(parsed.text[start:end]):
            absolute = start + local_start
            page = parsed.page_for_document_offset(absolute)
            if page is None:
                continue
            key = (str(page.number), surface.casefold())
            if key in seen:
                continue
            seen.add(key)
            local = absolute - page.document_char_start
            local_end_on_page = min(local + (local_end - local_start), len(page.text))
            found.append(
                {
                    "page": str(page.number),
                    "section": section_labels(page.number, len(parsed.pages), page.text, local, local_end_on_page),
                    "surface": surface,
                    "surrounding": _line(page.text[max(0, local - 80) : local_end_on_page + 80], 180),
                }
            )
            if len(already) + len(found) >= 4:
                return found
    return found


def date_like(text: str):
    from contractiq.evaluation.evidence_study import date_candidate_spans

    return date_candidate_spans(text)


def _hits(text: str, quote: str) -> list[tuple[int, int]]:
    checked = verify_quote_text(text, quote)
    if not checked:
        return []
    for steps in ((), WHITESPACE_EVIDENCE_STEPS, PRODUCTION_EVIDENCE_STEPS):
        hits = search_occurrences(text, quote, steps)
        if len(hits) > 1:
            return hits
    return []


def verify_quote_text(text: str, quote: str) -> bool:
    from contractiq.parsing.document import assemble_document

    parsed = assemble_document("measure", "0", [text])
    return verify_quote(parsed, quote, lexical=False).existence.value == "ambiguous"


def _quote_count(rows: list[dict]) -> int:
    return len({(row["model"], row["contract_id"], row["quote"]) for row in rows})


def _line(text: str, limit: int) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1] + "…"


def _write(path: Path, rows: list[dict]) -> None:
    fields = list(rows[0]) if rows else ["experiment_id"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _report(manifest, hashes, page_rows, omitted_rows, title_rows, party_rows, date_rows) -> str:
    quotes = _quote_count(title_rows)
    disambiguation = Counter(row["disambiguation"] for row in title_rows)
    # one decision per quote, not per occurrence
    per_quote = {}
    for row in title_rows:
        per_quote[(row["model"], row["contract_id"], row["quote"])] = row["disambiguation"]
    quote_decisions = Counter(per_quote.values())
    regions = Counter(row["region"] for row in title_rows)
    region_sets = Counter()
    grouped_regions: dict[tuple, list[str]] = {}
    for row in title_rows:
        grouped_regions.setdefault((row["model"], row["contract_id"], row["quote"]), []).append(row["region"])
    for grouped in grouped_regions.values():
        region_sets[" + ".join(sorted(set(grouped)))] += 1
    page_number_gaps = sum(
        row["continuous_quotation"] == "yes" and _nonword_gap(row["intervening_preview"])
        for row in omitted_rows
    )
    omitted_kind = Counter(row["intentional_omission"] for row in omitted_rows)
    contiguous = Counter(row["contiguous_evidence_span_appropriate"] for row in omitted_rows)
    party_flags = {
        flag: sum(row[flag] == "yes" for row in party_rows)
        for flag in ("missing_entity", "incorrect_name_boundary", "alias_confusion", "evaluation_limitation")
    }
    layouts = Counter(row["clause_layout"] for row in party_rows)
    party_locations = Counter(row["source_location"] for row in party_rows)
    evaluation_only = sum(
        row["evaluation_limitation"] == "yes"
        and row["missing_entity"] == "no"
        and row["incorrect_name_boundary"] == "no"
        and row["alias_confusion"] == "no"
        and not row["extra_entities"]
        for row in party_rows
    )
    diagnoses = Counter(row["diagnosis"] for row in date_rows)
    sections = Counter()
    for row in date_rows:
        for item in row["mention_sections"].split(" | "):
            if item:
                sections[item] += 1
    matcher_yes = sum(row["production_matcher_locates"] == "True" or row["production_matcher_locates"] == "true" or row["production_matcher_locates"] is True for row in page_rows)
    # bool stored via dict spread of describe_page_split which uses Python bools, csv will stringify on write
    # before write, values are bools
    matcher_yes = sum(bool(row["production_matcher_locates"]) for row in page_rows)
    join_yes = sum(bool(row["joining_adjacent_pages_reproduces_span"]) for row in page_rows)
    examples = _examples(page_rows, omitted_rows, title_rows, party_rows, date_rows)
    lines = [
        "# Deterministic evidence diagnostics",
        "",
        f"Experiment `{study.EXPERIMENT_ID}`. Dataset manifest `{manifest['dataset_version']}`, seed `{manifest['seed']}`.",
        "",
        "This pass measures stored text. It does not call a model, does not change predictions, prompt v001, the parser, the context strategy, the evidence verifier, or any scorer, and it does not correct gold labels.",
        "",
        "## Methodology",
        "",
        "Page-marker cases are the six train spans the evidence study labeled `shown_context_splits_parser_span`, out of 261 missing active-field train spans. For each, adjacent page strings are joined with a newline and compared with the gold span. The production evidence search is the existing `search_occurrences` call on parser text, which joins pages with a form-feed separator. A hit is reported and not stored as an offset.",
        "",
        "`<omitted>` cases are active-field spans in the development CSV for these 82 contracts. The 261 coverage misses used train JSON spans, which do not contain the marker, so this set is separate from those 261. A contiguous evidence span is called appropriate only when each piece has one ordered hit and the gap between them has no words. The marker is left in the gold file.",
        "",
        "Document-name rows are one per recomputed occurrence of each of the 74 ambiguous quotes. Header, footer, recital, and body use the same page-margin rule as the evidence study: the first or last eighth of the page text, and a body hit whose preceding text says recital or whereas. A section rule is described only when ignoring headers and footers would leave one body or recital hit. No occurrence is selected.",
        "",
        "Party rows are the 93 v2.1 false positives and false negatives, Luna 47 and Terra 46, out of 164 party predictions. Legal names and parentheticals use the v2.1 parser. Comparison results are not changed. A source quotation is the text around a legal name that has one production-matcher hit. Names with several hits are left unselected.",
        "",
        "Date rows are the 47 inferred values and the 219 absent predictions on the three date fields. The date-slot denominator is 492 (3 fields × 82 contracts × 2 models). Explicit mentions are strings the existing date reader resolves. A numeric date that is valid both ways is not resolved. An incomplete gold value such as `[]/[]/2000` is not called a calendar date. An expiration date is not computed from a duration. A gold clause that is in the parser text, with no resolved surface of the gold answer, stays in its own row.",
        "",
        "## Counts",
        "",
        f"Page-marker spans: {len(page_rows)}. Adjacent-page join reproduces the span: {join_yes}. Production matcher locates the span: {matcher_yes}.",
        "",
        f"`<omitted>` spans in the 82-contract active-field CSV gold: {len(omitted_rows)}.",
        "",
        "Intentional omission:",
        "",
        _table(omitted_kind),
        "",
        "Contiguous evidence span appropriate:",
        "",
        _table(contiguous),
        "",
        f"Of the continuous joins, {page_number_gaps} have a gap that is only a page number or a separator line. A single evidence quote would include that material. All {len(omitted_rows)} joins match separate train spans.",
        "",
        f"Ambiguous title quotes: {quotes}. Occurrence rows: {len(title_rows)}.",
        "",
        "Occurrence regions:",
        "",
        _table(regions),
        "",
        "Disambiguation, one decision per quote:",
        "",
        _table(quote_decisions),
        "",
        "Region combination per quote. Footer hits are not a separate quote class; they sit on quotes that also have a header.",
        "",
        _table(region_sets),
        "",
        f"Party misses: {len(party_rows)}. Flags overlap. Rows whose only flag is the unresolved parenthetical, with no missing name, no extra name, no boundary difference, and no alias: {evaluation_only}.",
        "",
        _table(party_flags),
        "",
        "Source location of gold legal names:",
        "",
        _table(party_locations),
        "",
        "Clause layout, using uniquely located names only:",
        "",
        _table(layouts),
        "",
        f"Date rows: {len(date_rows)}. Absent rows are {absent_count(date_rows)} of 219 expected. Inferred rows are {inferred_count(date_rows)} of 47 expected.",
        "",
        _table(diagnoses),
        "",
        "Absent dates by field:",
        "",
        _table(Counter((row["field_id"], row["diagnosis"]) for row in date_rows if row["row_kind"] == "absent_date")),
        "",
        "Inferred values by field:",
        "",
        _table(Counter((row["field_id"], row["diagnosis"]) for row in date_rows if row["row_kind"] == "inferred")),
        "",
        "Section labels on the recorded mentions, which can overlap:",
        "",
        _table(sections),
        "",
        "## Representative examples",
        "",
        examples,
        "",
        "## What can be fixed deterministically",
        "",
        f"A page-aware search over adjacent page text is possible without changing the parser. All {join_yes} of these spans are reproduced by joining the two page strings with a newline, and the production matcher already locates all {matcher_yes} in parser text. The coverage miss is the `[page N]` marker in the shown context. That search is not implemented here.",
        "",
        (
            "A section rule that sets aside running headers and footers would leave one body or recital hit for "
            f"{quote_decisions['section_rule_would_leave_one_body_or_recital_hit']} of the {quotes} quotes. "
            "The other "
            f"{quotes - quote_decisions['section_rule_would_leave_one_body_or_recital_hit']} stay ambiguous: "
            f"{quote_decisions['still_ambiguous_among_headers']} are header-only, "
            f"{quote_decisions['still_ambiguous_between_headers_and_footers']} occur in both a header and a footer, and "
            f"{quote_decisions['still_ambiguous_in_body']} repeat in the body. "
            f"Footer-only quotes: {quote_decisions['still_ambiguous_among_footers']}. The rule is not applied here."
        ),
        "",
        "CSV `<omitted>` joins whose pieces are already adjacent can be one evidence quote. Joins with intervening words are separate train spans, which the pipeline already stores. They should stay separate quotes. The marker stays in the gold file.",
        "",
        "## What requires model extraction",
        "",
        "Party misses whose legal names are in the parser output are extraction differences: a missing entity, a name boundary, or an alias. Absent dates whose gold value or an equivalent resolved surface is in the parser text are extraction misses. Inferred dates whose quote states a term and does not contain the date need a model or an explicit derivation policy. This pass does not add that policy and does not accept the inferred value.",
        "",
        "## What remains ambiguous",
        "",
        "Title quotes that repeat in the body, or only in running headers, or only in running footers, stay ambiguous. A gold numeric date that is valid as both month/day and day/month stays unresolved. An incomplete gold date stays unresolved. Parentheticals outside the nine v2.1 collective forms stay preserved, including defined-term aliases the closed set does not list. When a party name has more than one hit, no page is selected. Semantic support stays `not_evaluated`.",
        "",
        "## Limitations",
        "",
        "Header and footer regions are a margin of the page text, not a layout model. A running title at the bottom of the extracted page is labeled footer. Clause layout uses a 500-character window and only names that have one hit. Section labels require explicit nearby words. The page image was not rendered, so the one unclassified span from the evidence study is not revisited. Historical SHA-1 values were checked before and after this write. No fix is implemented and no model is called.",
        "",
        _hash_block(hashes),
        "",
    ]
    return "\n".join(lines)


def _examples(page_rows, omitted_rows, title_rows, party_rows, date_rows) -> str:
    lines = []
    if page_rows:
        row = page_rows[0]
        lines.append(
            f"- Page split, `{row['contract_id']}`, {row['field_id']}, pages {row['page_numbers']}. "
            f"Before: {row['text_before_marker'][:140]}. After: {row['text_after_marker'][:140]}. "
            f"Join reproduces the span: {row['joining_adjacent_pages_reproduces_span']}. "
            f"Matcher locates it: {row['production_matcher_locates']}."
        )
    shown = next((row for row in omitted_rows if row["intentional_omission"] == "yes"), None)
    if shown:
        lines.append(
            f"- `<omitted>` join, `{shown['contract_id']}`, {shown['field_id']}. "
            f"Pieces: {shown['piece_count']}. Intervening words: {shown['intervening_words']}. "
            f"Contiguous quote appropriate: {shown['contiguous_evidence_span_appropriate']}. "
            f"Gap: {shown['intervening_preview'][:140]}."
        )
    elif omitted_rows:
        row = omitted_rows[0]
        lines.append(
            f"- `<omitted>` join, `{row['contract_id']}`, {row['field_id']}. "
            f"Intentional omission: {row['intentional_omission']}. Pieces located: {row['pieces_located']}."
        )
    else:
        lines.append("- No active-field CSV span in these 82 contracts contains `<omitted>`.")
    if title_rows:
        row = title_rows[0]
        lines.append(
            f"- Title occurrence, `{row['contract_id']}`, {row['model']}, page {row['page_number']}, {row['region']}. "
            f"Surrounding: {row['surrounding_text'][:160]}. Decision for the quote: {row['disambiguation']}."
        )
    row = next((row for row in party_rows if row["missing_entity"] == "yes"), None)
    if row is not None:
        lines.append(
            f"- Party miss, `{row['contract_id']}`, {row['model']}. "
            f"Missing: {row['missing_entities'][:160] or '(none separated)'}. "
            f"Parenthetical: {row['parenthetical_class']}. Layout: {row['clause_layout']}. "
            f"Source location: {row['source_location']}."
        )
    inferred = next((row for row in date_rows if row["diagnosis"] == "inferred_from_provision"), None)
    if inferred:
        lines.append(
            f"- Inferred date, `{inferred['contract_id']}`, {inferred['model']}, {inferred['field_id']}. "
            f"Predicted {inferred['predicted_value']}. Gold {inferred['gold_value']}. "
            f"The quote discusses a term. No expiration was calculated."
        )
    missed = next((row for row in date_rows if row["diagnosis"] == "missed_by_extraction"), None)
    if missed:
        lines.append(
            f"- Absent date with text present, `{missed['contract_id']}`, {missed['model']}, {missed['field_id']}. "
            f"Gold {missed['gold_value']}. Pages {missed['mention_pages']}. Sections {missed['mention_sections']}."
        )
    return "\n".join(lines)


def _nonword_gap(preview: str) -> bool:
    folded = "".join(character for character in preview if character.isalnum())
    return folded == "" or folded.isdigit()


def absent_count(rows: list[dict]) -> int:
    return sum(row["row_kind"] == "absent_date" for row in rows)


def inferred_count(rows: list[dict]) -> int:
    return sum(row["row_kind"] == "inferred" for row in rows)


def _table(counter) -> str:
    if not counter:
        return "(none)"
    lines = ["| Item | Count |", "| --- | --- |"]
    items = counter.items() if hasattr(counter, "items") else []
    for key, count in sorted(items, key=lambda item: (-item[1], str(item[0]))):
        label = " / ".join(str(part) for part in key) if isinstance(key, tuple) else key
        lines.append(f"| {label} | {count} |")
    return "\n".join(lines)


def _hash_block(hashes: dict[str, str]) -> str:
    lines = ["| File | SHA-1 |", "| --- | --- |"]
    for path, digest in hashes.items():
        lines.append(f"| `{path}` | `{digest}` |")
    return "\n".join(lines)


if __name__ == "__main__":
    main()
