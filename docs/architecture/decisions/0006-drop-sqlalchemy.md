# ADR-0006: Drop SQLAlchemy; keep parameterized SQL in repositories

- **Status:** Accepted
- **Date:** 2026-12-20

## Context

`requirements.txt` lists `SQLAlchemy==2.0.46`, but a repository-wide search finds no import
of it. Persistence is raw `sqlite3` with parameterized queries.

## Decision

Remove SQLAlchemy from the dependencies. Keep `sqlite3` behind repository functions.

## Rationale

- An unused dependency is supply-chain surface and install weight for zero benefit.
- If an ORM is ever needed, the repository boundary makes the swap local.

## Consequences

- `requirements.txt` loses one entry.
- Future contributors should not expect an ORM.
