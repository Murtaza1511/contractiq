# Experiment plan

Status: historical Phase 1 plan. The opening paragraph records the state before the later 10-contract and 82-contract runs. Current scores and the frozen method are in [EVALUATION_METHODOLOGY.md](EVALUATION_METHODOLOGY.md) and [RESEARCH_FINAL_REPORT.md](RESEARCH_FINAL_REPORT.md).

The 10-contract pilot was started and did not produce model scores. The OpenRouter account returned HTTP 402, "Insufficient credits," on the first Luna request. Terra was not called. No actual model id was returned. Spend was $0. The always-no baseline was scored on the same 10 contracts: precision and F1 are undefined because it extracts nothing, and micro recall is 0 (88 false negatives). Full-document context recall against the training-span text was 0.739 across those 10 parses. That number is parser coverage, not model accuracy. The 82-contract run has not been started. Published CUAD paper numbers remain prior results about a different method.

## 1. What a result must be able to support

Each experiment answers one question. A run that changes the parser and the prompt and the model at the same time is not an experiment in this plan. It is an uncontrolled demo, and it can be stored, and it cannot be used to pick a component.

## 2. Data splits

| Split | Contracts | Source | Allowed use |
| --- | --- | --- | --- |
| `train_pool` | 408 | `train_separate_questions.json` titles | The only pool from which few-shot examples may be drawn |
| `dev` | 82 | SHA-256 rank of the 408, seed `20261211`, file `data/manifests/dev_split.json` | Prompt edits, parser choice, thresholds, error analysis |
| `dev_train` | 326 | complement of `dev` inside the 408 | Few-shot examples and any future fitting |
| `test` | 102 | `test.json` | One report after the configuration is frozen |

The official test set has zero contract overlap with the official training file. That was checked by the normalized document key in the dataset notes. The development split is a further cut inside the 408. It is not a new draw from the 102.

Rules:

- The manifest stores document keys, the normalization function version, and hashes of the gold files. Changing the gold file invalidates the manifest.
- Few-shot examples, synonym lists fitted to errors, and threshold sweeps use `dev` and `dev_train` only.
- `Price Restrictions` has zero positive contracts in `test`. Any test report prints "no positive support" for that field.
- Looking at a test document's gold label and then editing a prompt ends the seal. The run log should record a human attestation that the test split was not inspected. This is a process control, not a technical guarantee.

The development manifest is frozen. Contract ids are sorted by the SHA-256 hex digest of `20261211:{contract_id}`, then by the id. The first 82 are `dev`. The other 326 are `dev_train`. The file stores original train titles and CSV filenames, plus hashes of the gold files. It does not store annotation text. It is not re-rolled after scores exist. Budgets for later model runs are $5 for a pilot and $15 for a full development evaluation. Those runs have not been executed.

## 3. Metrics

Two output layers are scored. They answer different questions.

### 3.1 Field metric (product)

For each field on each document there is one gold value and one prediction.

Presence fields (`Yes` / `No` in the CSV):

- Gold positive: the gold span list is non-empty (the CSV answer is `Yes`).
- Predicted positive: the accepted value is `yes` and grounding did not reject the evidence.
- True positive: both positive.
- False positive: predicted positive, gold negative.
- False negative: gold positive, predicted negative or `unsupported` or `invalid_schema` or `conflict`.
- True negative: both negative. True negatives do not enter precision or recall. They are reported as a count so the always-`No` baseline is visible.

Normalized-value fields:

- A prediction is correct when the normalized prediction equals the normalized gold answer.
- Parties are a set. Gold is split on `;`. Order does not matter. Exact set equality is the primary score. Set-F1 over party strings is a secondary score because a contract can list many parties and missing one is different from missing all.
- Dates compare as calendar dates when both sides are complete. Redacted gold such as `[]/[]/2020` matches only the same redaction pattern, not a guessed day. Evaluation v1 parses a four-digit year only. Evaluation v2, described in [EVALUATION_METHODOLOGY.md](EVALUATION_METHODOLOGY.md), also accepts an unambiguous two-digit month/day/year and scores that value match separately from evidence location. The v1 numbers are not replaced.
- `perpetual` matches case-insensitively.
- If gold has a span and an empty answer cell, that document-field is excluded from value precision and recall and counted under `gold_answer_missing`.
- If gold has an answer and an empty span, value scoring still applies.
- An `unsupported` or `invalid_schema` prediction is a false negative when gold is non-empty, and a false positive when the system emitted a value that was then rejected and gold is empty. The rejected value is also counted in the hallucination table.

