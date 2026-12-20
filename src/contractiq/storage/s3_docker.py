"""Disposable S3-compatible service. Does not create AWS resources.

MinIO image pulls were denied in this environment. LocalStack community did not
refuse unsigned GET or invalid credentials. Scality S3 Server is used because it
refused those requests in local probes.
"""

from __future__ import annotations

import shutil
import subprocess
import time
import uuid

import httpx

from contractiq.security.secrets import redact_secrets
from contractiq.storage.base import StorageError
from contractiq.storage.s3 import S3ObjectStore

IMAGE = "scality/s3server:latest"
READY_ATTEMPTS = 60
LOG_LIMIT = 2000


class S3Unavailable(RuntimeError):
    """Disposable S3-compatible storage could not be started."""


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    probe = subprocess.run(["docker", "info"], capture_output=True, text=True)
    return probe.returncode == 0


class DisposableS3:
    def __init__(self) -> None:
        suffix = uuid.uuid4().hex[:10]
        self.name = f"contractiq-s3-17-7-{suffix}"
        self.started = False
        self.port: int | None = None
        self.bucket = f"contractiq-test-{suffix}"
        self.access_key = "accessKey1"
        self.secret_key = "verySecretKey1"
        self.region = "us-east-1"

    def start(self) -> None:
        if not docker_available():
            raise S3Unavailable("Docker is not available")
        present = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True, text=True)
        if present.returncode != 0:
            pull = subprocess.run(["docker", "pull", IMAGE], capture_output=True, text=True)
            if pull.returncode != 0:
                raise S3Unavailable(pull.stderr.strip() or "S3-compatible image pull failed")
        run = subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                self.name,
                "-e",
                "S3BACKEND=mem",
                "-p",
                "127.0.0.1::8000",
                IMAGE,
            ],
            capture_output=True,
            text=True,
        )
        if run.returncode != 0:
            raise S3Unavailable(run.stderr.strip() or "S3-compatible container failed to start")
        self.started = True
        last_error = "S3-compatible service did not become ready"
        for _ in range(READY_ATTEMPTS):
            mapped = subprocess.run(["docker", "port", self.name, "8000/tcp"], capture_output=True, text=True)
            if mapped.returncode == 0 and mapped.stdout.strip():
                self.port = int(mapped.stdout.strip().rsplit(":", 1)[-1])
                try:
                    health = httpx.get(f"{self.endpoint}/", timeout=2.0)
                    if health.status_code in {200, 403, 404}:
                        self._ensure_ready_bucket()
                        return
                    last_error = f"S3-compatible health returned {health.status_code}"
                except (httpx.HTTPError, StorageError, S3Unavailable) as exc:
                    last_error = str(exc)
            time.sleep(0.5)
        raise S3Unavailable(self._failure(last_error))

    def stop(self) -> None:
        if not self.started:
            return
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True, text=True)
        self.started = False
        self.port = None

    @property
    def endpoint(self) -> str:
        if self.port is None:
            raise S3Unavailable("S3-compatible port is not published")
        return f"http://127.0.0.1:{self.port}"

    def _ensure_ready_bucket(self) -> None:
        store = S3ObjectStore(
            endpoint=self.endpoint,
            bucket=self.bucket,
            access_key=self.access_key,
            secret_key=self.secret_key,
            region=self.region,
        )
        store.ensure_bucket()
        store.ping()
        unsigned = httpx.get(f"{self.endpoint}/{self.bucket}", timeout=2.0)
        if unsigned.status_code not in {401, 403}:
            raise S3Unavailable(f"unsigned bucket access returned {unsigned.status_code}")

    def _failure(self, reason: str) -> str:
        logs = subprocess.run(["docker", "logs", self.name], capture_output=True, text=True)
        detail = redact_secrets((logs.stdout + logs.stderr).strip())[-LOG_LIMIT:]
        if detail:
            return f"{reason}; container logs: {detail}"
        return reason
