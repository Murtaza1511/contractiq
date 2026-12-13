# ContractIQ product requirements

Status: Phase 1 design note. The implemented system and the measured results are in the repository README, `docs/RESEARCH_CASE_STUDY.md`, and `docs/PRODUCTION_READINESS.md`. Where this file disagrees with those, the later documents win.

Related: [CUAD dataset notes](CUAD_DATASET.md), [system architecture](SYSTEM_ARCHITECTURE.md), [technology choices](TECH_STACK.md), [experiment plan](EXPERIMENT_PLAN.md).

## 1. Problem

Enterprises review large sets of commercial contracts: vendor agreements, services agreements, licenses, employment agreements, and related filings. The review task in this project is the one CUAD was built for. A reviewer looks for a known list of provisions and for a small set of normalized facts (who signed, which dates, which law).

Doing that by reading is expensive and easy to miss. A model that chats about a PDF does not solve it. The output has to be structured, checked against a schema, tied to source wording, and scored against expert annotations on documents the system was not tuned on.

## 2. Product outcome

A caller submits a PDF and a field set. ContractIQ returns JSON:

- one value per requested field, or an explicit empty value when the document does not support one
- one or more evidence quotes, each with a page number when the parser can supply it
- a grounding status that says whether each quote was found in the parsed document
- validation errors when the payload breaks the schema
- document identity, parser version, prompt version, model id, token counts, latency, and cost

The system abstains when the document does not contain the fact. Abstaining on a field that is absent is a correct outcome. Inventing a governing law, a date, or a party is a product failure even if the JSON is schema-valid.

ContractIQ does not draft contracts, answer open-ended legal questions, or decide whether a clause is acceptable to a business. The Atticus datasheet says CUAD must not be the sole basis for drafting, contract management, dispute resolution, or legal advice. The API response and the README carry that limitation.

## 3. Users

| User | What they need from this project |
| --- | --- |
| Portfolio reviewer | A readable architecture, reproducible metrics, and honest negative results |
| Engineer running experiments | A way to swap parser, prompt, context budget, and model without forking the pipeline |
| API caller, later | Upload a PDF and receive validated JSON |

There is no multi-tenant customer in the MVP. Authentication can be a single local API token. Accounts, billing, and a review UI are out of scope until the extraction path is trustworthy.

## 4. Field catalog

The catalog is the 41 CUAD categories. Canonical ids are the `master_clauses.csv` headers, documented in [CUAD_DATASET.md](CUAD_DATASET.md). Each field has:

- a canonical id
- a task type: `normalized_value` or `clause_presence`
- an answer format (name, date, duration, jurisdiction, yes/no)
- the annotator description, used as prompt text and versioned with the prompt
- a group id, stored as both published mappings until one is selected
- whether multiple evidence spans are expected

Eight fields are normalized values: document name, parties, agreement date, effective date, expiration date, renewal term, notice period to terminate renewal, and governing law.

Thirty-three fields are clause presence in the gold CSV: the answer is `Yes` when a span was annotated and `No` when the span list is empty. Warranty duration is in this set inside the CSV, even though the prose datasheet describes a duration. The MVP records the Yes/No presence label from the CSV and keeps the span. It does not invent a duration gold label with a model.

### MVP field subset

The schema and loader cover all 41 fields from the first milestone, so adding a field is a catalog change. Live model calls during the MVP run on 13 fields:

Normalized values:

- Document Name
- Parties
- Agreement Date
- Effective Date
- Expiration Date
- Renewal Term
- Notice Period To Terminate Renewal
- Governing Law

Clause presence:

- Anti-Assignment
- Cap On Liability
- Termination For Convenience
- License Grant
- Audit Rights

These 13 are common enough in the official test split to produce a readable per-field report (see the positive-contract table in the dataset notes). Rare clauses such as source-code escrow and most-favored nation stay in the catalog and are included when the MVP baseline exists and a run is explicitly configured for the full set. Running all 41 fields on every prompt experiment multiplies API cost before the pipeline can ground a quote.

## 5. Functional requirements

### 5.1 Ingestion

- Accept a PDF upload.
- Reject a non-PDF payload with a typed error.
- Compute a SHA-256 of the bytes and store the original file unchanged.
- Record filename, byte size, page count, and the normalized document id when the file is a CUAD contract.
- Detect an empty or unreadable file: zero pages, or a parser exception, or a text layer below a configured character threshold after the primary parser runs.
- Support contracts at the lengths present in CUAD. The longest official training context is 338,211 characters. Processing is per document and streamed page by page so a single contract does not require the whole corpus in RAM.

