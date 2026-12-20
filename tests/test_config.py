"""Configuration, logging redaction and locale consistency tests."""

from __future__ import annotations

import logging

import pytest

from config import ConfigError, load_config


@pytest.fixture()
def clean_env(monkeypatch):
    for name in (
        "BOT_TOKEN",
        "ADMIN_ID",
        "USE_LOCAL_API",
        "LOCAL_API_URL",
        "DOWNLOAD_PATH",
        "DATABASE_PATH",
        "COOKIES_FILE",
        "LOG_LEVEL",
        "MAX_CONCURRENT_DOWNLOADS",
        "TEMP_FILE_TTL_HOURS",
        "MAX_UPLOAD_MB",
        "MAX_PLAYLIST_ENTRIES",
        "RATE_LIMIT_WINDOW_SECONDS",
        "RATE_LIMIT_MAX_REQUESTS",
    ):
        monkeypatch.delenv(name, raising=False)


def test_missing_token_fails(clean_env):
    with pytest.raises(ConfigError):
        load_config(env_file=None)


def test_malformed_token_fails(clean_env, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "not-a-token")
    monkeypatch.setenv("ADMIN_ID", "1")
    with pytest.raises(ConfigError):
        load_config(env_file=None)


def test_missing_admin_fails(clean_env, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123456:AAAA")
    with pytest.raises(ConfigError):
        load_config(env_file=None)


def test_admin_list_parsing(clean_env, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123456:AAAA")
    monkeypatch.setenv("ADMIN_ID", "1, 2;3")
    cfg = load_config(env_file=None)
    assert cfg.admin_ids == frozenset({1, 2, 3})
    assert cfg.admin(2) and not cfg.admin(9)


def test_bad_int_fails(clean_env, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123456:AAAA")
    monkeypatch.setenv("ADMIN_ID", "1")
    monkeypatch.setenv("MAX_UPLOAD_MB", "abc")
    with pytest.raises(ConfigError):
        load_config(env_file=None)


def test_defaults(clean_env, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123456:AAAA")
    monkeypatch.setenv("ADMIN_ID", "5")
    cfg = load_config(env_file=None)
    assert cfg.use_local_api is True
    assert cfg.max_concurrent_downloads == 3
    assert cfg.cookies_file is None


def test_log_redaction():
    from logging_setup import RedactionFilter

    record = logging.LogRecord(
        "x",
        logging.INFO,
        __file__,
        1,
        "calling https://api.telegram.org/bot123456:AAHsecretTOKENvalue123456789012345/sendMessage",
        (),
        None,
    )
    RedactionFilter().filter(record)
    assert "AAHsecretTOKENvalue" not in record.getMessage()
    assert "<redacted-token>" in record.getMessage()


def test_locales_have_identical_keys():
    from locales.en import MESSAGES as en
    from locales.fa import MESSAGES as fa

    assert set(fa) == set(en)
