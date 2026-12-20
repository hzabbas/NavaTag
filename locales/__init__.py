"""Localized messages.

``fa`` and ``en`` are complete dictionaries; adding a language means adding a
module with the same keys. Missing keys fall back to the default language and
then to the key itself, so a typo is visible instead of crashing.
"""

from __future__ import annotations

from locales import en, fa

LANGUAGES = {"fa": fa.MESSAGES, "en": en.MESSAGES}
DEFAULT_LANGUAGE = "fa"


def get_text(user_id: int | None, key: str, **kwargs) -> str:
    """Return the message for ``user_id``'s language, formatted with ``kwargs``."""
    from database.user_repository import get_user_language

    lang = get_user_language(user_id) if user_id is not None else DEFAULT_LANGUAGE
    template = LANGUAGES.get(lang, {}).get(key)
    if template is None:
        template = LANGUAGES[DEFAULT_LANGUAGE].get(key, key)
    if kwargs:
        try:
            return template.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return template
    return template
