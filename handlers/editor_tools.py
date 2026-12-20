"""Pro tools for the editor: convert, cut, clean, lock tags, rename, voice, channels."""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from database.user_repository import delete_channel, get_user_channels, toggle_channel_selection
from errors import MediaError
from handlers.common import SELECT_ACTION, WAITING_CHANNEL, WAITING_INPUT, answer, query_of
from locales import get_text
from logging_setup import get_logger
from media import audio
from media import tags as tagger
from services.progress import ProgressReporter
from services.tasks import TaskRegistry
from ui.markdown import md

logger = get_logger(__name__)

CONVERT_TARGETS = {
    "convert_mp3_128": ("mp3", "128k"),
    "convert_mp3_320": ("mp3", "320k"),
    "convert_flac": ("flac", "320k"),
    "convert_wav": ("wav", "320k"),
    "convert_ogg": ("ogg", "64k"),
}


async def handle_tool(update: Update, context: ContextTypes.DEFAULT_TYPE, session, registry: TaskRegistry):
    query = query_of(update)
    data = query.data or ""
    user_id = session.user_id

    if data == "menu_convert":
        rows = [
            [
                InlineKeyboardButton("MP3 128", callback_data="convert_mp3_128"),
                InlineKeyboardButton("MP3 320", callback_data="convert_mp3_320"),
            ],
            [
                InlineKeyboardButton("FLAC", callback_data="convert_flac"),
                InlineKeyboardButton("WAV", callback_data="convert_wav"),
            ],
            [InlineKeyboardButton("OGG", callback_data="convert_ogg")],
            [InlineKeyboardButton(get_text(user_id, "btn_back"), callback_data="goto_advanced")],
        ]
        await _edit_caption(context, session, "🔄 **Format**", rows)
        return SELECT_ACTION

    if data in CONVERT_TARGETS:
        fmt, bitrate = CONVERT_TARGETS[data]
        status = await context.bot.send_message(session.chat_id, "🚀 Initiating...")
        reporter = ProgressReporter(context.bot, session.chat_id, status.message_id)
        reporter.state.operation = "Converting"
        reporter.state.source = "FFmpeg"
        reporter.bind_loop(asyncio.get_running_loop())
        try:
            new_path = await asyncio.to_thread(audio.convert_audio, session.audio_path, fmt, bitrate)
            old = session.audio_path
            session.audio_path = new_path
            session.filename = Path(session.filename).with_suffix(new_path.suffix).name
            if old != new_path:
                old.unlink(missing_ok=True)
            await reporter.complete()
        except MediaError as exc:
            logger.warning("Conversion failed: %s", exc.detail or exc)
            await reporter.cancel()
            await answer(query, get_text(user_id, "convert_error"), alert=True)
        finally:
            with contextlib.suppress(Exception):  # the status message may already be gone
                await status.delete()
        await _show_advanced(update, context)
        return SELECT_ACTION

    if data == "convert_to_voice":
        status = await context.bot.send_message(session.chat_id, "🚀 Initiating...")
        reporter = ProgressReporter(context.bot, session.chat_id, status.message_id)
        reporter.state.operation = "Encoding voice"
        reporter.bind_loop(asyncio.get_running_loop())
        try:
            voice_path = await asyncio.to_thread(audio.convert_audio, session.audio_path, "ogg", "64k")
            session.audio_path.unlink(missing_ok=True)
            session.audio_path = voice_path
            session.filename = Path(session.filename).with_suffix(".ogg").name
            session.is_voice = True
            await reporter.complete()
            voice = await asyncio.to_thread(open, voice_path, "rb")
            try:
                await context.bot.send_voice(session.chat_id, voice=voice, caption=get_text(user_id, "voice_done"))
            finally:
                voice.close()
        except MediaError as exc:
            logger.warning("Voice conversion failed: %s", exc.detail or exc)
            await reporter.cancel()
            await answer(query, get_text(user_id, "convert_error"), alert=True)
        finally:
            with contextlib.suppress(Exception):  # the status message may already be gone
                await status.delete()
        await _show_advanced(update, context)
        return SELECT_ACTION

    if data == "start_cut":
        session.current_tag = "cut_audio"
        await context.bot.send_message(
            session.chat_id,
            get_text(user_id, "cutter_prompt"),
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton(get_text(user_id, "btn_back"), callback_data="goto_advanced")]]
            ),
        )
        return WAITING_INPUT

    if data == "pro_clean":
        try:
            await asyncio.to_thread(_smart_clean, session)
            await answer(query, get_text(user_id, "file_cleaned"), alert=True)
        except MediaError as exc:
            logger.warning("Clean failed: %s", exc.detail or exc)
            await answer(query, get_text(user_id, "clean_error"), alert=True)
        session.changes.clear()
        from handlers.editor import show_panel

        await show_panel(update, context)
        return SELECT_ACTION

    if data == "menu_lock":
        await _show_lock_menu(context, session)
        return SELECT_ACTION
    if data.startswith("toggle_lock_"):
        tag = data.removeprefix("toggle_lock_")
        session.locked.symmetric_difference_update({tag})
        await _show_lock_menu(context, session)
        return SELECT_ACTION

    if data == "auto_rename":
        tags = await asyncio.to_thread(tagger.read_tags, session.audio_path)
        session.filename = _standard_name(tags)
        await answer(query, get_text(user_id, "new_name").format(name=md(session.filename)), alert=True)
        await _show_advanced(update, context)
        return SELECT_ACTION

    if data == "detect_lang":
        tags = await asyncio.to_thread(tagger.read_tags, session.audio_path)
        lang = await asyncio.to_thread(_detect_language, tags.lyrics)
        await answer(query, get_text(user_id, "detected_lang").format(lang=lang), alert=True)
        return SELECT_ACTION

    if data == "manage_channels":
        await _show_channels(update, context, session, mode="view")
        return SELECT_ACTION
    if data == "mode_delete":
        await _show_channels(update, context, session, mode="delete")
        return SELECT_ACTION
    if data == "mode_view":
        await _show_channels(update, context, session, mode="view")
        return SELECT_ACTION
    if data.startswith("toggle_ch_"):
        toggle_channel_selection(user_id, data.removeprefix("toggle_ch_"))
        await _show_channels(update, context, session, mode="view")
        return SELECT_ACTION
    if data.startswith("del_ch_"):
        delete_channel(user_id, data.removeprefix("del_ch_"))
        await _show_channels(update, context, session, mode="delete")
        return SELECT_ACTION
    if data == "add_new_channel":
        await context.bot.send_message(
            session.chat_id,
            get_text(user_id, "add_channel_prompt"),
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton(get_text(user_id, "btn_back"), callback_data="mode_view")]]
            ),
        )
        return WAITING_CHANNEL

    return SELECT_ACTION


