"""Small PostgreSQL connection pool with transaction-local tenant context."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from queue import Empty, Queue

import psycopg
from psycopg.rows import dict_row


class PoolError(RuntimeError):
    """The PostgreSQL pool could not provide a safe connection."""


class PostgresPool:
    def __init__(self, dsn: str, *, max_size: int = 8) -> None:
        if max_size < 1:
            raise ValueError("pool size must be at least 1")
        self.dsn = dsn
        self.max_size = max_size
        self._idle: Queue[psycopg.Connection] = Queue()
        self._created = 0
        self._lock = threading.Lock()

    def close(self) -> None:
        while True:
            try:
                connection = self._idle.get_nowait()
            except Empty:
                break
            connection.close()
        with self._lock:
            self._created = 0

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection]:
        connection = self._checkout()
        try:
            yield connection
        finally:
            self._release(connection)

    @contextmanager
    def transaction(self, organization_id: str | None = None) -> Iterator[psycopg.Connection]:
        with self.connection() as connection:
            try:
                with connection.transaction():
                    if organization_id is not None:
                        if not organization_id.strip():
                            raise PoolError("organization context is required")
                        connection.execute(
                            "SELECT set_config('app.organization_id', %s, true)",
                            (organization_id,),
                        )
                    yield connection
            except Exception:
                raise

    def _checkout(self) -> psycopg.Connection:
        try:
            connection = self._idle.get_nowait()
        except Empty:
            with self._lock:
                if self._created < self.max_size:
                    connection = psycopg.connect(self.dsn, row_factory=dict_row, autocommit=True, prepare_threshold=None)
                    self._created += 1
                else:
                    connection = None
            if connection is None:
                connection = self._idle.get()
        if connection.closed:
            connection = psycopg.connect(self.dsn, row_factory=dict_row, autocommit=True, prepare_threshold=None)
        return connection

    def _release(self, connection: psycopg.Connection) -> None:
        try:
            if not connection.closed:
                connection.execute("DISCARD ALL")
        except Exception:
            try:
                connection.close()
            except Exception:
                pass
            with self._lock:
                self._created = max(0, self._created - 1)
            return
        self._idle.put(connection)
