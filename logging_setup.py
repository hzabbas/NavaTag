"""Structured logging setup.

Uses the standard library only: one console formatter with a ``[logger]`` tag so
log lines are greppable, and a redaction filter that removes secrets (bot token,
cookies, passwords) from every record before it is emitted.
"""

from __future__ import annotations

import logging
import re
import sys

_TOKEN_RE = re.compile(r"\d{6,12}:[A-Za-z0-9_-]{30,}")
_SECRET_PATTERNS = (
    re.compile(r"(?i)(bot_token|token|password|passwd|secret|api_hash|api_key)\s*[=:]\s*['\"]?([^\s'\"&,;]+)"),
    re.compile(r"(?i)(https?://[^/\s]+/file/bot)[^/\s]+"),
)


class RedactionFilter(logging.Filter):
    """Removes secret-looking substrings from log messages and args."""

    def _redact(self, text: str) -> str:
        # A bot token has the form <digits>:<secret>, wherever it appears
        # (including inside API URLs such as /bot<token>/getMe).
        text = _TOKEN_RE.sub("<redacted-token>", text)
        for pattern in _SECRET_PATTERNS:
            text = pattern.sub(r"\1=<redacted>", text)
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        redacted = self._redact(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def setup_logging(level: str = "INFO") -> None:
    """Configure root logging once."""
    root = logging.getLogger()
    if getattr(root, "_navatag_configured", False):
        root.setLevel(level)
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    handler.addFilter(RedactionFilter())
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)

    # httpx logs full request URLs (which contain the bot token) at INFO.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    root._navatag_configured = True  # type: ignore[attr-defined]


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
