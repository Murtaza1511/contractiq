"""Central authorization. Organization context comes from stored records, not the client."""

from __future__ import annotations

from contractiq.access.directory import IdentityDirectory
from contractiq.access.models import (
    OPERATOR_ACTIONS,
    ROLE_ACTIONS,
    WORKER_PRINCIPAL_ACTIONS,
    Decision,
    HumanPrincipal,
    MachinePrincipal,
    OperatorPrincipal,
    Principal,
    ResourceRef,
    WorkerPrincipal,
)


def deny(code: str, reason: str) -> Decision:
    return Decision(allowed=False, code=code, reason=reason)


def allow() -> Decision:
    return Decision(allowed=True, code="allowed", reason="allowed")


def authorize(
    directory: IdentityDirectory,
    principal: Principal,
    action: str,
    resource: ResourceRef,
    *,
    claimed_organization_id: str | None = None,
) -> Decision:
    """Authorize one action.

    `claimed_organization_id` is ignored. A client-supplied organization id is
    never proof of authorization. The resource organization comes from storage.
    """
    del claimed_organization_id
    live = _refresh_principal(directory, principal)
    if isinstance(live, Decision):
        return live

    if isinstance(live, OperatorPrincipal):
        if action not in OPERATOR_ACTIONS:
            return deny("forbidden", "operator credentials cannot perform customer data actions")
        return allow()

    if isinstance(live, WorkerPrincipal):
        if action not in WORKER_PRINCIPAL_ACTIONS:
            return deny("forbidden", "the worker cannot perform this action")
        return _authorize_worker_resource(directory, resource)

    located = _locate_resource(directory, live.organization_id, resource)
    if located is None:
        return deny("not_found", "resource was not found")
    if located != live.organization_id:
        return deny("not_found", "resource was not found")

    organization = directory.organization(live.organization_id)
    if organization is None or organization.status != "active":
        return deny("organization_disabled", "the organization is not active")

    if isinstance(live, MachinePrincipal):
        credential = directory.credential(live.credential_id)
        if credential is None or credential.status != "active" or credential.revoked_at is not None:
            return deny("revoked", "API key has been revoked")
        if action not in credential.scopes:
            return deny("forbidden", "this credential cannot perform that action")
        return allow()

    if isinstance(live, HumanPrincipal):
        membership = directory.membership(live.membership_id)
        if membership is None or membership.status != "active":
            return deny("forbidden", "membership is not active")
        if membership.organization_id != live.organization_id or membership.user_id != live.user_id:
            return deny("forbidden", "membership does not match the principal")
        allowed_actions = ROLE_ACTIONS[membership.role]
        if action not in allowed_actions:
            return deny("forbidden", "this role cannot perform that action")
        membership_decision = _authorize_membership_action(directory, membership.role, action, resource)
        if membership_decision is not None:
            return membership_decision
        return allow()

    return deny("forbidden", "principal is not recognized")


def _refresh_principal(directory: IdentityDirectory, principal: Principal) -> Principal | Decision:
    if isinstance(principal, HumanPrincipal):
        user = directory.user(principal.user_id)
        if user is None or user.status != "active":
            return deny("unauthorized", "the user is not active")
        membership = directory.active_membership(principal.organization_id, principal.user_id)
        if membership is None:
            return deny("forbidden", "membership is not active")
        return HumanPrincipal(
            kind="human",
            user_id=principal.user_id,
            organization_id=principal.organization_id,
            membership_id=membership.id,
            role=membership.role,
        )
    if isinstance(principal, MachinePrincipal):
        credential = directory.credential(principal.credential_id)
        if credential is None:
            return deny("unauthorized", "API key is missing or invalid")
        if credential.status != "active" or credential.revoked_at is not None:
            return deny("revoked", "API key has been revoked")
        return MachinePrincipal(
            kind="machine",
            credential_id=credential.id,
            organization_id=credential.organization_id,
            scopes=credential.scopes,
        )
    return principal


def _locate_resource(directory: IdentityDirectory, principal_organization_id: str, resource: ResourceRef) -> str | None:
    """Return the stored organization for a resource visible to this principal.

    Document lookup uses the principal organization, not a client-supplied id.
    """
    if resource.resource_type == "organization":
        organization = directory.organization(resource.resource_id)
        return None if organization is None else organization.id
    if resource.resource_type == "document":
        owned = directory.document(principal_organization_id, resource.resource_id)
        return None if owned is None else owned.organization_id
    if resource.resource_type in {"job", "result"}:
        job = directory.job(resource.resource_id)
        return None if job is None else job.organization_id
    if resource.resource_type == "credential":
        credential = directory.credential(resource.resource_id)
        return None if credential is None else credential.organization_id
    if resource.resource_type == "membership":
        membership = directory.membership(resource.resource_id)
        return None if membership is None else membership.organization_id
    if resource.resource_type in {"budget", "usage", "audit"}:
        organization = directory.organization(principal_organization_id)
        return None if organization is None else organization.id
    return None


def _authorize_membership_action(
    directory: IdentityDirectory,
    actor_role: str,
    action: str,
    resource: ResourceRef,
) -> Decision | None:
    if action not in {"membership.remove", "membership.change_role"}:
        return None
    if resource.resource_type != "membership":
        return deny("not_found", "resource was not found")
    target = directory.membership(resource.resource_id)
    if target is None:
        return deny("not_found", "resource was not found")
    if actor_role == "admin" and target.role in {"owner", "admin"}:
        return deny("forbidden", "an admin cannot change an owner or another admin")
    if actor_role != "owner" and action == "membership.change_role" and target.role == "owner":
        return deny("forbidden", "only an owner can change owner membership")
    return None


def _authorize_worker_resource(directory: IdentityDirectory, resource: ResourceRef) -> Decision:
    if resource.resource_type != "job":
        return deny("forbidden", "the worker may execute only a claimed job")
    job = directory.job(resource.resource_id)
    if job is None:
        return deny("not_found", "resource was not found")
    if job.organization_id != resource.organization_id:
        return deny("not_found", "resource was not found")
    owned = directory.document(job.organization_id, job.document_id)
    if owned is None:
        return deny("ownership_mismatch", "the job document is not owned by the job organization")
    organization = directory.organization(job.organization_id)
    if organization is None or organization.status != "active":
        return deny("organization_disabled", "the organization is not active")
    return allow()
