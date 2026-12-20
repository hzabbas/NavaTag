"""Admin panel: statistics, user management, force-join channels, broadcast, backup."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes, ConversationHandler

from database.user_repository import (
    add_locked_channel,
    ban_user,
    get_advanced_global_stats,
    get_all_users_id,
    get_locked_channels,
    get_today_users,
    get_total_users_count,
    get_user_info,
    get_user_report,
    is_banned,
    remove_locked_channel,
    unban_user,
)
from handlers.common import (
    ADMIN_MENU,
    BROADCAST_REQUEST,
    WAITING_DIRECT_MESSAGE,
    WAITING_LOCK_CHANNEL,
    WAITING_USER_ID,
    answer,
    chat_of,
    data_of,
    is_admin,
    message_of,
    query_of,
    user_of,
)
from locales import get_text
from logging_setup import get_logger
from services.tasks import TaskRegistry
from ui.markdown import md

logger = get_logger(__name__)


def _menu() -> InlineKeyboardMarkup:
    locks = get_locked_channels()
    lock_status = f"{len(locks)}" if locks else "❌"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📊 Advanced stats", callback_data="admin_adv_stats"),
                InlineKeyboardButton("👤 Users", callback_data="admin_search_user"),
            ],
            [
                InlineKeyboardButton(f"🔒 Force join ({lock_status})", callback_data="admin_lock_menu"),
                InlineKeyboardButton("📢 Broadcast", callback_data="admin_broadcast"),
            ],
            [
                InlineKeyboardButton("📥 DB backup", callback_data="admin_backup"),
                InlineKeyboardButton("🧹 Temp cleanup", callback_data="admin_clean"),
            ],
            [
                InlineKeyboardButton("🆕 Today's users", callback_data="admin_today_users"),
                InlineKeyboardButton("🔄 Restart", callback_data="admin_restart"),
            ],
            [InlineKeyboardButton("❌ Close", callback_data="close_panel")],
        ]
    )


async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update, context.application.bot_data["admin_ids"]):
        return ConversationHandler.END
    await message_of(update).reply_text(
        "⚡️ **NavaTag admin panel**\n━━━━━━━━━━━━━━━━━━━━\nControl center.",
        reply_markup=_menu(),
        parse_mode="Markdown",
    )
    return ADMIN_MENU


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = query_of(update)
    cfg = context.application.bot_data
    if query.from_user.id not in cfg["admin_ids"]:
        await answer(query, "⛔️", alert=True)
        return ConversationHandler.END
    data = query.data or ""
    await answer(query)

    if data == "back_to_main":
        await query.edit_message_text("⚡️ **NavaTag admin panel**", reply_markup=_menu(), parse_mode="Markdown")
        return ADMIN_MENU

    if data == "admin_lock_menu":
        await query.edit_message_text(
            "🔒 **Force join channels**", reply_markup=_locks_keyboard(), parse_mode="Markdown"
        )
        return ADMIN_MENU
    if data == "add_lock_channel":
        sent = await query.edit_message_text(
            "➕ Send the channel @username, a channel id, or forward a message from the channel.\n"
            "⚠️ The bot must be an admin there.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="admin_lock_menu")]]),
        )
        if not isinstance(sent, bool):
            data_of(context)["lock_instruction_id"] = sent.message_id
        return WAITING_LOCK_CHANNEL
    if data.startswith("unlock_"):
        remove_locked_channel(data.removeprefix("unlock_"))
        await query.edit_message_reply_markup(reply_markup=_locks_keyboard())
        return ADMIN_MENU

    if data == "admin_adv_stats":
        user_count = get_total_users_count()
        today_acts, total_acts = get_advanced_global_stats()

        def _disk_mb() -> float:
            return sum(f.stat().st_size for f in Path(cfg["download_root"]).rglob("*") if f.is_file()) / (1024 * 1024)

        disk = await asyncio.to_thread(_disk_mb)
        registry: TaskRegistry = cfg["registry"]
        text = (
            "⚜️ **Monitoring**\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"👥 Users: {user_count}\n"
            f"📈 Today: {today_acts}\n"
            f"🗄 All-time: {total_acts}\n"
            f"💾 Temp disk: {disk:.1f} MB\n"
            f"⚙️ Active tasks: {registry.active_count()}\n"
            "━━━━━━━━━━━━━━━━━━━━"
        )
        await query.edit_message_text(text, reply_markup=_menu(), parse_mode="Markdown")
        return ADMIN_MENU

    if data == "admin_search_user":
        await query.edit_message_text(
            "🔎 Send the numeric user id:",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="back_to_main")]]),
        )
        return WAITING_USER_ID

    if data == "admin_today_users":
        today_users = get_today_users()
        if not today_users:
            await answer(query, "No new users today.", alert=True)
            return ADMIN_MENU
        lines = "\n".join(f"▪️ {md(name)} (`{uid}`) @{md(username or '-')}" for uid, name, username in today_users[:50])
        await query.edit_message_text(
            f"🆕 **New users today:**\n\n{lines}",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="back_to_main")]]),
            parse_mode="Markdown",
        )
        return ADMIN_MENU

    if data.startswith("ban_"):
        ban_user(int(data.split("_")[1]))
        return await _profile(query, int(data.split("_")[1]))
    if data.startswith("unban_"):
        unban_user(int(data.split("_")[1]))
        return await _profile(query, int(data.split("_")[1]))
    if data.startswith("msguser_"):
        data_of(context)["dm_target"] = int(data.split("_")[1])
        await query.edit_message_text(
            "✉️ Send the message to forward:",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="back_to_main")]]),
        )
        return WAITING_DIRECT_MESSAGE

    if data == "admin_broadcast":
        await query.edit_message_text(
            "📢 Send the message to broadcast to all users:",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="back_to_main")]]),
        )
        return BROADCAST_REQUEST

    if data == "admin_backup":
        db_path = Path(cfg["database_path"])
        if await asyncio.to_thread(db_path.exists):
            await query.answer("Sending database…")
            handle = await asyncio.to_thread(open, db_path, "rb")
            try:
                await context.bot.send_document(
                    query.from_user.id, handle, filename=f"backup_{datetime.now():%Y%m%d_%H%M}.db"
                )
            finally:
                handle.close()
        return ADMIN_MENU

    if data == "admin_clean":
        from services.workspace import cleanup_stale_workspaces

        removed = await asyncio.to_thread(cleanup_stale_workspaces, Path(cfg["download_root"]), 0)
        await answer(query, f"✅ Removed {removed} workspace(s).", alert=True)
        return ADMIN_MENU

    if data == "admin_restart":
        # Graceful: ask the main loop to stop instead of exec'ing inside a handler.
        await answer(query, "Restarting…", alert=True)
        cfg["shutdown_event"].set()
        return ConversationHandler.END

    if data == "close_panel":
        with contextlib.suppress(Exception):  # the panel may already be gone
            if query.message is not None and hasattr(query.message, "delete"):
                await query.message.delete()
        return ConversationHandler.END
    return ADMIN_MENU


def _locks_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(f"🗑 {md(title[:20])}", callback_data=f"unlock_{channel_id}")]
        for channel_id, title, _link in get_locked_channels()
    ]
    rows.append([InlineKeyboardButton("➕ Add channel", callback_data="add_lock_channel")])
    rows.append([InlineKeyboardButton("🔙", callback_data="back_to_main")])
    return InlineKeyboardMarkup(rows)


async def _profile(query, user_id: int):
    info = get_user_info(user_id)
    total, recent = get_user_report(user_id)
    banned = is_banned(user_id)
    username, full_name, join_date = info if info else (None, None, None)
    history = "\n".join(f"▪️ {md(kind)}: {md(detail[:25])}" for kind, detail in recent) or "-"
    text = (
        "⚜️ **User profile**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 {md(full_name or 'unknown')}\n"
        f"🔗 @{md(username or '-')}\n"
        f"🆔 `{user_id}`\n"
        f"📅 {md(str(join_date)[:10] if join_date else '-')}\n"
        f"🛡 {'🔴 banned' if banned else '🟢 active'}\n"
        f"🗄 Processed: {total}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"{history}"
    )
    toggle = (
        InlineKeyboardButton("✅ Unban", callback_data=f"unban_{user_id}")
        if banned
        else InlineKeyboardButton("🚫 Ban", callback_data=f"ban_{user_id}")
    )
    keyboard = InlineKeyboardMarkup(
        [
            [toggle, InlineKeyboardButton("✉️ Message", callback_data=f"msguser_{user_id}")],
            [InlineKeyboardButton("🔙", callback_data="back_to_main")],
        ]
    )
    await query.edit_message_text(text, reply_markup=keyboard, parse_mode="Markdown")
    return ADMIN_MENU


async def process_user_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (message_of(update).text or "").strip()
    with contextlib.suppress(Exception):  # deleting the admin's message is best-effort
        await message_of(update).delete()
    if not text.isdigit():
        await context.bot.send_message(chat_of(update).id, "❌ Numeric id expected.")
        return WAITING_USER_ID

    class _Query:
        async def edit_message_text(self, text, reply_markup, parse_mode):
            await context.bot.send_message(chat_of(update).id, text, reply_markup=reply_markup, parse_mode=parse_mode)

        @property
        def from_user(self):
            return user_of(update)

    return await _profile(_Query(), int(text))


async def set_lock_channel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = message_of(update)
    chat_id = chat_of(update).id
    with contextlib.suppress(Exception):  # deleting the admin's message is best-effort
        await message.delete()

    target = None
    origin = message.forward_origin
    if origin is not None and getattr(origin, "type", None) == "channel":
        origin_chat = getattr(origin, "chat", None)
        target = origin_chat.id if origin_chat is not None else None
    elif message.text:
        text = message.text.strip()
        if text.startswith("@") or text.startswith("-100") or text.isdigit():
            target = text

    if target is None:
        await context.bot.send_message(chat_id, "❌ Invalid channel reference.")
        return WAITING_LOCK_CHANNEL

    try:
        chat = await context.bot.get_chat(target)
        member = await context.bot.get_chat_member(target, context.bot.id)
        if member.status not in ("administrator", "creator"):
            raise ValueError("bot is not an admin there")
        invite = chat.invite_link or await context.bot.export_chat_invite_link(target)
        add_locked_channel(chat.id, chat.title or str(chat.id), invite)
    except Exception as exc:
        logger.info("Lock channel failed (%s): %s", target, exc)
        await context.bot.send_message(chat_id, f"❌ {md(str(exc))}")
        return WAITING_LOCK_CHANNEL

    instruction_id = data_of(context).pop("lock_instruction_id", None)
    if instruction_id:
        with contextlib.suppress(Exception):  # the instruction may already be gone
            await context.bot.delete_message(chat_id, instruction_id)
    await context.bot.send_message(chat_id, "✅ Channel added to force join.")
    await context.bot.send_message(chat_id, "⚡️ **Admin panel**", reply_markup=_menu(), parse_mode="Markdown")
    return ADMIN_MENU


async def process_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Broadcast as a tracked background task with RetryAfter handling."""
    cfg = context.application.bot_data
    registry: TaskRegistry = cfg["registry"]
    user_id = user_of(update).id
    if user_id not in cfg["admin_ids"]:
        return ConversationHandler.END
    if not registry.try_start(user_id, "broadcast", "broadcast"):
        await message_of(update).reply_text(get_text(user_id, "busy"))
        return ADMIN_MENU

    users = get_all_users_id()
    status = await message_of(update).reply_text(f"⏳ Broadcasting to {len(users)} users…")

    async def run() -> None:
        from telegram.error import RetryAfter, TelegramError

        sent = failed = 0
        for uid in users:
            try:
                await message_of(update).copy(chat_id=uid)
                sent += 1
            except RetryAfter as exc:
                delay = exc.retry_after
                seconds = delay.total_seconds() if hasattr(delay, "total_seconds") else float(delay)
                await asyncio.sleep(seconds + 1)
            except TelegramError:
                failed += 1
            await asyncio.sleep(0.05)
        try:
            await status.edit_text(f"📢 **Broadcast finished**\n✅ {sent}\n⛔️ {failed}", parse_mode="Markdown")
        finally:
            registry.finish(user_id)

    context.application.create_task(run())
    return ADMIN_MENU


async def cancel_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await message_of(update).reply_text("Cancelled.", reply_markup=_menu())
    return ADMIN_MENU


async def send_direct_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    target = data_of(context).pop("dm_target", None)
    message = message_of(update)
    if target:
        try:
            await message.copy(chat_id=target)
            await message.reply_text("✅ Sent.", reply_markup=_menu())
        except Exception:
            await message.reply_text("❌ Failed (user may have blocked the bot).", reply_markup=_menu())
    return ADMIN_MENU
