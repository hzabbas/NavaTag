"""Application configuration.

Every setting comes from the environment (optionally via a ``.env`` file) and is
validated once at startup. Importing this module never has side effects.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


class ConfigError(ValueError):
    """Raised when the environment configuration is invalid."""


def _get_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    value = raw.strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{name} must be a boolean (true/false), got {raw!r}")


def _get_int(name: str, default: int, minimum: int | None = None) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
    if minimum is not None and value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {value}")
    return value


def _get_path(name: str, default: str | None, base: Path) -> Path | None:
    raw = os.getenv(name)
    if raw is None:
        return Path(default) if default else None
    raw = raw.strip()
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_absolute() else base / path


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_ids: frozenset[int] = field(default_factory=frozenset)
    use_local_api: bool = True
    local_api_url: str = "http://127.0.0.1:8081"
    download_path: Path = Path("downloads")
    database_path: Path = Path("bot_database.db")
    cookies_file: Path | None = None
    log_level: str = "INFO"
    max_concurrent_downloads: int = 3
    temp_file_ttl_hours: int = 6
    max_upload_mb: int = 2000
    max_playlist_entries: int = 20
    rate_limit_window_seconds: int = 5
    rate_limit_max_requests: int = 5

    @property
    def is_local_api(self) -> bool:
        return self.use_local_api

    def admin(self, user_id: int | None) -> bool:
        return user_id is not None and user_id in self.admin_ids


def _parse_admin_ids(raw: str | None) -> frozenset[int]:
    if not raw:
        return frozenset()
    ids: set[int] = set()
    for chunk in raw.replace(";", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            ids.add(int(chunk))
        except ValueError as exc:
            raise ConfigError(f"ADMIN_ID must contain integers, got {chunk!r}") from exc
    return frozenset(ids)


def load_config(env_file: str | os.PathLike[str] | None = ".env") -> Config:
    """Load and validate configuration from the environment.

    Raises:
        ConfigError: if a required value is missing or malformed.
    """
    if env_file and Path(env_file).exists():
        load_dotenv(env_file, override=False)

    base = Path.cwd()

    token = (os.getenv("BOT_TOKEN") or "").strip()
    if not token:
        raise ConfigError("BOT_TOKEN is not set. Copy .env.example to .env and fill it in.")
    if ":" not in token:
        raise ConfigError("BOT_TOKEN does not look like a Telegram bot token.")

    admin_ids = _parse_admin_ids(os.getenv("ADMIN_ID"))
    if not admin_ids:
        raise ConfigError("ADMIN_ID is not set. It must contain at least one numeric Telegram user id.")

    local_api_url = (os.getenv("LOCAL_API_URL") or "http://127.0.0.1:8081").strip().rstrip("/")
    if not local_api_url.startswith(("http://", "https://")):
        raise ConfigError(f"LOCAL_API_URL must start with http:// or https://, got {local_api_url!r}")

    log_level = (os.getenv("LOG_LEVEL") or "INFO").strip().upper()
    if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ConfigError(f"LOG_LEVEL must be one of DEBUG/INFO/WARNING/ERROR/CRITICAL, got {log_level!r}")

    return Config(
        bot_token=token,
        admin_ids=admin_ids,
        use_local_api=_get_bool("USE_LOCAL_API", True),
        local_api_url=local_api_url,
        download_path=_get_path("DOWNLOAD_PATH", "downloads", base) or base / "downloads",
        database_path=_get_path("DATABASE_PATH", "bot_database.db", base) or base / "bot_database.db",
        cookies_file=_get_path("COOKIES_FILE", None, base),
        log_level=log_level,
        max_concurrent_downloads=_get_int("MAX_CONCURRENT_DOWNLOADS", 3, minimum=1),
        temp_file_ttl_hours=_get_int("TEMP_FILE_TTL_HOURS", 6, minimum=1),
        max_upload_mb=_get_int("MAX_UPLOAD_MB", 2000, minimum=1),
        max_playlist_entries=_get_int("MAX_PLAYLIST_ENTRIES", 20, minimum=1),
        rate_limit_window_seconds=_get_int("RATE_LIMIT_WINDOW_SECONDS", 5, minimum=1),
        rate_limit_max_requests=_get_int("RATE_LIMIT_MAX_REQUESTS", 5, minimum=1),
    )
