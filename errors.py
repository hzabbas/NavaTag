"""Domain errors.

One hierarchy so handlers can distinguish expected failures (show a friendly
message) from unexpected ones (log with a correlation id, show a generic
message).
"""

from __future__ import annotations


class NavaTagError(Exception):
    """Base class for all expected application errors."""

    user_message_key: str = "generic_error"

    def __init__(self, message: str = "", *, detail: str | None = None) -> None:
        super().__init__(message or self.__class__.__name__)
        self.detail = detail


class ConfigError(NavaTagError):
    """Invalid or missing configuration."""


class DownloadError(NavaTagError):
    """The external platform could not be reached or extraction failed."""


class MediaError(NavaTagError):
    """Audio processing (ffmpeg, tagging, probing) failed."""


class UrlRejected(NavaTagError):
    """A user-supplied URL is not an allowed platform URL."""


class QuotaExceeded(NavaTagError):
    """A per-user or global limit was reached."""


class TaskAlreadyActive(QuotaExceeded):
    """The user already has a running task."""


class UserBanned(NavaTagError):
    """The user is banned."""
