"""Telegram delivery: sending files to the user and to target channels.

Central place for the upload flow so editor and platform handlers share it.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from telegram import Update
from telegram.error import TelegramError

from logging_setup import get_logger
from services.progress import ProgressReporter, UploadReader

logger = get_logger(__name__)


def _chat_id(value: str | int):
    """Channel ids are numeric (possibly negative); usernames stay strings."""
    text = str(value)
    return int(text) if text.lstrip("-").isdigit() else text


async def send_audio(
    bot,
    chat_id: int,
    file_path: Path,
    *,
    filename: str,
    reporter: ProgressReporter | None = None,
    caption: str | None = None,
    title: str | None = None,
    performer: str | None = None,
    thumbnail: bytes | None = None,
) -> object:
    """Upload an audio file, reporting progress through ``reporter``."""
    if reporter is not None:
        reporter.bind_loop(asyncio.get_running_loop())
        reader = UploadReader(str(file_path), reporter)
    else:
        reader = open(file_path, "rb")  # noqa: SIM115 - closed by PTB after upload
    try:
        return await bot.send_audio(
            chat_id=chat_id,
            audio=reader,
            filename=filename,
            caption=caption,
            title=title,
            performer=performer,
            thumbnail=thumbnail,
        )
    finally:
        if not reader.closed:
            reader.close()


async def send_voice(bot, chat_id: int, file_path: Path, *, caption: str | None = None) -> object:
    with open(file_path, "rb") as voice:
        return await bot.send_voice(chat_id=chat_id, voice=voice, caption=caption)


async def deliver_to_channels(
    bot,
    channels: list[str],
    file_path: Path,
    *,
    filename: str,
    caption: str | None,
    is_voice: bool = False,
) -> tuple[int, list[str]]:
    """Send the file to each channel; returns (success count, failed ids)."""
    sent, failed = 0, []
    for channel_id in channels:
        target = _chat_id(channel_id)
        try:
            if is_voice:
                await send_voice(bot, target, file_path, caption=caption)
            else:
                await send_audio(bot, target, file_path, filename=filename, caption=caption)
            sent += 1
        except (TelegramError, OSError) as exc:
            logger.warning("Delivery to channel %s failed: %s", channel_id, exc)
            failed.append(str(channel_id))
    return sent, failed


async def safe_delete(message) -> None:
    """Delete a message, ignoring every expected failure (already deleted, too old...)."""
    if message is None:
        return
    try:
        await message.delete()
    except TelegramError as exc:
        logger.debug("safe_delete ignored: %s", exc)
