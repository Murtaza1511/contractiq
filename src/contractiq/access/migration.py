"""Plan a migration from tenant API keys to organization credentials.

This module does not open or write the live serving database.
"""

from __future__ import annotations

from dataclasses import dataclass

from contractiq.access.directory import IdentityDirectory
from contractiq.access.models import LEGACY_SERVICE_SCOPES


@dataclass(frozen=True)
class LegacyKeyRow:
    key_id: str
    tenant_id: str
    key_hash: str
    label: str
    created_at: str
    revoked_at: str | None


@dataclass(frozen=True)
class PlannedOrganization:
    organization_id: str
    name: str
    source_tenant_id: str


@dataclass(frozen=True)
class PlannedCredential:
    credential_id: str
    organization_id: str
    name: str
    key_hash: str
    created_at: str
    revoked_at: str | None
    kind: str
    scopes: frozenset[str]


@dataclass(frozen=True)
class MigrationPlan:
    organizations: tuple[PlannedOrganization, ...]
    credentials: tuple[PlannedCredential, ...]
    users_created: int
    notes: tuple[str, ...]


def plan_legacy_migration(rows: list[LegacyKeyRow]) -> MigrationPlan:
    organizations: dict[str, PlannedOrganization] = {}
    credentials: list[PlannedCredential] = []
    for row in rows:
        tenant_id = row.tenant_id.strip()
        if not tenant_id:
            raise ValueError("legacy tenant id is required")
        if tenant_id not in organizations:
            organizations[tenant_id] = PlannedOrganization(
                organization_id=tenant_id,
                name=tenant_id,
                source_tenant_id=tenant_id,
            )
        credentials.append(
            PlannedCredential(
                credential_id=row.key_id,
                organization_id=tenant_id,
                name=row.label,
                key_hash=row.key_hash,
                created_at=row.created_at,
                revoked_at=row.revoked_at,
                kind="legacy_migrated",
                scopes=LEGACY_SERVICE_SCOPES,
            )
        )
    return MigrationPlan(
        organizations=tuple(organizations.values()),
        credentials=tuple(credentials),
        users_created=0,
        notes=(
            "Each current tenant_id becomes an organization with the same identifier.",
            "Each api_keys row becomes a machine credential with the current data-plane scopes.",
            "No human user is created from an API key.",
            "Migrated credentials do not receive owner or admin permissions.",
            "The live serving database is not modified by this plan.",
        ),
    )


def apply_plan_to_directory(directory: IdentityDirectory, plan: MigrationPlan) -> None:
    """Load a plan into the isolated directory. Never call this on serving.sqlite."""
    for organization in plan.organizations:
        if directory.organization(organization.organization_id) is None:
            directory.create_organization(organization.name, organization_id=organization.organization_id)
    for credential in plan.credentials:
        directory.create_credential(
            organization_id=credential.organization_id,
            name=credential.name,
            actor_id="migration",
            kind=credential.kind,
            scopes=credential.scopes,
            key_hash=credential.key_hash,
            credential_id=credential.credential_id,
            created_at=credential.created_at,
            revoked_at=credential.revoked_at,
        )
