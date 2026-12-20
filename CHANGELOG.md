# Changelog

All notable changes to this project are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/), versioning: SemVer.

## [2.0.0] - 2026-12-20

A full engineering overhaul. Everything below was verified locally
(tests, type checks, lint).

### Added
- Layered architecture: `handlers → services → integrations/media/database`.
- Versioned SQLite migrations with automatic backup and integrity verification.
- Thread-safe database access with one connection per thread.
- Normalised key/value user settings (fixes settings overwriting each other).
- URL guard: platform allowlist, scheme checks and SSRF/local-address rejection.
- Per-task download workspaces with age-based cleanup (no more wiping `downloads/`).
- One rate limiter with escalating warnings and temporary mutes.
- One yt-dlp adapter shared by all platforms.
- Playlist downloads with a configurable entry cap.
- Download service with slots, per-user task limits and size caps.
- Progress reporter with throttled edits and no unbounded pending coroutines.
- Structured logging with secret redaction.
- Validated configuration (`.env.example` documents every option).
- Automated test suite, Ruff, mypy, GitHub Actions CI and a Dockerfile.
- Full documentation set (README, installation, configuration, testing,
  deployment, architecture, ADRs, audit, service research).
- Graceful admin restart and RetryAfter-aware broadcasts.

### Changed
- Handlers rewritten on top of the service layers; the editor was split into
  `editor.py` and `editor_tools.py`.
- Spotify is honestly labelled: metadata from Spotify, audio matched on YouTube.
- Force-join checks fail open (with a warning) when the bot cannot verify a channel.

### Fixed
- `user_settings` schema lost language/fast-mode/caption values.
- Startup deleted all temporary files, even of running tasks.
- SoundCloud playlist buttons downloaded only the first track.
- Settings and editor panels crashed on Telegram `BadRequest` edits.
- Bot token could appear in HTTP logs.
- Upload failure no longer deletes the user's edited file.
- Markdown injection in titles/tags broke panels.

### Removed
- Dead modules (`handlers/callback.py`, `cover.py`, `utils/keyboards.py`, …).
- `SQLAlchemy` (listed but never used).
- The second, competing anti-spam implementation.

### Known limitations
- Rate limits and current API size limits of Telegram were not re-verified
  online during this session; see `docs/research/services/telegram-bot-api.md`.
- The `spotify` flow depends on YouTube search matching, which can pick the wrong
  track for ambiguous titles.
