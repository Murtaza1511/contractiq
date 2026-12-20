# Showcase demo walkthrough

Phase S3.1. Browser walkthrough of the ContractIQ workspace. The command-line path remains available.

## Browser path

1. Start the application:

```bash
.venv/bin/python -m contractiq.showcase start --detach
```

2. Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/).
3. Choose **Try a sample agreement**, or open **Add contract** and use the sample action.
4. Wait while the workspace reads the agreement. The page follows the real job status.
5. Review the extracted terms, evidence quotes, and any warnings.
6. Open **Run details** to see whether the run was a demo run or a live model run.
7. Return to the workspace to open another contract.
8. Stop the application:

```bash
.venv/bin/python -m contractiq.showcase stop
```

The browser never asks for the API key. The local gateway supplies it on the server.

## What the sample result should show

- Parties, dates, governing law, and the other active fields
- License Grant not found
- Evidence quotes copied from the parsed PDF
- Semantic support not evaluated
- Renewal Term and Notice Period To Terminate Renewal: the quote is found, and the extracted value does not appear in that quote

A located quote is not proof the value is correct.

If a job ends as `outcome_unknown`, stop. Do not submit that job again.

## Repeat the walkthrough

Restarting the application keeps the existing workspace. Uploading the sample agreement again reuses the same document and can start another extraction.

To clear the showcase workspace first:

```bash
.venv/bin/python -m contractiq.showcase stop
.venv/bin/python -m contractiq.showcase reset
.venv/bin/python -m contractiq.showcase start --detach
```

Reset does not touch `data/serving` or the authoritative demo directory.

## Command-line path

```bash
.venv/bin/python -m contractiq.showcase demo
```

It uses the real endpoints:

1. `GET /health`
2. `POST /api/v1/documents` with `demo/fixtures/lumen_harbor_services_agreement.pdf`
3. `POST /api/v1/documents/{document_id}/extractions`
4. `GET /api/v1/extractions/{extraction_id}` until `completed`, `failed`, or `outcome_unknown`
5. `GET /api/v1/extractions/{extraction_id}/result`

The API key is read from `data/showcase-demo/.demo-api-key`. The command does not print the key.

A second run uploads the same bytes and should report `duplicate=true`.

## Offline versus live

Default start uses the offline provider. The review page records that as a demo run.

Live start uses OpenRouter. Those results are provider output, still not a production claim, and still not the 82-contract development scores. Opening the workspace does not start a live extraction.
