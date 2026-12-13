# LinkedIn project launch

Draft for a personal post. It is not a product announcement. There are no users, no revenue, and no production deployment to describe.

---

I spent this project on a question that sounds smaller than it is: can you pull a fixed set of facts out of a contract PDF and show that the quoted sentence is actually in the file?

ContractIQ is that pipeline. It parses pages with pypdfium2, asks a model for schema-valid JSON, and checks each quote against the parsed text. A quote that appears twice is marked ambiguous instead of silently picking the first hit. A quote that appears once is still not proof the value is right. I left semantic entailment unevaluated and labeled it that way.

I scored it on CUAD, using a frozen 82-contract development split. The official test set stayed sealed. Two research models landed at v2.1 micro-F1 0.696875 and 0.6965572457966372 on that split. The strict score, which also demands a located quote, was 0.40156250000000004 and 0.4163330664531626. I am not calling a winner. On that run one model cost $2.04856225 and the other $0.215911725.

Two prompt revisions looked promising and lost. A party prompt made quotes easier to find and made the party sets much worse. A date prompt stopped the model from inferring dates and did not raise explicit date successes for every model and field. I kept both negative results. Deleting them would make the next experiment look new.

The serving side is a separate API and worker, with tenant API keys, a SQLite budget reservation, and a job state for "the provider may have answered and we did not finish storing it." Those jobs are not retried. I ran that stack on loopback with a local TLS certificate. I did not deploy it publicly, and I am not calling it production-ready. Encryption at rest is still unverified, OCR is not implemented, and one SQLite file is not a multi-host budget.

The useful part was the discipline: seal the test set, separate the scorer from the extractor, and write down the prompt that got worse.

---

## Notes for editing

- The draft uses the published figures. Shortening 0.696875 and 0.6965572457966372 to "0.697" invents a tie that the files do not print. If a caption must be short, name the source report instead of rounding.
- Do not add a customer, a company rollout, or "production-grade."
- Do not attach screenshots that show API keys, generation ids, or someone else's contract.
- ContractIQ source code is MIT. The text is in the root `LICENSE` file. CUAD and third-party dependencies keep their own licenses.
