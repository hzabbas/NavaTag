"""Start menu, language selection, help and force-join membership checks."""

from __future__ import annotations

import contextlib

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from database.user_repository import (
    add_user_async,
    get_locked_channels,
    has_language_set,
    set_user_language,
)
from handlers.common import answer, chat_of, query_of, user_of
from locales import get_text
from logging_setup import get_logger
from ui.keyboards import force_join_keyboard, language_menu, main_menu

logger = get_logger(__name__)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = user_of(update)
    await add_user_async(user.id, user.username, user.full_name)

    chat_id = chat_of(update).id
    if not has_language_set(user.id):
        await context.bot.send_message(
            chat_id,
            "لطفاً زبان خود را انتخاب کنید:\n\nPlease select your language:",
            reply_markup=language_menu(),
        )
        return
    await context.bot.send_message(
        chat_id,
        get_text(user.id, "welcome").format(name=user.first_name),
        reply_markup=main_menu(lambda key: get_text(user.id, key)),
        parse_mode="Markdown",
    )


async def render_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Re-render the start menu in place of the current menu message."""
    user = user_of(update)
    text = get_text(user.id, "welcome").format(name=user.first_name)
    markup = main_menu(lambda key: get_text(user.id, key))
    try:
        await query_of(update).edit_message_text(text, reply_markup=markup, parse_mode="Markdown")
    except Exception:
        await context.bot.send_message(chat_of(update).id, text, reply_markup=markup, parse_mode="Markdown")


async def initial_language_selection(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = query_of(update)
    user_id = query.from_user.id
    language = (query.data or "").replace("set_lang_", "")
    if language not in ("fa", "en"):
        await answer(query)
        return
    set_user_language(user_id, language)
    await answer(query, "✅")
    await render_main_menu(update, context)


async def help_support_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = query_of(update)
    user_id = query.from_user.id
    await answer(query)
    if query.data == "back_start":
        await render_main_menu(update, context)
        return
    key = "help_text" if query.data == "help" else "support_text"
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton(get_text(user_id, "back_to_start"), callback_data="back_start")]]
    )
    try:
        await query.edit_message_text(get_text(user_id, key), reply_markup=keyboard, parse_mode="Markdown")
    except Exception as exc:
        logger.debug("help edit failed: %s", exc)


# ---------------------------------------------------------------------------
# Force join
# ---------------------------------------------------------------------------


async def unjoined_channels(bot, user_id: int) -> list[tuple[str, str]]:
    """Channels the user must still join.

    If the bot cannot check a channel (not a member, deleted channel), the
    channel is skipped and the failure is logged instead of locking the user
    out forever.
    """
    result: list[tuple[str, str]] = []
    for channel_id, title, link in get_locked_channels():
        try:
            member = await bot.get_chat_member(chat_id=channel_id, user_id=user_id)
        except Exception as exc:
            logger.warning("Cannot check membership in %s: %s", channel_id, exc)
            continue
        if member.status in ("left", "kicked"):
            result.append((title, link or ""))
    return result


async def check_membership(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Return True if the user may proceed; otherwise show the join prompt."""
    user_id = user_of(update).id
    unjoined = await unjoined_channels(context.bot, user_id)
    if not unjoined:
        return True
    text = (
        "🔒 **دسترسی محدود شده است**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "👋 کاربر گرامی، جهت حمایت از ما و استفاده رایگان از ربات، لطفاً در کانال‌های اسپانسر عضو شوید.\n\n"
        "✅ **به محض عضویت، این پیام خودکار محو می‌شود.**"
    )
    markup = force_join_keyboard(unjoined)
    if update.callback_query is not None:
        with contextlib.suppress(Exception):  # the prompt may already be gone
            await update.callback_query.edit_message_text(text=text, reply_markup=markup, parse_mode="Markdown")
    elif update.message is not None:
        sent = await context.bot.send_message(user_id, text, reply_markup=markup, parse_mode="Markdown")
        context.bot_data[f"lock_msg_{user_id}"] = sent.message_id
    return False


async def check_join_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = query_of(update)
    user_id = user_of(update).id
    unjoined = await unjoined_channels(context.bot, user_id)
    if unjoined:
        await answer(query, "❌ هنوز در تمام کانال‌ها عضو نشده‌اید!", alert=True)
        return
    await answer(query, "✅ عضویت تایید شد! خوش آمدید.", alert=True)
    with contextlib.suppress(Exception):  # deleting the prompt is best-effort
        if query.message is not None and hasattr(query.message, "delete"):
            await query.message.delete()
    await context.bot.send_message(user_id, "🎉 حالا می‌تونی آهنگت رو بفرستی!")


async def chat_member_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Remove the join prompt when the user joins all required channels."""
    change = update.chat_member
    if change is None:
        return
    user_id = change.from_user.id
    if change.new_chat_member.status not in ("member", "administrator", "creator"):
        return
    message_id = context.bot_data.get(f"lock_msg_{user_id}")
    if not message_id:
        return
    if await unjoined_channels(context.bot, user_id):
        return
    try:
        await context.bot.delete_message(chat_id=user_id, message_id=message_id)
        context.bot_data.pop(f"lock_msg_{user_id}", None)
        await context.bot.send_message(
            user_id,
            "🎉 **عضویت شما تایید شد!**\nاکنون می‌توانید فایل خود را ارسال کنید. 🎧",
            parse_mode="Markdown",
        )
    except Exception as exc:
        logger.debug("chat_member cleanup failed: %s", exc)
