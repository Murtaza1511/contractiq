# ADR 0001: Seal the official CUAD contract split

- Status: Accepted
- Date: 2026-12-11

## Context

CUAD's datasheet says the authors do not publish a train/dev/test split. The paper then describes a random 80/20 split of contracts. The files that the authors' code and the `cuad-qa` loader actually use are in GitHub `data.zip`:

- `train_separate_questions.json`: 408 contracts, 22,450 QA rows
- `test.json`: 102 contracts, 4,182 QA rows

Those two sets are disjoint under the document-key normalization checked in [CUAD_DATASET.md](../CUAD_DATASET.md). The Hugging Face dataset-script loader is currently broken in the datasets library, so the JSON files themselves are the source of the split.

Contract-level separation is the property that matters. A random split of QA rows would put two questions from the same contract on both sides of the cut, and a prompt that had seen the contract could memorize parties, dates, and clause wording.

`Price Restrictions` has no positive example in `test.json`. That matches the paper's note about the random split. It is a property of this split, and a reason to keep the split stable rather than redraw it until every field appears.

## Decision

1. The official 102-contract file is the sealed test set.
2. The official 408-contract file is the only source of development data and few-shot examples.
3. A development subset of the 408 is frozen in a manifest before prompt iteration starts.
4. Evaluation joins on the normalized document key. Gold files are not edited to make filenames match.
5. The extraction package cannot import the gold-label package.

## Alternatives

| Alternative | Why it was rejected |
| --- | --- |
| A new random split of all 510 | Throws away comparability with the published test file and invites redrawing until the metrics look better |
| Row-wise split of the SQuAD JSON | Leaks contracts across splits |
| No held-out set, tune on everything | The brief requires reproducible evaluation and an explicit ban on leakage |
| Treat the datasheet sentence "we do not split" as a ban on using `test.json` | The code and the paper do split. Ignoring `test.json` would hide the only published contract-level cut. The datasheet sentence is recorded as a conflict, and the JSON files are preferred because they are the artifact the authors evaluate |

## Consequences

- Test-set F1 for Price Restrictions cannot be a positive-class score. Reports say so.
- The training JSON explodes multi-span answers into separate questions. Loaders must not assume that 22,450 and 4,182 are comparable units. Contract counts are 408 and 102.
- A developer who reads test labels and edits the prompt has invalidated the seal. The final report states the configuration id that was frozen on dev.

## Revisit when

A newer CUAD release replaces these files. The manifest is rebuilt from the new release and the old test numbers are archived, not merged.
