"""NavaTag entry point: builds the Telegram application and wires dependencies."""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from telegram import Update
from telegram.error import BadRequest, RetryAfter, TelegramError
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    InlineQueryHandler,
    MessageHandler,
    filters,
)

from config import Config, load_config
from database.repository import close_database, init_database
from database.user_repository import is_banned
from errors import NavaTagError
from handlers import admin, editor, inline, platforms, search, settings, start
from handlers.common import (
    ADMIN_MENU,
    BROADCAST_REQUEST,
    SELECT_ACTION,
    SETTINGS_MENU,
    WAITING_CHANNEL,
    WAITING_COVER,
    WAITING_DIRECT_MESSAGE,
    WAITING_INPUT,
    WAITING_LOCK_CHANNEL,
    WAITING_PRESET_VALUE,
    WAITING_SEARCH_QUERY,
    WAITING_SETTINGS_CHANNEL,
    WAITING_USER_ID,
    answer,
    data_of,
    message_of,
    user_of,
)
from handlers.platform_flow import PlatformFlow
from integrations.downloader import Downloader, DownloadOptions
from integrations.url_guard import UrlValidationError, validate_platform_url
from locales import get_text
from logging_setup import get_logger, setup_logging
from media import audio
from services.downloader import DownloadService
from services.tasks import RateLimiter, TaskRegistry

logger = get_logger(__name__)

URL_PATTERN = r"(?i)^https?://\S+$"


# ---------------------------------------------------------------------------
# Middleware and errors
# ---------------------------------------------------------------------------


async def rate_limit_gate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Drop floods before any handler runs (one limiter, not two)."""
    from telegram.ext import ApplicationHandlerStop

    user = update.effective_user
    if user is None:
        return
    cfg: Config = context.application.bot_data["config"]
    if cfg.admin(user.id):
        return
    if await asyncio.to_thread(is_banned, user.id):
        if update.effective_message:
            await update.effective_message.reply_text(get_text(user.id, "banned"))
        raise ApplicationHandlerStop

    limiter: RateLimiter = context.application.bot_data["rate_limiter"]
    status, seconds = limiter.check(user.id)
    if status == "ok":
        return
    key = {"warn1": "rate_warn1", "warn2": "rate_warn2"}.get(status)
    text = get_text(user.id, "rate_muted", seconds=seconds) if key is None else get_text(user.id, key)
    if update.callback_query:
        await answer(update.callback_query, text, alert=True)
    elif update.effective_message:
        await update.effective_message.reply_text(text)
    if status != "warn1":
        raise ApplicationHandlerStop


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Log unexpected errors with a reference id and tell the user politely."""
    import uuid

    error = context.error
    ref = uuid.uuid4().hex[:8]
    if isinstance(error, RetryAfter):
        logger.warning("[%s] Flood control: retry after %ss", ref, error.retry_after)
        return
    if isinstance(error, BadRequest):
        logger.info("[%s] BadRequest ignored: %s", ref, error)
        return
    if isinstance(error, NavaTagError):
        logger.info("[%s] Expected error: %s (%s)", ref, error, error.detail or "")
    else:
        logger.exception("[%s] Unhandled error", ref, exc_info=error)

    if isinstance(update, Update) and update.effective_chat:
        with contextlib.suppress(TelegramError):
            await context.bot.send_message(
                update.effective_chat.id,
                get_text(update.effective_user.id if update.effective_user else None, "generic_error", ref=ref),
            )


async def post_init(application: Application) -> None:
    cfg: Config = application.bot_data["config"]
    me = await application.bot.get_me()
    logger.info("Bot started as @%s (id %s)", me.username, me.id)
    if not audio.ffmpeg_available():
        logger.warning("ffmpeg/ffprobe not found on PATH: media features will fail")
    logger.debug("Config: local_api=%s admins=%d", cfg.use_local_api, len(cfg.admin_ids))


async def post_shutdown(application: Application) -> None:
    close_database()
    logger.info("Database closed; shutdown complete")


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