### 5.2 Parsing

- Produce text per page, in reading order as the parser defines it.
- Retain page numbers starting at 1.
- Retain character or block bounding boxes when the parser provides them.
- Preserve the parser name and version on every downstream artifact.
- Allow a second parser to run on the same stored PDF without re-upload.
- Send a page to OCR or a page-image extractor only when the text-layer check fails. The sample PDF that was opened has a text layer, so OCR is a fallback, not the default path.

### 5.3 Extraction

- Extract only fields that are in the catalog and requested for the run.
- Return a list of evidence spans per field. Parties in particular are multi-span: 101 of 102 official test contracts have more than one parties span.
- Represent a missing field as an empty value and an empty evidence list.
- Support the ways CUAD itself normalizes variation: `May 8, 2014` and `8th day of May 2014` both become `5/8/2014` in the gold answers; `perpetual` is a legal expiration value; redactions such as `[]/[]/2020` must be preserved, not guessed.
- Batch several fields in one model call when they fit the context budget. Date fields that share wording (agreement, effective, expiration, renewal, notice) are extracted together so the model sees the dependencies the datasheet describes.
- Never copy a gold label into a prompt, a retrieval index, or a few-shot example for a document that belongs to the official test split.

### 5.4 Validation

Validation has three gates. All three run. Passing one does not imply the others.

1. **Schema.** The payload matches the Pydantic model: types, enums, required keys, and unknown-field rejection.
2. **Normalization.** Dates, yes/no, jurisdictions, and party lists are converted by deterministic code. The model is not the normalizer of record.
3. **Grounding.** Every evidence quote must be found in the parsed document. A quote that cannot be found is marked `unsupported`. The field value is withheld from the "accepted" output and retained in the audit payload.

A value can be schema-valid and still be unsupported. A value can be grounded and still be the wrong field. Schema validation measures malformed output. It does not measure factual correctness. Experiment 5 exists to quantify that difference.

Model-reported confidence is stored when the provider returns it. It is not a validation result and it is not a label.

### 5.5 Evaluation

- Compare predictions to CUAD on a frozen contract split.
- Report precision, recall, and F1 at field level, using the definitions in [EXPERIMENT_PLAN.md](EXPERIMENT_PLAN.md).
- Report the authors' span metric (word-set Jaccard ≥ 0.5, with the parties substring exception) separately.
- Break results down by field and, once a group map is chosen, by group.
- Report missing-field behavior: gold empty and prediction empty is a true negative for presence fields; gold empty and prediction non-empty is a false positive.
- Report unsupported-value counts from the grounding gate.
- Write a report that names the dataset revision, split id, parser version, prompt version, model id, and code revision.
- Keep the official 102-contract test set sealed. Development and test contracts never share a document id.

### 5.6 Experimentation

The runner records, for each trial, the factors that the experiment plan calls independent variables, the factors it holds constant, the metrics, token usage, latency, and estimated cost. Results are appended. A later run does not overwrite an earlier one.

### 5.7 API

MVP endpoints:

| Method | Path | Behavior |
| --- | --- | --- |
| `POST` | `/documents` | Upload a PDF. Returns document id and ingestion status. |
| `GET` | `/documents/{id}` | Metadata, page count, parse status. |
| `POST` | `/documents/{id}/extractions` | Run extraction for a field set and a named configuration. |
| `GET` | `/extractions/{id}` | Validated payload plus audit details. |
| `GET` | `/health` | Process up. |

Evaluation runs as a command-line job so gold labels never travel through the request path that builds prompts. Interactive API docs come from the FastAPI schema.

## 6. Non-functional requirements

| Area | Requirement |
| --- | --- |
| Hardware | Runnable on an Apple Silicon Mac with 16 GB RAM for the application, parsers, OCR fallback, and tests. Model inference for quality experiments may call an external API. |
| Configuration | Paths, model names, budgets, and thresholds come from the environment. No API key in source. |
| Logging | Structured logs with document id, extraction id, and stage. Document text is not written to info-level logs. |
| Errors | Typed exceptions per stage: ingestion, parse, provider, validation. A provider failure is not reported as "field absent." |
| Tests | Unit tests for normalization, grounding, Jaccard matching, and schema. Integration test that parses a tiny local fixture PDF with the network disabled. |
| Reproducibility | Split manifest, prompt files, and tool versions are inputs to every report. |
| Packaging | Docker image for the API after the local path works. The image does not bake in secrets or the CUAD corpus. |
| Privacy of the dev machine | `.env` and `data/raw/` are gitignored. |

