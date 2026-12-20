"""Current database schema (version 2).

The original (version 0) schema was created ad hoc in ``database/user_service.py``.
Version 1 keeps every original table and column so existing installations can be
upgraded in place, and adds indexes plus a ``schema_version`` table. Version 2
normalises ``user_settings`` into ``(user_id, key, value)`` while preserving the
legacy ``fast_mode`` / ``custom_caption`` / ``key`` / ``value`` columns.

See ``database/migrations.py`` for the upgrade steps.
"""

from __future__ import annotations

SCHEMA_VERSION = 2

BASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    full_name TEXT,
    join_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS locked_channels (
    channel_id TEXT PRIMARY KEY,
    title TEXT,
    invite_link TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS user_channels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    channel_id TEXT,
    channel_title TEXT,
    is_selected INTEGER DEFAULT 1,
    UNIQUE(user_id, channel_id)
);

CREATE TABLE IF NOT EXISTS user_settings (
    user_id INTEGER PRIMARY KEY,
    fast_mode INTEGER DEFAULT 0,
    custom_caption TEXT DEFAULT NULL,
    key TEXT,
    value TEXT
);

CREATE TABLE IF NOT EXISTS user_presets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    tag_name TEXT,
    tag_value TEXT,
    UNIQUE(user_id, tag_name)
);

CREATE TABLE IF NOT EXISTS banned_users (
    user_id INTEGER PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS activity_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    act_type TEXT,
    detail TEXT,
    created_at DATE DEFAULT CURRENT_DATE
);
"""

# Indexes are idempotent and safe to re-create on every startup.
INDEXES = """
CREATE INDEX IF NOT EXISTS idx_activity_user ON activity_log(user_id);
CREATE INDEX IF NOT EXISTS idx_activity_created ON activity_log(created_at);
CREATE INDEX IF NOT EXISTS idx_user_channels_user ON user_channels(user_id);
CREATE INDEX IF NOT EXISTS idx_user_presets_user ON user_presets(user_id);
"""

# Normalised key/value settings table introduced in version 2.
USER_SETTINGS_KV = """
CREATE TABLE IF NOT EXISTS user_settings_kv (
    user_id INTEGER NOT NULL,
    key TEXT NOT NULL,
    value TEXT,
    PRIMARY KEY (user_id, key)
);
"""