# -- helpers ----------------------------------------------------------------


def _smart_clean(session) -> None:
    """Remove every tag except locked ones (and their cover)."""
    locked = session.locked
    kept = {}
    tags = tagger.read_tags(session.audio_path)
    for name in locked:
        if name == "has_cover":
            continue
        value = getattr(tags, name, "")
        if value:
            kept[name] = value
    cover = tagger.read_cover(session.audio_path) if "has_cover" in locked else None
    tagger.delete_all_tags(session.audio_path)
    for name, value in kept.items():
        tagger.write_tag(session.audio_path, name, value)
    if cover:
        tagger.write_cover(session.audio_path, cover[0], cover[1])


def _standard_name(tags) -> str:
    def safe(text: str) -> str:
        return "".join(c for c in text if c.isalnum() or c in " -_()")

    name = f"{safe(tags.artist)} - {safe(tags.title)}".strip(" -")
    if tags.year and len(tags.year) == 4:
        name += f" ({tags.year})"
    return (name or "audio") + ".mp3"


def _detect_language(lyrics: str) -> str:
    if not lyrics or len(lyrics) < 10:
        return "نامشخص"
    try:
        from langdetect import detect

        return detect(lyrics).upper()
    except Exception:
        return "نامشخص"


async def _edit_caption(context, session, caption: str, rows: list) -> None:
    try:
        await context.bot.edit_message_caption(
            chat_id=session.chat_id,
            message_id=session.panel_id,
            caption=caption,
            reply_markup=InlineKeyboardMarkup(rows),
            parse_mode="Markdown",
        )
    except Exception:
        sent = await context.bot.send_message(
            session.chat_id, caption, reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown"
        )
        session.panel_id = sent.message_id


async def _show_advanced(update, context) -> None:
    from handlers.editor import show_advanced

    await show_advanced(update, context)


async def _show_lock_menu(context, session) -> None:
    locked = session.locked

    def state(tag: str) -> str:
        return "🔒" if tag in locked else "🔓"

    rows = [
        [
            InlineKeyboardButton(f"artist {state('artist')}", callback_data="toggle_lock_artist"),
            InlineKeyboardButton(f"title {state('title')}", callback_data="toggle_lock_title"),
        ],
        [
            InlineKeyboardButton(f"album {state('album')}", callback_data="toggle_lock_album"),
            InlineKeyboardButton(f"cover {state('has_cover')}", callback_data="toggle_lock_has_cover"),
        ],
        [
            InlineKeyboardButton(f"comment {state('comment')}", callback_data="toggle_lock_comment"),
            InlineKeyboardButton(f"lyrics {state('lyrics')}", callback_data="toggle_lock_lyrics"),
        ],
        [InlineKeyboardButton(get_text(session.user_id, "btn_back"), callback_data="goto_advanced")],
    ]
    await _edit_caption(context, session, "🔒 **Lock tags**", rows)


async def _show_channels(update, context, session, mode: str) -> None:
    user_id = session.user_id
    rows = []
    for channel_id, title, selected in get_user_channels(user_id):
        if mode == "view":
            rows.append(
                [InlineKeyboardButton(f"{'✅' if selected else '❌'} {title}", callback_data=f"toggle_ch_{channel_id}")]
            )
        else:
            rows.append([InlineKeyboardButton(f"🗑 {title}", callback_data=f"del_ch_{channel_id}")])
    controls = [InlineKeyboardButton("➕", callback_data="add_new_channel")]
    if mode == "view":
        controls.append(InlineKeyboardButton("🗑", callback_data="mode_delete"))
    else:
        controls = [InlineKeyboardButton("🔙", callback_data="mode_view")]
    rows.append(controls)
    rows.append([InlineKeyboardButton(get_text(user_id, "btn_back"), callback_data="goto_advanced")])
    await _edit_caption(context, session, "📢 **Channels**", rows)
