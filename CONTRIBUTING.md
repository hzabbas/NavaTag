# Contributing

Thanks for wanting to help!

## Setup

```bash
git clone https://github.com/hzabbas/NavaTag.git && cd NavaTag
python -m venv .venv && source .venv/Scripts/activate   # or bin/activate
pip install -e ".[dev]"
cp .env.example .env   # fill BOT_TOKEN and ADMIN_ID
```

## Before opening a pull request

```bash
ruff check .
ruff format --check .   # or: ruff format .
mypy config.py logging_setup.py errors.py integrations services media database ui handlers locales bot.py
pytest
```

All four must pass; CI runs the same checks on Python 3.11–3.13.

## Guidelines

- Keep handlers thin: business logic goes in `services/`, external systems in
  `integrations/`, file/media work in `media/`, SQL in `database/`.
- Never block the event loop: wrap blocking calls with `asyncio.to_thread`.
- No bare `except:`. Handle expected errors; log unexpected ones.
- No new external service without a research note in `docs/research/services/`.
- Add a test for every bug you fix.
- Never commit secrets (`.env`, cookies, tokens, databases).
- Write commit messages in the imperative mood: `fix: ...`, `feat: ...`, `docs: ...`.

## Adding a platform

1. Add its domains to `PLATFORM_DOMAINS` in `integrations/url_guard.py`.
2. Add a `PlatformSpec` in `handlers/platform_flow.py` and a locale prefix.
3. Add the localized panel strings to `locales/fa.py` and `locales/en.py`.
4. Add the callback pattern in `bot.py` if the button names are new.
5. Write a research note and tests.
