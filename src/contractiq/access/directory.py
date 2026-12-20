"""In-memory identity directory. This store is not the live serving database."""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime

from contractiq.access.audit import AuditLog
from contractiq.access.models import (
    ORGANIZATION_SERVICE_SCOPES,
    ApiCredential,
    Membership,
    Organization,
    OwnedDocument,
    OwnedJob,
    Role,
    User,
)
from contractiq.api.keys import generate_api_key, hash_api_key


class DirectoryError(ValueError):
    """The identity directory rejected a write."""


def _iso(moment: datetime | None) -> str:
    current = moment or datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    return current.astimezone(UTC).isoformat()


def _require_text(value: str, label: str) -> str:
    text = value.strip()
    if not text:
        raise DirectoryError(f"{label} is required")
    return text


class IdentityDirectory:
    """Isolated identity store used by the Phase 17.3 authorization tests."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.audit = AuditLog()
        self.organizations: dict[str, Organization] = {}
        self.users: dict[str, User] = {}
        self.memberships: dict[str, Membership] = {}
        self.credentials: dict[str, ApiCredential] = {}
        self.credentials_by_hash: dict[str, str] = {}
        self.documents: dict[tuple[str, str], OwnedDocument] = {}
        self.jobs: dict[str, OwnedJob] = {}

    def create_organization(self, name: str, *, now: datetime | None = None, organization_id: str | None = None) -> Organization:
        stamp = _iso(now)
        organization = Organization(
            id=organization_id or uuid.uuid4().hex,
            name=_require_text(name, "organization name"),
            status="active",
            created_at=stamp,
            updated_at=stamp,
        )
        with self._lock:
            if organization.id in self.organizations:
                raise DirectoryError("organization already exists")
            self.organizations[organization.id] = organization
            self.audit.append(
                actor_kind="operator",
                actor_id="directory",
                organization_id=organization.id,
                action="organization.create",
                target_type="organization",
                target_id=organization.id,
                outcome="allowed",
                now=now,
            )
        return organization

    def suspend_organization(self, organization_id: str, *, actor_id: str, now: datetime | None = None) -> Organization:
        stamp = _iso(now)
        with self._lock:
            current = self._organization(organization_id)
            updated = Organization(
                id=current.id,
                name=current.name,
                status="suspended",
                created_at=current.created_at,
                updated_at=stamp,
            )
            self.organizations[organization_id] = updated
            self.audit.append(
                actor_kind="operator",
                actor_id=actor_id,
                organization_id=organization_id,
                action="organization.suspend",
                target_type="organization",
                target_id=organization_id,
                outcome="allowed",
                now=now,
            )
            return updated

    def create_user(
        self,
        email: str,
        *,
        idp_subject: str | None = None,
        now: datetime | None = None,
        user_id: str | None = None,
    ) -> User:
        stamp = _iso(now)
        normalized = _require_text(email, "email").lower()
        user = User(
            id=user_id or uuid.uuid4().hex,
            email=normalized,
            status="active",
            created_at=stamp,
            updated_at=stamp,
            idp_subject=idp_subject,
        )
        with self._lock:
            if any(existing.email == normalized for existing in self.users.values()):
                raise DirectoryError("email already exists")
            if user.id in self.users:
                raise DirectoryError("user already exists")
            self.users[user.id] = user
            self.audit.append(
                actor_kind="operator",
                actor_id="directory",
                organization_id=None,
                action="user.create",
                target_type="user",
                target_id=user.id,
                outcome="allowed",
                now=now,
            )
        return user

    def disable_user(self, user_id: str, *, actor_id: str, now: datetime | None = None) -> User:
        stamp = _iso(now)
        with self._lock:
            current = self._user(user_id)
            updated = User(
                id=current.id,
                email=current.email,
                status="disabled",
                created_at=current.created_at,
                updated_at=stamp,
                idp_subject=current.idp_subject,
            )
            self.users[user_id] = updated
            self.audit.append(
                actor_kind="operator",
                actor_id=actor_id,
                organization_id=None,
                action="user.disable",
                target_type="user",
                target_id=user_id,
                outcome="allowed",
                now=now,
            )
            return updated

    def add_membership(
        self,
        *,
        organization_id: str,
        user_id: str,
        role: Role,
        actor_id: str,
        now: datetime | None = None,
    ) -> Membership:
        if role not in {"owner", "admin", "member"}:
            raise DirectoryError("role is not allowed")
        stamp = _iso(now)
        membership = Membership(
            id=uuid.uuid4().hex,
            organization_id=organization_id,
            user_id=user_id,
            role=role,
            status="active",
            created_at=stamp,
        )
        with self._lock:
            self._organization(organization_id)
            self._user(user_id)
            if self.active_membership(organization_id, user_id) is not None:
                raise DirectoryError("membership already exists")
            if role == "owner" and self._active_owners(organization_id):
                raise DirectoryError("organization already has an owner")
            self.memberships[membership.id] = membership
            self.audit.append(
                actor_kind="human",
                actor_id=actor_id,
                organization_id=organization_id,
                action="membership.add",
                target_type="membership",
                target_id=membership.id,
                outcome="allowed",
                metadata={"role": role, "user_id": user_id},
                now=now,
            )
        return membership

    def remove_membership(self, membership_id: str, *, actor_id: str, now: datetime | None = None) -> Membership:
        with self._lock:
            current = self._membership(membership_id)
            if current.role == "owner" and current.status == "active" and len(self._active_owners(current.organization_id)) <= 1:
                raise DirectoryError("the last owner cannot be removed")
            updated = Membership(
                id=current.id,
                organization_id=current.organization_id,
                user_id=current.user_id,
                role=current.role,
                status="removed",
                created_at=current.created_at,
            )
            self.memberships[membership_id] = updated
            self.audit.append(
                actor_kind="human",
                actor_id=actor_id,
                organization_id=current.organization_id,
                action="membership.remove",
                target_type="membership",
                target_id=membership_id,
                outcome="allowed",
                metadata={"user_id": current.user_id, "role": current.role},
                now=now,
            )
            return updated

    def change_role(self, membership_id: str, role: Role, *, actor_id: str, now: datetime | None = None) -> Membership:
        if role not in {"owner", "admin", "member"}:
            raise DirectoryError("role is not allowed")
        with self._lock:
            current = self._membership(membership_id)
            if current.status != "active":
                raise DirectoryError("membership is not active")
            if current.role == "owner" and role != "owner" and len(self._active_owners(current.organization_id)) <= 1:
                raise DirectoryError("the last owner cannot be downgraded")
            if role == "owner" and current.role != "owner" and self._active_owners(current.organization_id):
                raise DirectoryError("organization already has an owner")
            updated = Membership(
                id=current.id,
                organization_id=current.organization_id,
                user_id=current.user_id,
                role=role,
                status=current.status,
                created_at=current.created_at,
            )
            self.memberships[membership_id] = updated
            self.audit.append(
                actor_kind="human",
                actor_id=actor_id,
                organization_id=current.organization_id,
                action="membership.change_role",
                target_type="membership",
                target_id=membership_id,
                outcome="allowed",
                metadata={"from_role": current.role, "to_role": role, "user_id": current.user_id},
                now=now,
            )
            return updated

    def create_credential(
        self,
        *,
        organization_id: str,
        name: str,
        actor_id: str,
        created_by_user_id: str | None = None,
        expires_at: str | None = None,
        kind: str = "organization_service",
        scopes: frozenset[str] | None = None,
        now: datetime | None = None,
        key_hash: str | None = None,
        credential_id: str | None = None,
        created_at: str | None = None,
        revoked_at: str | None = None,
    ) -> tuple[ApiCredential, str | None]:
        plaintext: str | None
        if key_hash is None:
            plaintext = generate_api_key()
            digest = hash_api_key(plaintext)
        else:
            plaintext = None
            digest = key_hash
        stamp = created_at or _iso(now)
        status = "revoked" if revoked_at else "active"
        credential = ApiCredential(
            id=credential_id or uuid.uuid4().hex,
            organization_id=organization_id,
            name=_require_text(name, "credential name"),
            key_hash=digest,
            status=status,
            created_at=stamp,
            expires_at=expires_at,
            last_used_at=None,
            revoked_at=revoked_at,
            created_by_user_id=created_by_user_id,
            kind=kind,
            scopes=scopes or ORGANIZATION_SERVICE_SCOPES,
        )
        with self._lock:
            self._organization(organization_id)
            if digest in self.credentials_by_hash:
                raise DirectoryError("credential hash already exists")
            self.credentials[credential.id] = credential
            self.credentials_by_hash[digest] = credential.id
            self.audit.append(
                actor_kind="human" if created_by_user_id else "operator",
                actor_id=actor_id,
                organization_id=organization_id,
                action="credential.create",
                target_type="credential",
                target_id=credential.id,
                outcome="allowed",
                metadata={"kind": kind, "name": credential.name},
                now=now,
            )
        return credential, plaintext

    def revoke_credential(self, credential_id: str, *, actor_id: str, now: datetime | None = None) -> ApiCredential:
        stamp = _iso(now)
        with self._lock:
            current = self._credential(credential_id)
            if current.status == "revoked":
                return current
            updated = ApiCredential(
                id=current.id,
                organization_id=current.organization_id,
                name=current.name,
                key_hash=current.key_hash,
                status="revoked",
                created_at=current.created_at,
                expires_at=current.expires_at,
                last_used_at=current.last_used_at,
                revoked_at=stamp,
                created_by_user_id=current.created_by_user_id,
                kind=current.kind,
                scopes=current.scopes,
            )
            self.credentials[credential_id] = updated
            self.audit.append(
                actor_kind="human",
                actor_id=actor_id,
                organization_id=current.organization_id,
                action="credential.revoke",
                target_type="credential",
                target_id=credential_id,
                outcome="allowed",
                now=now,
            )
            return updated

    def mark_credential_used(self, credential_id: str, *, now: datetime | None = None) -> ApiCredential:
        stamp = _iso(now)
        with self._lock:
            current = self._credential(credential_id)
            updated = ApiCredential(
                id=current.id,
                organization_id=current.organization_id,
                name=current.name,
                key_hash=current.key_hash,
                status=current.status,
                created_at=current.created_at,
                expires_at=current.expires_at,
                last_used_at=stamp,
                revoked_at=current.revoked_at,
                created_by_user_id=current.created_by_user_id,
                kind=current.kind,
                scopes=current.scopes,
            )
            self.credentials[credential_id] = updated
            return updated

    def record_document(self, organization_id: str, document_id: str) -> OwnedDocument:
        owned = OwnedDocument(document_id=_require_text(document_id, "document id"), organization_id=organization_id)
        with self._lock:
            self._organization(organization_id)
            self.documents[(organization_id, owned.document_id)] = owned
        return owned

    def record_job(self, organization_id: str, job_id: str, document_id: str) -> OwnedJob:
        job = OwnedJob(
            job_id=_require_text(job_id, "job id"),
            organization_id=organization_id,
            document_id=_require_text(document_id, "document id"),
        )
        with self._lock:
            self._organization(organization_id)
            self.jobs[job.job_id] = job
        return job

    def organization(self, organization_id: str) -> Organization | None:
        with self._lock:
            return self.organizations.get(organization_id)

    def user(self, user_id: str) -> User | None:
        with self._lock:
            return self.users.get(user_id)

    def membership(self, membership_id: str) -> Membership | None:
        with self._lock:
            return self.memberships.get(membership_id)

    def credential(self, credential_id: str) -> ApiCredential | None:
        with self._lock:
            return self.credentials.get(credential_id)

    def credential_for_hash(self, key_hash: str) -> ApiCredential | None:
        with self._lock:
            credential_id = self.credentials_by_hash.get(key_hash)
            if credential_id is None:
                return None
            return self.credentials.get(credential_id)

    def active_membership(self, organization_id: str, user_id: str) -> Membership | None:
        with self._lock:
            for membership in self.memberships.values():
                if (
                    membership.organization_id == organization_id
                    and membership.user_id == user_id
                    and membership.status == "active"
                ):
                    return membership
            return None

    def document(self, organization_id: str, document_id: str) -> OwnedDocument | None:
        with self._lock:
            return self.documents.get((organization_id, document_id))

    def document_by_id(self, document_id: str) -> OwnedDocument | None:
        with self._lock:
            matches = [item for item in self.documents.values() if item.document_id == document_id]
            if len(matches) == 1:
                return matches[0]
            return None

    def job(self, job_id: str) -> OwnedJob | None:
        with self._lock:
            return self.jobs.get(job_id)

    def stored_plaintext_values(self) -> tuple[str, ...]:
        """Used by tests. The directory never stores plaintext keys."""
        return ()

    def _organization(self, organization_id: str) -> Organization:
        organization = self.organizations.get(organization_id)
        if organization is None:
            raise DirectoryError("organization was not found")
        return organization

    def _user(self, user_id: str) -> User:
        user = self.users.get(user_id)
        if user is None:
            raise DirectoryError("user was not found")
        return user

    def _membership(self, membership_id: str) -> Membership:
        membership = self.memberships.get(membership_id)
        if membership is None:
            raise DirectoryError("membership was not found")
        return membership

    def _credential(self, credential_id: str) -> ApiCredential:
        credential = self.credentials.get(credential_id)
        if credential is None:
            raise DirectoryError("credential was not found")
        return credential

    def _active_owners(self, organization_id: str) -> list[Membership]:
        return [
            membership
            for membership in self.memberships.values()
            if membership.organization_id == organization_id and membership.role == "owner" and membership.status == "active"
        ]
