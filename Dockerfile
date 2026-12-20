# NavaTag container image.
# ffmpeg/ffprobe are installed because media processing requires them.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml ./
COPY config.py logging_setup.py errors.py bot.py ./
COPY database integrations services media handlers ui locales ./

RUN pip install --upgrade pip && pip install .

# Persist the database and temporary downloads outside the container.
VOLUME ["/app/data"]
ENV DATABASE_PATH=/app/data/bot_database.db \
    DOWNLOAD_PATH=/app/data/downloads

HEALTHCHECK --interval=60s --timeout=10s --start-period=20s \
    CMD python -c "import sqlite3,os; p=os.environ['DATABASE_PATH']; c=sqlite3.connect(p); c.execute('SELECT 1'); c.close()" || exit 1

CMD ["python", "bot.py"]
