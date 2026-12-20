# Demo guide

Current local demonstration. The browser workspace is the default path. This guide does not use the earlier external file `demo-agreement.pdf`.

The current sample is the fictional agreement `demo/fixtures/lumen_harbor_services_agreement.pdf`. It is not a CUAD contract, and it is not the 82-contract development set.

Do not show `.env`, an API key, or a provider generation id.

## Browser path

Python 3.12 and the project virtualenv are enough. Docker is not required.

```bash
.venv/bin/python -m contractiq.showcase start --detach
```

Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/). Choose **Try a sample agreement**, wait for the job, and review the extracted terms with their evidence quotes.

Stop with:

```bash
.venv/bin/python -m contractiq.showcase stop
```

The default showcase mode uses the offline demonstration provider. It needs no API key. Run details distinguish a demo run from a live model run. The browser never receives the local API key.

Optional live extraction:

```bash
export OPENROUTER_API_KEY
.venv/bin/python -m contractiq.showcase start --live --detach
```

The key stays in the environment. Live mode spends provider budget.

Full walkthrough: [SHOWCASE_DEMO_WALKTHROUGH.md](SHOWCASE_DEMO_WALKTHROUGH.md). Setup: [SHOWCASE_LOCAL_SETUP.md](SHOWCASE_LOCAL_SETUP.md). Sample contract: [SHOWCASE_SAMPLE_CONTRACT.md](SHOWCASE_SAMPLE_CONTRACT.md).

## What to say

Contracts hide a few facts in a long PDF. A model can return fluent JSON that cites a sentence the file does not contain. ContractIQ checks the quote against the parsed text and scores that behavior on a frozen development split. It does not score the official CUAD test set.

On the sample agreement:

- The API stores the PDF and a job. It does not call the model.
- The worker parses with pypdfium2, calls the provider, validates the schema, and runs `verify_quote`.
- Gold labels are not imported by that path. Evaluation is a separate program.
- A located quote is not proof that the extracted value is correct.
- `semantic_support` stays `not_evaluated`.
- Renewal Term and Notice Period To Terminate Renewal can show a found quote whose extracted value is not written in that passage.

If a job ends as `outcome_unknown`, stop. Do not submit that document again. The reservation stays.

## Research numbers

Read the 82-contract v2.1 row: Luna micro-F1 `0.696875`, Terra `0.6965572457966372`. They are development-set scores, close, and not a winner. Party v002 raised grounding and collapsed Parties F1, so that prompt was rejected. The 10-contract pilot is a different sample with higher F1. It is not the baseline.

The sample PDF did not produce those F1 numbers.

## Optional command-line showcase

```bash
.venv/bin/python -m contractiq.showcase demo
```

That command uses the same sample PDF and the real local endpoints. It reads the showcase key from `data/showcase-demo/.demo-api-key` and does not print the key.

## Optional API process, without the workspace

The README also documents a direct API and worker. That path is for operators and tests. It is not the current browser demo.

```bash
python -m contractiq.api.admin create-key --tenant local --label dev
export CONTRACTIQ_SERVING_BUDGET_USD=1
uvicorn contractiq.api.main:create_app --factory
python -m contractiq.api.worker
```

Upload `demo/fixtures/lumen_harbor_services_agreement.pdf`. A missing serving budget is a failed worker start.

If the Docker stack is up, use the loopback HTTPS URL in [TLS_AND_REVERSE_PROXY.md](TLS_AND_REVERSE_PROXY.md). Compose does not publish container port 8000. The showcase UI is port 8765.

## Limits

Not production-ready. Single-host SQLite is the default demo backend. Encryption at rest is unverified. OCR is not an extraction step. The official test set is sealed. Source code is under the MIT License in the root `LICENSE` file. CUAD and third-party dependencies keep their own licenses.

## Screenshots

The current capture list is in the repository README. Capture the workspace, not a reconstructed screen. Crop API keys and home-directory prompts. Do not photograph a CUAD contract.

Older API-oriented screenshot and presentation notes remain in the tree as history. See [archive/README.md](archive/README.md).
