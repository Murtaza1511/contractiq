"""Provider and budget failures. These are not field values."""


class ProviderError(Exception):
    """A model call failed. `classification` is stable; the message is detail."""

    def __init__(
        self,
        classification: str,
        message: str,
        *,
        retryable: bool,
        status_code: int | None = None,
        generation_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.classification = classification
        self.retryable = retryable
        self.status_code = status_code
        self.generation_id = generation_id


class BudgetExhausted(Exception):
    """The next request's conservative estimate does not fit the remaining cap."""

    def __init__(self, spent_usd: str, reserved_usd: str, cap_usd: str) -> None:
        super().__init__(
            f"budget exhausted: spent {spent_usd}, next reserve {reserved_usd}, cap {cap_usd}"
        )
        self.spent_usd = spent_usd
        self.reserved_usd = reserved_usd
        self.cap_usd = cap_usd


class PriceUnavailable(Exception):
    """No snapshot price, or the prompt is inside the undocumented override band."""

    def __init__(self, message: str) -> None:
        super().__init__(message)


class DuplicateExtraction(Exception):
    """This run already stored the document, so the model is not called again."""

    def __init__(self, run_id: str, document_id: str, status: str) -> None:
        super().__init__(f"document {document_id} is already stored on run {run_id} with status {status}")
        self.run_id = run_id
        self.document_id = document_id
        self.status = status
