# Model comparison

Scored retry: batch `20261212T143617Z-ef8fdf9e`. Ten frozen development contracts, 13 fields, prompt `v001`, schema `1.0.0`, full-document context, pypdfium2. Temperature was not sent. Both aliases routed to OpenAI.

The scores below are that batch only. Two earlier attempts are kept separate.

## Attempts

| Batch | What happened | Completions | Provider cost in the scores |
| --- | --- | ---: | --- |
| `20261212T142236Z-ebb243fd` | HTTP 402 before any completion. The account had not purchased credits. Terra was not called. | 0 | none; debited $0 |
| `20261212T143604Z-9a860098` | A second pilot process overlapped this retry for about three minutes and was stopped. Same aliases, same routed model ids. Its answers are not scored. | 10 Luna and 4 Terra | $0.145136875, excluded |
| `20261212T143617Z-ef8fdf9e` | The scored retry. Luna finished all 10, then Terra finished all 10. | 20 | $0.221174 |

The 402 files are in `experiments/model_comparison/prior_attempts/20261212T142236Z-ebb243fd/` and `experiments/pilot_10/20261212T142236Z-ebb243fd/`. The stopped overlap is in `data/processed/pilot10/20261212T143604Z-9a860098/`.

Before this retry the key’s account had $5.00 of credits and $0.22722122 of prior usage, so $4.77277878 remained. The scored run plus the stopped overlap is $0.366310875 of reported provider cost. That is under the $5 pilot cap. The budget controller did not refuse a request.

## Routed models

| Requested alias | Actual model | Provider | Completions |
| --- | --- | --- | ---: |
| `~openai/gpt-luna-latest` | `openai/gpt-6-luna` | OpenAI | 10 |
| `~openai/gpt-terra-latest` | `openai/gpt-6.1-terra` | OpenAI | 10 |

Every completion returned a generation id. All 20 first responses validated against the schema. There were no repair calls.

## Field scores

Micro counts use the same 88 gold-positive field instances for both models. Precision’s denominator is true positives plus false positives. Recall’s denominator is true positives plus false negatives. A field whose gold has spans but no answer text is `gold_answer_missing` and is left out of F1. An ambiguous quote is not uniquely verified. Semantic support was not evaluated.

| | Luna | Terra |
| --- | ---: | ---: |
| True positives | 39 | 41 |
| False positives | 44 | 42 |
| False negatives | 49 | 47 |
| Precision | 0.46987951807228917 (39/83) | 0.4939759036144578 (41/83) |
| Recall | 0.4431818181818182 (39/88) | 0.4659090909090909 (41/88) |
| Micro-F1 | 0.456140350877193 | 0.47953216374269003 |
| Macro-F1 | 0.43186813186813183 | 0.45750915750915755 |
| Fields with a defined F1 | 13/13 | 13/13 |

| Field | Gold positive | Luna P / R / F1 | Terra P / R / F1 |
| --- | ---: | --- | --- |
| Document Name | 10 | 0.300 / 0.300 / 0.300 | 0.300 / 0.300 / 0.300 |
| Parties | 10 | 0 / 0 / 0 | 0 / 0 / 0 |
| Agreement Date | 9 | 0 / 0 / 0 | 0 / 0 / 0 |
| Effective Date | 8 | 0 / 0 / 0 | 0 / 0 / 0 |
| Expiration Date | 4 | 0 / 0 / 0 | 0 / 0 / 0 |
| Renewal Term | 4 | 0 / 0 / 0 | 0 / 0 / 0 |
| Notice Period To Terminate Renewal | 3 | 0 / 0 / 0 | 0 / 0 / 0 |
| Governing Law | 10 | 1 / 1 / 1 | 1 / 1 / 1 |
| Anti-Assignment | 7 | 0.750 / 0.857 / 0.800 | 0.875 / 1 / 0.933 |
| Cap On Liability | 8 | 1 / 0.750 / 0.857 | 1 / 0.750 / 0.857 |
| Termination For Convenience | 3 | 0.750 / 1 / 0.857 | 0.750 / 1 / 0.857 |
| License Grant | 5 | 0.800 / 0.800 / 0.800 | 1 / 1 / 1 |
| Audit Rights | 7 | 1 / 1 / 1 | 1 / 1 / 1 |

