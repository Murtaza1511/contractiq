# Phase 15.2 research closure

Documentation and planning only. No parser, prompt, schema, evaluator, or stored result was changed. No model was called. No new measurement was run. The test suite was not run in this phase. The last full-suite line in this repository remains the one recorded with the shadow implementation, and the Phase 11 line in `docs/PRODUCTION_READINESS.md` remains that earlier run.

The research conclusion is `docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md`.

## Closure decision

The glyph-recovery track is closed. `get_text_bounded` stays the production extraction source. `CONTRACTIQ_GLYPH_RECOVERY` stays default `off`. `shadow` stays in the tree as a diagnostic that does not insert text. `on` stays unsupported and fails startup. Historical studies are kept.

Phase 15.1 is the evidence: 82/82 checksums, 1,665 pages, 0 eligible pages, 0 accepted glyphs, 100 alignment failures, 7 interior-drop pages, 56 interior glyphs in 31 runs on the replay, 0 pdfplumber opens, 0 model calls, and no change to extraction input or stored results. That zero is not a claim that every parser is perfect.

## Audit

These files were checked against the code and against Phase 15.1.

| Document | Finding |
| --- | --- |
| `README.md` | The production parser sentence was still only the 10-contract benchmark. pdfplumber was described as benchmark-only, while `shadow` can call it and then discard the result. |
| `docs/RESEARCH_CASE_STUDY.md` | Scores were current. The glyph study was absent, so a reader could treat the parser question as open. |
| `docs/ENGINEERING_CASE_STUDY.md` | Serving decisions were current. Nothing recorded the choice not to ship recovery. |
| `docs/INTERVIEW_PREPARATION.md` | The pypdfium2 answer cited the 10-contract benchmark only. The production-readiness answer said "223 tests describe the code paths that were written," which reads as the current suite. 223 is the Phase 11 count. |
| `docs/PUBLIC_RESEARCH_SUMMARY.md` | Parser section stopped at the benchmark. |
| `docs/RESUME_PROJECT_ENTRY.md` | Parser bullet stopped at the benchmark. |
| `docs/EXPERIMENT_REGISTRY.md` | No Phase 15.1 row. Historical F1 and spend figures were left as published. |
| `docs/PARSER_BENCHMARK.md` | The 172/174 table is still the benchmark. It did not point at the later shadow decision. The table was not rewritten. |
| `docs/ADR/0003-pdf-parser-interface.md` | The default is still correct. The revisit clause did not record that the benchmark and the shadow study left it in place. |
| `docs/TECH_STACK.md` | Labeled a Phase 1 design note. The parser revisit row is still a condition, and it does not say the condition was already missed. |
| `docs/SYSTEM_ARCHITECTURE.md` | Labeled a Phase 1 design note. Section 3.4 still describes a CPU OCR fallback as the MVP. The status line already defers to later documents. The implementation stops at `needs_ocr`. |
| `docs/PRODUCTION_READINESS.md` | Parser pin and "not production-ready" are correct. The suite paragraph records 223 passed for the Phase 11 verification. Later tests exist. `on` was not listed. |
| `docs/DEMO_GUIDE.md` | "The worker parses with pypdfium2" matches the default path. OCR is still not an extraction step. No change. |
| Phase 14.6 through 15.1 reports | Left as historical records. Phase 15.0 still says the 82-contract study had not been run, which was true when that note was written. |

Phase 1 design notes were not rewritten into implementation specs. Pointers were added where a current reader would otherwise follow an outdated parser or OCR claim.

## Portfolio narrative

The useful story is the refusal. A plausible clip was measured on a fictional page, conservative acceptance rules were written, a checksum-verified shadow run was executed on the frozen split, and the production parser stayed put when the eligible count was zero. That is not a performance improvement. The published v2.1 micro-F1 values are untouched.

## Next work

Three phases, in order. None of them reopens glyph recovery.

### 1. Semantic support on the stored baseline

Current evidence. `semantic_support` is `not_evaluated` on every serving result. Phase 14.5, on one fictional extraction, found production lexical support on 7 of 9 normalized-value quotes. The two misses are `Successive one-year terms` against `successive terms of one year`, and `30 days` against `thirty days`. Twelve synthetic cases passed. The duration rules were fit to that page. `docs/EVIDENCE_FAILURE_ANALYSIS.md` read the 82-contract baseline, assigned no evidence-support stage, and did not call a model.

Gap. Occurrence and encoding have been measured. Whether a unique quote supports the value has not been measured on the 82 stored predictions.

Value. This is the product claim that sits next to F1. A reader can currently confuse a located quote with a supported value.

Complexity. Medium, if the phase only classifies stored quotes and values with rules fixed before the run and writes a report. High, if a model is asked to judge entailment.

Provider spend. None for a deterministic pass over stored rows. A model judge would spend money and is not the recommended first step.

### 2. Interrupt a provider read without a live call

Current evidence. `outcome_unknown` keeps the budget reservation, and reconcile requires a stored response. `docs/PRODUCTION_READINESS.md` lists "a process kill during a live provider `complete()`" as not verified. Phase 11 did not kill a process mid-request.

Gap. The crash story is implemented and only partly drilled. The expensive case is the one that was not run.

Value. It is the difference between a ledger that survives a crash and a test that never pulls the plug.

Complexity. Medium. A fake transport that blocks, a killed worker, and assertions on job status and the reservation. A live kill is a separate, optional confirmation.

Provider spend. None for the fake transport. One small call only if a later confirmation uses the real provider. Do not start with the live call.

### 3. Operator health without a new product surface

Current evidence. `/health` and `/ready` return `status` only. `python -m contractiq.ops.health --check` exits 1 for database, worker, disk, backup age, queue age, uncertain jobs, and provider-classified failures. The engineering case study records that nothing pages a human unless an operator wires that command to a scheduler.

Gap. The check exists and is local. There is no documented, tested schedule that fails closed when the worker is absent, and there is no check that a shadow log line cannot contain page text if someone turns the diagnostic on.

Value. Staging already claims these alerts. A scheduler test and a log-shape test make that claim something a reviewer can run. It does not pretend there is an on-call rotation.

Complexity. Low to medium. A test and a runbook paragraph. No new public metrics port.

Provider spend. None.

## Explicitly not next

OCR execution. The parser benchmark ran Tesseract on 4 pages and recovered 0 of the 2 still-missing spans. Extraction already stops at `needs_ocr`. Building an OCR extractor is not justified by that sample or by the glyph study.

Shipping `on`. Phase 15.1 is a no-go.

Encryption at rest, a non-root proxy, multi-host SQLite, and a production model selection remain open in `docs/PRODUCTION_READINESS.md`. They are release blockers, not the next research step, and this phase does not call the system production-ready.

A page-image study of the 100 alignment failures would be a new parser investigation. It is a reopening condition only if a later phase defines it that way. It is not one of the three phases above.
