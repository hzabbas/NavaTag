"""Markdown-safe text helpers for Telegram ``parse_mode='Markdown'`` messages.

Telegram's legacy Markdown treats ``* _ ` [`` as entities. Any user-controlled
value (titles, tags, filenames, channel names) must pass through ``md`` before
being interpolated, otherwise Telegram answers with
``BadRequest: can't parse entities`` and the panel disappears.
"""

from __future__ import annotations

_SPECIAL = ("\\", "_", "*", "`", "[")


def md(value: object) -> str:
    """Escape a value for Telegram legacy Markdown."""
    if value is None:
        return ""
    text = str(value)
    for char in _SPECIAL:
        text = text.replace(char, "\\" + char)
    return text


def truncate(value: str, limit: int = 40) -> str:
    value = str(value or "")
    return value if len(value) <= limit else value[: limit - 1] + "…"
