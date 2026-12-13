"""Store original PDFs by hash. This package does not read gold labels."""

from contractiq.ingestion.store import DocumentRepository, identify_contract

__all__ = ["DocumentRepository", "identify_contract"]
