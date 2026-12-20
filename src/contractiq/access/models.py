"""Identity and authorization records. Plaintext API keys are never stored."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Role = Literal["owner", "admin", "member"]
OrganizationStatus = Literal["active", "suspended"]
UserStatus = Literal["active", "disabled"]
MembershipStatus = Literal["active", "removed"]
CredentialStatus = Literal["active", "revoked"]
PrincipalKind = Literal["human", "machine", "operator", "worker"]

ROLES: tuple[Role, ...] = ("owner", "admin", "member")

DOCUMENT_ACTIONS = (
    "document.upload",
    "document.read",
)
JOB_ACTIONS = (
    "job.create",
    "job.read",
    "result.read",
)
CREDENTIAL_ACTIONS = (
    "credential.create",
    "credential.revoke",
    "credential.list",
)
MEMBERSHIP_ACTIONS = (
    "membership.add",
    "membership.remove",
    "membership.change_role",
    "membership.list",
)
ORG_ACTIONS = (
    "organization.read",
    "organization.suspend",
)
ACCOUNTING_ACTIONS = (
    "budget.read",
    "usage.read",
)
AUDIT_ACTIONS = ("audit.read",)
ADMIN_ACTIONS = (
    "admin.recover",
    "admin.reconcile",
)
WORKER_ACTIONS = ("worker.execute",)

ACTIONS: tuple[str, ...] = (
    DOCUMENT_ACTIONS
    + JOB_ACTIONS
    + CREDENTIAL_ACTIONS
    + MEMBERSHIP_ACTIONS
    + ORG_ACTIONS
    + ACCOUNTING_ACTIONS
    + AUDIT_ACTIONS
    + ADMIN_ACTIONS
    + WORKER_ACTIONS
)

# Current tenant API keys can upload, read documents, create jobs, and read results.
# They cannot manage members or credentials. Migration must keep that ceiling.
LEGACY_SERVICE_SCOPES: frozenset[str] = frozenset(DOCUMENT_ACTIONS + JOB_ACTIONS)
ORGANIZATION_SERVICE_SCOPES: frozenset[str] = LEGACY_SERVICE_SCOPES

DATA_PLANE_ACTIONS: frozenset[str] = LEGACY_SERVICE_SCOPES

ROLE_ACTIONS: dict[Role, frozenset[str]] = {
    "owner": frozenset(
        DOCUMENT_ACTIONS
        + JOB_ACTIONS
        + CREDENTIAL_ACTIONS
        + MEMBERSHIP_ACTIONS
        + ("organization.read",)
        + ACCOUNTING_ACTIONS
        + AUDIT_ACTIONS
    ),
    "admin": frozenset(
        DOCUMENT_ACTIONS
        + JOB_ACTIONS
        + CREDENTIAL_ACTIONS
        + (
            "membership.add",
            "membership.remove",
            "membership.change_role",
            "membership.list",
        )
        + ("organization.read",)
        + ACCOUNTING_ACTIONS
        + AUDIT_ACTIONS
    ),
    "member": frozenset(DOCUMENT_ACTIONS + JOB_ACTIONS + ("organization.read",)),
}

OPERATOR_ACTIONS: frozenset[str] = frozenset(
    CREDENTIAL_ACTIONS
    + MEMBERSHIP_ACTIONS
    + ORG_ACTIONS
    + ACCOUNTING_ACTIONS
    + AUDIT_ACTIONS
    + ADMIN_ACTIONS
)

WORKER_PRINCIPAL_ACTIONS: frozenset[str] = frozenset(WORKER_ACTIONS)

FORBIDDEN_AUDIT_KEYS: frozenset[str] = frozenset(
    {
        "api_key",
        "plaintext",
        "secret",
        "password",
        "token",
        "content",
        "fields",
        "fields_json",
        "quote",
        "quotes",
        "evidence",
        "prompt",
        "payload",
        "provider_payload",
        "document_text",
        "extracted_value",
        "extracted_values",
    }
)


@dataclass(frozen=True)
class Organization:
    id: str
    name: str
    status: OrganizationStatus
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class User:
    id: str
    email: str
    status: UserStatus
    created_at: str
    updated_at: str
    idp_subject: str | None = None


@dataclass(frozen=True)
class Membership:
    id: str
    organization_id: str
    user_id: str
    role: Role
    status: MembershipStatus
    created_at: str


@dataclass(frozen=True)
class ApiCredential:
    id: str
    organization_id: str
    name: str
    key_hash: str
    status: CredentialStatus
    created_at: str
    expires_at: str | None
    last_used_at: str | None
    revoked_at: str | None
    created_by_user_id: str | None
    kind: str
    scopes: frozenset[str]


@dataclass(frozen=True)
class OwnedDocument:
    document_id: str
    organization_id: str


@dataclass(frozen=True)
class OwnedJob:
    job_id: str
    organization_id: str
    document_id: str


@dataclass(frozen=True)
class AuditEvent:
    event_id: str
    occurred_at: str
    actor_kind: PrincipalKind | str
    actor_id: str
    organization_id: str | None
    action: str
    target_type: str
    target_id: str
    outcome: str
    metadata: dict[str, str] = field(default_factory=dict)
    prev_hash: str = ""
    event_hash: str = ""


@dataclass(frozen=True)
class HumanPrincipal:
    kind: Literal["human"]
    user_id: str
    organization_id: str
    membership_id: str
    role: Role


@dataclass(frozen=True)
class MachinePrincipal:
    kind: Literal["machine"]
    credential_id: str
    organization_id: str
    scopes: frozenset[str]


@dataclass(frozen=True)
class OperatorPrincipal:
    kind: Literal["operator"]
    operator_id: str


@dataclass(frozen=True)
class WorkerPrincipal:
    kind: Literal["worker"]
    worker_id: str


Principal = HumanPrincipal | MachinePrincipal | OperatorPrincipal | WorkerPrincipal


@dataclass(frozen=True)
class ResourceRef:
    resource_type: str
    resource_id: str
    organization_id: str


@dataclass(frozen=True)
class Decision:
    allowed: bool
    code: str
    reason: str
