# Motion graphics

Source cards for the S10.4 silent master. Generated PNGs are written to `video/tmp/graphics/` and are gitignored.

## Visual system

| Token | Value | Use |
| --- | --- | --- |
| Dark green | `#1b2826` | Opening, closing, architecture, film frame |
| Paper | `#f4f0e8` | Product workspace |
| Accent | `#1f4f48` | Hairline, kicker, step numbers |
| Warning | `#8a3b12` | Product warning copy only; not used as decoration |
| Title | Iowan Old Style / Palatino | `ContractIQ` |
| Body | Avenir Next | Subtitles, architecture labels, captions |

No glow, particles, gradients, or stock AI imagery.

## Cards

- Opening: `ContractIQ` / `Evidence-Grounded Contract Intelligence`. The S13 cards drop the 4 px accent bar that previously cut the C. A CQ mark sits above the wordmark, not through it.
- Problem (S13): `A model-generated answer is not automatically trustworthy.`
- Architecture: seven serving-path steps with implemented labels, then the production limits
- Closing: same identity, `Local demonstration · Not legal advice`

Architecture steps follow `docs/ARCHITECTURE_OVERVIEW.md` and `docs/MASTER_VIDEO_SCRIPT.md`. Semantic entailment is listed as not evaluated. OCR is listed as not implemented. The 82-contract line is a development experiment, not a production benchmark.
