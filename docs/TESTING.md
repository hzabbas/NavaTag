# Testing

## Running

```bash
pip install -e ".[dev]"
pytest                # whole suite
pytest tests/test_database.py -v
pytest -k migration   # by name
```

No Telegram credentials, network access or paid services are needed: Telegram,
yt-dlp and the bot objects are faked. Media tests use a real 1-second MP3
generated with FFmpeg and are skipped automatically if FFmpeg is missing.

## What is covered

| File | Area |
|---|---|
| `tests/test_database.py` | Migrations from the legacy schema (data preserved, backup, rollback on failure, idempotency), repositories, SQL-injection impossibility |
| `tests/test_url_guard.py` | SSRF protection: allowed platforms, `file:`/`javascript:`/`ftp:` schemes, loopback/link-local/reserved hosts, credential and lookalike-host tricks, control characters |
| `tests/test_tasks.py` | Rate limiter (escalation, mute, per-user isolation, window expiry), task registry (single task per user, stale eviction, semaphore), workspaces (isolation, traversal rejection, age-based cleanup) |
| `tests/test_media.py` | mutagen round-trips, Persian/Unicode values, cover embed/extract, unsupported and empty files, ffmpeg conversion and cutting |
| `tests/test_config.py` | Environment validation, admin id parsing, log redaction of bot tokens, fa/en key parity |

## Conventions

- Every bug fix gets a regression test.
- External calls are replaced by `AsyncMock`/fakes, never by real network calls.
- Tests must be deterministic: no `sleep`-based synchronisation, clocks are injected.
