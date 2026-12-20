# Instagram

- **Research date:** 2026-12-20
- **Status:** Integration path verified locally (yt-dlp); platform policy not re-verifiable online this session.

## What it is used for in NavaTag

`handlers/instagram.py` sends an Instagram post/reel URL to yt-dlp, previews the metadata,
and downloads the audio.

## Verified technical findings (local)

- yt-dlp 2026.12.12 ships Instagram extractors, so extraction is routed through yt-dlp.
- The handler requires a `cookies.txt` when posts are login-gated.

## Authentication

- Public posts: sometimes works anonymously.
- Private/login-required posts: require a logged-in cookie file. That cookie file is
  sensitive user data and must never be committed.

## Limitations, failure modes, legal notes

- Instagram frequently rate-limits or blocks anonymous/bot traffic → HTTP 429/401/403.
- Logged-out preview pages expire quickly.
- Downloading must respect Instagram's Terms and copyright. NavaTag should only support
  downloading content a user is entitled to access, and must not bypass private content.
- Never implement DRM circumvention or scraping of private accounts.

## Integration recommendation

Keep the yt-dlp adapter, surface a clear error when cookies are missing/expired, and
validate that the host is `instagram.com` / `instagr.am` before extraction (SSRF guard).
