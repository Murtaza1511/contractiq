"""Phase 17.3 identity and authorization foundation. Isolated from live serving."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from contractiq.access.audit import AuditError, AuditEvent
from contractiq.access.authentication import authenticate_api_key, bind_verified_human
from contractiq.access.authorization import authorize
from contractiq.access.directory import IdentityDirectory
from contractiq.access.migration import LegacyKeyRow, apply_plan_to_directory, plan_legacy_migration
from contractiq.access.models import LEGACY_SERVICE_SCOPES, OperatorPrincipal, ResourceRef
from contractiq.access.worker import validate_job_execution
from contractiq.api.errors import ApiError
from contractiq.api.keys import hash_api_key

ROOT = Path(__file__).resolve().parents[1]


def _world():
    directory = IdentityDirectory()
    org_a = directory.create_organization("Org A", organization_id="org-a")
    org_b = directory.create_organization("Org B", organization_id="org-b")
    owner = directory.create_user("owner@example.test", user_id="user-owner")
    admin = directory.create_user("admin@example.test", user_id="user-admin")
    member = directory.create_user("member@example.test", user_id="user-member")
    outsider = directory.create_user("other@example.test", user_id="user-other")
    owner_m = directory.add_membership(
        organization_id=org_a.id, user_id=owner.id, role="owner", actor_id="bootstrap"
    )
    admin_m = directory.add_membership(
        organization_id=org_a.id, user_id=admin.id, role="admin", actor_id=owner.id
    )
    member_m = directory.add_membership(
        organization_id=org_a.id, user_id=member.id, role="member", actor_id=owner.id
    )
    directory.add_membership(
        organization_id=org_b.id, user_id=outsider.id, role="owner", actor_id="bootstrap"
    )
    directory.record_document(org_a.id, "doc-a")
    directory.record_document(org_b.id, "doc-b")
    directory.record_job(org_a.id, "job-a", "doc-a")
    directory.record_job(org_b.id, "job-b", "doc-b")
    credential, plaintext = directory.create_credential(
        organization_id=org_a.id,
        name="service",
        actor_id=owner.id,
        created_by_user_id=owner.id,
    )
    return {
        "directory": directory,
        "org_a": org_a,
        "org_b": org_b,
        "owner": owner,
        "admin": admin,
        "member": member,
        "outsider": outsider,
        "owner_m": owner_m,
        "admin_m": admin_m,
        "member_m": member_m,
        "credential": credential,
        "plaintext": plaintext,
    }


def _human(directory: IdentityDirectory, user_id: str, organization_id: str):
    return bind_verified_human(directory, user_id=user_id, organization_id=organization_id)


def _doc(document_id: str, organization_id: str) -> ResourceRef:
    return ResourceRef(resource_type="document", resource_id=document_id, organization_id=organization_id)


def _job(job_id: str, organization_id: str, resource_type: str = "job") -> ResourceRef:
    return ResourceRef(resource_type=resource_type, resource_id=job_id, organization_id=organization_id)


def test_owner_admin_and_member_permissions() -> None:
    world = _world()
    directory = world["directory"]
    owner = _human(directory, "user-owner", "org-a")
    admin = _human(directory, "user-admin", "org-a")
    member = _human(directory, "user-member", "org-a")
    document = _doc("doc-a", "org-a")
    job = _job("job-a", "org-a")
    result = _job("job-a", "org-a", "result")
    org = ResourceRef("organization", "org-a", "org-a")
    budget = ResourceRef("budget", "org-a", "org-a")
    audit = ResourceRef("audit", "org-a", "org-a")
    credential = ResourceRef("credential", world["credential"].id, "org-a")

    for principal in (owner, admin, member):
        assert authorize(directory, principal, "document.read", document).allowed
        assert authorize(directory, principal, "job.create", document).allowed
        assert authorize(directory, principal, "job.read", job).allowed
        assert authorize(directory, principal, "result.read", result).allowed
        assert authorize(directory, principal, "organization.read", org).allowed

    assert authorize(directory, owner, "credential.create", org).allowed
    assert authorize(directory, owner, "membership.add", org).allowed
    assert authorize(directory, owner, "budget.read", budget).allowed
    assert authorize(directory, owner, "audit.read", audit).allowed
    assert authorize(directory, owner, "credential.revoke", credential).allowed

    assert authorize(directory, admin, "credential.create", org).allowed
    assert authorize(directory, admin, "membership.add", org).allowed
    assert authorize(directory, admin, "budget.read", budget).allowed
    assert authorize(directory, admin, "audit.read", audit).allowed

    assert not authorize(directory, member, "credential.create", org).allowed
    assert not authorize(directory, member, "membership.add", org).allowed
    assert not authorize(directory, member, "budget.read", budget).allowed
    assert not authorize(directory, member, "audit.read", audit).allowed
    assert authorize(directory, member, "credential.create", org).code == "forbidden"


def test_admin_cannot_change_owner_or_another_admin() -> None:
    world = _world()
    directory = world["directory"]
    admin = _human(directory, "user-admin", "org-a")
    owner_target = ResourceRef("membership", world["owner_m"].id, "org-a")
    member_target = ResourceRef("membership", world["member_m"].id, "org-a")
    assert authorize(directory, admin, "membership.change_role", member_target).allowed
    denied_owner = authorize(directory, admin, "membership.remove", owner_target)
    assert not denied_owner.allowed
    assert denied_owner.code == "forbidden"


def test_machine_credential_is_not_human_identity() -> None:
    world = _world()
    directory = world["directory"]
    principal = authenticate_api_key(directory, world["plaintext"])
    assert principal.kind == "machine"
    assert principal.organization_id == "org-a"
    assert principal.scopes == LEGACY_SERVICE_SCOPES
    document = _doc("doc-a", "org-a")
    org = ResourceRef("organization", "org-a", "org-a")
    assert authorize(directory, principal, "document.upload", document).allowed
    assert authorize(directory, principal, "result.read", _job("job-a", "org-a", "result")).allowed
    denied = authorize(directory, principal, "membership.add", org)
    assert not denied.allowed
    assert denied.code == "forbidden"
    stored = directory.credential(world["credential"].id)
    assert stored is not None
    assert stored.key_hash == hash_api_key(world["plaintext"])
    assert world["plaintext"] not in stored.key_hash
    assert directory.stored_plaintext_values() == ()
    assert stored.last_used_at is not None


def test_revoked_and_expired_credentials_fail_closed() -> None:
    world = _world()
    directory = world["directory"]
    directory.revoke_credential(world["credential"].id, actor_id="user-owner")
    with pytest.raises(ApiError) as revoked:
        authenticate_api_key(directory, world["plaintext"])
    assert revoked.value.code == "revoked"

    expired_at = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    _credential, plaintext = directory.create_credential(
        organization_id="org-a",
        name="expired",
        actor_id="user-owner",
        expires_at=expired_at,
    )
    with pytest.raises(ApiError) as expired:
        authenticate_api_key(directory, plaintext)
    assert expired.value.code == "expired"


def test_disabled_organization_and_removed_membership_fail_closed() -> None:
    world = _world()
    directory = world["directory"]
    member = _human(directory, "user-member", "org-a")
    directory.remove_membership(world["member_m"].id, actor_id="user-owner")
    denied = authorize(directory, member, "document.read", _doc("doc-a", "org-a"))
    assert not denied.allowed
    with pytest.raises(ApiError) as removed:
        bind_verified_human(directory, user_id="user-member", organization_id="org-a")
    assert removed.value.code == "forbidden"

    owner = _human(directory, "user-owner", "org-a")
    directory.suspend_organization("org-a", actor_id="operator-1")
    suspended = authorize(directory, owner, "document.read", _doc("doc-a", "org-a"))
    assert not suspended.allowed
    with pytest.raises(ApiError) as disabled:
        authenticate_api_key(directory, world["plaintext"])
    assert disabled.value.code == "organization_disabled"


def test_role_downgrade_is_enforced_on_the_next_check() -> None:
    world = _world()
    directory = world["directory"]
    admin = _human(directory, "user-admin", "org-a")
    org = ResourceRef("organization", "org-a", "org-a")
    assert authorize(directory, admin, "credential.create", org).allowed
    directory.change_role(world["admin_m"].id, "member", actor_id="user-owner")
    denied = authorize(directory, admin, "credential.create", org)
    assert not denied.allowed
    assert denied.code == "forbidden"
    assert authorize(directory, admin, "document.read", _doc("doc-a", "org-a")).allowed


def test_cross_organization_access_and_identifier_guessing_fail_closed() -> None:
    world = _world()
    directory = world["directory"]
    owner = _human(directory, "user-owner", "org-a")
    foreign_doc = authorize(
        directory,
        owner,
        "document.read",
        _doc("doc-b", "org-b"),
        claimed_organization_id="org-b",
    )
    guessed_doc = authorize(directory, owner, "document.read", _doc("doc-b", "org-a"))
    foreign_job = authorize(directory, owner, "job.read", _job("job-b", "org-b"))
    foreign_result = authorize(directory, owner, "result.read", _job("job-b", "org-b", "result"))
    missing = authorize(directory, owner, "job.read", _job("job-missing", "org-a"))
    for decision in (foreign_doc, guessed_doc, foreign_job, foreign_result, missing):
        assert not decision.allowed
        assert decision.code == "not_found"


def test_worker_rejects_mismatched_document_ownership() -> None:
    world = _world()
    directory = world["directory"]
    allowed = validate_job_execution(
        directory,
        worker_id="worker-1",
        job_id="job-a",
        job_organization_id="org-a",
        document_id="doc-a",
    )
    assert allowed.allowed
    mismatched = validate_job_execution(
        directory,
        worker_id="worker-1",
        job_id="job-a",
        job_organization_id="org-a",
        document_id="doc-b",
    )
    assert not mismatched.allowed
    assert mismatched.code == "ownership_mismatch"
    directory.record_job("org-a", "job-stolen", "doc-b")
    stolen = validate_job_execution(
        directory,
        worker_id="worker-1",
        job_id="job-stolen",
        job_organization_id="org-a",
        document_id="doc-b",
    )
    assert not stolen.allowed
    assert stolen.code == "ownership_mismatch"


def test_revocation_is_visible_to_a_previously_authenticated_principal() -> None:
    world = _world()
    directory = world["directory"]
    principal = authenticate_api_key(directory, world["plaintext"])
    assert authorize(directory, principal, "document.read", _doc("doc-a", "org-a")).allowed
    directory.revoke_credential(world["credential"].id, actor_id="user-owner")
    denied = authorize(directory, principal, "document.read", _doc("doc-a", "org-a"))
    assert not denied.allowed
    assert denied.code == "revoked"


def test_legacy_migration_does_not_grant_broader_permissions() -> None:
    plan = plan_legacy_migration(
        [
            LegacyKeyRow(
                key_id="key-1",
                tenant_id="tenant-demo",
                key_hash=hash_api_key("ciq_legacy_fixture_not_a_real_secret"),
                label="demo",
                created_at="2026-12-01T00:00:00+00:00",
                revoked_at=None,
            )
        ]
    )
    assert plan.users_created == 0
    assert plan.credentials[0].scopes == LEGACY_SERVICE_SCOPES
    assert "membership.add" not in plan.credentials[0].scopes
    assert "credential.create" not in plan.credentials[0].scopes
    directory = IdentityDirectory()
    apply_plan_to_directory(directory, plan)
    principal = authenticate_api_key(directory, "ciq_legacy_fixture_not_a_real_secret")
    directory.record_document("tenant-demo", "doc-demo")
    org = ResourceRef("organization", "tenant-demo", "tenant-demo")
    assert authorize(directory, principal, "document.read", _doc("doc-demo", "tenant-demo")).allowed
    denied = authorize(directory, principal, "credential.create", org)
    assert not denied.allowed
    assert directory.user("tenant-demo") is None


def test_audit_chain_detects_tampering_and_rejects_secrets() -> None:
    world = _world()
    directory = world["directory"]
    directory.audit.verify()
    events = list(directory.audit.events())
    assert events
    blob = " ".join(f"{event.action} {event.metadata} {event.target_id}" for event in events)
    assert world["plaintext"] not in blob
    with pytest.raises(AuditError):
        directory.audit.append(
            actor_kind="human",
            actor_id="user-owner",
            organization_id="org-a",
            action="credential.create",
            target_type="credential",
            target_id="x",
            outcome="allowed",
            metadata={"api_key": "should-not-be-logged"},
        )
    tampered = events[0]
    broken = AuditEvent(
        event_id=tampered.event_id,
        occurred_at=tampered.occurred_at,
        actor_kind=tampered.actor_kind,
        actor_id=tampered.actor_id,
        organization_id=tampered.organization_id,
        action="organization.suspend",
        target_type=tampered.target_type,
        target_id=tampered.target_id,
        outcome=tampered.outcome,
        metadata=tampered.metadata,
        prev_hash=tampered.prev_hash,
        event_hash=tampered.event_hash,
    )
    directory.audit.replace_for_test([broken, *events[1:]])
    with pytest.raises(AuditError):
        directory.audit.verify()


def test_operator_cannot_read_customer_documents() -> None:
    world = _world()
    directory = world["directory"]
    operator = OperatorPrincipal(kind="operator", operator_id="operator-1")
    denied = authorize(directory, operator, "document.read", _doc("doc-a", "org-a"))
    assert not denied.allowed
    assert denied.code == "forbidden"
    allowed = authorize(
        directory,
        operator,
        "organization.suspend",
        ResourceRef("organization", "org-a", "org-a"),
    )
    assert allowed.allowed


def test_disabled_user_cannot_bind_or_authorize() -> None:
    world = _world()
    directory = world["directory"]
    member = _human(directory, "user-member", "org-a")
    directory.disable_user("user-member", actor_id="operator-1")
    with pytest.raises(ApiError) as disabled:
        bind_verified_human(directory, user_id="user-member", organization_id="org-a")
    assert disabled.value.code == "unauthorized"
    denied = authorize(directory, member, "document.read", _doc("doc-a", "org-a"))
    assert not denied.allowed


def test_live_serving_path_is_unchanged() -> None:
    dependencies = (ROOT / "src" / "contractiq" / "api" / "dependencies.py").read_text(encoding="utf-8")
    main = (ROOT / "src" / "contractiq" / "api" / "main.py").read_text(encoding="utf-8")
    worker = (ROOT / "src" / "contractiq" / "api" / "worker.py").read_text(encoding="utf-8")
    store = (ROOT / "src" / "contractiq" / "api" / "store.py").read_text(encoding="utf-8")
    assert "require_tenant" in dependencies
    assert "contractiq.access" not in dependencies
    assert "contractiq.access" not in main
    assert "contractiq.access" not in worker
    assert "CREATE TABLE IF NOT EXISTS api_keys" in store
    assert "organization_id" not in store
