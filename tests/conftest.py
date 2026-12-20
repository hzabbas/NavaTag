"""Shared pytest fixtures."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from database import repository
from database.migrations import migrate


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "test.db"
    migrate(str(path))
    repository.init_database(str(path))
    yield path
    repository.close_database()


@pytest.fixture()
def legacy_db(tmp_path: Path) -> Path:
    """A database exactly as the pre-overhaul code created it."""
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE users (user_id INTEGER PRIMARY KEY, username TEXT, full_name TEXT,
                            join_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE locked_channels (channel_id TEXT PRIMARY KEY, title TEXT, invite_link TEXT);
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE user_channels (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
                                    channel_id TEXT, channel_title TEXT, is_selected INTEGER DEFAULT 1,
                                    UNIQUE(user_id, channel_id));
        CREATE TABLE user_settings (user_id INTEGER PRIMARY KEY, fast_mode INTEGER DEFAULT 0,
                                    custom_caption TEXT DEFAULT NULL, key TEXT, value TEXT);
        CREATE TABLE user_presets (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
                                   tag_name TEXT, tag_value TEXT, UNIQUE(user_id, tag_name));
        CREATE TABLE banned_users (user_id INTEGER PRIMARY KEY);
        CREATE TABLE activity_log (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
                                   act_type TEXT, detail TEXT, created_at DATE DEFAULT CURRENT_DATE);
        """
    )
    conn.execute("INSERT INTO users (user_id, username, full_name) VALUES (7, 'u7', 'User Seven')")
    conn.execute(
        "INSERT INTO user_settings (user_id, fast_mode, custom_caption, key, value) "
        "VALUES (7, 1, 'hello', 'language', 'en')"
    )
    conn.execute("INSERT INTO user_presets (user_id, tag_name, tag_value) VALUES (7, 'artist', 'A')")
    conn.execute("INSERT INTO user_channels (user_id, channel_id, channel_title) VALUES (7, '-1001', 'Chan')")
    conn.execute("INSERT INTO activity_log (user_id, act_type, detail) VALUES (7, 'Link', 'YouTube')")
    conn.commit()
    conn.close()
    return path


@pytest.fixture()
def fake_bot() -> MagicMock:
    bot = MagicMock()
    bot.id = 42
    bot.username = "NavaTagbot"
    bot.send_message = AsyncMock(return_value=MagicMock(message_id=1))
    bot.edit_message_text = AsyncMock(return_value=True)
    bot.send_audio = AsyncMock(return_value=MagicMock(message_id=2))
    bot.send_voice = AsyncMock(return_value=MagicMock(message_id=3))
    bot.send_photo = AsyncMock(return_value=MagicMock(message_id=4))
    bot.get_file = AsyncMock()
    return bot


@pytest.fixture()
def tmp_audio(tmp_path: Path) -> Path:
    """A short, real MP3 produced by ffmpeg (skipped if ffmpeg is absent)."""
    import shutil
    import subprocess

    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg not available")
    path = tmp_path / "sample.mp3"
    # Fixed argument list; no shell, no user input.
    subprocess.run(  # noqa: S603
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:a", "libmp3lame", str(path)],
        capture_output=True,
        check=True,
    )
    return path
