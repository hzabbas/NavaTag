# YouTube / Spotify-search & yt-dlp

- **Research date:** 2026-12-20
- **Status:** Version and capability verified locally against the installed package.

## What it is

`yt-dlp` is the actively maintained fork of youtube-dl and the extraction engine behind
every downloader in NavaTag (YouTube, Instagram, TikTok, SoundCloud, and the
Spotify→YouTube search fallback).

## Why NavaTag needs it

- Resolve media metadata (`extract_info(..., download=False)`) for preview panels.
- Download the best audio stream and post-process it to MP3.
- Perform `ytsearchN:query` searches for the song-search feature and Spotify matching.

## Verified technical findings (local, 2026-12-20)

- Installed version: **2026.12.12**.
- **1756** extractor classes are registered in the installed build.
- `requirements.txt` pins `yt-dlp>=2024.03.10` (an old floor; the installed build is far newer).
- Extractors break regularly when platforms change. A pinned old version is a liability;
  yt-dlp must be kept current.

## Current usage in NavaTag (observations)

- `utils/download_manager.py` hard-codes `cookiefile: 'cookies.txt'` and a desktop Chrome
  User-Agent.
- Three separate download option sets exist: `utils/download_manager.py`,
  `handlers/youtube.py:_download_yt`, and `handlers/search.py:_perform_yt_search`.
  They have drifted (e.g., only some set `no_warnings`, `socket_timeout` differs).
- `handlers/spotify.py` does not call Spotify at all: it reads Spotify's public oEmbed
  endpoint and then downloads `ytsearch1:<title> audio`. The UI says "Spotify" but the
  audio is a YouTube match.

## Limitations and failure modes

- Expired/private/geo-blocked media → `DownloadError`/`ExtractorError`.
- Rate limits, HTTP 403 from YouTube, and bot checks → cookie file or PO-token related.
- Playlists can be enormous (unbounded work) → must cap entries.
- `ffmpeg` and `ffprobe` must be on PATH for post-processing.
- Thumbnail embedding needs `writethumbnail` + a valid image.

## Security considerations

- **SSRF:** yt-dlp accepts generic URLs; `file:`, `pipe:` and local paths must be blocked
  before extraction. Only allow http(s) with a hostname on a platform allowlist.
- Cookie file must never be committed or logged.

## Integration recommendation for NavaTag

1. One `Downloader` adapter with a single option builder (timeouts, retries, cookie path
   from config, progress hook, playlist cap).
2. Keep yt-dlp as an optional runtime dependency kept up to date; do not vendor it.
3. Treat every extraction as untrusted: sanitize titles, cap durations, validate output.

## Alternatives considered

| Option | Verdict |
|---|---|
| youtube-dl | Unmaintained, slower updates → rejected |
| Platform-specific official APIs | YouTube Data API cannot download audio; Instagram/TikTok/Spotify APIs need accounts/approvals → not viable for audio extraction |
| Custom scrapers | Fragile, high maintenance → rejected |

yt-dlp wins on coverage, maintenance, and community speed. NavaTag should wrap it, not
duplicate it.
