# Showcase sample contract

Phase S2.

File: `demo/fixtures/lumen_harbor_services_agreement.pdf`

Source text: `demo/fixtures/lumen_harbor_services_agreement.txt`

This agreement is original fictional demonstration data created solely for ContractIQ. The parties, dates, and clauses are invented. It is not a real contract, not a CUAD document, and not legal advice. No third-party contract template was copied.

## Parties and purpose

- Provider: Northline Analytics LLC
- Customer: Cedar and Quill Press Inc.
- Document name: Lumen Harbor Software Services Agreement

## Fields covered

The PDF contains clauses for the 13 active extraction fields:

| Field | How the sample treats it |
| --- | --- |
| Document Name | Title line |
| Parties | Two named fictional companies |
| Agreement Date | March 3, 2026 |
| Effective Date | March 15, 2026 |
| Expiration Date | March 14, 2028 |
| Renewal Term | Successive twelve-month periods |
| Notice Period To Terminate Renewal | Sixty days |
| Governing Law | Delaware |
| Termination For Convenience | Thirty days' notice |
| Anti-Assignment | Consent required, with a successor exception |
| License Grant | Expressly not granted |
| Audit Rights | Annual usage-record audit |
| Cap On Liability | Fees paid in the prior twelve months |

## Intentionally difficult passages

- Agreement Date and Effective Date are different.
- The first-month invoices may say "March 2026 start" without a day.
- Renewal notice and in-term termination notice are different.
- Termination for convenience, termination for breach, and expiration are all present and distinguished.
- The license section uses the word "license" while granting none.
- The liability cap has a confidentiality carve-out.
- Party names appear again in the signature block.

A live model may find those passages harder than the offline fixture. That is useful for a later real-provider demonstration. The offline fixture uses quotes that occur in the parsed text.

## Generation

```bash
.venv/bin/python scripts/generate_showcase_pdf.py
```

The PDF uses a Helvetica text layer so pypdfium2 can read it without OCR.
