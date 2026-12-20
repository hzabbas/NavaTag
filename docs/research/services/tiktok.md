# TikTok

- **Research date:** 2026-12-20
- **Status:** Integration path verified locally (yt-dlp).

## What it is used for in NavaTag

`handlers/tiktok.py` extracts metadata from a TikTok URL via yt-dlp, then downloads audio.

## Verified technical findings (local)

- yt-dlp 2026.12.12 ships TikTok extractors.
- The handler is nearly a duplicate of the Instagram/Spotify/SoundCloud handlers.

## Limitations and failure modes

- Region blocks, captchas, and frequent extractor breakage.
- Short links (`vm.tiktok.com`) redirect → must be followed by the extractor, not by us.
- Music rights: TikTok audio may be licensed music; the user is responsible for use.

## Security

- Allowlist `tiktok.com` hosts only before extraction (SSRF guard).
- No DRM circumvention, no private-account scraping.

## Integration recommendation

Same adapter as every other platform. Keep the platform-specific code to a thin "extract
and describe" function; the download/upload/progress flow must be shared.
