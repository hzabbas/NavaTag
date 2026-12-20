# Configuration

All settings are environment variables, loaded from `.env` (if present) or the
process environment. `config.py` validates them at startup and refuses to run
with a clear error message if something is wrong.

## Required

| Variable | Example | Description |
|---|---|---|
| `BOT_TOKEN` | `123456:ABC-DEF…` | Bot token from @BotFather |
| `ADMIN_ID` | `123456789` | Telegram user id(s) allowed to use `/admin`. Several ids: `1,2,3` |

## Optional

| Variable | Default | Description |
|---|---|---|
| `USE_LOCAL_API` | `true` | Use a self-hosted Telegram Bot API server |
| `LOCAL_API_URL` | `http://127.0.0.1:8081` | Its base URL |
| `DOWNLOAD_PATH` | `downloads` | Root for per-task temporary workspaces |
| `DATABASE_PATH` | `bot_database.db` | SQLite database file |
| `COOKIES_FILE` | *(none)* | Netscape cookie file for sites that need a session |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL` |
| `MAX_CONCURRENT_DOWNLOADS` | `3` | Global download concurrency |
| `TEMP_FILE_TTL_HOURS` | `6` | Age after which abandoned workspaces are deleted |
| `MAX_UPLOAD_MB` | `2000` | Refuse downloaded files larger than this |
| `MAX_PLAYLIST_ENTRIES` | `20` | Playlist entries processed per request |
| `RATE_LIMIT_WINDOW_SECONDS` | `5` | Rate-limit window |
| `RATE_LIMIT_MAX_REQUESTS` | `5` | Requests allowed per window before warnings |

## Notes

- **Local Bot API server.** With `USE_LOCAL_API=true` the bot talks to a
  `telegram-bot-api` server you run yourself, which allows much larger uploads.
  Set it to `false` to use `api.telegram.org` directly.
- **Cookies.** Instagram and some other platforms need a logged-in session.
  Export cookies in Netscape format, store the file *outside* the repository and
  point `COOKIES_FILE` at it. Never commit it.
- **Relative paths** are resolved against the working directory.
