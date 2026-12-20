"""User, settings, presets, channels, bans and activity persistence.

Every public function is synchronous and safe to call from a worker thread; the
``*_async`` variants run them via ``asyncio.to_thread``.
"""

from __future__ import annotations

from database.repository import async_call, get_database

# --------------------------------------------------------------------------
# Users
# --------------------------------------------------------------------------


def add_user(user_id: int, username: str | None, full_name: str | None) -> None:
    get_database().execute(
        """
        INSERT INTO users (user_id, username, full_name) VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, full_name=excluded.full_name
        """,
        (int(user_id), username, full_name),
    )


def get_user_info(user_id: int):
    row = get_database().fetchone("SELECT username, full_name, join_date FROM users WHERE user_id = ?", (int(user_id),))
    return tuple(row) if row else None


def get_total_users_count() -> int:
    row = get_database().fetchone("SELECT COUNT(*) FROM users")
    return int(row[0]) if row else 0


def get_all_users_id() -> list[int]:
    rows = get_database().fetchall("SELECT user_id FROM users")
    return [int(row[0]) for row in rows]


def get_today_users() -> list[tuple[int, str | None, str | None]]:
    rows = get_database().fetchall(
        "SELECT user_id, full_name, username FROM users WHERE DATE(join_date) = DATE('now', 'localtime')"
    )
    return [(int(r[0]), r[1], r[2]) for r in rows]


# --------------------------------------------------------------------------
# Settings (normalised key/value)
# --------------------------------------------------------------------------


def set_user_setting(user_id: int, key: str, value: str) -> None:
    get_database().execute(
        """
        INSERT INTO user_settings_kv (user_id, key, value) VALUES (?, ?, ?)
        ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value
        """,
        (int(user_id), key, str(value)),
    )


def get_user_setting(user_id: int, key: str, default: str | None = None) -> str | None:
    row = get_database().fetchone(
        "SELECT value FROM user_settings_kv WHERE user_id = ? AND key = ?", (int(user_id), key)
    )
    return row[0] if row else default


def delete_user_setting(user_id: int, key: str) -> None:
    get_database().execute("DELETE FROM user_settings_kv WHERE user_id = ? AND key = ?", (int(user_id), key))


def set_fast_mode(user_id: int, enabled: bool) -> None:
    set_user_setting(user_id, "fast_mode", "1" if enabled else "0")


def get_fast_mode(user_id: int) -> bool:
    return get_user_setting(user_id, "fast_mode", "0") == "1"


def set_custom_caption(user_id: int, caption: str | None) -> None:
    if caption is None or caption.strip() in ("", "0"):
        delete_user_setting(user_id, "caption")
    else:
        set_user_setting(user_id, "caption", caption.strip())


def get_custom_caption(user_id: int) -> str | None:
    return get_user_setting(user_id, "caption")


def has_language_set(user_id: int) -> bool:
    return get_user_setting(user_id, "language") is not None


def get_user_language(user_id: int) -> str:
    return get_user_setting(user_id, "language", "fa") or "fa"


def set_user_language(user_id: int, lang: str) -> None:
    set_user_setting(user_id, "language", lang)


# --------------------------------------------------------------------------
# Global bot settings
# --------------------------------------------------------------------------


def set_bot_setting(key: str, value: str) -> None:
    get_database().execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))


def get_bot_setting(key: str, default: str | None = None) -> str | None:
    row = get_database().fetchone("SELECT value FROM settings WHERE key = ?", (key,))
    return row[0] if row else default


# --------------------------------------------------------------------------
# Presets
# --------------------------------------------------------------------------


def set_user_preset(user_id: int, tag_name: str, tag_value: str) -> None:
    get_database().execute(
        "INSERT OR REPLACE INTO user_presets (user_id, tag_name, tag_value) VALUES (?, ?, ?)",
        (int(user_id), tag_name, tag_value),
    )


def delete_user_preset(user_id: int, tag_name: str) -> None:
    get_database().execute("DELETE FROM user_presets WHERE user_id = ? AND tag_name = ?", (int(user_id), tag_name))


def get_user_presets(user_id: int) -> dict[str, str]:
    rows = get_database().fetchall(
        "SELECT tag_name, tag_value FROM user_presets WHERE user_id = ?", (int(user_id),)
    )
    return {row[0]: row[1] for row in rows}


