"""Thread-safe SQLite access.

SQLite objects cannot be shared across threads unless ``check_same_thread=False``
is set, so each thread gets its own connection (``threading.local``). Calls are
synchronous by design and are meant to be executed in a worker thread via
``Database.run_in_thread`` / ``asyncio.to_thread`` from async code.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from logging_setup import get_logger

logger = get_logger(__name__)

Params = Sequence[Any] | dict[str, Any]


class Database:
    """Owns one SQLite connection per thread for a single database file."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._local = threading.local()

    def connection(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=30000")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = conn
        return conn

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    # -- query helpers -------------------------------------------------

    def execute(self, sql: str, params: Params = ()) -> int:
        """Execute a write statement and return the number of affected rows."""
        conn = self.connection()
        cursor = conn.execute(sql, params)
        try:
            return cursor.rowcount
        finally:
            cursor.close()

    def executemany(self, sql: str, seq: Iterable[Params]) -> int:
        conn = self.connection()
        cursor = conn.executemany(sql, seq)
        try:
            return cursor.rowcount
        finally:
            cursor.close()

    def fetchone(self, sql: str, params: Params = ()) -> sqlite3.Row | None:
        conn = self.connection()
        cursor = conn.execute(sql, params)
        try:
            return cursor.fetchone()
        finally:
            cursor.close()

    def fetchall(self, sql: str, params: Params = ()) -> list[sqlite3.Row]:
        conn = self.connection()
        cursor = conn.execute(sql, params)
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def executescript(self, script: str) -> None:
        self.connection().executescript(script)

    def transaction(self):
        """Context manager yielding a connection with BEGIN/COMMIT semantics."""
        return _Transaction(self.connection())


class _Transaction:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def __enter__(self) -> sqlite3.Connection:
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is None:
            self.conn.execute("COMMIT")
        else:
            self.conn.execute("ROLLBACK")
