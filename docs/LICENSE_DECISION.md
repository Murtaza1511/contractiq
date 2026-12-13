# License decision

Selected license: MIT.

Copyright holder: Murtaza Tinwala. Copyright year: 2026. The notice in the root `LICENSE` file is `Copyright (c) 2026 Murtaza Tinwala`.

## Why MIT

MIT was selected for permissive reuse, simplicity, commercial-use permission, and suitability for an open-source portfolio engineering project. Recipients may use, modify, and distribute the source code, including in proprietary software, if they keep the copyright notice and this permission notice. MIT does not include an express patent grant.

Apache-2.0 was considered and not selected. It is also permissive. It adds an express patent license from contributors and requires a statement of modifications. Several runtime libraries use Apache-2.0. That fact did not decide the license for this source tree.

## The source license does not cover the dataset or dependencies

The MIT license applies to ContractIQ source code. It does not apply to CUAD data, downloaded contracts, or third-party dependencies.

CUAD v1 is published under CC BY 4.0 by The Atticus Project. That grant covers the dataset. It does not cover ContractIQ's Python, prompts, tests, or documentation. The MIT license does not relicense CUAD, and using CUAD in development does not relicense this code as CC BY 4.0.

Each dependency keeps its own license. Choosing MIT for ContractIQ does not relicense pypdfium2, FastAPI, or any other package in `requirements.lock`. Users must independently comply with those terms and with the CUAD license.

ContractIQ output is not legal advice. The CUAD datasheet says the dataset is not a substitute for legal advice.
