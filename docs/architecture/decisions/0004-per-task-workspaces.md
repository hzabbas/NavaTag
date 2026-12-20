# ADR-0004: Per-task directories instead of wiping downloads/

- **Status:** Accepted
- **Date:** 2026-12-20

## Context

`bot.py` deletes everything in `downloads/` at startup. If two instances run, or an upload
is in progress in another process, files are destroyed. The cleanup also hides errors.

## Decision

Each task gets `downloads/<task_id>/` created atomically; cleanup deletes only that
directory in a `finally`. A maintenance job removes directories older than a TTL
(`TEMP_FILE_TTL_HOURS`, default 6). Startup cleanup is removed.

## Rationale

- No cross-task interference, no data loss on restart.
- Age-based cleanup bounds disk usage.
- Directory isolation is also a security boundary (a user's files cannot collide with
  another user's).

## Consequences

- Slightly more paths to manage; handled by the `TaskWorkspace` helper.
