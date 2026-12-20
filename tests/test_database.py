"""Database migration and repository tests."""

from __future__ import annotations

import sqlite3

import pytest

from database import repository
from database import user_repository as users
from database.migrations import MigrationError, get_version, migrate


def test_fresh_database_migrates_to_current_version(db_path):
    conn = sqlite3.connect(db_path)
    assert get_version(conn) == 2
    conn.close()


def test_legacy_database_upgrade_preserves_all_data(legacy_db):
    assert migrate(str(legacy_db)) == 2
    repository.init_database(str(legacy_db))
    try:
        assert users.get_user_info(7) == ("u7", "User Seven", users.get_user_info(7)[2])
        assert users.get_fast_mode(7) is True
        assert users.get_custom_caption(7) == "hello"
        assert users.get_user_language(7) == "en"
        assert users.get_user_presets(7) == {"artist": "A"}
        assert users.get_selected_channels(7) == ["-1001"]
        total, recent = users.get_user_report(7)
        assert total == 1 and recent == [("Link", "YouTube")]
    finally:
        repository.close_database()


def test_legacy_upgrade_creates_a_verified_backup(legacy_db):
    migrate(str(legacy_db))
    backups = list(legacy_db.parent.glob(legacy_db.name + ".backup-*"))
    assert len(backups) == 1
    check = sqlite3.connect(backups[0])
    assert check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    check.close()


def test_migrate_is_idempotent(legacy_db):
    assert migrate(str(legacy_db)) == 2
    assert migrate(str(legacy_db)) == 2


def test_failed_migration_rolls_back(tmp_path, monkeypatch):
    path = tmp_path / "broken.db"
    sqlite3.connect(path).close()
    import database.migrations as migrations

    def boom(conn):
        conn.execute("CREATE TABLE should_roll_back (x INTEGER)")
        raise RuntimeError("boom")

    monkeypatch.setitem(migrations.MIGRATIONS, 0, boom)
    with pytest.raises(MigrationError):
        migrate(str(path))
    conn = sqlite3.connect(path)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "should_roll_back" not in tables
    conn.close()


def test_settings_are_independent_per_key(db_path):
    users.set_user_setting(1, "language", "en")
    users.set_user_setting(1, "fast_mode", "1")
    assert users.get_user_language(1) == "en"
    assert users.get_fast_mode(1) is True
    users.set_user_setting(1, "fast_mode", "0")
    assert users.get_user_language(1) == "en"  # was overwritten in the old schema


def test_channel_crud_and_toggle(db_path):
    assert users.add_channel(5, -100123, "My Channel") is True
    assert users.add_channel(5, -100123, "My Channel") is False  # duplicate
    assert users.get_selected_channels(5) == ["-100123"]
    users.toggle_channel_selection(5, "-100123")
    assert users.get_selected_channels(5) == []
    users.delete_channel(5, "-100123")
    assert users.get_user_channels(5) == []


def test_ban_lifecycle(db_path):
    users.ban_user(9)
    assert users.is_banned(9)
    users.unban_user(9)
    assert not users.is_banned(9)


def test_reports_do_not_crash_for_unknown_user(db_path):
    # The old implementation raised TypeError on empty fetch results.
    assert users.get_user_report(404) == (0, [])
    assert users.get_advanced_global_stats() == (0, 0)


def test_sql_injection_is_impossible(db_path):
    users.set_user_preset(1, "artist", "x'); DROP TABLE user_presets; --")
    assert users.get_user_presets(1)["artist"] == "x'); DROP TABLE user_presets; --"
    users.add_user(2, "a' OR '1'='1", "name")
    assert users.get_total_users_count() == 1
