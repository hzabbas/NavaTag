# Spotify

- **Research date:** 2026-12-20
- **Status:** Current implementation read and verified in code; official API not re-verifiable online this session.

## What NavaTag actually does (verified in code)

`handlers/spotify.py`:

1. Calls `https://open.spotify.com/oembed?url=<spotify_url>` with `urllib` to get
   `title`, `thumbnail_url`.
2. Strips `" - song and lyrics by"` from the title.
3. Downloads `ytsearch1:<title> audio` through yt-dlp.

So NavaTag does **not** use the Spotify API and never downloads audio from Spotify. It uses
Spotify only as a search hint, and the audio comes from YouTube. The UI presents this as
"Spotify", which is misleading.

## Why this matters

- No Spotify client secret / OAuth is needed, so there is no new paid service.
- Matching by title alone can pick the wrong track (wrong artist, live version, cover).
- Spotify's oEmbed endpoint is public but rate-limited and can change.

## Limitations and legal notes

- Spotify audio cannot be downloaded from Spotify's service; only metadata is available.
- Resolving metadata through the official Spotify Web API (client credentials) would give
  artist/album/duration/ISRC and allow much better matching, but requires a free developer
  app with `SPOTIFY_CLIENT_ID`/`SPOTIFY_CLIENT_SECRET`.
- Copyright: the downloaded audio is the YouTube copy; the user is responsible for rights.

## Integration recommendation

Keep the oEmbed→YouTube approach as the zero-credential default (it works today), but:
- Improve matching: include the artist in the search query, not just the title.
- Rename the UI honestly ("Search source: YouTube") or clearly label the match.
- Optionally support the Spotify Web API when credentials are configured (future work,
  documented in the roadmap, not required).

## Alternatives

| Option | Verdict |
|---|---|
| Spotify Web API metadata + YouTube match | Better metadata, needs free credentials → optional enhancement |
| Deezer/iTunes public search APIs | No auth needed for search; useful fallback for matching → consider in roadmap |
| Direct Spotify audio | Not available; rejecting |