# --------------------------------------------------------------------------
# User channels
# --------------------------------------------------------------------------


def add_channel(user_id: int, channel_id: int | str, title: str) -> bool:
    changed = get_database().execute(
        "INSERT OR IGNORE INTO user_channels (user_id, channel_id, channel_title, is_selected) VALUES (?, ?, ?, 1)",
        (int(user_id), str(channel_id), title),
    )
    return changed > 0


def get_user_channels(user_id: int) -> list[tuple[str, str, int]]:
    rows = get_database().fetchall(
        "SELECT channel_id, channel_title, is_selected FROM user_channels WHERE user_id = ? ORDER BY id",
        (int(user_id),),
    )
    return [(r[0], r[1], int(r[2])) for r in rows]


def toggle_channel_selection(user_id: int, channel_id: str) -> None:
    get_database().execute(
        "UPDATE user_channels SET is_selected = 1 - is_selected WHERE user_id = ? AND channel_id = ?",
        (int(user_id), str(channel_id)),
    )


def delete_channel(user_id: int, channel_id: str) -> None:
    get_database().execute(
        "DELETE FROM user_channels WHERE user_id = ? AND channel_id = ?", (int(user_id), str(channel_id))
    )


def get_selected_channels(user_id: int) -> list[str]:
    rows = get_database().fetchall(
        "SELECT channel_id FROM user_channels WHERE user_id = ? AND is_selected = 1", (int(user_id),)
    )
    return [r[0] for r in rows]


# --------------------------------------------------------------------------
# Force-join channels
# --------------------------------------------------------------------------


def add_locked_channel(channel_id: int | str, title: str, invite_link: str | None) -> None:
    get_database().execute(
        "INSERT OR REPLACE INTO locked_channels (channel_id, title, invite_link) VALUES (?, ?, ?)",
        (str(channel_id), title, invite_link),
    )


def remove_locked_channel(channel_id: int | str) -> None:
    get_database().execute("DELETE FROM locked_channels WHERE channel_id = ?", (str(channel_id),))


def get_locked_channels() -> list[tuple[str, str, str | None]]:
    rows = get_database().fetchall("SELECT channel_id, title, invite_link FROM locked_channels")
    return [(r[0], r[1], r[2]) for r in rows]


# --------------------------------------------------------------------------
# Bans
# --------------------------------------------------------------------------


def ban_user(user_id: int) -> None:
    get_database().execute("INSERT OR IGNORE INTO banned_users (user_id) VALUES (?)", (int(user_id),))


def unban_user(user_id: int) -> None:
    get_database().execute("DELETE FROM banned_users WHERE user_id = ?", (int(user_id),))


def is_banned(user_id: int) -> bool:
    return get_database().fetchone("SELECT 1 FROM banned_users WHERE user_id = ?", (int(user_id),)) is not None


# --------------------------------------------------------------------------
# Activity
# --------------------------------------------------------------------------


def log_activity(user_id: int, act_type: str, detail: str) -> None:
    get_database().execute(
        "INSERT INTO activity_log (user_id, act_type, detail) VALUES (?, ?, ?)",
        (int(user_id), act_type, detail),
    )


def get_user_report(user_id: int) -> tuple[int, list[tuple[str, str]]]:
    db = get_database()
    row = db.fetchone("SELECT COUNT(*) FROM activity_log WHERE user_id = ?", (int(user_id),))
    total = int(row[0]) if row else 0
    recent = db.fetchall(
        "SELECT act_type, detail FROM activity_log WHERE user_id = ? ORDER BY id DESC LIMIT 5", (int(user_id),)
    )
    return total, [(r[0], r[1]) for r in recent]


def get_advanced_global_stats() -> tuple[int, int]:
    db = get_database()
    today_row = db.fetchone(
        "SELECT COUNT(*) FROM activity_log WHERE created_at = DATE('now', 'localtime')"
    )
    total_row = db.fetchone("SELECT COUNT(*) FROM activity_log")
    return (int(today_row[0]) if today_row else 0), (int(total_row[0]) if total_row else 0)


# Async wrappers ------------------------------------------------------------
add_user_async = async_call(add_user)
log_activity_async = async_call(log_activity)
