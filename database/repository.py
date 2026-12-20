"""Repository layer.

Synchronous functions own the SQL; async wrappers run them in a worker thread so
the Telegram event loop is never blocked by SQLite I/O.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from functools import wraps
from typing import Any, TypeVar

from database.connection import Database
from database.migrations import migrate
from logging_setup import get_logger

logger = get_logger(__name__)

T = TypeVar("T")

_db: Database | None = None


def init_database(path: str) -> Database:
    """Open (creating if needed), migrate and return the global database."""
    global _db
    migrate(path)
    _db = Database(path)
    return _db


def get_database() -> Database:
    if _db is None:
        raise RuntimeError("Database not initialised; call init_database() first")
    return _db


def close_database() -> None:
    global _db
    if _db is not None:
        _db.close()
        _db = None


def async_call(func: Callable[..., T]) -> Callable[..., Any]:
    """Wrap a sync function so awaiting it runs it in a worker thread."""

    @wraps(func)
    async def wrapper(*args: Any, **kwargs: Any) -> T:
        return await asyncio.to_thread(func, *args, **kwargs)

    return wrapper
