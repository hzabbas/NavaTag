"""The metadata editor conversation: panel, tag editing, cover, finish.

State lives in an ``EditorSession`` under ``context.user_data`` so a single
cleanup point can always free files and task slots.
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, Update
from telegram.ext import ContextTypes, ConversationHandler

from database.user_repository import (
    add_channel,
    get_custom_caption,
    get_fast_mode,
    get_selected_channels,
    get_user_presets,
)
from errors import MediaError
from handlers.common import (
    SELECT_ACTION,
    WAITING_CHANNEL,
    WAITING_COVER,
    WAITING_INPUT,
    WAITING_SETTINGS_CHANNEL,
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
from media import audio
from media import tags as tagger
from services.delivery import deliver_to_channels, send_audio, send_voice
from services.progress import ProgressReporter
from services.tasks import TaskRegistry
from services.workspace import TaskWorkspace
from ui.markdown import md

logger = get_logger(__name__)

EDITABLE = ("title", "artist", "album", "genre", "year", "track", "comment", "lyrics")


@dataclass
class EditorSession:
    user_id: int
    chat_id: int
    audio_path: Path
    workspace: TaskWorkspace
    filename: str
    panel_id: int | None = None
    changes: set[str] = field(default_factory=set)
    locked: set[str] = field(default_factory=set)
    current_tag: str | None = None
    is_voice: bool = False

    @classmethod
    def from_context(cls, context: ContextTypes.DEFAULT_TYPE) -> EditorSession | None:
        data = context.user_data
        return data.get("editor") if data is not None else None

    def cleanup(self, registry: TaskRegistry) -> None:
        self.workspace.cleanup()
        registry.finish(self.user_id)


def _session(context) -> EditorSession | None:
    return EditorSession.from_context(context)


def _mark(session: EditorSession, tag: str) -> str:
    return "✏️" if tag in session.changes else ""


# ---------------------------------------------------------------------------
# Panel rendering
# ---------------------------------------------------------------------------


async def show_panel(update: Update, context: ContextTypes.DEFAULT_TYPE, *, first: bool = False) -> None:
    session = _session(context)
    if session is None:
        return
    tags = await asyncio.to_thread(tagger.read_tags, session.audio_path)
    user_id = session.user_id

    def t(key: str) -> str:
        return get_text(user_id, key)

    caption = get_text(user_id, "editor_panel").format(
        size=tags.size_text,
        duration=tags.duration_text,
        artist=md(tags.artist),
        mark_artist=_mark(session, "artist"),
        title=md(tags.title),
        mark_title=_mark(session, "title"),
        album=md(tags.album),
        mark_album=_mark(session, "album"),
        genre=md(tags.genre),
        mark_genre=_mark(session, "genre"),
        year=md(tags.year),
        mark_year=_mark(session, "year"),
        track=md(tags.track or "0"),
        mark_track=_mark(session, "track"),
        comment=md(tags.comment),
        mark_comment=_mark(session, "comment"),
        lyrics_status=t("has_it") if tags.lyrics else t("doesnt_have_it"),
        mark_lyrics=_mark(session, "lyrics"),
        cover_status=t("has_it") if tags.has_cover else t("doesnt_have_it"),
        mark_cover=_mark(session, "has_cover"),
    )
    rows = [
        [
            InlineKeyboardButton(t("btn_title"), callback_data="edit_title"),
            InlineKeyboardButton(t("btn_artist"), callback_data="edit_artist"),
        ],
        [
            InlineKeyboardButton(t("btn_genre"), callback_data="edit_genre"),
            InlineKeyboardButton(t("btn_album"), callback_data="edit_album"),
        ],
        [
            InlineKeyboardButton(t("btn_track"), callback_data="edit_track"),
            InlineKeyboardButton(t("btn_year"), callback_data="edit_year"),
        ],
        [
            InlineKeyboardButton(t("btn_comment"), callback_data="edit_comment"),
            InlineKeyboardButton(t("btn_lyrics"), callback_data="edit_lyrics"),
        ],
        [
            InlineKeyboardButton(t("btn_cover"), callback_data="edit_cover"),
            InlineKeyboardButton(t("btn_advanced"), callback_data="goto_advanced"),
        ],
        [
            InlineKeyboardButton(t("btn_cancel"), callback_data="cancel"),
            InlineKeyboardButton(t("btn_done"), callback_data="done"),
        ],
    ]
    markup = InlineKeyboardMarkup(rows)

    cover_path = session.workspace.file("panel_cover.jpg")
    cover = await asyncio.to_thread(tagger.read_cover, session.audio_path)
    try:
        if cover:
            await asyncio.to_thread(cover_path.write_bytes, cover[0])
        if first or session.panel_id is None:
            if cover:
                photo = await asyncio.to_thread(open, cover_path, "rb")
                try:
                    sent = await context.bot.send_photo(
                        session.chat_id, photo=photo, caption=caption, reply_markup=markup, parse_mode="Markdown"
                    )
                finally:
                    photo.close()
            else:
                sent = await context.bot.send_message(
                    session.chat_id, caption, reply_markup=markup, parse_mode="Markdown"
                )
            session.panel_id = sent.message_id
        else:
            try:
                if cover:
                    photo = await asyncio.to_thread(open, cover_path, "rb")
                    try:
                        await context.bot.edit_message_media(
                            chat_id=session.chat_id,
                            message_id=session.panel_id,
                            media=InputMediaPhoto(media=photo, caption=caption, parse_mode="Markdown"),
                            reply_markup=markup,
                        )
                    finally:
                        photo.close()
                else:
                    await context.bot.edit_message_caption(
                        chat_id=session.chat_id,
                        message_id=session.panel_id,
                        caption=caption,
                        reply_markup=markup,
                        parse_mode="Markdown",
                    )
            except Exception:
                # Panel no longer editable (deleted or media changed): post a new one.
                sent = await context.bot.send_message(
                    session.chat_id, caption, reply_markup=markup, parse_mode="Markdown"
                )
                session.panel_id = sent.message_id
    finally:
        cover_path.unlink(missing_ok=True)


async def show_advanced(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = _session(context)
    if session is None:
        return
    user_id = session.user_id

    def t(key: str) -> str:
        return get_text(user_id, key)

    caption = get_text(user_id, "advanced_panel").format(filename=md(session.filename))
    rows = [
        [
            InlineKeyboardButton(t("btn_convert"), callback_data="menu_convert"),
            InlineKeyboardButton(t("btn_clean"), callback_data="pro_clean"),
        ],
        [
            InlineKeyboardButton(t("btn_cut"), callback_data="start_cut"),
            InlineKeyboardButton(t("btn_rename"), callback_data="auto_rename"),
        ],
        [
            InlineKeyboardButton(t("btn_lock"), callback_data="menu_lock"),
            InlineKeyboardButton(t("btn_lang"), callback_data="detect_lang"),
        ],
        [
            InlineKeyboardButton(t("btn_edit_filename"), callback_data="edit_filename"),
            InlineKeyboardButton(t("btn_channels"), callback_data="manage_channels"),
        ],
        [InlineKeyboardButton(t("btn_voice"), callback_data="convert_to_voice")],
        [InlineKeyboardButton(t("btn_back"), callback_data="goto_main")],
    ]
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


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


async def editor_entry(
    update: Update, context: ContextTypes.DEFAULT_TYPE, *, registry: TaskRegistry, downloads_root: Path
):
    """Entry point for an uploaded audio file."""
    message = message_of(update)
    user_id = user_of(update).id
    audio_meta = message.audio
    if audio_meta is None:
        return ConversationHandler.END

    if not registry.try_start(user_id, str(update.update_id), "editor"):
        await message.reply_text(get_text(user_id, "busy"))
        return ConversationHandler.END

    workspace = TaskWorkspace(downloads_root)
    suffix = Path(audio_meta.file_name or "audio.mp3").suffix or ".mp3"
    target = workspace.file(f"input{suffix}")
    status = await message.reply_text("🚀 Initiating...")
    try:
        file = await context.bot.get_file(audio_meta.file_id)
        await file.download_to_drive(str(target))
    except Exception as exc:
        logger.info("File download failed: %s", exc)
        workspace.cleanup()
        registry.finish(user_id)
        await safe_edit(status, text=get_text(user_id, "send_error").format(e=type(exc).__name__))
        return ConversationHandler.END
    finally:
        await safe_edit(status, text="✅")

    session = EditorSession(
        user_id=user_id,
        chat_id=chat_of(update).id,
        audio_path=target,
        workspace=workspace,
        filename=audio_meta.file_name or target.name,
    )
    data_of(context)["editor"] = session

    # Apply the user's fixed presets (best effort: a bad preset never blocks editing).
    for name, value in get_user_presets(user_id).items():
        try:
            if name == "has_cover":
                file = await context.bot.get_file(value)
                cover_path = workspace.file("preset_cover.jpg")
                await file.download_to_drive(str(cover_path))
                await asyncio.to_thread(tagger.write_cover, target, cover_path.read_bytes())
                cover_path.unlink(missing_ok=True)
            else:
                await asyncio.to_thread(tagger.write_tag, target, name, value)
            session.changes.add(name)
        except Exception as exc:
            logger.warning("Preset %s not applied: %s", name, exc)

    if get_fast_mode(user_id):
        await finish(update, context, registry=registry)
        return ConversationHandler.END

    await show_panel(update, context, first=True)
    return SELECT_ACTION


# ---------------------------------------------------------------------------
# Buttons and input
# ---------------------------------------------------------------------------


async def handle_button(update: Update, context: ContextTypes.DEFAULT_TYPE, *, registry: TaskRegistry):
    query = query_of(update)
    session = _session(context)
    data = query.data or ""
    await answer(query)

    if data == "cancel":
        if session:
            with contextlib.suppress(Exception):  # the panel may already be gone
                if query.message is not None and hasattr(query.message, "delete"):
                    await query.message.delete()
            session.cleanup(registry)
        data_of(context).pop("editor", None)
        return ConversationHandler.END

    if session is None:
        await context.bot.send_message(chat_of(update).id, get_text(user_of(update).id, "bot_reset"))
        return ConversationHandler.END

    if data == "done":
        await finish(update, context, registry=registry)
        return ConversationHandler.END

    if data == "goto_main":
        await show_panel(update, context)
        return SELECT_ACTION
    if data == "goto_advanced":
        await show_advanced(update, context)
        return SELECT_ACTION

    if data.startswith("edit_") and data.removeprefix("edit_") in (*EDITABLE, "filename", "cover"):
        tag = data.removeprefix("edit_")
        if tag == "cover":
            await context.bot.send_message(session.chat_id, get_text(session.user_id, "send_cover"))
            return WAITING_COVER
        session.current_tag = tag
        await context.bot.send_message(session.chat_id, get_text(session.user_id, "send_new_value"))
        return WAITING_INPUT

    from handlers import editor_tools

    return await editor_tools.handle_tool(update, context, session, registry)


async def receive_value(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive a new tag value, filename or cut range."""
    session = _session(context)
    message = message_of(update)
    if session is None:
        return ConversationHandler.END
    value = (message.text or "").strip()
    with contextlib.suppress(Exception):  # deleting the user's message is best-effort
        await message.delete()
    if not value:
        return WAITING_INPUT

    tag = session.current_tag
    if tag is None:
        return SELECT_ACTION
    if tag == "cut_audio":
        return await _handle_cut(update, context, session, value)

    if tag == "filename":
        session.filename = (
            value if value.lower().endswith(session.audio_path.suffix) else value + session.audio_path.suffix
        )
        await context.bot.send_message(session.chat_id, f"✅ {md(session.filename)}", parse_mode="Markdown")
        await show_advanced(update, context)
        return SELECT_ACTION
    if tag == "year" and (not value.isdigit() or len(value) != 4):
        await context.bot.send_message(session.chat_id, "❌ Year must be 4 digits.")
        return WAITING_INPUT
    if tag == "track" and not value.isdigit():
        await context.bot.send_message(session.chat_id, "❌ Track must be a number.")
        return WAITING_INPUT
    try:
        await asyncio.to_thread(tagger.write_tag, session.audio_path, tag, value)
    except MediaError as exc:
        logger.warning("Tag write failed: %s", exc.detail or exc)
        await context.bot.send_message(session.chat_id, get_text(session.user_id, "convert_error"))
        return WAITING_INPUT
    session.changes.add(tag)
    await show_panel(update, context)
    return SELECT_ACTION


