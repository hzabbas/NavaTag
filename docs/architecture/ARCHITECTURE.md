# NavaTag Architecture

- **Status:** Accepted (2026-12-20)
- **Supersedes:** the ad-hoc layout at commit `14d695a`

## 1. Overview

NavaTag is a single-process, asyncio Telegram application. Its real complexity is not in
scale but in breadth: platform-specific extraction, media processing, metadata editing,
channel delivery, persistence and per-user conversational state. The architecture is a
**modular monolith with a layered core**:

```
┌──────────────────────────── Telegram (PTB 22.6) ────────────────────────────┐
│  bot.py: builds Application, registers routers, wires dependencies         │
└───────────────┬─────────────────────────────────────────────────────────────┘
                │ updates
┌───────────────▼───────────────┐   thin adapters: parse input, render UI,
│ handlers/  (presentation)     │   call services, return conversation state
└───────────────┬───────────────┘
                │ async service calls
┌───────────────▼─────────────────────────────────────────────────────────────┐
│ services/  (application core)                                               │
│  DownloadService · MediaService · TagService · ChannelService · UserService │
│  ProgressFactory · TaskRegistry (concurrency + quotas)                       │
└───────┬───────────────────────┬───────────────────────┬─────────────────────┘
        │                       │                       │
┌───────▼────────┐   ┌──────────▼──────────┐   ┌────────▼──────────────────┐
│ integrations/  │   │ media/              │   │ database/                 │
│ Downloader     │   │ ffmpeg runner       │   │ SQLite + migrations       │
│ (yt-dlp)       │   │ mutagen tagger      │   │ repositories              │
│ url_guard      │   │ cleanup             │   │                           │
└───────┬────────┘   └─────────────────────┘   └───────────────────────────┘
        │
┌───────▼────────┐   ┌─────────────────────┐   ┌───────────────────────────┐
│ config.py      │   │ locales/            │   │ logging/ (structured)     │
│ (validated env)│   │ fa.py · en.py       │   │                           │
└────────────────┘   └─────────────────────┘   └───────────────────────────┘
```

## 2. Layers and responsibilities

| Layer | Package | Responsibility | Must not |
|---|---|---|---|
| Composition root | `bot.py` | Build `Application`, register routers, wire dependencies, run polling | Contain business logic |
| Presentation | `handlers/` | Convert updates to UI, keep conversation state, call services | Touch `sqlite3`, `yt_dlp`, `mutagen` or `subprocess` directly |
| Application core | `services/` | Orchestrate download → process → deliver; enforce quotas; own task lifecycle | Know about Telegram message ids beyond progress callbacks |
| Integrations | `integrations/` | External systems behind interfaces (`Downloader`, URL guard) | Contain UI text |
| Media | `media/` | Pure functions over files: ffmpeg, tagging, probing, cleanup | Do network or Telegram I/O |
| Persistence | `database/` | Schema, migrations, repositories, thread-safe access | Know about Telegram objects |
| Cross-cutting | `config.py`, `locales/`, `logging_` | Validated settings, translations, structured logs | Import handlers |

**Dependency rule:** dependencies point inward: `handlers → services → integrations/media/database`.
Nothing below `handlers` imports `telegram`.

## 3. Data flow

### Request lifecycle (a user sends a link)

1. PTB dispatches the update to the middleware group (`RateLimiter`) then to a handler.
2. The handler validates the text, extracts a URL, and calls
   `services.download.prepare(url)`.
3. `prepare` asks `UrlGuard` to normalize/allowlist the URL, then the `Downloader` adapter
   to fetch metadata (off the event loop), then returns a `MediaPreview` DTO.
4. The handler renders the preview with a localized keyboard.
5. A button callback calls `services.download.execute(task, quality, mode)`, which acquires
   a task slot, downloads to a per-task directory, and returns a `ProcessedMedia`.
6. `mode == edit` opens the editor conversation; `mode == direct` uploads immediately.
7. Delivery (`ChannelService`) sends to the user and to selected channels, then
   `cleanup` removes the task directory in a `finally`.

### Download lifecycle

```
queued → downloading → converting → ready → uploading → done
                     ↘ failed                 ↘ cancelled
```
Each transition emits progress to the `ProgressReporter`; terminal states always release the
task slot and delete the task directory.

## 4. Database interactions

- Repositories expose async methods backed by a thread-bound SQLite connection.
- `schema.py` holds the current schema; `migrations.py` upgrades version N → N+1 with a
  backup and integrity check before and after.
- WAL journal mode, `busy_timeout`, foreign keys ON.
- No raw SQL in handlers.

## 5. Error handling

- One exception hierarchy: `NavaTagError` → `DownloadError`, `MediaError`, `ConfigError`,
  `UrlRejected`, `QuotaExceeded`.
- Expected failures produce a localized message; unexpected ones are logged with a
  correlation id and produce a generic message that includes the id.
- No bare `except:`; broad catches must log.
- The PTB error handler logs uncaught exceptions and never crashes polling.

## 6. Concurrency

- One event loop; blocking work via `asyncio.to_thread` with a bounded executor.
- `TaskRegistry`: per-user single active task (configurable), a global semaphore for
  downloads (`MAX_CONCURRENT_DOWNLOADS`, default 3), and a per-user cooldown.
- One `RateLimiter` for updates; admin bypasses via a role check.
- Graceful shutdown: stop accepting updates, cancel tasks, await cleanup, close DB.

## 7. Security boundaries

- **Trust boundary 1:** user input (text, URLs, files, callback data).
  Validated by `url_guard`, size caps, and filename sanitization.
- **Trust boundary 2:** external media (yt-dlp output, uploaded audio).
  Parsed only by ffmpeg/mutagen inside the task directory.
- **Trust boundary 3:** Telegram channel content forwarded into the bot.
- Secrets (`BOT_TOKEN`, `ADMIN_ID`, cookie path) only in `config`; never logged.
- Admin commands check the configured admin set at the handler entry, and every admin
  action is written to an audit log.

## 8. Background tasks

No broker. PTB's `JobQueue` is used for scheduled maintenance (stale file cleanup, task
registry eviction, analytics rollup). Long jobs (broadcast, playlist downloads) run as
tracked asyncio tasks in the `TaskRegistry` so they can be cancelled and reported.

## 9. Infrastructure decisions

- SQLite stays (single process, small data, zero-ops) with migrations.
- No Docker requirement, but a `Dockerfile` is provided because deployment is otherwise manual.
- CI: GitHub Actions (ruff, mypy, pytest).

## 10. Extensibility: adding a platform

1. Add an extractor adapter under `integrations/downloader` if yt-dlp does not already
   support it (or just a host entry plus UI strings if it does).
2. Register hostnames in `url_guard`.
3. Add localized strings and a preview formatter.
4. No changes to editor, database or delivery code.
