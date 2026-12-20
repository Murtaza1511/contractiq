# Visual asset checklist

Status: historical. Inspected on 13 December 2026. The current screenshot list is in the repository README.

Inspected the repository on 13 December 2026. No PNG, SVG, JPG, or WebP files are part of the project. Do not draw a chart that is not in an artifact.

## Already available as text

| Asset | Where | Use |
| --- | --- | --- |
| System, ingestion, extraction, evaluation, serving, job, budget, and recovery diagrams | `docs/diagrams/*.mmd` | README and case studies. GitHub renders Mermaid when the same source is fenced in a `.md` file. Raw `.mmd` files are the source. |
| 82-contract score table | `docs/RESEARCH_FINAL_REPORT.md` | The only overall quality figure to show. |
| 10-contract pilot table | same file | Label it as 10 contracts. |
| Parser table | `docs/PARSER_BENCHMARK.md` | 172/174 and the two timings. Not an F1 chart. |
| Party v002 and Date v003 tables | `docs/RESEARCH_FINAL_REPORT.md` | Negative results. |
| Cost and latency table | same file | Baseline, not the serving checks. |

## Worth creating later, from those tables only

1. Grouped bars for the four 82-contract micro-F1 cells: Luna v1, Luna v2.1, Terra v1, Terra v2.1. Title the sample "82 development contracts, 13 fields." Do not add the pilot bars to the same axis.
2. A second, separate chart for the 10-contract pilot if a slide needs it. Different title, different sample size.
3. Two bars for baseline provider cost, `$0.215911725` and `$2.04856225`. Do not plot Phase 8.5 (`$0.03687945`, eight serving jobs) or Phase 11 (`$0.0022806`, two serving jobs) on that chart. Those are serving checks.
4. A small before/after for Parties only: v001 versus v002 complete-set counts (50 to 14, 51 to 8). Caption it "Parties only, not overall F1."

No chart file was generated in this phase. A rendered image would round the published decimals and create a second source.

## Screenshots still to take

The list is in `docs/DEMO_GUIDE.md`. Capture them from a synthetic one-page PDF. Do not photograph a CUAD contract, a generation id, or a key.

## Do not create

- A single "model accuracy" number.
- A chart that mixes v1, v2.1, 6A, and 6B.
- An architecture picture that shows OCR feeding the extractor or gold labels flowing into the prompt.
- A production-deployment diagram. The implemented picture is loopback Compose.