async def _handle_cut(update: Update, context: ContextTypes.DEFAULT_TYPE, session: EditorSession, value: str):
    """Parse ``MM:SS-MM:SS`` and trim the audio in place."""

    def to_ms(text: str) -> int:
        minutes, seconds = (int(part) for part in text.split(":"))
        return (minutes * 60 + seconds) * 1000

    try:
        start_text, end_text = value.split("-")
        start_ms, end_ms = to_ms(start_text.strip()), to_ms(end_text.strip())
    except (ValueError, TypeError):
        await context.bot.send_message(session.chat_id, "❌ Format: `00:30-01:15`", parse_mode="Markdown")
        return WAITING_INPUT

    status = await context.bot.send_message(session.chat_id, "🚀 Initiating...")
    reporter = ProgressReporter(context.bot, session.chat_id, status.message_id)
    reporter.state.operation = "Cutting"
    reporter.state.source = "FFmpeg"
    try:
        await asyncio.to_thread(audio.cut_audio, session.audio_path, start_ms, end_ms)
        session.changes.add("cut")
        await reporter.complete()
    except MediaError as exc:
        logger.warning("Cut failed: %s", exc.detail or exc)
        await reporter.cancel()
        await context.bot.send_message(session.chat_id, get_text(session.user_id, "convert_error"))
        return WAITING_INPUT
    finally:
        with contextlib.suppress(Exception):  # the status message may already be gone
            await status.delete()
    await show_advanced(update, context)
    return SELECT_ACTION