## 7. MVP and later scope

### In the MVP

- One primary PDF parser and a second parser behind the same interface, so Experiment 1 can run.
- OCR interface plus one CPU implementation, invoked only on low-text pages.
- One remote LLM provider and one local OpenAI-compatible endpoint (for example a small model served on the Mac) behind the same client interface.
- Context builder with a token budget and a lexical candidate selector. Full-document prompting only when the document fits the budget.
- Pydantic schema, grounding, and the evaluation report on the development split.
- SQLite plus the filesystem.
- FastAPI as above.
- pytest.

### After the MVP, and only with a reason from a measured result

- Full 41-field default runs.
- Page-image multimodal extraction as a third extractor, compared in Experiment 2.
- PostgreSQL, if more than one process must write job state.
- A review UI.
- Fine-tuning. The CUAD paper's best reported models were trained on 8 A100 GPUs. That setup is not available here, and fine-tuning is not required to demonstrate the pipeline.
- A vector index, if lexical candidate selection is measured as the accuracy bottleneck.
- Authentication beyond a local token, multi-user storage, and deployment to a host.

## 8. Success criteria for the MVP

The MVP is complete when all of the following are true:

- A CUAD development contract can be parsed from the PDF, extracted, grounded, and scored without manual file editing.
- The official test contract ids are absent from every prompt, few-shot pool, and development report.
- A fixture with an empty text layer is reported as unreadable or routed to OCR, and is not given invented fields.
- A schema-invalid model payload is rejected and stored as a failed extraction.
- A schema-valid payload whose quote is not in the document is stored as unsupported and excluded from accepted values.
- The evaluation command emits per-field precision, recall, and F1, plus a span-level score, for a development run.
- Unit tests cover the metric and grounding code with the network off.

Numeric F1 targets are not set in this PRD. Setting them before a development baseline exists would be a guess. The first development report becomes the baseline. Later changes are judged against that report.

## 9. Risks that change the product

| Risk | Why it matters | Mitigation |
| --- | --- | --- |
| Gold spans were taken from a TXT conversion that does not match a fresh PDF extraction | A correct quote can fail exact grounding, and a span metric can punish the parser | Keep PDF text and official JSON context as separate texts. Score the model against the text it actually saw, and report parser-agreement as its own metric. |
| Class imbalance | Accuracy hides missed rare clauses | Per-field precision, recall, and F1. Always-`No` is a reported baseline, not a success. |
| Long contracts | Stuffing the PDF into one prompt will truncate or cost too much | Context budgets are an experimental factor, not an invisible default. |
| Provider variance | The same prompt and a changed model are different systems | Model id and provider response id are part of the run record. |
| Leakage through examples | Few-shot examples drawn from test contracts inflate scores | Few-shot pool is built only from the training remainder after the development split is removed. |
| Warranty-duration gold is Yes/No in the CSV and a duration in the prose | A duration scorer would be scoring labels we do not have | Span metric for that field until a hand-built duration gold exists. |
| Legal misuse | A portfolio demo can be mistaken for advice | Limitation in the API schema description and the README. |

## 10. Approved decisions

These replace the open questions from the Phase 1 review.

| Topic | Decision |
| --- | --- |
| Provider | OpenRouter, through an OpenAI-compatible client. Base URL `https://openrouter.ai/api/v1`. |
| Primary model | `~openai/gpt-luna-latest` |
| Comparison model | `~openai/gpt-terra-latest` |
| Pilot budget | $5 |
| Full development evaluation cap | $15 |
| Active fields | The 13 fields in section 4. The catalog still defines all 41. |
| Development split | 82 contracts from the official 408, seed `20261211`, ranked by SHA-256 of `"{seed}:{contract_id}"`. Frozen in `data/manifests/dev_split.json`. |
| Test split | The official 102 contracts. Sealed. |
| Parsers | pypdfium2 by default, pdfplumber second. PyMuPDF stays optional and out of the default install. |
| OCR | Fallback detection only. |
| Storage | SQLite plus the filesystem. |
| Deferred | The model adapter, paid calls, a vector index, a dashboard, and Docker. |

Structured output: on 11 December 2026 the OpenRouter models index listed `response_format` and `structured_outputs` for both aliases. The public endpoint list for each alias was empty because the alias redirects. The adapter, when it is written, must send `response_format` with `require_parameters: true` and must record the concrete model id the provider actually served. That adapter is not part of the current code.
