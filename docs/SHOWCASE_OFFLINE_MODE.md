# Showcase offline mode

Phase S2. Offline mode is a development-only simulator. It is not a model, and it is not an evaluation result.

## Why it exists

The worker normally requires `OPENROUTER_API_KEY` and calls OpenRouter. A reviewer should still be able to run upload, job processing, schema validation, and quote checks with no provider spend.

## How to turn it on

The showcase start command sets `CONTRACTIQ_EXTRACTION_PROVIDER=offline`.

The default for the rest of the application remains `openrouter`. Existing OpenRouter behavior is unchanged.

## What it returns

`OfflineDemoModel` implements the existing `LanguageModel` protocol. It returns schema-compatible JSON for the fictional showcase PDF. The quotes in `demo/fixtures/offline_extraction.json` were copied from the pypdfium2 text of that PDF.

If the uploaded document does not contain the showcase markers, the simulator returns every active field as `absent`. It does not invent values for an unrelated file.

The completion is labeled:

- `provider=offline-demo`
- `actual_model=contractiq-offline-demo`
- `generation_id=simulated-offline-demo`
- `provider_cost_usd=0`

Worker logs include `extraction_provider_offline` with `simulated=true`.

## Safety

- `CONTRACTIQ_REQUIRE_TLS=true` refuses the offline provider.
- Cloud staging still requires a real worker key.
- Offline mode does not change prompt v001, schema 1.0.0, or historical scores.
- Simulated output must never be described as Luna or Terra performance.

## What it does not prove

It does not prove extraction accuracy. It proves that the local serving path can parse the sample PDF, accept a schema-shaped payload, and check quotes against the parsed text.

The fixture quotes are present in the parsed PDF. Two normalized values, Renewal Term and Notice Period To Terminate Renewal, are intentionally left in catalog form, so lexical support can report `not_supported` even though the quotes are located.