Terra’s only field gains on this sample are one Anti-Assignment true positive and one License Grant true positive. Governing Law, Cap On Liability, Termination For Convenience, and Audit Rights match exactly. The six zero-F1 fields match exactly too. Macro-F1 differs by about 0.026. That is not enough evidence to rank one alias above the other.

## Evidence and schema

| | Luna | Terra | Denominator |
| --- | ---: | ---: | --- |
| Evidence occurrence | 0.9809523809523809 | 1.0 | quotes with text: 105 Luna, 100 Terra |
| Unique grounding | 0.9047619047619048 (95) | 0.89 (89) | same |
| Ambiguous evidence | 0.0761904761904762 (8) | 0.11 (11) | same |
| Quotes not found | 2 | 0 | same |
| Schema-valid, first response | 1.0 (10/10) | 1.0 (10/10) | first completions |
| Unsupported value | 0.11842105263157894 (9/76) | 0.13157894736842105 (10/76) | fields with a value and a located quote |
| Missing field | 0.36923076923076925 (48/130) | 0.3769230769230769 (49/130) | 10 contracts × 13 fields |

Context recall on the text shown to both models is 0.7385772122614228. That is the whitespace coverage of the gold spans, the same figure as the earlier pilot. It is not extraction accuracy.

## Cost and latency

Reported provider cost is the usage cost on the completion. The snapshot estimate for the same 20 calls was $0.4913073. The reported cost was $0.221174. The estimate is not the expenditure.

| | Luna | Terra |
| --- | ---: | ---: |
| Input tokens | 183315 | 183315 |
| Output tokens | 15337 | 12201 |
| Provider cost | $0.00950435 | $0.21166965 |
| Cost per completed contract | $0.000950435 | $0.021166965 |
| Mean request latency | 8079.2 ms | 14924.9 ms |
| Mean document latency | 8189.6 ms | 15022.6 ms |
| Provider cost missing | 0 | 0 |

Inputs match because the prompts match. Terra’s reported cost is about 22 times Luna’s on this sample. One Terra call, the Verizon agreement at 64,866 input tokens, accounts for $0.08743675 of Terra’s $0.21166965.

## What the zero-F1 fields are doing

The models did not leave these fields blank. The published F1 still counts them wrong.

Dates. Eight or nine agreement dates per model came back as `YYYY-MM-DD`, for example `2015-04-14` where the gold answer is `4/14/15`. The comparator parses a four-digit year and does not parse that two-digit form, so the strings do not match. One gold date is the redacted `03/[]/2018`; both models abstained. Another gold date is `08/[]/2019`; the models returned `August __, 2019` and `08/__/2019`.

Parties. The predictions are the legal names. The gold answer keeps the defined-term parentheticals, such as `PennTex North Louisiana Operating, LLC ("Carrier")`. Set equality against that full string fails for every contract. One or two party fields were also `evidence_unsupported` because a quote was ambiguous.

Document Name. The title text usually matches. Six of ten per model are `evidence_unsupported` because the title occurs more than once, so no offset was chosen. Those are not true positives. Three per model were unique and matched.

Renewal term and notice period. Several values are the right idea and the quote is a nearby sentence that does not contain the normalized value (`thirty (30)` in the quote, `30 days` in the value). Those stay unsupported. They are not semantic matches.

Clause fields that the scorer can check directly, Governing Law and the yes/no clauses, are where the two models actually agree and score well.

## Recommendation

Keep both aliases available. This sample does not justify replacing Luna with Terra, or the reverse. Terra’s F1 edge is two true positives. Luna is cheaper and faster on the same inputs.

Do not change prompt `v001` from these results. Do not start the 82-contract evaluation until the date and party comparison rules are reviewed, because those rules are currently assigning zero F1 to answers that name the same day and the same companies.

Records for the scored retry:

- `experiments/model_comparison/report.json`
- `experiments/model_comparison/model_comparison.csv`
- `experiments/model_comparison/field_metrics.csv`
- `experiments/model_comparison/failures.csv`
