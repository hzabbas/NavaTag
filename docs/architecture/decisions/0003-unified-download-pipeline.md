# ADR-0003: One download pipeline for all platforms

- **Status:** Accepted
- **Date:** 2026-12-20

## Context

YouTube, Instagram, TikTok, SoundCloud and Spotify handlers each reimplement extraction,
keyboard building, download, progress, direct upload and cleanup (~700 duplicated lines).
The copies have already drifted: only some use cookies, timeouts differ, playlist
callbacks are broken in SoundCloud, and progress completion is ordered differently.

## Decision

A single `DownloadService` with one yt-dlp option builder and one delivery path. Platform
modules contribute only: a host matcher, a preview text builder, and optional extractor
options. Playlist handling, progress, cancellation, quotas and cleanup live in one place.

## Rationale

- Fixes the same class of bug once instead of five times.
- Enables testing with a fake `Downloader`.
- Adding a platform becomes data + strings, as required by the architecture doc.

## Consequences

- Handlers shrink; platform modules become small adapters.
- Slightly more abstraction for the simplest case (a single track), accepted for consistency.
