"""Per-user settings: language, fast mode, caption, fixed tags, target channels."""

from __future__ import annotations

import contextlib

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes, ConversationHandler

from database.user_repository import (
    delete_channel,
    delete_user_preset,
    get_custom_caption,
    get_fast_mode,
    get_selected_channels,
    get_user_channels,
    get_user_language,
    get_user_presets,
    set_custom_caption,
    set_fast_mode,
    set_user_language,
    set_user_preset,
    toggle_channel_selection,
)
from handlers.common import (
    SETTINGS_MENU,
    WAITING_PRESET_VALUE,
    WAITING_SETTINGS_CHANNEL,
    answer,
    chat_of,
    data_of,
    message_of,
    query_of,
    user_of,
)
from locales import get_text
from logging_setup import get_logger

logger = get_logger(__name__)


def _kb(user_id: int) -> InlineKeyboardMarkup:
    def t(key, **kw):
        return get_text(user_id, key, **kw)

    presets = get_user_presets(user_id)
    channels = get_selected_channels(user_id)
    caption = get_custom_caption(user_id)

    def status(tag: str) -> str:
        if tag == "cover":
            return t("fixed_cover") if "has_cover" in presets else t("not_set")
        return t("locked", value=presets[tag]) if tag in presets else t("not_set")

    channel_status = t("active_channels", count=len(channels)) if channels else t("inactive")
    caption_status = "✅" if caption else t("not_set")
    fast = t("fast_mode_on") if get_fast_mode(user_id) else t("fast_mode_off")

    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(t("fast_mode_btn", status=fast), callback_data="toggle_fast_mode")],
            [InlineKeyboardButton(t("auto_send_btn", status=channel_status), callback_data="manage_channels_settings")],
            [InlineKeyboardButton(t("caption_btn", status=caption_status), callback_data="set_preset_caption")],
            [
                InlineKeyboardButton(t("artist_btn", status=status("artist")), callback_data="set_preset_artist"),
                InlineKeyboardButton(t("album_btn", status=status("album")), callback_data="set_preset_album"),
            ],
            [
                InlineKeyboardButton(t("genre_btn", status=status("genre")), callback_data="set_preset_genre"),
                InlineKeyboardButton(t("year_btn", status=status("year")), callback_data="set_preset_year"),
            ],
            [
                InlineKeyboardButton(t("cover_btn", status=status("cover")), callback_data="set_preset_cover"),
                InlineKeyboardButton(t("comment_btn", status=status("comment")), callback_data="set_preset_comment"),
            ],
            [InlineKeyboardButton(t("language_btn"), callback_data="toggle_language")],
            [InlineKeyboardButton(t("close_settings_btn"), callback_data="close_settings")],
        ]
    )


async def settings_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = user_of(update).id
    text = get_text(user_id, "settings_menu")
    markup = _kb(user_id)
    store = data_of(context)
    if update.callback_query is not None:
        await answer(update.callback_query)
        try:
            edited = await update.callback_query.edit_message_text(text, reply_markup=markup, parse_mode="Markdown")
            if not isinstance(edited, bool) and edited is not None:
                store["settings_panel_id"] = edited.message_id
        except Exception as exc:
            logger.debug("settings edit failed: %s", exc)
    else:
        sent = await message_of(update).reply_text(text, reply_markup=markup, parse_mode="Markdown")
        store["settings_panel_id"] = sent.message_id
    return SETTINGS_MENU


async def _show_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user_id = user_of(update).id
    text = get_text(user_id, "settings_menu")
    markup = _kb(user_id)
    try:
        await query_of(update).edit_message_text(text, reply_markup=markup, parse_mode="Markdown")
    except Exception:
        await context.bot.send_message(chat_of(update).id, text, reply_markup=markup, parse_mode="Markdown")
    return SETTINGS_MENU