async def receive_cover(update: Update, context: ContextTypes.DEFAULT_TYPE):
    session = _session(context)
    message = message_of(update)
    if session is None or not message.photo:
        return WAITING_COVER
    with contextlib.suppress(Exception):  # deleting the user's message is best-effort
        await message.delete()
    file = await message.photo[-1].get_file()
    cover_path = session.workspace.file(f"cover_{message.id}.jpg")
    await file.download_to_drive(str(cover_path))
    try:
        await asyncio.to_thread(tagger.write_cover, session.audio_path, cover_path.read_bytes())
        session.changes.add("has_cover")
    except MediaError as exc:
        logger.warning("Cover write failed: %s", exc.detail or exc)
    finally:
        cover_path.unlink(missing_ok=True)
    await show_panel(update, context)
    return SELECT_ACTION


async def receive_channel(update: Update, context: ContextTypes.DEFAULT_TYPE, *, registry: TaskRegistry):
    """Add a target channel (from the editor flow or the settings flow)."""
    message = message_of(update)
    from_settings = bool(data_of(context).get("from_settings"))
    user_id = user_of(update).id

    channel_id = None
    origin = message.forward_origin
    if origin is not None and getattr(origin, "type", None) == "channel":
        origin_chat = getattr(origin, "chat", None)
        channel_id = origin_chat.id if origin_chat is not None else None
    elif message.text:
        channel_id = message.text.strip()
    with contextlib.suppress(Exception):  # deleting the user's message is best-effort
        await message.delete()
    if channel_id is None:
        await context.bot.send_message(
            chat_of(update).id, get_text(user_id, "add_channel_prompt"), parse_mode="Markdown"
        )
        return WAITING_SETTINGS_CHANNEL if from_settings else WAITING_CHANNEL

    try:
        member = await context.bot.get_chat_member(chat_id=channel_id, user_id=context.bot.id)
        if member.status not in ("administrator", "creator"):
            raise ValueError("bot is not an admin in that channel")
        if member.status == "administrator" and getattr(member, "can_post_messages", True) is False:
            raise ValueError("bot cannot post messages in that channel")
        chat = await context.bot.get_chat(channel_id)
        added = add_channel(user_id, chat.id, chat.title or str(chat.id))
    except Exception as exc:
        logger.info("Channel add failed for %s: %s", channel_id, exc)
        await context.bot.send_message(chat_of(update).id, f"❌ {md(str(exc))}", parse_mode="Markdown")
        return WAITING_SETTINGS_CHANNEL if from_settings else WAITING_CHANNEL

    text = "✅" if added else "⚠️"
    await context.bot.send_message(chat_of(update).id, f"{text} {md(str(channel_id))}", parse_mode="Markdown")

    if from_settings:
        data_of(context).pop("from_settings", None)
        from handlers.settings import _show_panel

        return await _show_panel(update, context)

    if _session(context) is not None:
        await show_advanced(update, context)
        return SELECT_ACTION
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# Finish
# ---------------------------------------------------------------------------