Precision, recall, and F1 use the definitions from the brief:

- Precision = correct extracted fields / total extracted fields
- Recall = correct extracted fields / total ground-truth fields
- F1 = harmonic mean of precision and recall

"Extracted" means the system accepted a non-empty value. Abstaining does not inflate precision. Micro-F1 pools counts across fields. Macro-F1 averages the per-field F1 values and treats a rare clause as equal to document name. Both are reported. Macro-F1 is the one used to compare systems, because micro-F1 will track the frequent fields.

### 3.2 Span metric (CUAD task)

Implemented to match the authors' `evaluate.py`, and tested against hand-computed fixtures:

- Word-set Jaccard ≥ 0.5 after lowercasing, deleting `. , ; :`, and turning `/` into space.
- One ground-truth span contributes at most one true positive.
- Unmatched predictions are false positives.
- For `Parties`, a ground-truth span that is a substring of a prediction also counts as a match.
- Empty predictions are ignored.

Span scores use the text the model quoted, compared to the gold span strings. They do not require the quote to align to PDF coordinates. A second diagnostic, `span_in_parser_text`, measures whether the gold span's words appear in each parser's output. That diagnostic is how Experiment 1 avoids blaming the model for a parser miss.

### 3.3 Multiple valid spans

A field can be worded in more than one place. The scoring rules are:

- Span metric: greedy one-to-one matching. A second gold span still needs its own prediction. A second prediction that repeats the first gold span does not create a second true positive.
- Field metric: any one sufficient span may support the same normalized value. If the normalized value matches gold, the field is correct even when the model cited a different gold span that carries the same value. The span metric still records whether the cited spans cover the gold spans.
- If the model cites a real sentence that does not overlap any gold span and emits a value, the field score follows the value and the span score records a false positive. The report has a cell for this disagreement. It is the interesting error: right answer, wrong evidence, or wrong answer, right neighborhood.
- Conflicting normalized values from two spans produce status `conflict` and count as incorrect when gold has a single value.

### 3.4 Hallucination and unsupported values

These counts are separate from F1:

| Name | Definition |
| --- | --- |
| `unsupported_quote` | Evidence string not found in the text shown to the model |
| `abstain_when_present` | Gold non-empty, system empty |
| `emit_when_absent` | Gold empty, system accepted a value |
| `schema_invalid` | Payload failed Pydantic after the single repair attempt |
| `conflict` | Windows disagreed and no value was accepted |

Model-reported confidence is stored and is not used in any of these definitions. A high confidence on an `unsupported_quote` is a finding, not a pass.

### 3.5 Cost and latency

Per document and per run:

- wall time per stage (parse, context, provider, validate)
- provider-reported input and output tokens
- estimated USD from the price table, or null
- calls per document (including the repair call)

Comparisons use the same document set. A system that skips long contracts is not faster in a way the report will accept; the report includes coverage, the fraction of documents that produced a terminal status.

## 4. Shared controls

Unless a specific experiment says otherwise, runs hold these constant:

- split: `dev`
- field set: the 13-field MVP subset
- temperature: 0
- schema: the same Pydantic models
- grounding: the same function
- gold revision: the hashed files in the manifest

The first completed dev run of the initial configuration is the baseline. Later experiments name that run id as the control.

## 5. Recording

Every trial writes the experiment-run row defined in the architecture. The human-readable summary is a Markdown report with:

- question, hypothesis, configuration ids
- per-field precision, recall, F1
- micro-F1, macro-F1
- span precision, recall, F1
- unsupported and schema-invalid counts
- latency and cost
- a short error sample: five false negatives and five false positives, with document keys and quotes

The report does not include a recommendation that the numbers do not support. If two configurations are within a small gap and the dev set is only a few dozen contracts, the report says the difference is unresolved and names the sample size. It does not compute a p-value theater on overlapping fields without a pre-registered comparison. A paired comparison (same documents, McNemar or a bootstrap on document-level F1) can be added when the first real gap appears and the sample size is known.

## 6. Experiments

### Experiment 1 — Which document parser recovers the gold wording?

**Hypothesis.** On CUAD PDFs, parsers differ in how much of each gold span is present in the extracted text, before any LLM runs.

