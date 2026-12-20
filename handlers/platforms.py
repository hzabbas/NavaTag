"""Platform entry points.

Each platform is a thin wrapper over ``PlatformFlow``; host validation lives in
``integrations.url_guard`` and extraction in ``integrations.downloader``.
"""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from handlers.platform_flow import PlatformFlow


def _flow(context: ContextTypes.DEFAULT_TYPE) -> PlatformFlow:
    return context.application.bot_data["platform_flow"]


async def youtube(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _flow(context).handle_link(update, context, "youtube")


async def instagram(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _flow(context).handle_link(update, context, "instagram")


async def tiktok(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _flow(context).handle_link(update, context, "tiktok")


async def soundcloud(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _flow(context).handle_link(update, context, "soundcloud")


async def spotify(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _flow(context).handle_link(update, context, "spotify")


async def platform_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _flow(context).handle_callback(update, context)