async def finish(update: Update, context: ContextTypes.DEFAULT_TYPE, *, registry: TaskRegistry):
    """Upload the edited file, then clean up. On failure the session is kept."""
    session = _session(context)
    if session is None:
        return
    user_id = session.user_id
    chat_id = session.chat_id
    status = await context.bot.send_message(chat_id, "🚀 Initiating...")
    reporter = ProgressReporter(context.bot, chat_id, status.message_id)
    reporter.state.operation = "Uploading"
    reporter.state.title = session.filename
    caption = get_custom_caption(user_id)
    try:
        if session.is_voice:
            await send_voice(context.bot, chat_id, session.audio_path, caption=caption)
        else:
            await send_audio(
                context.bot,
                chat_id,
                session.audio_path,
                filename=session.filename,
                reporter=reporter,
                caption=caption,
            )
        channels = get_selected_channels(user_id)
        if channels:
            sent, _failed = await deliver_to_channels(
                context.bot,
                channels,
                session.audio_path,
                filename=session.filename,
                caption=caption,
                is_voice=session.is_voice,
            )
            if sent:
                await context.bot.send_message(chat_id, get_text(user_id, "fast_sent_channels").format(count=sent))
        await reporter.complete()
    except Exception as exc:
        logger.warning("Upload failed: %s", exc)
        await reporter.cancel()
        await context.bot.send_message(chat_id, get_text(user_id, "upload_failed_kept"))
        return
    with contextlib.suppress(Exception):  # best-effort
        await status.delete()
        session.cleanup(registry)
        data_of(context).pop("editor", None)
