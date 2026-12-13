"""Deterministic evidence checks. No model is called from this package."""

from contractiq.validation.evidence import EvidenceCheck, judge_field, verify_quote

__all__ = ["EvidenceCheck", "judge_field", "verify_quote"]
