"""Inline mode: re-share an already uploaded file by its Telegram file id.

Query format: ``audio:<file_id>``, ``voice:<file_id>`` or a bare ``<file_id>``.
Only file ids belonging to the querying user's own files are useful; Telegram
enforces ownership of cached file ids itself.
"""

from __future__ import annotations

from telegram import (
    InlineQueryResult,
    InlineQueryResultCachedAudio,
    InlineQueryResultCachedDocument,
    InlineQueryResultCachedVoice,
    Update,
)
from telegram.ext import ContextTypes

from logging_setup import get_logger

logger = get_logger(__name__)


async def inline_query(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    inline = update.inline_query
    if inline is None:
        return
    text = (inline.query or "").strip()
    if not text:
        await inline.answer([], cache_time=1)
        return

    kind, _, file_id = text.partition(":")
    if not file_id:
        kind, file_id = "document", text
    result_id = file_id[-12:]

    results: list[InlineQueryResult] = []
    if kind == "voice":
        results.append(InlineQueryResultCachedVoice(id=result_id, voice_file_id=file_id, title="Voice"))
    elif kind == "audio":
        results.append(
            InlineQueryResultCachedAudio(id=result_id, audio_file_id=file_id, caption="🔥 Edited by @NavaTagbot")
        )
    else:
        results.append(InlineQueryResultCachedDocument(id=result_id, title="File", document_file_id=file_id))

    try:
        await inline.answer(results, cache_time=1)
    except Exception as exc:
        logger.debug("Inline answer failed (%s), falling back to document", exc)
        try:
            await inline.answer(
                [InlineQueryResultCachedDocument(id=result_id, title="File", document_file_id=file_id)],
                cache_time=1,
            )
        except Exception as exc2:
            logger.warning("Inline query failed: %s", exc2)