async def settings_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = query_of(update)
    user_id = query.from_user.id
    data = query.data or ""
    await answer(query)

    if data == "toggle_language":
        set_user_language(user_id, "en" if get_user_language(user_id) == "fa" else "fa")
        return await _show_panel(update, context)

    if data == "toggle_fast_mode":
        set_fast_mode(user_id, not get_fast_mode(user_id))
        return await _show_panel(update, context)

    if data == "manage_channels_settings":
        return await show_channels(update, context, mode="view")
    if data.startswith("toggle_ch_set_"):
        toggle_channel_selection(user_id, data.removeprefix("toggle_ch_set_"))
        return await show_channels(update, context, mode="view")
    if data.startswith("del_ch_set_"):
        delete_channel(user_id, data.removeprefix("del_ch_set_"))
        return await show_channels(update, context, mode="delete")
    if data == "mode_delete_settings":
        return await show_channels(update, context, mode="delete")
    if data == "mode_view_settings":
        return await show_channels(update, context, mode="view")
    if data == "add_new_channel_settings":
        data_of(context)["from_settings"] = True
        await query.edit_message_text(
            get_text(user_id, "add_channel_prompt"),
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton(get_text(user_id, "btn_back"), callback_data="manage_channels_settings")]]
            ),
            parse_mode="Markdown",
        )
        return WAITING_SETTINGS_CHANNEL
    if data == "back_to_main_settings":
        return await _show_panel(update, context)

    if data == "close_settings":
        data_of(context).pop("settings_panel_id", None)
        with contextlib.suppress(Exception):  # message may already be gone
            if query.message is not None and hasattr(query.message, "delete"):
                await query.message.delete()
        return ConversationHandler.END

    if data.startswith("set_preset_"):
        tag = data.removeprefix("set_preset_")
        data_of(context)["target_preset"] = tag
        if tag == "cover":
            text = get_text(user_id, "send_cover")
        elif tag == "caption":
            text = get_text(user_id, "send_caption")
        else:
            current = get_user_presets(user_id).get(tag, "-")
            text = f"✍️ {tag.upper()}\n\n`{current}`\n❌ 0 = {get_text(user_id, 'not_set')}"
        await query.edit_message_text(
            text,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton(get_text(user_id, "btn_back"), callback_data="back_to_main_settings")]]
            ),
        )
        return WAITING_PRESET_VALUE
    return SETTINGS_MENU


async def receive_preset_value(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Store a fixed tag, caption or cover sent by the user."""
    user_id = user_of(update).id
    tag = data_of(context).get("target_preset")
    message = message_of(update)
    with contextlib.suppress(Exception):  # deleting the user's message is best-effort
        await message.delete()

    if message.photo and tag == "cover":
        set_user_preset(user_id, "has_cover", message.photo[-1].file_id)
    elif message.text:
        text = message.text.strip()
        if tag is None:
            pass
        elif text in ("0", "del"):
            if tag == "caption":
                set_custom_caption(user_id, None)
            else:
                delete_user_preset(user_id, "has_cover" if tag == "cover" else tag)
        elif tag == "caption":
            set_custom_caption(user_id, text)
        elif tag == "year" and (not text.isdigit() or len(text) != 4):
            await context.bot.send_message(chat_of(update).id, "⚠️ Year must be 4 digits.")
            return WAITING_PRESET_VALUE
        else:
            set_user_preset(user_id, tag, text)

    await context.bot.send_message(
        chat_of(update).id, get_text(user_id, "settings_menu"), reply_markup=_kb(user_id), parse_mode="Markdown"
    )
    return SETTINGS_MENU


async def show_channels(update: Update, context: ContextTypes.DEFAULT_TYPE, mode: str = "view"):
    user_id = user_of(update).id
    query = query_of(update)
    channels = get_user_channels(user_id)
    rows = []
    for channel_id, title, selected in channels:
        if mode == "view":
            rows.append(
                [
                    InlineKeyboardButton(
                        f"{'✅' if selected else '❌'} {title}", callback_data=f"toggle_ch_set_{channel_id}"
                    )
                ]
            )
        else:
            rows.append([InlineKeyboardButton(f"🗑 {title}", callback_data=f"del_ch_set_{channel_id}")])
    controls = [InlineKeyboardButton("➕", callback_data="add_new_channel_settings")]
    if channels and mode == "view":
        controls.append(InlineKeyboardButton("🗑", callback_data="mode_delete_settings"))
    if mode == "delete":
        controls = [InlineKeyboardButton("🔙", callback_data="mode_view_settings")]
    rows.append(controls)
    rows.append([InlineKeyboardButton(get_text(user_id, "btn_back"), callback_data="back_to_main_settings")])
    text = get_text(user_id, "settings_menu")
    try:
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown")
    except Exception:
        await context.bot.send_message(user_id, text, reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown")
    return SETTINGS_MENU