**Independent variable.** Parser backend: pypdfium2 and pdfplumber. PyMuPDF only if it is installed as an optional extra.

**Controlled.** Same PDFs (dev split), same gold spans, no model call.

**Metrics.** For each gold span, whether a normalized word-set overlap with the parser text meets the same 0.5 Jaccard threshold; fraction of spans recovered; fraction of documents with zero extracted text; parse failures; seconds per document; peak RSS if it is cheap to record.

**Expected observations.** Differences are likely on files with unusual encodings or layout, including the UTF-16 text operators seen in the one sample PDF. The experiment exists to measure the size of that difference. No winner is assumed.

**Recording.** A parser-agreement report keyed by document and field. This report becomes an input to later experiments: a miss that is absent from the parser text is attributed to parsing.

### Experiment 2 — When should OCR or a page-image model replace the text layer?

**Hypothesis.** OCR and page-image extraction help on pages whose text layer is below the quality gate, and they do not help enough to justify their cost on pages that already have a text layer.

**Independent variable.** Path: text layer only; text layer plus OCR on low-text pages; page-image model on low-text pages; page-image model on every page.

**Controlled.** Same dev documents, same model for the text and (if used) image conditions that share a model, same fields, same budget where the path is text.

**Metrics.** Field macro-F1; span recovery; fraction of pages routed to OCR; added latency; added cost. The page-image-on-every-page arm is expected to cost more. Whether it improves F1 is the measurement.

**Expected observations.** If most dev PDFs resemble the sampled text-layer file, the OCR rate will be low and the text-layer path will dominate the MVP. If a cluster of files is image-only, those files will show a large gap. Both outcomes are useful. The threshold in the quality gate is adjusted only on dev, and the chosen threshold is frozen before any test run.

**Recording.** Per-document path taken, so a later test report can apply the frozen rule rather than a new judgment.

### Experiment 3 — How does prompt design change extraction quality?

**Hypothesis.** Instructions that require a quote and an explicit abstain will reduce `emit_when_absent` and `unsupported_quote` relative to a minimal "fill the JSON" prompt, and may reduce recall.

**Independent variable.** Prompt version, at least:

- `v001` minimal JSON fill
- `v002` quote required, abstain if absent, definitions from `category_descriptions.csv`
- `v003` `v002` plus one few-shot document from `dev_train`, labels included only for that example document

**Controlled.** Parser chosen in Experiment 1, model, context strategy, dev split, field set.

**Metrics.** Field macro-F1, `emit_when_absent`, `unsupported_quote`, `abstain_when_present`, cost, latency.

**Expected observations.** The quote instruction should move errors from silent invention toward abstention. Whether F1 rises is not assumed. Few-shot may help rare fields and may also teach the model to copy example style that does not match the target. The error sample is part of the result.

**Recording.** Prompt file hash on the run. The few-shot document key is recorded so it can be checked against the dev and test lists.

### Experiment 4 — How does context size affect accuracy, latency, and cost?

**Hypothesis.** A full-document context helps on short contracts and hurts or truncates on long ones. A lexical window strategy holds up better as length grows, until the lexical query misses the clause.

**Independent variable.** Strategy (`full_document`, `sliding_window`, `lexical`) and budget (at least two budgets, chosen after token usage of the baseline is measured; the numbers are not fixed here because the tokenizer depends on the model).

**Controlled.** Parser, prompt version, model, dev split.

**Metrics.** Field macro-F1 overall and split by document-length quartile (quartiles computed on dev character counts). Input tokens, cost, latency, `abstain_when_present`.

**Expected observations.** The longest CUAD contexts exceed 300,000 characters, so `full_document` will be impossible or truncated for part of the corpus under ordinary context limits. The interesting result is the shortest budget that matches the full-document F1 on the documents where full-document fits. That budget becomes the default.

**Recording.** For each field error, whether any gold span overlapped the shown context. This separates "the model never saw the clause" from "the model saw it and missed it."

### Experiment 5 — How effective is schema validation at catching bad outputs?

**Hypothesis.** Schema validation catches malformed JSON and illegal enums. It does not catch a plausible, well-typed value that is absent from the document. Grounding catches unsupported quotes. Neither grounding nor schema catches a wrong value attached to a real sentence.

**Independent variable.** Gate set:

- no gate (raw model JSON, best-effort)
- schema only
- schema plus grounding

The prompt and model stay fixed. This is an evaluation of the gates, not a new model.

