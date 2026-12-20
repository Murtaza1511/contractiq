"""Resolve S3 credentials. Secret values and provider responses are never logged."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping, Protocol

from botocore.credentials import ContainerProvider, Credentials
from botocore.session import Session

from contractiq.storage.base import StorageError

ECS_RELATIVE_URI = "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI"
ECS_FULL_URI = "AWS_CONTAINER_CREDENTIALS_FULL_URI"

SOURCE_ECS = "ecs-task-role"
SOURCE_AWS = "aws-chain"
SOURCE_EXPLICIT = "explicit-s3"


@dataclass(frozen=True)
class S3Credentials:
    access_key: str
    secret_key: str
    token: str | None
    source: str


class S3CredentialProvider(Protocol):
    def resolve(self) -> S3Credentials: ...


class StaticS3CredentialProvider:
    def __init__(
        self,
        access_key: str,
        secret_key: str,
        token: str | None = None,
        *,
        source: str = SOURCE_EXPLICIT,
    ) -> None:
        if not access_key or not secret_key:
            raise StorageError("S3 credentials could not be resolved")
        self._credentials = S3Credentials(access_key, secret_key, token or None, source)

    def resolve(self) -> S3Credentials:
        return self._credentials


class RefreshableS3CredentialProvider:
    def __init__(self, credentials: Credentials, source: str) -> None:
        self._credentials = credentials
        self._source = source

    def resolve(self) -> S3Credentials:
        try:
            frozen = self._credentials.get_frozen_credentials()
        except Exception as exc:
            raise StorageError("S3 credentials could not be resolved") from exc
        if not frozen.access_key or not frozen.secret_key:
            raise StorageError("S3 credentials could not be resolved")
        return S3Credentials(frozen.access_key, frozen.secret_key, frozen.token, self._source)


def ecs_task_credentials_configured(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return bool(env.get(ECS_RELATIVE_URI) or env.get(ECS_FULL_URI))


def resolve_s3_credential_provider(
    *,
    access_key: str = "",
    secret_key: str = "",
    region: str = "us-east-1",
    environ: Mapping[str, str] | None = None,
) -> S3CredentialProvider:
    """Return a credential provider using the documented precedence.

    1. ECS task-role credentials when the container credential URI is present.
    2. The standard AWS credential chain (environment, shared profile, and related providers).
    3. Explicit CONTRACTIQ_S3_ACCESS_KEY and CONTRACTIQ_S3_SECRET_KEY values.

    On ECS, static S3 keys and ordinary AWS environment keys are ignored. A failed
    task-role lookup does not fall back to those keys.
    """
    env = os.environ if environ is None else environ
    if ecs_task_credentials_configured(env):
        return _ecs_provider(env)
    aws_provider = _aws_chain_provider(region)
    if aws_provider is not None:
        return aws_provider
    if access_key.strip() and secret_key.strip():
        return StaticS3CredentialProvider(access_key.strip(), secret_key.strip(), source=SOURCE_EXPLICIT)
    raise StorageError("S3 credentials could not be resolved")


def _ecs_provider(environ: Mapping[str, str]) -> S3CredentialProvider:
    try:
        loaded = ContainerProvider(environ=dict(environ)).load()
    except Exception as exc:
        raise StorageError("ECS task-role credentials could not be resolved") from exc
    if loaded is None:
        raise StorageError("ECS task-role credentials could not be resolved")
    return RefreshableS3CredentialProvider(loaded, SOURCE_ECS)


def _aws_chain_provider(region: str) -> S3CredentialProvider | None:
    try:
        session = Session()
        if region:
            session.set_config_variable("region", region)
        credentials = session.get_credentials()
        if credentials is None:
            return None
        frozen = credentials.get_frozen_credentials()
    except Exception as exc:
        raise StorageError("S3 credentials could not be resolved") from exc
    if not frozen.access_key or not frozen.secret_key:
        return None
    return RefreshableS3CredentialProvider(credentials, SOURCE_AWS)
