# Interview preparation

Answer from the artifacts. If a number is not in `docs/RESEARCH_FINAL_REPORT.md` or the report it cites, do not invent one. The system is not production-ready. Say that before a listener fills it in.

## Why no vector database?

The task is a known field list on one document, not nearest-neighbor search over a corpus. ADR 0006 records the rejection. Lexical, page-aware context is something you can diff. An embedding index would add a model, a store, and a way to leak gold text into retrieval. The evidence study found the gold wording already in the full-document context for the party misses it inspected. Retrieval was not the measured failure.

## Why pypdfium2?

On the 10-contract parser benchmark, 174 gold spans, pypdfium2 5.15.2 and pdfplumber 0.11.11 both reached 172/174 after the punctuation profile. pypdfium2 took 0.345 seconds. pdfplumber took 10.573 seconds. The hybrid never swapped in a pdfplumber page. That sample is not the 82-contract F1. It is why the production parser is pypdfium2. PyMuPDF stayed out because of AGPL.

A later shadow study did not change that choice. On the frozen 82-contract PDFs, 1,665 pages were inspected under a unique-alignment rule and 0 pages had an eligible edge glyph. `CONTRACTIQ_GLYPH_RECOVERY` defaults to `off`. `on` is unsupported. Details: `docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md`.

## Why page-aware context?

Quotes need a page number, and a match can cross a page boundary. The parser keeps per-page text and original offsets. Normalization maps a match back to those offsets instead of searching a flattened string and guessing the page afterward.

## Why deterministic evidence verification?

The model is not a reliable witness to its own citation. `verify_quote` answers whether the quote occurs once. Ambiguous quotes do not get a silent first-hit offset. Fuzzy matching would have "fixed" the `14t h` spans by editing the text. That edit was rejected. A unique quote still does not prove the value. `semantic_support` is `not_evaluated`.

## Why is the evaluator separate from extraction?

If the prompt or the API can import gold labels, a leak looks like accuracy. `contractiq.gold` and `contractiq.evaluation` are a research path. Extraction, the API, and `ops` are barred from importing them, and a test fails the build if they do. Serving a PDF does not require CUAD.

## Why SQLite?

One operator, one machine, jobs plus a budget ledger that must commit together. `BEGIN IMMEDIATE` and WAL were enough to claim a job once and to enforce quotas without Redis. PostgreSQL becomes relevant when a second host must commit. This design does not pretend the file works across two computers. The serving budget would be wrong if it did.

## Why no automatic retry after an uncertain provider outcome?

The provider may already have billed the call. Retrying spends again. Releasing the reservation hides that spend. `outcome_unknown` keeps the hold. If a response body was stored, reconcile finishes it locally and checks the generation id and the document hash. If no body was stored, there is nothing safe to replay. Phase 11 did not kill a process mid-request, so that last case is unmeasured.

## Why were Luna and Terra not declared winners?

On 82 contracts, v2.1 micro-F1 is 0.696875 for Luna and 0.6965572457966372 for Terra. Strict v1 leans the other way by a small margin. Terra cost about ten times more on that run (`$2.04856225` versus `$0.215911725`). The official test set has no score. The aliases route to concrete models that can change. A cost advantage is not a test-set win.

## Why were Party v002 and Date v003 rejected?

Party v002 was a Parties-only experiment. Unique grounding rose. Complete party sets fell from 50 to 14 for Luna and from 51 to 8 for Terra. Parties v2.1 F1 fell from `0.4268292682926829` to `0.11320754716981132` for Luna and from `0.43902439024390244` to `0.09032258064516129` for Terra. Better citations with worse sets is a failed prompt.

Date v003 zeroed inferred dates. Micro-F1 ticked up because false positives fell. The retain rule required explicit successes not to fall for any model on either date field. Luna's Agreement Date explicit successes went from 29 to 28. The rule failed. Those one-field and two-field scores are not the 13-field baseline.

## Why is the system not production-ready?

The Phase 11 suite was 223 tests. They describe the paths that existed then: auth, tenant isolation, quotas, the budget gate, symlink refusal, backup sealing, worker shutdown, and the import boundary. They do not encrypt the disk, select a model, or put the API on the internet. Later tests were added, including the glyph-shadow cases, and 223 is not the current total. Staging TLS is a local CA on loopback. FileVault was off. The proxy runs as root with no capabilities because of the upstream binary. OCR stops at `needs_ocr`. Semantic support is unevaluated. Edge-glyph recovery was measured on 1,665 development pages and not adopted. Host root can read the volume while the machine is unlocked. `docs/PRODUCTION_READINESS.md` is the list to walk through if the question continues.

## Numbers worth memorizing

| Fact | Value | Sample |
| --- | --- | --- |
| Luna v2.1 micro-F1 | 0.696875 | 82 contracts, 13 fields |
| Terra v2.1 micro-F1 | 0.6965572457966372 | same |
| Luna v1 micro-F1 | 0.40156250000000004 | same |
| Terra v1 micro-F1 | 0.4163330664531626 | same |
| Baseline provider cost | $0.215911725 Luna, $2.04856225 Terra | same run |
| Parser punctuation coverage | 172/174 both text parsers | 10 contracts |
| Prompt | v001, SHA-1 `d4383e7256986c65d8e7a6ab9e2406ee1755b113` | frozen |
| Phase 11 suite | 223 passed | tests, not a quality score |
| Phase 11 container spend | $0.0022806 | two Luna jobs, not a benchmark |
