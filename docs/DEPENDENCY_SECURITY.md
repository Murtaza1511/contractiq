# Dependency security

Reviewed on 2026-12-13 from the local virtualenv and the OSV PyPI API. Nothing was upgraded. `pip-audit` is not installed, and it was not added.

## Direct requirements

| Package | Installed | OSV advisories for this version |
| --- | --- | --- |
| fastapi | 0.168.0 | none |
| httpx | 0.29.0 | none |
| pdfplumber | 0.11.11 | none |
| pydantic | 2.14.4 | none |
| pydantic-settings | 2.16.4 | none |
| python-multipart | 0.0.34 | none |
| pypdfium2 | 5.15.2 | none |
| structlog | 26.1.0 | none |
| uvicorn | 0.56.0 | none |

`pdfplumber` is the comparison parser from the benchmark. The serving worker parses with pypdfium2. Removing pdfplumber would drop that benchmark, so it stays.

## Transitive packages checked

starlette 1.10.0, pillow 13.0.0, cryptography 51.0.1, pdfminer.six 20260107, anyio 4.16.0, h11 0.16.0, httpcore 1.0.9, certifi 2026.11.20, idna 3.22, click 8.5.1. OSV reported no advisories for these versions. pytest 9.2.0 is a development dependency and also had none.

`opentelemetry-api` is present in the environment and is not imported by ContractIQ. It is not a direct requirement.

## Configuration defaults

| Setting | Default | Production note |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | empty | The API can boot. The worker exits before it builds a client |
| `CONTRACTIQ_SERVING_BUDGET_USD` | unset, so the cap is `min($5, $15)` | Set this explicitly before any shared or live worker |
| `CONTRACTIQ_EXPOSE_API_DOCS` | false | Leave it false outside local inspection |
| `CONTRACTIQ_LOG_LEVEL` | `INFO` | Logs are ids, stage, and error type |
| `CONTRACTIQ_UPLOAD_MAX_BYTES` | 64 MiB, also the hard parser cap | A lower cap is safe. Raising it above 64 MiB does not raise the hard cap |
| `CONTRACTIQ_MAX_RETRIES` | 2 | Retries are for specific HTTP statuses. Connection errors and `outcome_unknown` are not retried |
| Debug / reload | not enabled by the application factory | Do not start uvicorn with `--reload` against a data directory that holds contracts |

No upgrade is proposed. The installed versions have no matching OSV advisory, and an upgrade was not required to fix the code findings in this phase. Re-query OSV before a deployment freeze. Native pdfium behavior is not fully described by the Python package advisory list.

Parser pin for the frozen configuration remains pypdfium2 5.15.2. Do not move that pin as part of a general dependency bump.
