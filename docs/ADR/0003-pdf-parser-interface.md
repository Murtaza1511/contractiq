# ADR 0003: Parser interface, with a permissively licensed default

- Status: Accepted
- Date: 2026-12-11

## Context

Page text and page numbers are required. Bounding boxes are required when the library can supply them. The official TXT and JSON contexts do not contain page breaks, so the PDF is the source for traceability.

One sampled CUAD PDF is a text-layer file produced by EvoPdf, with UTF-16 show-text strings. That rules out naive byte scraping for that file. It does not rank libraries.

PyMuPDF is a common recommendation and is AGPL-3.0, with a separate commercial license. This repository is a portfolio project that is expected to be runnable by other people. An AGPL default is a distribution decision, not just a technical one.

The machine has no NVIDIA GPU. Parser code must run locally on Apple Silicon.

## Decision

1. The pipeline depends on a `PageParser` protocol that returns pages of text and optional blocks with boxes.
2. The default backend is pypdfium2.
3. The second backend, for Experiment 1, is pdfplumber.
4. PyMuPDF is an optional extra, documented as AGPL, and is not imported by the default install.
5. OCR is a later stage, triggered by a text-density gate, not a flag that is always on.

## Alternatives

| Alternative | Why it was rejected as the default |
| --- | --- |
| PyMuPDF | Capability is real. The AGPL obligation is the reason it is optional rather than default. Experiment 1 can still measure it if you opt in |
| pypdf alone | Too little layout information for evidence coordinates |
| unstructured as the parser | Hides which engine ran, which makes Experiment 1 harder to interpret |
| OCR every page | The sampled file has a text layer. Always-on OCR spends CPU before the OCR rate is known |

## Consequences

- Experiment 1 is a real comparison, not a formality. The default can lose.
- Docker and the README must mention Tesseract only when the OCR adapter lands.
- A parser that cannot return boxes still satisfies the MVP if it returns page numbers. The evidence object allows a null box.

## Revisit when

Experiment 1 shows a material gap in gold-span recovery on the development split. The winner becomes the default, and this ADR is superseded with the measured table attached. If the winner is PyMuPDF, the superseding ADR records the license choice explicitly.

## Later record

13 December 2026. The 10-contract benchmark did not show that gap: both text parsers located 172/174 spans after punctuation. Phase 15.1 inspected 1,665 pages of the frozen 82-contract split in shadow mode and accepted 0 glyphs. This ADR is not superseded. The default remains pypdfium2 `get_text_bounded`. `CONTRACTIQ_GLYPH_RECOVERY` defaults to `off`, and `on` is unsupported. See `docs/GLYPH_RECOVERY_RESEARCH_CONCLUSION.md`.
