# NavaTag Initial Audit

- **Date:** 2026-12-20
- **Scope:** entire repository at commit `14d695a` (`main`)
- **Method:** read every tracked Python module, parsed all modules with `ast`, verified
  library versions and dependency resolution in a local venv, and searched git history for
  leaked secrets.
- **Severity:** `Critical` (data loss / security / crash), `High` (wrong behavior,
  reliability), `Medium` (maintainability, performance), `Low` (style, polish).

---

## 0. Repository facts

| Item | Finding |
|---|---|
| Tracked files | 31 (23 commits, first 2026-02-11) |
| Python LOC | ~3,700 across 21 modules |
| Largest module | `handlers/editor.py` (1,236 lines) |
| Dead modules | `handlers/callback.py`, `handlers/cover.py`, `utils/file_manager.py`, `utils/keyboards.py` (all 0 bytes, never imported) |
| Dependency manifest | `requirements.txt` with 6 unpinned-or-loosely-pinned entries, no lockfile |
| Tests | None |
| CI | None |
| Logging | `logging.basicConfig` in `bot.py`, but 15 `print()` calls and 29 bare `except:` in handlers/utils |

---

## 1. Critical findings

### SEC-1: Server credentials committed in `.vscode/sftp.json` (Critical)
`.vscode/sftp.json` contains the production server **host, port, username `root`, and a
plaintext password**, plus `uploadOnSave: true`. It is untracked (`.vscode/` is gitignored)
but it sits in the working tree and would be uploaded with any careless archive. The
password must be rotated and the file must never leave the machine.
*Recommendation:* delete the file (or replace with an env-var-driven template), rotate the
password, document the incident.

### SEC-2: `cookies.txt` in the project root (Critical)
`utils/download_manager.py` hard-codes `cookiefile: 'cookies.txt'`. The file contains real
Netscape-format session cookies. It is gitignored (verified: never in git history), but it
is adjacent to the code, easy to leak, and has no file-mode protection.
*Recommendation:* move cookie handling behind config (`COOKIES_FILE` env var), default to
none, never log it.

### BUG-1: `user_settings` schema is broken by design (Critical)
`database/user_service.py:47-53` creates:
```sql
CREATE TABLE user_settings (
    user_id INTEGER PRIMARY KEY,
    fast_mode INTEGER DEFAULT 0,
    custom_caption TEXT DEFAULT NULL,
    key TEXT,
    value TEXT
);
```
`user_id` is the primary key, but language storage uses `set_user_setting(user_id, 'language', lang)`
with `ON CONFLICT(user_id) DO UPDATE SET key=..., value=...`. Consequences:
- One row per user: setting a language **overwrites** `key`/`value` for the same row used by
  any other setting.
- `has_language_set` / `get_user_language` filter `WHERE user_id=? AND key=?`, so a user who
  later sets any other key loses their language.
- Two different data shapes (columns vs. key/value) in one table.
*Recommendation:* normalized settings table `(user_id, key, value)` with a migration that
preserves existing `fast_mode`/`custom_caption`/language values.

### BUG-2: Destructive `downloads/` wipe on every startup (Critical, data-loss risk)
`bot.py:39-52 clear_downloads()` deletes **everything** under `Config.DOWNLOAD_PATH` at
startup, including active files if two instances run or if the folder is shared. It also
swallows all exceptions (`except Exception: pass`).
*Recommendation:* per-task subdirectories keyed by task id, stale-file cleanup by age, never
blind `rmtree` of the whole folder.

### BUG-3: Shared state across users in `conversation` handlers (Critical)
`context.user_data` is per user in PTB, but `bot_data[f"lock_msg_{user_id}"]` and
`bot_data[f"msg_{message_id}"]` are global dicts that grow forever (memory leak). Additionally
`handlers/editor.py` stores a single `panel_id`/`file_path` per user, and the download
handlers share `context.user_data` keys (`file_path`, `changes`) across concurrent flows.
*Recommendation:* bound these dicts, expire entries, keep per-task state in a task object.

