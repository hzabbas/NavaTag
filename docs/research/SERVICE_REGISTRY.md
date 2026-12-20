# Service Registry

Central overview of every external service, platform and significant dependency NavaTag
relies on. Research documents live in `docs/research/services/`.

| Service / dependency | Purpose | Status in NavaTag | Doc | Required? |
|---|---|---|---|---|
| Telegram Bot API (via python-telegram-bot 22.6) | All bot I/O: updates, UI, file upload/download | Working, blocking calls on event loop | [telegram-bot-api.md](services/telegram-bot-api.md) | Mandatory (`BOT_TOKEN`) |
| Telegram Local Bot API server | Larger uploads, local file paths | Supported via `USE_LOCAL_API`/`LOCAL_API_URL` | [telegram-bot-api.md](services/telegram-bot-api.md) | Optional |
| yt-dlp (2026.12.12 verified) | Media extraction/download for all platforms | Three divergent option sets | [youtube-yt-dlp.md](services/youtube-yt-dlp.md) | Mandatory for downloads |
| YouTube | Media source + song search | Working | [youtube-yt-dlp.md](services/youtube-yt-dlp.md) | Optional platform |
| Instagram | Media source | Working when cookies allow | [instagram.md](services/instagram.md) | Optional platform |
| TikTok | Media source | Working | [tiktok.md](services/tiktok.md) | Optional platform |
| SoundCloud | Media source (track + playlist) | Track works; playlist buttons broken | [soundcloud.md](services/soundcloud.md) | Optional platform |
| Spotify | Metadata hint only (oEmbed) → YouTube download | Misleading UI, weak matching | [spotify.md](services/spotify.md) | Optional platform |
| FFmpeg (8.0.1 verified) | Conversion, cutting, voice encoding, yt-dlp post-processing | External binary requirement | [ffmpeg.md](services/ffmpeg.md) | Mandatory |
| mutagen (1.47.0) | ID3/Vorbis metadata read/write | Used throughout | (library, no service doc) | Mandatory |
| SQLite (stdlib sqlite3) | Persistence | Ad-hoc, no migrations, schema flaws | (see audit DB-*) | Mandatory |
| langdetect (1.0.9) | Lyrics language detection | Used by `pro_tools` | (library) | Optional feature |
| python-dotenv (1.2.1) | `.env` loading | Used by `config.py` | (library) | Mandatory |
| SQLAlchemy (2.0.46) | Listed in requirements | **Unused in code** | (see audit DEP-*) | Remove or adopt |

## Notes

- No paid service is used. Every integration is either free or self-hosted.
- Credentials are supplied through environment variables (`.env`), never in code.
- Web research could not be performed during this session; documents state what was
  verified locally versus what could not be re-verified online.
