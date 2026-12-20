"""Isolated identity and authorization foundation.

This package is not wired into the live FastAPI serving path. The current demo
continues to authenticate hashed API keys against `api_keys.tenant_id`.
"""

from contractiq.access.models import (
    ACTIONS,
    LEGACY_SERVICE_SCOPES,
    ROLES,
)

__all__ = ["ACTIONS", "LEGACY_SERVICE_SCOPES", "ROLES"]