### BUG-4: Database access is blocking on the event loop (Critical for throughput)
Every `_execute` opens a new SQLite connection synchronously (`with sqlite3.connect(...)`)
inside async handlers. Under load this blocks the single event loop for every query.
*Recommendation:* run DB calls in a thread pool and keep one connection per thread, or use
`aiosqlite`.

---

## 2. High findings

### BUG-5: Force-join check can lock everyone out when the bot is not a member (High)
`get_unjoined_channels` appends the channel to `not_joined` when `get_chat_member` raises
(bot not in channel / channel deleted). The user is then told to join forever.
*Recommendation:* log the failure, notify the admin, and fail open for that channel.

### BUG-6: `check_membership` and membership state bugs (High)
- `member.status in ['left', 'kicked']` is the only failure test: `restricted`, and a user
  who never joined (`left`) are covered, but `member.status` is compared to plain strings
  while PTB returns `ChatMemberStatus` enums in newer versions (`member.status` works as a
  string in 22.6, but this is brittle).
- `auto_check_join` only removes the lock message for one chat; if the user joins several
  locked channels, edits fail silently.

### BUG-7: Playlist buttons download a single track (High)
`handlers/soundcloud.py:121` handles both track and playlist callbacks identically; the
playlist panel's buttons (`scdl_dir_320/128`) download only the first entry.
*Recommendation:* implement playlist download with a cap, or remove the buttons.

### BUG-8: Concurrency / cancellation races (High)
- `IndeterminateProgress.stop()` cancels the asyncio task without awaiting it → the
  cancelled task's `CancelledError` can surface later ("Task exception was never retrieved").
- `TransferProgress._edit_message` is fired from worker threads via
  `asyncio.run_coroutine_threadsafe`, but the returned future is never awaited → unbounded
  pending coroutines during fast yt-dlp progress callbacks.
- `with_task_protection` releases the task only on `ConversationHandler.END` or error; a
  handler that returns `None` (the common path when a conversation stays open) leaves the
  task locked until the 1-hour eviction.

### BUG-9: `task_manager.check_spam` double-counts
`spam_middleware` (`utils/anti_spam.py`) and `TaskManager.check_spam` both implement
flood control with different limits and different stores. Two systems, two behaviors.
*Recommendation:* one rate limiter.

### BUG-10: Global callback handler swallows every unmatched button (High)
`bot.py:381 app.add_handler(CallbackQueryHandler(global_button_handler))` answers "session
expired" for *any* callback not matched earlier. Combined with `per_message=False`
conversations, valid buttons from another conversation can be eaten.
*Recommendation:* only handle a dedicated `stale:` namespace.

### BUG-11: `receive_channel` can pass `None` to the Telegram API (High)
If the forwarded message has no `forward_origin` and no text (e.g., a photo), `channel_id`
stays `None` and `get_chat_member(None, ...)` raises; the error is caught and shown, but the
user loses the panel state.

### BUG-12: Unbounded playlist/large-file downloads (High)
`fetch_info` without `extract_flat` expands playlists fully; no duration/size cap; the
download directory can fill the disk.
*Recommendation:* caps (`playlistend`, `max_filesize`) and per-user quotas.

### BUG-13: Upload of very large files through `ProgressBufferedReader` (High)
`ProgressBufferedReader` subclasses `io.BufferedReader` over an unbuffered file. PTB reads
chunks synchronously in the event loop while uploading (the upload itself is async HTTPX),
so progress updates use `run_coroutine_threadsafe` from the loop thread *and* the reader is
read by PTB's own async file handling. Mixing thread-safe scheduling from the loop thread
works but is fragile; `seek()` restart logic resets progress even on legitimate rewinds.
*Recommendation:* feed progress from PTB's upload request data instead of file-read side
effects.