**Controlled.** The same raw responses. Gates are applied offline to stored payloads so provider noise is not a factor.

**Metrics.** Count of schema failures; count of unsupported quotes among schema-valid outputs; field F1 with and without each gate; number of gold-absent fields that schema-valid output still fills.

**Expected observations.** Schema failure rate may be low if the provider's JSON mode works, which would itself be the result: schema validation is then necessary as a backstop and insufficient as a quality metric. The gap between schema-valid F1 and grounded F1 is the number this experiment exists to publish.

**Recording.** A contingency table of gate outcome versus gold match. Confidence, if the model supplied it, is plotted or binned against correctness as a negative demonstration: agreement between confidence and correctness is measured, and confidence is still not used as a decision threshold unless that measurement says it ranks answers.

### Experiment 6 — Which field categories are hardest?

**Hypothesis.** Difficulty follows label rarity, span length, and cross-field dependencies more than it follows a single "legal complexity" ranking. Date fields that require combining two clauses will trail fields whose answer is a local string. Rare presence fields will show unstable F1 on a small dev set.

**Independent variable.** The field id. This experiment is a breakdown of the best configuration from Experiments 1–5, run on the full 41-field catalog for the dev split once, not a new model.

**Controlled.** One frozen configuration.

**Metrics.** Per-field precision, recall, F1, support (positive count), mean gold span length, `span_in_parser_text` rate, and the context-miss rate from Experiment 4.

**Expected observations.** Document name and parties should be easier to find and harder to normalize (parties are multi-span; 55 spans exist in one training contract). Governing law should be easier than expiration date if the datasheet's arithmetic cases are common. Rare fields may show a recall of zero on dev by chance. The report groups fields by support so a zero on a field with three positives is not narrated the same way as a zero on anti-assignment.

**Recording.** The per-field table is the artifact. It decides which fields get prompt revisions. Those revisions are a new prompt version, re-run on all fields, so a tweak for one field cannot silently damage another.

### Experiment 7 — Accuracy versus cost across models

**Hypothesis.** A larger or more expensive model improves macro-F1, and the gain per dollar flattens. A small local model is cheaper and weaker, and it is still the right tool for pipeline tests.

**Independent variable.** Model id. At least one small local model and two remote models, chosen when keys and prices are known. The plan does not name a winner in advance and does not require a specific vendor.

**Controlled.** Parser, prompt, context strategy, budget, dev split, field set. Temperature 0.

**Metrics.** Macro-F1, micro-F1, unsupported rate, median latency, mean USD per document, USD per correct field.

**Expected observations.** Rank order is a result, not an input. If two models land close on macro-F1, the cheaper one is preferred for the default configuration and the gap is described with the dev sample size. The sealed test set is scored once, for the single configuration selected from dev.

**Recording.** Price-table version, token counts, and a scatter of cost against macro-F1. The selected configuration id is written into the ADR or a short addendum before the test run.

## 7. Final test protocol

After Experiments 1–7, one configuration is frozen:

- parser
- OCR rule and threshold
- prompt hash
- context strategy and budget
- model id
- field set (13-field MVP, and optionally a second full-catalog run if cost allows)

That configuration is run on the 102-contract test split once. Failures may be analyzed afterward. They may not be used to edit the prompt and run test again under the same report. A second test run is a new, labeled, exploratory run and is not the headline number.

## 8. Baselines that do not involve a new model

These runs are required because they keep the model results interpretable:

| Baseline | What it does | What a model must beat |
| --- | --- | --- |
| Always abstain | Empty value for every field | Precision is undefined or vacuously high if "extracted" is empty; recall is 0. Reported so the denominator is clear. |
| Always `No` on presence fields | Predicts the majority class | Accuracy looks high. Recall on `Yes` is 0. |
| Regex / lexicon for governing law and dates | A small set of patterns, no LLM | Shows how much of the easy fields is pattern matching. Built on dev examples only. |

The lexicon baseline is code with tests. It is allowed to be simple.

## 9. What this plan will not claim

- A production accuracy number for unseen private contracts. CUAD is EDGAR material contracts.
- That schema-valid output is true.
- That a provider confidence score is a probability of correctness.
- That the CUAD paper's AUPR figures are forecasts for this pipeline. Those models were trained extractive QA systems with their own confidence curves. This pipeline is prompted extraction and needs its own measurements.
