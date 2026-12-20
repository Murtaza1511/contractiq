"""Disposable PostgreSQL via Docker. Does not touch live serving data."""

from __future__ import annotations

import shutil
import subprocess
import time
import uuid
from pathlib import Path

from contractiq.persistence.schema import SCHEMA_FILES

IMAGE = "postgres:16-alpine"
READY_ATTEMPTS = 40


class PostgresUnavailable(RuntimeError):
    """Disposable PostgreSQL could not be started."""


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    probe = subprocess.run(["docker", "info"], capture_output=True, text=True)
    return probe.returncode == 0


class DisposablePostgres:
    def __init__(self) -> None:
        self.name = f"contractiq-pg-17-4-{uuid.uuid4().hex[:10]}"
        self.started = False
        self.port: int | None = None

    def start(self) -> None:
        if not docker_available():
            raise PostgresUnavailable("Docker is not available")
        present = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True, text=True)
        if present.returncode != 0:
            pull = subprocess.run(["docker", "pull", IMAGE], capture_output=True, text=True)
            if pull.returncode != 0:
                raise PostgresUnavailable(pull.stderr.strip() or "postgres image pull failed")
        run = subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                self.name,
                "-e",
                "POSTGRES_HOST_AUTH_METHOD=trust",
                "-e",
                "POSTGRES_DB=contractiq",
                "-p",
                "127.0.0.1::5432",
                IMAGE,
            ],
            capture_output=True,
            text=True,
        )
        if run.returncode != 0:
            raise PostgresUnavailable(run.stderr.strip() or "postgres container failed to start")
        self.started = True
        for _ in range(READY_ATTEMPTS):
            ready = subprocess.run(
                ["docker", "exec", self.name, "pg_isready", "-U", "postgres", "-d", "contractiq"],
                capture_output=True,
                text=True,
            )
            if ready.returncode == 0:
                probe = subprocess.run(
                    [
                        "docker",
                        "exec",
                        self.name,
                        "psql",
                        "-U",
                        "postgres",
                        "-d",
                        "contractiq",
                        "-c",
                        "SELECT 1",
                    ],
                    capture_output=True,
                    text=True,
                )
                if probe.returncode == 0:
                    mapped = subprocess.run(
                        ["docker", "port", self.name, "5432/tcp"],
                        capture_output=True,
                        text=True,
                    )
                    if mapped.returncode == 0 and mapped.stdout.strip():
                        self.port = int(mapped.stdout.strip().rsplit(":", 1)[-1])
                        return
            time.sleep(0.5)
        raise PostgresUnavailable("postgres did not become ready")

    def stop(self) -> None:
        if not self.started:
            return
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True, text=True)
        self.started = False

    def apply_schema(self) -> None:
        for path in SCHEMA_FILES:
            self.execute(path.read_text(encoding="utf-8"), user="postgres")

    def execute(self, sql: str, *, user: str = "postgres") -> str:
        result = subprocess.run(
            [
                "docker",
                "exec",
                "-i",
                self.name,
                "psql",
                "-U",
                user,
                "-d",
                "contractiq",
                "-v",
                "ON_ERROR_STOP=1",
                "-q",
                "-t",
                "-A",
            ],
            input=sql,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "psql failed")
        return result.stdout.strip()

    def execute_as_app(self, sql: str) -> str:
        wrapped = "SET ROLE contractiq_app;\n" + sql
        return self.execute(wrapped, user="postgres")

    def execute_as_worker(self, sql: str) -> str:
        wrapped = "SET ROLE contractiq_worker;\n" + sql
        return self.execute(wrapped, user="postgres")

    def dsn(self, user: str) -> str:
        if self.port is None:
            raise PostgresUnavailable("postgres port is not published")
        return f"postgresql://{user}@127.0.0.1:{self.port}/contractiq"

    def dump_sql(self) -> str:
        result = subprocess.run(
            ["docker", "exec", self.name, "pg_dump", "-U", "postgres", "-d", "contractiq", "--no-owner", "--format=plain"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "pg_dump failed")
        return result.stdout

    def restore_sql(self, sql: str) -> None:
        self.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        self.execute(sql)