### BUG-14: `finish_process` deletes the source panel and clears state even on failure (High)
`finally:` always cleans up and `context.user_data.clear()`; if the send fails the user
loses the edited file and must re-upload.
*Recommendation:* keep the file on a failed upload and offer a retry.

### BUG-15: `fast_finish_process` reports success incorrectly (High)
On any exception it posts a raw `{e}` to the user (`send_error`) which can leak internals.
It also uses `context.user_data.get('title')` which is never set for the uploaded-file flow.

### BUG-16: `admin_restart` executes `os.execl` inside a handler (High)
The process is replaced immediately, possibly mid-upload/mid-DB-write, corrupting WAL state
and killing other users' tasks.
*Recommendation:* graceful shutdown flag instead of `exec` inside a handler.

### BUG-17: Admin broadcast is blocking and unbounded (High)
`process_broadcast` loops over every user in the event loop with `sleep(0.05)`; a large user
base blocks all other updates for minutes and there is no rate-limit handling
(`RetryAfter`).
*Recommendation:* background job, `RetryAfter` handling, progress reporting, cancellation.

---

## 3. Medium findings

### ARCH-1: Four nearly identical platform handlers (Medium)
`youtube.py`, `instagram.py`, `spotify.py`, `tiktok.py`, `soundcloud.py` each reimplement:
fetch info → build keyboard → download → progress → `dir` upload → cleanup. ~700 lines of
duplication; a fix in one is missed in the others (and has been: playlist handling,
progress completion order, etc.).

### ARCH-2: `handlers/editor.py` is a 1,236-line god module (Medium)
It owns UI rendering, tag editing, conversion, cutting, channel management, inline queries,
cleanup, and fast mode. Untestable in practice.

### ARCH-3: No service/repository boundaries (Medium)
Handlers import `database.user_service` directly and call synchronous SQL inline; business
rules live in keyboard callbacks.

### ARCH-4: Three different download option sets (Medium)
`utils/download_manager.py`, `handlers/youtube.py`, `handlers/search.py` configure yt-dlp
differently (cookies only in one, timeouts differ, `no_warnings` differs).

### DB-1: No migrations (Medium)
Schema changes are handled with `try: ALTER TABLE ... except OperationalError: pass`
(`user_service.py:73-76`). There is no version table, no upgrade path, no backup.

### DB-2: Missing indexes (Medium)
`activity_log(user_id)`, `activity_log(created_at)`, `user_channels(user_id)`,
`user_presets(user_id)` have no indexes; admin queries scan.

### DB-3: `_execute` returns `cursor.rowcount` after `conn.commit()` (Medium)
`rowcount` is read after commit closes the cursor in some sqlite versions; it is also unused
by callers. Connection is opened per call (no pooling).

### DB-4: `get_user_report` crashes for unknown users (Medium)
`_execute(...)[0]` raises `TypeError` when `fetch` returns `None`; `get_advanced_global_stats`
has the same pattern.

### DB-5: Date handling (Medium)
`activity_log.created_at DATE DEFAULT CURRENT_DATE` and `DATE(join_date) = CURRENT_DATE`
depend on SQLite's default timezone (UTC), while the admin expects local-day statistics.

### DEAD-1: Dead modules and assets (Medium)
Four 0-byte modules; `handlers/default.png` is tracked but never used (`show_panel` looks for
`default.jpg`, which does not exist, then falls back to a remote Pinterest URL).

### DEAD-2: Unused dependency (Medium)
`SQLAlchemy==2.0.46` is in `requirements.txt` but never imported (verified by grep) →
removed or actually adopted (see ADR).

### DEP-1: Loosely pinned dependencies (Medium)
`yt-dlp>=2024.03.10` while the installed build is 2026.12.12; no lockfile; `langdetect`
1.0.9 is unmaintained-ish and pulls `six`.

### PERF-1: Repeated blocking `os.path`/mutagen calls in handlers (Medium)
`get_tags` is called on every panel render (mutagen parses the file each time); thumbnails
are written to disk and deleted on every render.

