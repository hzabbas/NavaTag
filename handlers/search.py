"""Song search over YouTube, reusing the download pipeline."""

from __future__ import annotations

import contextlib

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes, ConversationHandler

from handlers.common import (
    SELECT_ACTION,
    WAITING_SEARCH_QUERY,
    answer,
    chat_of,
    data_of,
    message_of,
    query_of,
    safe_edit,
    user_of,
)
from locales import get_text
from logging_setup import get_logger
from services.downloader import DownloadService
from ui.markdown import md

logger = get_logger(__name__)


def _search_service(context) -> DownloadService:
    return context.application.bot_data["downloads"]


async def ask_query(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = query_of(update)
    user_id = user_of(update).id
    await answer(query)
    with contextlib.suppress(Exception):  # best-effort
        await query.edit_message_text(
            get_text(user_id, "search_prompt"),
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton(get_text(user_id, "btn_cancel"), callback_data="cancel")]]
            ),
            parse_mode="Markdown",
        )
        return WAITING_SEARCH_QUERY


async def receive_query(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = user_of(update).id
    text = (message_of(update).text or "").strip()
    if not text:
        return WAITING_SEARCH_QUERY
    status = await message_of(update).reply_text(get_text(user_id, "search_searching"))
    try:
        results = await _search_service(context).search(text)
    except Exception as exc:
        logger.info("Search failed: %s", exc)
        await safe_edit(status, text=get_text(user_id, "search_error"))
        return ConversationHandler.END
    if not results:
        await safe_edit(status, text=get_text(user_id, "search_no_results"))
        return ConversationHandler.END

    store = data_of(context)
    store["search_results"] = results[:20]
    store["search_index"] = 0
    with contextlib.suppress(Exception):  # best-effort
        await status.delete()
        await _display(update, context)
        return SELECT_ACTION


async def navigate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = query_of(update)
    await answer(query)
    store = data_of(context)
    results = store.get("search_results") or []
    index = store.get("search_index", 0)
    if query.data == "search_prev":
        index = max(0, index - 1)
    elif query.data == "search_next":
        index = min(len(results) - 1, index + 1)
    store["search_index"] = index
    await _display(update, context)
    return SELECT_ACTION


async def _display(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = user_of(update).id
    store = data_of(context)
    results = store.get("search_results") or []
    index = store.get("search_index", 0)
    if not results:
        return
    entry = results[index]
    url = entry.get("webpage_url") or entry.get("url") or f"https://www.youtube.com/watch?v={entry.get('id')}"
    duration = int(entry.get("duration") or 0)
    caption = get_text(user_id, "search_panel").format(
        current=index + 1,
        total=len(results),
        title=md(entry.get("title") or "Unknown"),
        channel=md(entry.get("uploader") or entry.get("channel") or "Unknown"),
        duration=f"{duration // 60}:{duration % 60:02d}",
        views=int(entry.get("view_count") or 0),
    )
    nav = []
    if index > 0:
        nav.append(InlineKeyboardButton(get_text(user_id, "btn_prev"), callback_data="search_prev"))
    if index < len(results) - 1:
        nav.append(InlineKeyboardButton(get_text(user_id, "btn_next"), callback_data="search_next"))
    rows = [nav] if nav else []
    rows += [
        [
            InlineKeyboardButton(get_text(user_id, "yt_edit_320"), callback_data="ytdl_edit_320"),
            InlineKeyboardButton(get_text(user_id, "yt_edit_128"), callback_data="ytdl_edit_128"),
        ],
        [
            InlineKeyboardButton(get_text(user_id, "yt_dir_320"), callback_data="ytdl_dir_320"),
            InlineKeyboardButton(get_text(user_id, "yt_dir_128"), callback_data="ytdl_dir_128"),
        ],
        [InlineKeyboardButton(get_text(user_id, "btn_cancel"), callback_data="cancel")],
    ]
    markup = InlineKeyboardMarkup(rows)

    # Reuse the platform flow: it reads the preview from user_data.
    from services.downloader import MediaPreview

    store["preview_youtube"] = MediaPreview(
        platform="youtube",
        url=url,
        title=entry.get("title") or "Unknown",
        uploader=entry.get("uploader") or entry.get("channel") or "Unknown",
        duration=duration,
        view_count=int(entry.get("view_count") or 0),
        thumbnail=entry.get("thumbnail"),
    )
    store["platform"] = "youtube"

    query = update.callback_query
    thumb = entry.get("thumbnail")
    try:
        if query:
            try:
                if query.message is not None and hasattr(query.message, "delete"):
                    await query.message.delete()
            except Exception:  # noqa: S110 - the message may already be gone
                pass
        chat_id = chat_of(update).id
        if thumb and query is not None:
            await context.bot.send_photo(
                chat_id, photo=thumb, caption=caption, reply_markup=markup, parse_mode="Markdown"
            )
        elif query is not None:
            await context.bot.send_message(chat_id, caption, reply_markup=markup, parse_mode="Markdown")
        elif thumb:
            await message_of(update).reply_photo(
                photo=thumb, caption=caption, reply_markup=markup, parse_mode="Markdown"
            )
        else:
            await message_of(update).reply_text(caption, reply_markup=markup, parse_mode="Markdown")
    except Exception:  # thumbnail failure must not break navigation
        await context.bot.send_message(chat_of(update).id, caption, reply_markup=markup, parse_mode="Markdown")
