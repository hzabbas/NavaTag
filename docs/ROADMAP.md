# NavaTag Roadmap

Prioritized from `docs/audit/INITIAL_AUDIT.md`. Severity: **Critical** → **High** →
**Medium** → **Advanced**. Status is updated as work lands.

Legend: `[ ]` planned · `[~]` in progress · `[x]` done

## Critical (bugs, security, data integrity)

- [~] **C1** `.vscode/sftp.json` is gitignored and never entered git history; the password
      still needs rotation by the owner (only they can). (SEC-1)
- [x] **C2** Move `cookies.txt` handling behind `COOKIES_FILE` config; never log it. (SEC-2)
- [x] **C3** Replace the startup wipe of `downloads/` with per-task directories and
      age-based cleanup. (BUG-2)
- [x] **C4** Normalize `user_settings` into `(user_id, key, value)` with a verified migration
      that preserves language, fast mode and captions. (BUG-1)
- [x] **C5** Move all SQLite access off the event loop. (BUG-4)
- [x] **C6** Bound global dicts (`lock_msg_*`, `msg_*`) and per-task state. (BUG-3)

## High (architecture, reliability, performance)

- [x] **H1** One download pipeline: single yt-dlp option builder, shared download/upload/
      progress/cleanup code for all platforms. (ARCH-1, ARCH-4)
- [x] **H2** Split `handlers/editor.py` into focused modules (UI, tagging, tools, channels,
      inline). (ARCH-2)
- [x] **H3** Fix SoundCloud playlist buttons (download all, capped) or remove them. (BUG-7)
- [x] **H4** One rate limiter. (BUG-9, BUG-8)
- [x] **H5** Fail-open force-join when the bot cannot check a channel, with admin alert.
      (BUG-5, BUG-6)
- [x] **H6** Replace the catch-all callback handler with a namespaced stale-button handler.
      (BUG-10)
- [x] **H7** Keep the edited file on failed upload and offer retry. (BUG-14)
- [x] **H8** Graceful restart/shutdown instead of `os.execl` in a handler. (BUG-16)
- [x] **H9** Non-blocking, rate-limit-aware broadcast with progress and cancel. (BUG-17)
- [x] **H10** Caps on playlist length, duration and file size; per-user quotas. (BUG-12)

## Medium (major user-facing features and quality)

- [x] **M1** Database migrations with a version table, automatic backup before upgrade and
      integrity verification. (DB-1)
- [x] **M2 Indexes and query fixes. (DB-2, DB-3, DB-4, DB-5)
- [x] **M3** URL validation + SSRF protection for every user-supplied link. (SEC-3)
- [x] **M4** Central UI renderer with Markdown escaping. (LOC-2)
- [~] **M5** Finish localization: no hard-coded Persian strings. (LOC-1)
- [x] **M6** Structured logging (no prints, no bare excepts). (STYLE-1)
- [x] **M7** Test suite: unit, DB, handlers, media, download, security, concurrency.
- [x] **M8** Lint, type-check, CI, lockfile, `.env.example`, `.env` validation.
- [x] **M9** Documentation set (README, INSTALLATION, CONFIGURATION, ARCHITECTURE, ...).
- [x] **M10** Honest Spotify UI (label the YouTube match) and better matching by
      artist+title.

## Advanced (new integrations and sophisticated capabilities)

- [ ] **A1** Metadata enrichment providers (Deezer/iTunes public search, optional Spotify
      Web API with user credentials) with an explicit "never overwrite without policy" rule.
- [ ] **A2** Download queue with per-user concurrency limits and cancellation.
- [ ] **A3** Admin analytics dashboard (downloads by platform, errors, active tasks).
- [ ] **A4** Batch metadata editing and duplicate detection.
- [ ] **A5** Optional Docker deployment with healthcheck.
- [ ] **A6** Audio fingerprint identification (e.g. AcoustID) as an opt-in service.

## Deliberately not planned

- Microservices, message brokers or separate databases for this workload (unnecessary).
- DRM circumvention or private-content scraping (out of scope, not permitted).
- Paid infrastructure or subscriptions.