async def audio_entry(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cfg: Config = context.application.bot_data["config"]
    if not await start.check_membership(update, context):
        return ConversationHandler.END
    return await editor.editor_entry(
        update,
        context,
        registry=context.application.bot_data["registry"],
        downloads_root=Path(cfg.download_path),
    )


def _platform_entry(platform: str | None = None):
    async def handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await start.check_membership(update, context):
            return ConversationHandler.END
        text = message_of(update).text or ""
        try:
            detected = validate_platform_url(text).platform
        except UrlValidationError:
            await message_of(update).reply_text(get_text(user_of(update).id, "url_rejected"))
            return ConversationHandler.END
        return await getattr(platforms, detected)(update, context)

    return handler


def build_editor_conversation(registry: TaskRegistry) -> ConversationHandler:
    def wrap(handler):
        """Bind the registry to an editor handler (returns a plain coroutine function)."""

        async def inner(update: Update, context: ContextTypes.DEFAULT_TYPE):
            return await handler(update, context, registry=registry)

        return inner

    return ConversationHandler(
        entry_points=[
            MessageHandler(filters.AUDIO, audio_entry),
            CallbackQueryHandler(search.ask_query, pattern="^search_song$"),
            MessageHandler(
                filters.Regex(URL_PATTERN),
                _platform_entry("youtube"),
            ),
        ],
        states={
            SELECT_ACTION: [
                CallbackQueryHandler(platforms.platform_callback, pattern="^(yt|ig|tk|sc|sp)dl_(edit|dir)_(320|128)$"),
                CallbackQueryHandler(search.navigate, pattern="^search_(prev|next)$"),
                CallbackQueryHandler(
                    wrap(editor.handle_button),
                    pattern="^(goto_advanced|goto_main|cancel|done|edit_.*|menu_convert|menu_lock|pro_clean|toggle_lock_.*|auto_rename|detect_lang|start_cut|convert_.*|manage_channels|mode_delete|mode_view|add_new_channel|toggle_ch_.*|del_ch_.*)$",
                ),
            ],
            WAITING_INPUT: [
                CallbackQueryHandler(wrap(editor.handle_button), pattern="^(goto_advanced|goto_main|cancel)$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, editor.receive_value),
            ],
            WAITING_COVER: [
                CallbackQueryHandler(wrap(editor.handle_button), pattern="^(goto_advanced|goto_main|cancel)$"),
                MessageHandler(filters.PHOTO, editor.receive_cover),
            ],
            WAITING_CHANNEL: [
                CallbackQueryHandler(
                    wrap(editor.handle_button), pattern="^(goto_advanced|goto_main|cancel|mode_view)$"
                ),
                MessageHandler((filters.TEXT & ~filters.COMMAND) | filters.FORWARDED, wrap(editor.receive_channel)),
            ],
            WAITING_SEARCH_QUERY: [
                CallbackQueryHandler(wrap(editor.handle_button), pattern="^cancel$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, search.receive_query),
            ],
            ConversationHandler.TIMEOUT: [MessageHandler(filters.ALL, timeout_entry)],
        },
        fallbacks=[CommandHandler("cancel", editor_cancel)],
        allow_reentry=True,
        conversation_timeout=3600,
        per_message=False,
    )


async def editor_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    registry: TaskRegistry = context.application.bot_data["registry"]
    session = data_of(context).pop("editor", None)
    if session is not None:
        session.cleanup(registry)
    await message_of(update).reply_text(get_text(user_of(update).id, "task_cancelled"))
    return ConversationHandler.END


async def timeout_entry(update: Update, context: ContextTypes.DEFAULT_TYPE):
    registry: TaskRegistry = context.application.bot_data["registry"]
    session = data_of(context).pop("editor", None)
    if session is not None:
        session.cleanup(registry)
        try:
            if session.panel_id:
                await context.bot.delete_message(session.chat_id, session.panel_id)
        except TelegramError:
            pass
    await message_of(update).reply_text(get_text(user_of(update).id, "timeout_msg"))
    return ConversationHandler.END


def build_settings_conversation() -> ConversationHandler:
    async def _channel_receiver(update: Update, context: ContextTypes.DEFAULT_TYPE):
        return await editor.receive_channel(update, context, registry=context.application.bot_data["registry"])

    return ConversationHandler(
        entry_points=[CommandHandler("settings", settings.settings_panel)],
        states={
            SETTINGS_MENU: [
                CallbackQueryHandler(
                    settings.settings_callback,
                    pattern="^(toggle_language|toggle_fast_mode|manage_channels_settings|toggle_ch_set_.*|del_ch_set_.*|mode_delete_settings|mode_view_settings|add_new_channel_settings|back_to_main_settings|close_settings|set_preset_.*)$",
                )
            ],
            WAITING_PRESET_VALUE: [
                CallbackQueryHandler(settings.settings_callback, pattern="^(back_to_main_settings|close_settings)$"),
                MessageHandler((filters.TEXT & ~filters.COMMAND) | filters.PHOTO, settings.receive_preset_value),
            ],
            WAITING_SETTINGS_CHANNEL: [
                CallbackQueryHandler(settings.settings_callback, pattern="^(manage_channels_settings|close_settings)$"),
                MessageHandler((filters.TEXT & ~filters.COMMAND) | filters.FORWARDED, _channel_receiver),
            ],
        },
        fallbacks=[CommandHandler("cancel", editor_cancel)],
        allow_reentry=True,
        per_message=False,
    )


def build_admin_conversation() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[CommandHandler("admin", admin.admin_panel)],
        states={
            ADMIN_MENU: [
                CallbackQueryHandler(
                    admin.admin_callback,
                    pattern="^(back_to_main|admin_lock_menu|add_lock_channel|unlock_.*|admin_adv_stats|admin_search_user|admin_broadcast|admin_backup|admin_clean|admin_restart|close_panel|ban_.*|unban_.*|msguser_.*|admin_today_users)$",
                )
            ],
            BROADCAST_REQUEST: [
                CallbackQueryHandler(admin.admin_callback, pattern="^(back_to_main|close_panel)$"),
                MessageHandler(filters.ALL & ~filters.COMMAND, admin.process_broadcast),
            ],
            WAITING_LOCK_CHANNEL: [
                CallbackQueryHandler(admin.admin_callback, pattern="^(admin_lock_menu|close_panel)$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, admin.set_lock_channel),
            ],
            WAITING_USER_ID: [
                CallbackQueryHandler(admin.admin_callback, pattern="^(back_to_main|close_panel)$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, admin.process_user_search),
            ],
            WAITING_DIRECT_MESSAGE: [
                CallbackQueryHandler(admin.admin_callback, pattern="^(back_to_main|close_panel)$"),
                MessageHandler(filters.ALL & ~filters.COMMAND, admin.send_direct_message),
            ],
        },
        fallbacks=[CommandHandler("cancel", admin.cancel_broadcast)],
        allow_reentry=True,
        per_message=False,
    )


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------


def build_application(cfg: Config) -> Application:
    builder = ApplicationBuilder().token(cfg.bot_token)
    if cfg.use_local_api:
        builder = (
            builder.base_url(f"{cfg.local_api_url}/bot").base_file_url(f"{cfg.local_api_url}/file/bot").local_mode(True)
        )
    application = (
        builder.read_timeout(60)
        .write_timeout(120)
        .connect_timeout(30)
        .pool_timeout(30)
        .concurrent_updates(True)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    registry = TaskRegistry(max_concurrent=cfg.max_concurrent_downloads)
    downloader = Downloader(
        DownloadOptions(cookies_file=cfg.cookies_file, max_playlist_entries=cfg.max_playlist_entries)
    )
    downloads = DownloadService(
        downloader,
        registry,
        cfg.download_path,
        max_upload_mb=cfg.max_upload_mb,
        max_playlist_entries=cfg.max_playlist_entries,
    )
    application.bot_data.update(
        {
            "config": cfg,
            "registry": registry,
            "downloads": downloads,
            "rate_limiter": RateLimiter(cfg.rate_limit_max_requests, cfg.rate_limit_window_seconds),
            "platform_flow": PlatformFlow(downloads, registry, cfg.admin_ids),
            "admin_ids": cfg.admin_ids,
            "download_root": cfg.download_path,
            "database_path": cfg.database_path,
            "shutdown_event": asyncio.Event(),
        }
    )

    application.add_handler(MessageHandler(filters.ALL, rate_limit_gate), group=-1)
    application.add_handler(CommandHandler("start", start.start))
    application.add_handler(CallbackQueryHandler(start.initial_language_selection, pattern="^set_lang_"))
    application.add_handler(CallbackQueryHandler(start.help_support_callback, pattern="^(help|support|back_start)$"))
    application.add_handler(CallbackQueryHandler(start.check_join_callback, pattern="^check_join_status$"))
    application.add_handler(ChatMemberHandler(start.chat_member_update, ChatMemberHandler.CHAT_MEMBER))
    application.add_handler(build_settings_conversation())
    application.add_handler(build_admin_conversation())
    application.add_handler(build_editor_conversation(registry))
    application.add_handler(InlineQueryHandler(inline.inline_query))
    application.add_error_handler(error_handler)
    return application


def main() -> None:
    cfg = load_config()
    setup_logging(cfg.log_level)

    if not audio.ffmpeg_available():
        logger.warning("ffmpeg/ffprobe missing: downloads and conversions will fail")
    cfg.download_path.mkdir(parents=True, exist_ok=True)
    init_database(str(cfg.database_path))

    from services.workspace import cleanup_stale_workspaces

    removed = cleanup_stale_workspaces(cfg.download_path, cfg.temp_file_ttl_hours)
    if removed:
        logger.info("Removed %d stale task workspace(s)", removed)

    application = build_application(cfg)
    logger.info("Starting NavaTag polling…")
    application.run_polling(allowed_updates=Update.ALL_TYPES, close_loop=False)


if __name__ == "__main__":
    main()
