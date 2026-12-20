# ADR-0001: Modular monolith with a layered core

- **Status:** Accepted
- **Date:** 2026-12-20

## Context

NavaTag is one Telegram bot process with a small user base and a broad feature set. The
current code mixes UI, business logic, SQL, subprocess calls and external HTTP in single
functions (`handlers/editor.py` alone is 1,236 lines).

## Options

1. **Microservices / broker-based workers** (separate downloader, media worker, bot).
2. **Modular monolith with layers** (`handlers → services → integrations/media/database`).
3. **Leave as is, fix bugs only.**

## Decision

Option 2.

## Rationale

- The workload is one process and SQLite; distributing it adds operational cost with no
  benefit. Option 1 is rejected as premature.
- Option 3 leaves the duplication and untestability that caused the current bugs.
- Layers give testability (services tested without Telegram) and a clear place for future
  workers if scale ever demands it, without rewriting handlers.

## Consequences

- Handlers become thin; more modules but each small.
- Some indirection for simple operations; mitigated by keeping DTOs plain dataclasses.
