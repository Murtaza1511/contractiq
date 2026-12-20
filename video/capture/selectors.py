"""Selectors and expected copy confirmed against the live showcase UI."""

from __future__ import annotations

VIEWPORT = {"width": 1440, "height": 900}
DEVICE_SCALE_FACTOR = 2

PAGE_TITLE = "#page-title"
SESSION_STATUS = "#session-status"
RAIL = "aside.rail"
MAIN = "#main"

EMPTY_TITLE = "Your contracts"
EMPTY_COPY = "Your workspace is empty. Add a contract to get started."
ADD_CONTRACT = 'a.btn[href="#/upload"]'
RUN_SAMPLE = "#run-sample"

UPLOAD_TITLE = "Bring a contract into your workspace"
DROPZONE = "#dropzone"
UPLOAD_SAMPLE = "#upload-sample"

PROGRESS_TITLE = "Extracting terms"
PROGRESS_STATUSES = (
    "Waiting to start",
    "Preparing",
    "Reading the contract",
    "Ready to review",
)

RESULTS_TITLE = "Your contract is ready to review"
FIELD_CARD = "details.field-card"
RUN_DETAILS = "details.run-details"
RUN_DETAILS_SUMMARY = "details.run-details summary"

SAMPLE_FILENAME = "lumen_harbor_services_agreement.pdf"
FIELD_COUNT = 13
FIELD_ORDER = (
    "Document Name",
    "Parties",
    "Agreement Date",
    "Effective Date",
    "Expiration Date",
    "Renewal Term",
    "Notice Period To Terminate Renewal",
    "Governing Law",
    "Anti-Assignment",
    "Cap On Liability",
    "Termination For Convenience",
    "License Grant",
    "Audit Rights",
)

NOTICE_FIELD = "Notice Period To Terminate Renewal"
NOTICE_VALUE = "60 days"
NOTICE_QUOTE = "sixty (60) days"
NOTICE_QUOTE_FOUND = "Quote found"
NOTICE_VALUE_NOT_IN_QUOTE = "Value does not appear in the quote"
NOTICE_SEMANTIC = "Semantic support not evaluated"

LICENSE_FIELD = "License Grant"
LICENSE_NOT_FOUND = "Not found"
LICENSE_NO_CLAUSE = "No supporting clause returned"

RUN_TYPE = "Demo run"
PROVIDER_LABEL = "offline-demo"
ACTUAL_MODEL = "contractiq-offline-demo"
PARSER = "pypdfium2 5.15.2"
SCHEMA = "1.0.0"
