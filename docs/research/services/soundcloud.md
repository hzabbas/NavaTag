# SoundCloud

- **Research date:** 2026-12-20
- **Status:** Integration path verified locally (yt-dlp).

## What it is used for in NavaTag

`handlers/soundcloud.py` extracts track or playlist metadata via yt-dlp and downloads audio.
Playlist support is advertised in the UI (`sc_pl_dir_320/128`), but the callback handler
treats everything as a single track (verified in code) → the playlist buttons download only
the first entry.

## Verified technical findings (local)

- yt-dlp 2026.12.12 ships SoundCloud extractors.
- `DownloadManager.fetch_info` is called without `extract_flat`, so playlists are expanded
  fully (slow and unbounded).

## Limitations and failure modes

- Client-id rotation and rate limits; some tracks are geo/region restricted.
- Playlists can contain hundreds of tracks → must be capped and processed sequentially.

## Security

- Allowlist `soundcloud.com`, `m.soundcloud.com`, `on.soundcloud.com`.

## Integration recommendation

Implement playlist handling through the shared download pipeline with a hard entry cap, or
remove the playlist buttons until they work. Do not leave a button that silently downloads
the wrong thing.
