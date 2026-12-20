# ADR-0002: Keep SQLite, add a real migration system

- **Status:** Accepted
- **Date:** 2026-12-20

## Context

The bot stores users, channels, presets, bans and activity in a single SQLite file
(`bot_database.db`). The schema is created with `CREATE TABLE IF NOT EXISTS` and changed by
swallowing `ALTER TABLE` errors. `user_settings` mixes column-based and key/value data.

## Options

1. Keep SQLite with a versioned migration system.
2. Move to PostgreSQL.
3. Adopt SQLAlchemy ORM.

## Decision

Option 1. Use the stdlib `sqlite3` module with a hand-written migration runner.

## Rationale

- One process, one writer, small data: SQLite is the correct fit and requires no server.
- PostgreSQL would add infrastructure for no measurable gain (Option 2 rejected).
- SQLAlchemy is currently an unused dependency; the queries are simple and a repository
  layer already provides abstraction, so an ORM adds indirection without benefit
  (Option 3 rejected for now; see ADR-0006).

## Consequences

- Every schema change is a numbered migration with a backup and integrity check.
- Existing installations upgrade automatically from schema version 0.
