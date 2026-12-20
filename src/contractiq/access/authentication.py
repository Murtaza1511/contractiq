"""Authentication helpers. Human identity is not inferred from an API key."""

from __future__ import annotations

from datetime import UTC, datetime

from contractiq.access.directory import IdentityDirectory
from contractiq.access.models import HumanPrincipal, MachinePrincipal
from contractiq.api.errors import ApiError
from contractiq.api.keys import hash_api_key, hashes_match


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def authenticate_api_key(
    directory: IdentityDirectory,
    plaintext: str,
    *,
    now: datetime | None = None,
) -> MachinePrincipal:
    """Resolve a machine credential. Possession of the key is not a human login."""
    if not plaintext:
        raise ApiError(401, "unauthorized", "API key is missing or invalid.")
    presented = hash_api_key(plaintext)
    credential = directory.credential_for_hash(presented)
    try:
        matched = credential is not None and hashes_match(credential.key_hash, presented)
    except ValueError:
        matched = False
    if not matched or credential is None:
        raise ApiError(401, "unauthorized", "API key is missing or invalid.")
    if credential.status == "revoked" or credential.revoked_at is not None:
        raise ApiError(401, "revoked", "API key has been revoked.")
    moment = now or datetime.now(UTC)
    if credential.expires_at is not None and _parse_time(credential.expires_at) <= moment.astimezone(UTC):
        raise ApiError(401, "expired", "API key has expired.")
    organization = directory.organization(credential.organization_id)
    if organization is None or organization.status != "active":
        raise ApiError(401, "organization_disabled", "The organization is not active.")
    directory.mark_credential_used(credential.id, now=moment)
    return MachinePrincipal(
        kind="machine",
        credential_id=credential.id,
        organization_id=credential.organization_id,
        scopes=credential.scopes,
    )


def bind_verified_human(
    directory: IdentityDirectory,
    *,
    user_id: str,
    organization_id: str,
) -> HumanPrincipal:
    """Bind a user after an external identity provider has already verified them.

    This function does not check a password and does not accept an API key.
    """
    user = directory.user(user_id)
    if user is None or user.status != "active":
        raise ApiError(401, "unauthorized", "The user is not active.")
    organization = directory.organization(organization_id)
    if organization is None or organization.status != "active":
        raise ApiError(401, "organization_disabled", "The organization is not active.")
    membership = directory.active_membership(organization_id, user_id)
    if membership is None:
        raise ApiError(403, "forbidden", "The user is not a member of this organization.")
    return HumanPrincipal(
        kind="human",
        user_id=user.id,
        organization_id=organization.id,
        membership_id=membership.id,
        role=membership.role,
    )