### PERF-2: `asyncio.sleep` used to pace UI updates (Medium)
Conversion and cut flows `await asyncio.sleep(1)`/`(2)` before deleting messages: sloppy but
harmless; the pattern hides that progress completion is not awaited properly.

### LOC-1: Hard-coded Persian strings in code (Medium)
Despite the localization system, `editor.py`, `settings.py`, `admin.py`, `bot.py` contain
dozens of literal Persian strings (e.g., "مدیریت کانال‌های مقصد", "خطا در پردازش صدا!"),
so English users still see Persian.

### LOC-2: Markdown injection (Medium)
User-controlled tag values and titles are interpolated into `parse_mode='Markdown'` messages
without escaping → `BadRequest: can't parse entities` breaks panels (and `escape_md` exists
only in `admin.py`).

### SEC-3: No URL validation before yt-dlp (Medium → High if exposed)
Any text matching the platform regex is passed to yt-dlp. yt-dlp supports many schemes and
local paths; the regexes anchor loosely (`youtube.com/...`). A crafted URL could reach
internal hosts or local files.
*Recommendation:* parse with `urllib.parse`, require `https?`, allowlist hostnames, reject
private/loopback IPs.

### SEC-4: No authorization model beyond one admin id (Medium)
`ADMIN_ID` is a single integer; there is no role system, no audit log of admin actions
(beyond activity), and admin callbacks rely on `query.from_user.id` checks repeated ad hoc.

### SEC-5: User files not isolated (Medium)
All downloads share one flat folder name-spaced only by random hex; no per-user directory
permissions.

---

## 4. Low findings

- **STYLE-1:** 15 `print()` calls instead of the logger; 29 bare `except:` (e.g.
  `editor.py:198, 212, 731, 867, 919`).
- **STYLE-2:** Mixed Persian/English identifiers and comments; inconsistent naming.
- **STYLE-3:** Unused imports (`random`, `InlineQueryResultCachedVoice` etc. in places,
  `delete_all_tags` imported but unused, `math` etc.).
- **STYLE-4:** No `pyproject.toml`, no formatter/linter/type-checker config, no pre-commit.
- **DOC-1:** No README, no docs, no `.env.example`, no CONTRIBUTING.
- **TEST-1:** Zero tests.
- **CI-1:** No GitHub Actions.
- **CFG-1:** `config.py` raises at import time on a missing token (good), but creates
  `downloads/` as a side effect of import (bad for tests), and has no validation of
  `ADMIN_ID`, URLs, or paths.
- **UI-1:** `default.jpg` is referenced but absent; a remote Pinterest URL is the fallback.
- **UI-2:** Spotify buttons say "Spotify" but download from YouTube.
- **UI-3:** Inconsistent Persian/English in menus and error messages.

---

## 5. Summary table

| Area | Critical | High | Medium | Low |
|---|---|---|---|---|
| Security | 2 | 0 | 3 | 2 |
| Data integrity | 2 | 1 | 2 | 0 |
| Concurrency | 1 | 3 | 2 | 0 |
| Correctness / bugs | 1 | 6 | 3 | 2 |
| Architecture | 0 | 0 | 4 | 0 |
| Database | 0 | 0 | 5 | 0 |
| Dependencies | 0 | 0 | 2 | 0 |
| Localization / UX | 0 | 0 | 2 | 3 |
| Testing / CI / docs | 0 | 0 | 0 | 5 |

## 6. Recommended order of work

1. Secrets and data-loss guards (SEC-1, SEC-2, BUG-2, BUG-1 with migration).
2. Unify the download pipeline (ARCH-1, ARCH-4) and fix playlist/concurrency bugs.
3. Database layer with migrations and indexes (DB-1..DB-5).
4. Input validation and SSRF protection (SEC-3).
5. Tests, lint, CI, documentation.

See `docs/ROADMAP.md` for the prioritized plan.
