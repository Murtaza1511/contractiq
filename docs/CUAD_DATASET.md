# CUAD dataset notes

This file records what was inspected for ContractIQ Phase 1. Figures below come from the official datasheet, the CUAD paper, or from files downloaded and counted locally on 11 December 2026. Published model scores from the paper are prior results on a different system. They are not ContractIQ results.

## Sources

| Source | What it is | What was opened |
| --- | --- | --- |
| [Atticus CUAD page](https://www.atticusprojectai.org/cuad) | Project home | Linked from the datasheet |
| [CUAD v1 README and datasheet](https://huggingface.co/datasets/theatticusproject/cuad/blob/main/CUAD_v1/CUAD%20v1%20ReadMe%20_%20Datasheet/CUAD_v1_README.txt) | Official file inventory, 41 categories, license | Full text |
| [Datasheet PDF](https://huggingface.co/datasets/theatticusproject/cuad) | Composition, splits, license, intended use | Full extracted text |
| `master_clauses.csv` from `theatticusproject/cuad` | Contract-level gold table | Downloaded, 3,955,428 bytes, parsed |
| [GitHub `data.zip`](https://github.com/TheAtticusProject/cuad) | SQuAD-style JSON used by the authors' code | Downloaded and counted |
| `category_descriptions.csv` from that repo | Category text used by `evaluate.py` | Downloaded |
| `evaluate.py` from that repo | Official span-matching metric | Read from the repository |
| One PDF under `full_contract_pdf/Part_I/Affiliate_Agreements/` | Sanity check that a source file is a real PDF | 80,849-byte sample only |

The full PDF bundle was not downloaded in Phase 1. The datasheet says the release contains 510 PDFs and 510 TXT files. The CSV contains 510 filenames. That count is not yet confirmed by listing every object in the PDF tree.

## What the release contains

The datasheet and README describe CUAD v1 as more than 13,000 labels across 510 commercial contracts and 41 categories. The files they list are:

- `master_clauses.csv` (and an xlsx copy)
- one SQuAD-style JSON (`CUAD_v1.json` / `CUADv1.json`)
- 28 Excel label reports
- 510 PDFs
- 510 TXT conversions

On Hugging Face the bundle lives at `theatticusproject/cuad`, revision tree `CUAD_v1/`. The dataset page listed the bundle at 159 MB. Folder names on Hugging Face are `full_contract_pdf` and `full_contract_txt`. The README text says `full_contracts_pdf` and `full_contracts_txt`. Use the names that exist in the tree.

PDFs are nested. `full_contract_pdf` contains `Part_I`, `Part_II`, and `Part_III`. Those parts contain contract-type folders, and the PDFs are inside those folders. A download script has to walk the tree. It cannot assume a flat directory.

GitHub `data.zip` (18,309,308 bytes compressed) contains only:

- `CUADv1.json` (40,128,638 bytes)
- `train_separate_questions.json` (35,065,844 bytes)
- `test.json` (7,378,232 bytes)

It does not contain the PDFs. The authors' repository also contains `evaluate.py`, `category_descriptions.csv`, and training code aimed at extractive question answering. It does not contain a script that rebuilds `train_separate_questions.json` and `test.json` from the CSV. That script was requested in [GitHub issue #3](https://github.com/TheAtticusProject/cuad/issues/3) and was still absent. ContractIQ will treat the published JSON files as the split of record, and will not invent a new test split.

`datasets.load_dataset("theatticusproject/cuad-qa")` is not a reliable loader right now. The Hugging Face dataset card still documents the QA view, and the viewer reports that dataset scripts are no longer supported because `cuad-qa.py` is present. Phase 2 should read the JSON and CSV directly.

License, from the datasheet: Creative Commons Attribution 4.0 for the dataset. The datasheet also says the authors make no warranty about the underlying contracts, which are public EDGAR filings, and that CUAD should not be the sole input for drafting, contract management, dispute resolution, or legal advice.

Contracts were selected from 25 agreement types (affiliate, license, service, and so on). The datasheet's type counts sum to 510. EDGAR filings are material contracts of reporting companies. The datasheet itself says they are more heavily negotiated than contracts in general. Metrics on CUAD do not automatically transfer to a random private-company contract.

## `master_clauses.csv`

Parsed locally:

| Property | Observed value |
| --- | --- |
| Data rows | 510 |
| Columns | 83, and every data row has 83 fields |
| Column 0 | `Filename` |
| Remaining columns | 41 pairs of `<Category>` and `<Category>-Answer` |

Every filename in the sample of the file ends in `.pdf`. Example:

`CybergyHoldingsInc_20140520_10-Q_EX-10.27_8605784_EX-10.27_Affiliate Agreement.pdf`

The category clause cell is a stringified Python list, not a bare string:

- absent clause: `[]`
- one span: a one-element list
- several spans: a longer list

`ast.literal_eval` parsed all 20,910 clause cells (510 × 41). `json.loads` failed on 6,034 cells because many lists use single quotes. The loader must use a Python-literal parser, then immediately convert to plain strings. It must not `eval` arbitrary input in the application path; the gold file is a known dataset, and the parser should accept only lists of strings.

Span counts across those 20,910 cells:

| Spans in the cell | Cells |
| --- | --- |
| 0 | 14,208 |
| 1 | 4,331 |
| 2 | 970 |
| 3 | 400 |
| 4 | 455 |
| 5 | 240 |
| 6 | 101 |
| 7 | 75 |
| 8 or more | 130 |

The largest cell observed was `Parties` on one construction and maintenance agreement, with 55 spans. Multi-span answers are a normal case, especially for parties.

Answer columns are normalized by the annotators. Thirty-three categories are stored as `Yes` or `No`. Eight categories are stored as names, dates, durations, or jurisdictions. The datasheet's examples match the file: agreement dates such as `5/8/2014`, redacted dates such as `[]/[]/2020`, expiration values such as `perpetual` and `Perpetual`, renewal values such as `successive 1 year`.

`Warranty Duration-Answer` is `Yes` or `No` in the CSV (75 `Yes`, 435 `No`). The README and `category_descriptions.csv` say the answer format is a number of months or years. The duration text, when present, is inside the clause span. The CSV does not contain a normalized duration. Span overlap can be scored for this field immediately. A duration exact-match score needs a separate gold normalization, created by hand on the development split, and that new gold must be frozen before any model sees it.

Header defect to preserve, not "fix" in a way that drops the column: the answer header is `Notice Period To Terminate Renewal- Answer` with a space before `Answer`.

Names differ across artifacts. Examples:

| README / prose | CSV and QA JSON key |
| --- | --- |
| Notice to Terminate Renewal | Notice Period To Terminate Renewal |
| Price Restriction | Price Restrictions |
| Right of First Refusal, Offer or Negotiation (ROFR/ROFO/ROFN) | Rofr/Rofo/Rofn |

Canonical field ids will be the CSV category headers. Display names and the question text from `category_descriptions.csv` are aliases.

Clause presence and normalized answers sometimes diverge. Counts from the CSV:

| Field | Span and answer | Span only | Answer only | Neither |
| --- | --- | --- | --- | --- |
| Document Name | 510 | 0 | 0 | 0 |
| Parties | 509 | 0 | 0 | 1 |
| Agreement Date | 463 | 7 | 2 | 38 |
| Effective Date | 356 | 34 | 3 | 117 |
| Expiration Date | 327 | 86 | 2 | 95 |
| Renewal Term | 160 | 16 | 3 | 331 |
| Notice Period To Terminate Renewal | 100 | 11 | 1 | 398 |
| Governing Law | 431 | 6 | 3 | 70 |

For the Yes/No columns, a `No` answer is paired with `[]`. A `Yes` answer is paired with one or more spans. "Span only" in the table above means a span whose normalized answer cell is empty, which happens on the value fields.

Positive (`Yes`, or a non-empty value answer) counts are heavily skewed. Rarest presence labels in the full CSV:

| Answer column | Yes | No |
| --- | --- | --- |
| Source Code Escrow | 13 | 497 |
| Price Restrictions | 15 | 495 |
| Unlimited/All-You-Can-Eat-License | 17 | 493 |
| Affiliate License-Licensor | 23 | 487 |
| Most Favored Nation | 28 | 482 |
| Third Party Beneficiary | 33 | 477 |

Accuracy is a misleading headline metric on these fields. A predictor that always emits `No` looks strong and finds none of the clauses a reviewer opened the document to find.

## Category groups

The README groups categories that can share wording. Group 1 is the date and term cluster (agreement date, effective date, expiration date, renewal term, notice period). Group 2 is competitive restrictions. Group 3 is change of control and anti-assignment. Group 4 is license grant and several license qualifiers.

`category_descriptions.csv` disagrees with the README on several group numbers:

| Category | README group | `category_descriptions.csv` group |
| --- | --- | --- |
| Unlimited/All-You-Can-Eat-License | none (`-`) | 4 |
| Post-Termination Services | none | 5 |
| Audit Rights | none | 5 |
| Uncapped Liability | 5 | 6 |
| Cap on Liability | 5 | 6 |

`evaluate.py` does not use the group column. ContractIQ will keep both mappings in the catalog and will not treat either as silently corrected. Category-level reports use the 41 fields. Group-level reports wait until one mapping is chosen and written down.

`category_descriptions.csv` also leaves the answer-format cell blank for Affiliate License-Licensee. The master CSV stores that field as Yes/No.

## SQuAD-style JSON

`test.json` and `train_separate_questions.json` have the same top-level shape: `version` and `data`. Each contract is one object with `title` and `paragraphs`. In both files that were counted, each contract has exactly one paragraph. The README describes a paragraph-level modeling setup. The published JSON used here stores the whole contract as one `context` string.

Each QA object has `id`, `question`, `answers`, and `is_impossible`.

- `answers` is a list of `{text, answer_start}`.
- `is_impossible` is true exactly when `answers` is empty. On `test.json` that relationship held for all 4,182 questions.
- Question text follows the authors' template: highlight the parts related to the category, then a short description.
- `answer_start` is a character offset into that context. On the first 20 test contracts, every answer string occurred inside its context.

The official split, counted from the JSON:

| File | Contracts | QA rows | Rows with at least one answer | Rows with no answer | QA rows with multiple answers |
| --- | --- | --- | --- | --- | --- |
| `train_separate_questions.json` | 408 | 22,450 | 11,180 | 11,270 | 0 |
| `test.json` | 102 | 4,182 | 1,244 | 2,938 | 482 |

408/510 and 102/510 are the paper's 80/20 contract split. The contract sets are disjoint. The Hugging Face `cuad-qa` card's 22,450 / 4,182 figures match these QA-row counts. They are not contract counts.

`test.json` keeps every span for a category on one question, which is why 482 test questions have multiple answers. `train_separate_questions.json` splits those spans into separate questions (`...__Parties_0`, `...__Parties_1`) and therefore shows zero multi-answer questions. Evaluation against the test file must accept a list of spans per category. Training-style row counts must not be compared to test-style row counts.

Context length in characters (the converted contract text, not a token count):

| Split | Min | Median | 90th percentile | Max | Mean |
| --- | --- | --- | --- | --- | --- |
| Test | 645 | 25,392 | 102,071 | 300,768 | 46,848 |
| Train | 1,081 | 35,902 | 127,205 | 338,211 | 53,992 |

A single prompt cannot assume the whole contract fits. The longest training context is on the order of a few hundred thousand characters. Token counts depend on the tokenizer and will be measured in Phase 2, not estimated here as a model limit.

The converted context that was sampled has no form-feed and no `Page ` marker. Page traceability has to be rebuilt from the PDF. The README warns that the TXT conversion changes spacing and drops table layout, and that annotators sometimes joined non-adjacent spans. A quote from the gold span may therefore fail an exact search against a fresh PDF extraction even when both refer to the same clause. The evaluator has to allow a normalized comparison, and a failed exact match must be reported rather than silently treated as a model error.

### Joining CSV rows to JSON contracts

Raw filenames do not match raw JSON titles. Extensions differ (`.pdf` / `.PDF`), one CSV filename carries a trailing quote, and `&` in a CSV name is often `_` in the JSON title (`A&R` versus `A_R`, `MOELIS&CO` versus `MOELIS_CO`).

This normalization matched all 408 training titles and all 102 test titles, with no duplicate keys and no leftovers:

1. Strip whitespace and a surrounding single quote.
2. Remove a trailing `.pdf` ignoring case.
3. Lowercase.
4. Replace `&` with a space. Do not expand it to the word "and".
5. Replace every remaining non-alphanumeric run with a single space.
6. Collapse whitespace.

The document id stored by ContractIQ is this normalized key, plus the original filename and the original JSON title. Gold files are copied, not edited.

### Test-set label counts

Positive contracts per category in `test.json` (a contract counts once if that question has any answer):

| Category | Positive contracts | Negative | Of which have multiple spans |
| --- | --- | --- | --- |
| Price Restrictions | 0 | 102 | 0 |
| Source Code Escrow | 1 | 101 | 1 |
| Most Favored Nation | 3 | 99 | 0 |
| Unlimited/All-You-Can-Eat-License | 3 | 99 | 1 |
| Affiliate License-Licensor | 6 | 96 | 4 |
| Third Party Beneficiary | 6 | 96 | 2 |
| Joint Ip Ownership | 7 | 95 | 4 |
| No-Solicit Of Customers | 7 | 95 | 4 |
| Non-Disparagement | 7 | 95 | 4 |
| Warranty Duration | 10 | 92 | 3 |
| No-Solicit Of Employees | 10 | 92 | 4 |
| Affiliate License-Licensee | 12 | 90 | 6 |
| Uncapped Liability | 13 | 89 | 2 |
| Irrevocable Or Perpetual License | 13 | 89 | 4 |
| Liquidated Damages | 14 | 88 | 5 |
| Notice Period To Terminate Renewal | 16 | 86 | 2 |
| Competitive Restriction Exception | 16 | 86 | 8 |
| Volume Restriction | 17 | 85 | 10 |
| Rofr/Rofo/Rofn | 17 | 85 | 12 |
| Non-Transferable License | 22 | 80 | 8 |
| Non-Compete | 23 | 79 | 12 |
| Ip Ownership Assignment | 23 | 79 | 15 |
| Covenant Not To Sue | 24 | 78 | 10 |
| Renewal Term | 26 | 76 | 3 |
| Change Of Control | 26 | 76 | 15 |
| Termination For Convenience | 29 | 73 | 9 |
| Post-Termination Services | 29 | 73 | 15 |
| Insurance | 32 | 70 | 21 |
| Minimum Commitment | 32 | 70 | 20 |
| Exclusivity | 33 | 69 | 21 |
| Revenue/Profit Sharing | 35 | 67 | 22 |
| Audit Rights | 38 | 64 | 24 |
| Cap On Liability | 44 | 58 | 28 |
| License Grant | 50 | 52 | 30 |
| Effective Date | 70 | 32 | 14 |
| Anti-Assignment | 72 | 30 | 28 |
| Expiration Date | 78 | 24 | 5 |
| Governing Law | 83 | 19 | 5 |
| Agreement Date | 93 | 9 | 0 |
| Document Name | 102 | 0 | 0 |
| Parties | 102 | 0 | 101 |

`Price Restrictions` has zero positive test contracts. The training file has 27 answer-bearing QA rows for that category. The paper already reported that this provision did not appear in the test set because of the random split. A test-set F1 for that field is undefined on the positive class. It stays in the schema, and its test metric is reported as "no positive support" rather than as a score of zero or one.

`Parties` is positive on every test contract, and 101 of 102 have more than one span. `Document Name` is positive on every test contract with a single span in this count.

## How the authors score a span

From the paper and from `evaluate.py`:

- A true positive is a ground-truth span that matches some prediction.
- A false positive is a prediction that matches no ground-truth span.
- A false negative is a ground-truth span that matches no prediction.
- Several predictions that hit the same ground-truth span count as one true positive. Extra unmatched predictions are false positives. This is one-to-one at the ground-truth span, not "any overlap inflates recall."
- Match rule: Jaccard similarity of word sets ≥ 0.5.
- Word sets are built by lowercasing, deleting `.` `,` `;` `:`, replacing `/` with space, and splitting on spaces.
- For `Parties` only, a match is also accepted when the ground-truth string is a substring of the prediction.
- Empty predictions are ignored.
- The paper's headline metrics are area under the precision-recall curve, plus precision at 80% recall and precision at 90% recall, because the label set is sparse and the model emits a confidence. Those curves require a confidence that ranks spans. An LLM that returns one structured object per field does not automatically provide that curve.

ContractIQ will implement this span metric so results can be discussed against the published task. The product metric is separate and is defined in [EXPERIMENT_PLAN.md](EXPERIMENT_PLAN.md): one normalized field value per category, plus evidence, scored with precision, recall, and F1. Both numbers are reported. Neither is silently substituted for the other.

The paper's Table 2 reports extractive QA models trained on CUAD, including DeBERTa-xlarge at 47.8 AUPR and 44.0 precision at 80% recall, under their training setup on 8 A100 GPUs. That table is background. It is not a target ContractIQ has measured, and it is not a forecast.

## Sample PDF

One file was downloaded:

`UnionDentalHoldingsInc_20050204_8-KA_EX-10_3345577_EX-10_Affiliate Agreement.pdf` (80,849 bytes, PDF 1.4).

Observations limited to this file:

- Streams use FlateDecode.
- Embedded subset fonts include Courier New.
- The producer string in the content is EvoPdf.
- Text operators exist, so a text layer is present.
- Show-text strings are UTF-16 with a leading NUL byte per character. A parser that assumes PDF literal strings are Latin-1 will emit garbage.
- The page content box on the body stream is very tall (about 1208 × 4501 units). Layout from this conversion should not be assumed to match a normal letter page until more files are measured.
- A footer line is selectable text: `Source: UNION DENTAL HOLDINGS, INC., 8-K/A, 2/4/2005`.

This single file is enough to reject two assumptions: that the PDFs are empty scans, and that any PDF library will return clean text without an encoding-aware extractor. It is not enough to estimate what fraction of the 510 files need OCR. That fraction is an output of Experiment 2, measured on the development split.

## What Phase 2 rechecked in code

Loaders now read the CSV and both JSON files. On this machine that check found:

- All 408 training ids and all 102 test ids join the 510 CSV rows. The two splits are disjoint.
- For every field on every JSON contract, the CSV span list is empty exactly when the JSON answer list is empty.
- Document-name span texts match as a set. Order does not. Other fields often differ in span boundaries because the CSV joins non-adjacent text with the literal marker `<omitted>` (695 spans contain that marker). The JSON keeps those pieces separate. Loaders preserve both forms and do not rewrite the files.
- `Price Restrictions` is empty on all 102 test contracts. Parties have more than one span on 101 test contracts.

## Implications for ContractIQ

1. Freeze the official 102-contract test set. Do all prompt, parser, and threshold choices on a development subset of the 408.
2. Store original filenames, JSON titles, and the normalized id. Do not rewrite gold files.
3. Parse clause cells as Python literals of strings.
4. Score spans and normalized values as different outputs.
5. Rebuild page coordinates from the PDF. Do not expect them in the TXT or JSON context.
6. Treat missing fields as first-class. Most category cells are empty lists.
7. Report per-field metrics. Micro-averages will be dominated by common fields such as document name, parties, dates, and governing law.
8. Keep rare fields in the schema, and suppress a positive-class score when the evaluated split has no positives.
9. Download data with a script into `data/raw/`, which is gitignored. Record the file hashes and the Hugging Face / GitHub revisions in the split manifest.
