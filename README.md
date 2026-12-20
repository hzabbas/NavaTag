<div align="right">فارسی در پایین</div>

# NavaTag

A Telegram bot for downloading audio from social platforms and editing music
metadata: YouTube, Instagram, TikTok, SoundCloud and Spotify (metadata only),
plus a full ID3 editor with conversion, cutting, cover art and channel delivery.

[![CI](https://github.com/hzabbas/NavaTag/actions/workflows/ci.yml/badge.svg)](https://github.com/hzabbas/NavaTag/actions/workflows/ci.yml)

## Features

- **Download** best-quality audio from supported links and send it directly or
  open it in the editor.
- **Edit metadata** (title, artist, album, genre, year, track, comment, lyrics,
  cover art) for MP3/FLAC/OGG.
- **Pro tools**: format conversion (MP3/FLAC/WAV/OGG), audio cutting, tag
  cleaning with locks, standard renaming, voice conversion, language detection.
- **Delivery**: forward finished files to your own channels, with custom captions.
- **Presets**: fixed tags, fixed cover and a caption applied automatically.
- **Admin panel**: stats, user management, force-join channels, broadcast, backup.
- **Bilingual UI**: Persian and English.
- **Safety**: URL allowlisting/SSRF protection, per-user rate limiting,
  per-task workspaces, migration-backed database upgrades.

## Requirements

- Python 3.11+
- FFmpeg and ffprobe on `PATH`
- A Telegram bot token from [@BotFather](https://t.me/BotFather)

## Quick start

```bash
git clone https://github.com/hzabbas/NavaTag.git
cd NavaTag
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -e .
cp .env.example .env      # then edit .env
python bot.py
```

See [docs/INSTALLATION.md](docs/INSTALLATION.md) for details and
[docs/CONFIGURATION.md](docs/CONFIGURATION.md) for every setting.

## Project layout

```
bot.py             entry point / composition root
config.py          validated environment configuration
database/          schema, migrations, repositories
handlers/          Telegram conversation handlers
integrations/      yt-dlp adapter, URL guard
media/             ffmpeg and mutagen operations
services/          download pipeline, tasks, progress, delivery, workspaces
locales/           Persian and English messages
ui/                keyboards and Markdown helpers
tests/             automated test suite
docs/              audit, research, architecture and guides
```

## Documentation

- [Installation](docs/INSTALLATION.md) · [Configuration](docs/CONFIGURATION.md)
- [Architecture](docs/architecture/ARCHITECTURE.md) · [Roadmap](docs/ROADMAP.md)
- [Testing](docs/TESTING.md) · [Deployment](docs/DEPLOYMENT.md) · [Security](SECURITY.md)
- [Audit](docs/audit/INITIAL_AUDIT.md) · [Service research](docs/research/SERVICE_REGISTRY.md)

## Development

```bash
pip install -e ".[dev]"
ruff check . && ruff format --check .
mypy config.py logging_setup.py errors.py integrations services media database ui handlers locales bot.py
pytest
```

## Copyright

NavaTag only processes content the user is allowed to access. Downloading
copyrighted media may violate platform terms or local law; you are responsible
for how you use it. No DRM circumvention is implemented or supported.

---

# نواتگ (فارسی)

ربات تلگرامی برای دانلود صدا از شبکه‌های اجتماعی و ویرایش متادیتای آهنگ.
امکانات: دانلود از یوتیوب، اینستاگرام، تیک‌تاک، ساندکلاد و اسپاتیفای (فقط متادیتا)،
ویرایش کامل تگ‌ها و کاور، تبدیل فرمت، برش، پاکسازی، ارسال به کانال و پنل مدیریت.

نصب: پایتون ۳٫۱۱ یا بالاتر، FFmpeg، و توکن ربات از BotFather.
راهنما: [docs/INSTALLATION.md](docs/INSTALLATION.md) و [docs/CONFIGURATION.md](docs/CONFIGURATION.md)
