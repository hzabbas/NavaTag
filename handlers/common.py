"""Shared conversation states and guarded callback helpers."""

from __future__ import annotations

from telegram import CallbackQuery, Chat, Message, Update, User
from telegram.error import BadRequest, TelegramError

from logging_setup import get_logger

logger = get_logger(__name__)

# Editor conversation
SELECT_ACTION, WAITING_INPUT, WAITING_COVER, WAITING_CHANNEL = range(4)
# Search
WAITING_SEARCH_QUERY = 4
# Admin
ADMIN_MENU, BROADCAST_REQUEST, WAITING_LOCK_CHANNEL, WAITING_USER_ID, WAITING_DIRECT_MESSAGE = range(5, 10)
# Settings
SETTINGS_MENU, WAITING_PRESET_VALUE, WAITING_SETTINGS_CHANNEL = range(10, 13)


# Narrowing helpers: PTB types every update field as Optional, but a handler
# registered for a specific update kind always receives it.
def user_of(update: Update) -> User:
    user = update.effective_user
    if user is None:
        raise RuntimeError("update has no effective_user")
    return user


def message_of(update: Update) -> Message:
    message = update.effective_message
    if message is None:
        raise RuntimeError("update has no effective_message")
    return message


def query_of(update: Update) -> CallbackQuery:
    query = update.callback_query
    if query is None:
        raise RuntimeError("update has no callback_query")
    return query


def chat_of(update: Update) -> Chat:
    chat = update.effective_chat
    if chat is None:
        raise RuntimeError("update has no effective_chat")
    return chat


def data_of(context) -> dict:
    data = context.user_data
    if data is None:
        raise RuntimeError("context has no user_data")
    return data


async def answer(query, text: str | None = None, *, alert: bool = False) -> None:
    """Answer a callback query, ignoring expiry (old buttons)."""
    try:
        await query.answer(text or "", show_alert=alert)
    except TelegramError as exc:
        logger.debug("Callback answer failed (expired query?): %s", exc)


async def safe_edit(message, **kwargs) -> bool:
    """Edit a message, falling back silently when Telegram rejects the edit."""
    try:
        await message.edit_text(**kwargs)
        return True
    except BadRequest as exc:
        logger.debug("Edit rejected: %s", exc)
        return False


def is_admin(update: Update, admin_ids: frozenset[int]) -> bool:
    user = update.effective_user
    return user is not None and user.id in admin_ids
