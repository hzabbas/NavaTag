# Installation

## 1. Requirements

| Requirement | Version | Notes |
|---|---|---|
| Python | 3.11+ | 3.12/3.13/3.14 also work |
| FFmpeg + ffprobe | any recent build | must be on `PATH` (`ffmpeg -version`) |
| Telegram bot token | – | from [@BotFather](https://t.me/BotFather) |
| Disk space | a few GB | temporary audio files |

Installing FFmpeg:

- Windows: `winget install Gyan.FFmpeg` or download from <https://ffmpeg.org/download.html>
- Debian/Ubuntu: `sudo apt install ffmpeg`
- macOS: `brew install ffmpeg`

## 2. Get the code

```bash
git clone https://github.com/hzabbas/NavaTag.git
cd NavaTag
```

## 3. Virtual environment

```bash
python -m venv .venv
# Windows (PowerShell/Git Bash)
source .venv/Scripts/activate
# Linux/macOS
source .venv/bin/activate
```

## 4. Install dependencies

```bash
pip install -e .
# or, for development tools (pytest, ruff, mypy):
pip install -e ".[dev]"
```

## 5. Configure

```bash
cp .env.example .env
```

Then edit `.env` and set at least `BOT_TOKEN` and `ADMIN_ID`. Every option is
described in [CONFIGURATION.md](CONFIGURATION.md).

## 6. Run

```bash
python bot.py
```

On first start the bot creates `bot_database.db` and applies all migrations.

## 7. Upgrading an existing installation

Nothing manual is needed: start the new version with the same
`DATABASE_PATH`. The migration runner backs up the database, upgrades it and
verifies its integrity. If a migration fails, the database is left untouched and
the error is printed with the backup location.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `BOT_TOKEN is not set` | `.env` missing or not in the working directory |
| `ffmpeg/ffprobe not found` | install FFmpeg and make sure it is on `PATH` |
| Downloads fail for Instagram | the post needs a `COOKIES_FILE` with a logged-in session |
| `Conflict: terminated by other getUpdates` | two bot instances poll the same token |
| Panels show "bot restarted" | the conversation timed out (1 hour) – send the file again |
