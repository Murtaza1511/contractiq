"""Phase 17.12 S3 credential precedence and Terraform IAM wiring."""

from __future__ import annotations

from pathlib import Path

import pytest
from botocore.credentials import Credentials

from contractiq.config import Settings
from contractiq.storage.base import StorageError
from contractiq.storage.credentials import (
    SOURCE_AWS,
    SOURCE_ECS,
    SOURCE_EXPLICIT,
    resolve_s3_credential_provider,
)
from contractiq.storage.factory import open_object_store
from contractiq.storage.s3 import S3ObjectStore

ROOT = Path(__file__).resolve().parents[1]


def _isolate_aws(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in (
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_PROFILE",
        "AWS_DEFAULT_PROFILE",
        "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
        "AWS_CONTAINER_CREDENTIALS_FULL_URI",
        "AWS_CONTAINER_AUTHORIZATION_TOKEN",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "missing-aws-credentials"))
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "missing-aws-config"))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")


def test_explicit_s3_credentials_are_used_when_aws_chain_is_empty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate_aws(monkeypatch, tmp_path)
    provider = resolve_s3_credential_provider(access_key="local-access", secret_key="local-secret")
    resolved = provider.resolve()
    assert resolved.source == SOURCE_EXPLICIT
    assert resolved.access_key == "local-access"
    assert resolved.token is None


def test_aws_environment_credentials_outrank_explicit_s3_keys(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate_aws(monkeypatch, tmp_path)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAAWSCHAINEXAMPLE")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-chain-secret")
    provider = resolve_s3_credential_provider(access_key="local-access", secret_key="local-secret")
    resolved = provider.resolve()
    assert resolved.source == SOURCE_AWS
    assert resolved.access_key == "AKIAAWSCHAINEXAMPLE"


def test_ecs_task_role_outranks_static_and_environment_keys(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate_aws(monkeypatch, tmp_path)
    monkeypatch.setenv("AWS_CONTAINER_CREDENTIALS_RELATIVE_URI", "/v2/credentials/task")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAAWSCHAINEXAMPLE")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-chain-secret")

    class FakeContainerProvider:
        def __init__(self, environ=None, fetcher=None) -> None:
            self.environ = environ

        def load(self):
            return Credentials("ASIAECSROLEEXAMPLE", "ecs-role-secret", "ecs-session-token")

    monkeypatch.setattr("contractiq.storage.credentials.ContainerProvider", FakeContainerProvider)
    provider = resolve_s3_credential_provider(access_key="local-access", secret_key="local-secret")
    resolved = provider.resolve()
    assert resolved.source == SOURCE_ECS
    assert resolved.access_key == "ASIAECSROLEEXAMPLE"
    assert resolved.token == "ecs-session-token"


def test_ecs_task_role_failure_does_not_fall_back_to_static_keys(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate_aws(monkeypatch, tmp_path)
    monkeypatch.setenv("AWS_CONTAINER_CREDENTIALS_RELATIVE_URI", "/v2/credentials/task")

    class FailingContainerProvider:
        def __init__(self, environ=None, fetcher=None) -> None:
            self.environ = environ

        def load(self):
            raise RuntimeError("credential response must not leak ecs-session-token")

    monkeypatch.setattr("contractiq.storage.credentials.ContainerProvider", FailingContainerProvider)
    with pytest.raises(StorageError, match="ECS task-role credentials could not be resolved") as caught:
        resolve_s3_credential_provider(access_key="local-access", secret_key="local-secret")
    assert "ecs-session-token" not in str(caught.value)
    assert "local-secret" not in str(caught.value)


def test_missing_credentials_fail_closed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _isolate_aws(monkeypatch, tmp_path)
    with pytest.raises(StorageError, match="S3 credentials could not be resolved"):
        resolve_s3_credential_provider()


def test_session_token_is_included_in_signed_headers() -> None:
    store = S3ObjectStore(
        endpoint="https://objects.example.invalid",
        bucket="contractiq",
        access_key="ASIAECSROLEEXAMPLE",
        secret_key="ecs-role-secret",
        session_token="ecs-session-token",
        sse="aws:kms",
        kms_key_id="alias/contractiq-staging-s3",
    )
    headers = store._signed_headers(
        "PUT",
        "https://objects.example.invalid/contractiq/org/a/sha256/" + ("a" * 64),
        payload_hash="a" * 64,
        content_type="application/pdf",
        content_length=4,
        private_acl=True,
        sse=True,
    )
    assert headers["x-amz-security-token"] == "ecs-session-token"
    assert "x-amz-security-token" in headers["authorization"]
    assert headers["x-amz-server-side-encryption"] == "aws:kms"
    assert headers["x-amz-acl"] == "private"


def test_factory_can_open_without_static_keys_when_aws_chain_is_present(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate_aws(monkeypatch, tmp_path)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAAWSCHAINEXAMPLE")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-chain-secret")
    settings = Settings(
        _env_file=None,
        openrouter_api_key="",
        data_dir=tmp_path,
        database_backend="postgres",
        database_url="postgresql://contractiq_app@127.0.0.1:1/contractiq",
        object_storage_backend="s3",
        s3_endpoint="http://127.0.0.1:1",
        s3_bucket="missing",
    )
    with pytest.raises(RuntimeError, match="unavailable"):
        open_object_store(settings, blob_dir=tmp_path / "blobs")


def test_sqlite_demo_still_ignores_s3_credentials(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, openrouter_api_key="", data_dir=tmp_path)
    assert open_object_store(settings, blob_dir=tmp_path / "blobs") is None


def test_terraform_tasks_use_roles_and_isolate_provider_secret() -> None:
    ecs = (ROOT / "infrastructure/terraform/modules/ecs/main.tf").read_text(encoding="utf-8")
    iam = (ROOT / "infrastructure/terraform/modules/iam/main.tf").read_text(encoding="utf-8")
    secrets = (ROOT / "infrastructure/terraform/modules/secrets/main.tf").read_text(encoding="utf-8")
    assert "CONTRACTIQ_S3_ACCESS_KEY" not in ecs
    assert "CONTRACTIQ_S3_SECRET_KEY" not in ecs
    assert "OPENROUTER_API_KEY" in ecs
    api_block = ecs.split('resource "aws_ecs_task_definition" "api"', 1)[1].split(
        'resource "aws_ecs_task_definition" "worker"', 1
    )[0]
    assert "OPENROUTER_API_KEY" not in api_block
    assert "aws_iam_user" not in iam
    assert "${var.objects_bucket_arn}/org/*" in iam
    assert "s3:PutObjectAcl" in iam
    assert "kms:ViaService" in iam
    assert "api_s3_access_key" not in secrets
    worker_secrets = secrets.split('output "worker_secret_arns"', 1)[1]
    api_secrets = secrets.split('output "api_secret_arns"', 1)[1].split('output "worker_secret_arns"', 1)[0]
    assert "openrouter_api_key" not in api_secrets
    assert "openrouter_api_key" in worker_secrets
