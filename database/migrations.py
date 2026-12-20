"""Versioned schema migrations.

Design:
- ``schema_version`` (a one-row table) records the applied version.
- Before any upgrade, the database file is copied to ``<db>.backup-<version>-<ts>``
  and the copy is integrity-checked.
- Each migration runs in a transaction; ``PRAGMA integrity_check`` must pass
  afterwards or the upgrade raises and the operator restores the backup.

Existing installations start at version 0 (the legacy schema) and are upgraded
without losing users, channels, presets, settings or activity records.
"""

from __future__ import annotations

import shutil
import sqlite3
import time
from pathlib import Path

from database.schema import BASE_SCHEMA, INDEXES, SCHEMA_VERSION, USER_SETTINGS_KV
from logging_setup import get_logger

logger = get_logger(__name__)


class MigrationError(RuntimeError):
    pass


def _ensure_version_table(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
    row = conn.execute("SELECT version FROM schema_version").fetchone()
    if row is None:
        conn.execute("INSERT INTO schema_version (version) VALUES (0)")


def get_version(conn: sqlite3.Connection) -> int:
    _ensure_version_table(conn)
    row = conn.execute("SELECT version FROM schema_version").fetchone()
    return int(row[0]) if row else 0


def _set_version(conn: sqlite3.Connection, version: int) -> None:
    conn.execute("UPDATE schema_version SET version = ?", (version,))


def _backup(db_path: Path) -> Path | None:
    if not db_path.exists() or db_path.stat().st_size == 0:
        return None
    backup = db_path.with_name(f"{db_path.name}.backup-{int(time.time())}")
    shutil.copy2(db_path, backup)
    check = sqlite3.connect(backup)
    try:
        result = check.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise MigrationError(f"Backup {backup} failed integrity check: {result}")
    finally:
        check.close()
    logger.info("Database backup verified: %s", backup.name)
    return backup


def _integrity_ok(conn: sqlite3.Connection) -> bool:
    row = conn.execute("PRAGMA integrity_check").fetchone()
    return bool(row) and row[0] == "ok"


_EXPECTED_COLUMNS = {
    "users": {"user_id": "INTEGER", "username": "TEXT", "full_name": "TEXT", "join_date": "TIMESTAMP"},
    "locked_channels": {"channel_id": "TEXT", "title": "TEXT", "invite_link": "TEXT"},
    "settings": {"key": "TEXT", "value": "TEXT"},
    "user_channels": {
        "id": "INTEGER",
        "user_id": "INTEGER",
        "channel_id": "TEXT",
        "channel_title": "TEXT",
        "is_selected": "INTEGER",
    },
    "user_settings": {
        "user_id": "INTEGER",
        "fast_mode": "INTEGER",
        "custom_caption": "TEXT",
        "key": "TEXT",
        "value": "TEXT",
    },
    "user_presets": {"id": "INTEGER", "user_id": "INTEGER", "tag_name": "TEXT", "tag_value": "TEXT"},
    "banned_users": {"user_id": "INTEGER"},
    "activity_log": {
        "id": "INTEGER",
        "user_id": "INTEGER",
        "act_type": "TEXT",
        "detail": "TEXT",
        "created_at": "DATE",
    },
}


def _repair_missing_columns(conn: sqlite3.Connection) -> None:
    """Add columns that older installations may lack (never drops anything)."""
    for table, columns in _EXPECTED_COLUMNS.items():
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if not existing:
            continue  # table did not exist and was just created by BASE_SCHEMA
        for name, sql_type in columns.items():
            if name not in existing:
                logger.info("Migration: adding missing column %s.%s", table, name)
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")


def _run_script(conn: sqlite3.Connection, script: str) -> None:
    """Execute a DDL script statement by statement.

    ``executescript`` commits any open transaction, which would break the
    migration transaction, so statements are split and executed individually.
    """
    for statement in script.split(";"):
        statement = statement.strip()
        if statement:
            conn.execute(statement)


def _migration_0_to_1(conn: sqlite3.Connection) -> None:
    """Create the legacy schema if missing, repair columns, add indexes."""
    _run_script(conn, BASE_SCHEMA)
    _repair_missing_columns(conn)
    _run_script(conn, INDEXES)


def _migration_1_to_2(conn: sqlite3.Connection) -> None:
    """Normalise settings into user_settings_kv, preserving every value."""
    _run_script(conn, USER_SETTINGS_KV)
    # Legacy per-user rows: fast_mode, custom_caption and the single key/value pair.
    rows = conn.execute("SELECT user_id, fast_mode, custom_caption, key, value FROM user_settings").fetchall()
    for user_id, fast_mode, custom_caption, key, value in rows:
        if fast_mode is not None:
            conn.execute(
                "INSERT INTO user_settings_kv (user_id, key, value) VALUES (?, 'fast_mode', ?) "
                "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value",
                (user_id, str(int(fast_mode))),
            )
        if custom_caption:
            conn.execute(
                "INSERT INTO user_settings_kv (user_id, key, value) VALUES (?, 'caption', ?) "
                "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value",
                (user_id, custom_caption),
            )
        if key and value is not None:
            conn.execute(
                "INSERT INTO user_settings_kv (user_id, key, value) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value",
                (user_id, key, value),
            )


MIGRATIONS = {
    0: _migration_0_to_1,
    1: _migration_1_to_2,
}


def migrate(db_path: str | Path) -> int:
    """Upgrade the database to ``SCHEMA_VERSION`` and return the final version."""
    db_path = Path(db_path)
    # isolation_level=None => autocommit, so BEGIN/COMMIT below are explicit and
    # executescript (used by CREATE TABLE statements) cannot nest a transaction.
    conn = sqlite3.connect(db_path, timeout=30, isolation_level=None)
    try:
        current = get_version(conn)
        if current >= SCHEMA_VERSION:
            _run_script(conn, INDEXES)  # cheap, idempotent
            return current

        # Back up any existing database with content before the first upgrade,
        # including a legacy (version 0) database.
        if db_path.exists() and db_path.stat().st_size > 0:
            _backup(db_path)
        target = current
        while target < SCHEMA_VERSION:
            migration = MIGRATIONS.get(target)
            if migration is None:
                raise MigrationError(f"No migration registered for schema version {target}")
            logger.info("Applying migration %s -> %s", target, target + 1)
            try:
                conn.execute("BEGIN")
                migration(conn)
                _set_version(conn, target + 1)
                conn.execute("COMMIT")
            except Exception as exc:
                conn.execute("ROLLBACK")
                raise MigrationError(
                    f"Migration {target} -> {target + 1} failed: {exc}. "
                    "The database was not modified; a backup exists if one was needed."
                ) from exc
            if not _integrity_ok(conn):
                raise MigrationError(f"Integrity check failed after migration {target} -> {target + 1}")
            target += 1
        _run_script(conn, INDEXES)
        return target
    finally:
        conn.close()
