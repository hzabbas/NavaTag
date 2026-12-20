# Telegram Bot API (and python-telegram-bot)

- **Research date:** 2026-12-20
- **Status:** Verified against the installed library locally; web documentation could not be fetched during this session (see *Verification notes*).

## What it is

The HTTP API Telegram exposes to bots. NavaTag uses it for every user interaction:
receiving updates (messages, callback queries, inline queries, chat-member updates),
sending/editing messages, uploading audio/voice, and downloading files the user sends.

The project talks to it through **python-telegram-bot (PTB)**, not raw HTTP.

## Why NavaTag needs it

- Receive inbound updates and route them to handlers.
- Send the editor UI (photo + inline keyboard) and edit it in place.
- Upload processed audio/voice files back to the user and to target channels.
- Download the user's uploaded audio to disk for editing.

## Verified technical findings

Locally verified (2026-12-20, analysis venv):

- `python-telegram-bot` **22.6** is installed.
- `ApplicationBuilder` exposes `base_url`, `base_file_url`, `local_mode`, `read_timeout`,
  `write_timeout`, `connect_timeout`, `pool_timeout`, `concurrent_updates`, `rate_limiter`.
  The project currently sets the timeouts to 30s and uses the local-API options.
- PTB runs handlers in an `asyncio` loop; synchronous DB/ffmpeg/mutagen calls block that loop.

## Local Bot API server

NavaTag defaults to `USE_LOCAL_API=True` with `LOCAL_API_URL=http://127.0.0.1:8081`,
which points PTB at a self-hosted `telegram-bot-api` server:

- `base_url = f"{LOCAL_API_URL}/bot"`
- `base_file_url = f"{LOCAL_API_URL}/file/bot"`
- `local_mode(True)` makes PTB treat `file_path` values as local filesystem paths,
  so downloads can be a file move instead of an HTTP transfer.

This is a legitimate and common setup for high-volume bots because a local server allows
larger uploads and avoids re-downloading files from Telegram's CDN. It is **optional**:
the bot must work against `api.telegram.org` too (`USE_LOCAL_API=False`).

## Credentials / configuration

- `BOT_TOKEN` (required, secret).
- `USE_LOCAL_API` (bool, default True in current code).
- `LOCAL_API_URL` (default `http://127.0.0.1:8081`).

## Limitations and failure modes

- Cloud API upload/download size limits (documented by Telegram; exact numbers were not
  re-verifiable this session, so the code must not hard-code a stale figure in user text).
- `BadRequest` on edits when the message content is unchanged, too old, or a photo caption
  is missing; every edit must be guarded.
- Flood limits → `RetryAfter` (`telegram.error.RetryAfter`); PTB's rate limiter handles the
  global case, but per-chat 429s still need handling.
- Callback queries expire; a stale button must answer with a friendly alert.
- Inline keyboards carry a 64-byte `callback_data` limit, so channel ids / long values must
  be trimmed or stored server-side.
- Network interruptions during long polls → PTB retries with `get_updates`, but handler
  exceptions must be caught or they bubble to the error handler.

## Security considerations

- Never log the bot token (PTB's HTTPX logger can log request URLs which contain it).
- Validate every user-supplied URL before it reaches yt-dlp (SSRF / local files).
- Download path must be fixed by the server, never derived from user text.

## Integration recommendation for NavaTag

Keep PTB (it is current and well maintained). Change the *usage*:

1. Move all blocking I/O off the event loop (`asyncio.to_thread` or a worker pool).
2. Centralize UI rendering so panels are consistent and edit failures are handled once.
3. Keep local-API support but make it fully optional and configuration-driven.
4. Handle `RetryAfter` and `BadRequest` in one place.

## Verification notes

Web access failed in this session, so the following could **not** be re-verified online:
the exact Telegram cloud upload/download size limits, and the current local-server
feature matrix. The code should therefore treat limits as configuration and avoid
promising exact numbers to users. Anything above that is marked unverified.
