# Deployment

## Option A: systemd (recommended for a VPS)

```ini
# /etc/systemd/system/navatag.service
[Unit]
Description=NavaTag Telegram bot
After=network-online.target

[Service]
WorkingDirectory=/opt/NavaTag
EnvironmentFile=/opt/NavaTag/.env
ExecStart=/opt/NavaTag/.venv/bin/python bot.py
Restart=on-failure
RestartSec=5
User=navatag

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now navatag
journalctl -u navatag -f
```

## Option B: Docker

```bash
docker build -t navatag .
docker run -d --name navatag --env-file .env \
  -v "$PWD/data:/app/data" --restart unless-stopped navatag
docker logs -f navatag
```

The image includes FFmpeg. The database and downloads live in the mounted
`data/` volume, so containers can be recreated without losing data.

## Local Bot API server (optional, large uploads)

Run [`telegram-bot-api`](https://github.com/tdlib/telegram-bot-api) on the same
machine and set `USE_LOCAL_API=true` and `LOCAL_API_URL=http://127.0.0.1:8081`.
Without it the bot uses the public API, which limits upload size.

## Operational notes

- One instance per bot token: two pollers cause `Conflict` errors.
- Back up `bot_database.db` regularly (the admin panel has a backup button).
- Temporary files are cleaned on startup for old workspaces and after every task;
  set `TEMP_FILE_TTL_HOURS` to bound disk usage.
- Rotate `BOT_TOKEN` and server credentials if a machine is compromised.
