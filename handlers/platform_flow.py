"""Platform download flow shared by YouTube, Instagram, TikTok, SoundCloud and Spotify.

One implementation of: validate -> preview -> download -> (edit panel | direct send).
Platform modules only provide extraction tweaks and preview formatting.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import urllib.request
from dataclasses import dataclass

from telegram import Update
from telegram.ext import ContextTypes, ConversationHandler

from database.user_repository import get_custom_caption, get_selected_channels
from errors import DownloadError, NavaTagError, UrlRejected
from handlers.common import SELECT_ACTION, answer, chat_of, data_of, message_of, query_of, safe_edit, user_of
from locales import get_text
from logging_setup import get_logger
from services.delivery import deliver_to_channels, send_audio
from services.downloader import DownloadedMedia, DownloadService, MediaPreview
from services.progress import ProgressReporter
from services.tasks import TaskRegistry
from ui.keyboards import platform_menu
from ui.markdown import md

logger = get_logger(__name__)


def _spotify_oembed(url: str) -> dict:
    """Public Spotify oEmbed metadata (no credentials required)."""
    request = urllib.request.Request(
        f"https://open.spotify.com/oembed?url={url}", headers={"User-Agent": "Mozilla/5.0"}
    )
    try:
        # Fixed https host (open.spotify.com); the user URL is only a query value.
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        logger.info("Spotify oEmbed failed: %s", exc)
        return {}


@dataclass(frozen=True)
class PlatformSpec:
    """What a platform module contributes beyond the shared pipeline."""

    callback_prefix: str  # e.g. "ytdl_"
    locale_prefix: str  # e.g. "yt"
    data_key: str  # context.user_data key for the preview


PLATFORM_SPECS = {
    "youtube": PlatformSpec("ytdl_", "yt", "preview_youtube"),
    "instagram": PlatformSpec("igdl_", "ig", "preview_instagram"),
    "tiktok": PlatformSpec("tkdl_", "tk", "preview_tiktok"),
    "soundcloud": PlatformSpec("scdl_", "sc", "preview_soundcloud"),
    "spotify": PlatformSpec("spdl_", "sp", "preview_spotify"),
}


def _callback_regex(prefix: str) -> str:
    return f"^{prefix}(edit|dir)_(320|128)$"


class PlatformFlow:
    """Handler object holding the shared dependencies."""

    def __init__(
        self,
        downloads: DownloadService,
        registry: TaskRegistry,
        admin_ids: frozenset[int],
        *,
        spotify_search: bool = False,
    ) -> None:
        self.downloads = downloads
        self.registry = registry
        self.admin_ids = admin_ids
        self.spotify_search = spotify_search

    # -- entry point -----------------------------------------------------

    async def handle_link(self, update: Update, context: ContextTypes.DEFAULT_TYPE, platform: str):
        user_id = user_of(update).id
        raw = message_of(update).text or ""
        spec = PLATFORM_SPECS[platform]
        status = await message_of(update).reply_text(get_text(user_id, f"{spec.locale_prefix}_fetching"))
        try:
            if platform == "spotify":
                preview = await self._spotify_preview(raw)
            else:
                preview = await self.downloads.preview(raw)
        except UrlRejected:
            await safe_edit(status, text=get_text(user_id, "url_rejected"))
            return ConversationHandler.END
        except DownloadError as exc:
            logger.info("Preview failed for %s: %s", platform, exc.detail or exc)
            await safe_edit(status, text=get_text(user_id, f"{spec.locale_prefix}_error"))
            return ConversationHandler.END

        store = data_of(context)
        store[spec.data_key] = preview
        store["platform"] = platform
        caption = self._caption(user_id, platform, preview)
        markup = platform_menu(get_text_for(user_id), spec.locale_prefix if platform != "soundcloud" else "sc")
        if platform == "spotify":
            caption += "\n" + get_text(user_id, "spotify_source_note")

        try:
            if preview.thumbnail:
                await message_of(update).reply_photo(
                    photo=preview.thumbnail, caption=caption, reply_markup=markup, parse_mode="Markdown"
                )
            else:
                await message_of(update).reply_text(caption, reply_markup=markup, parse_mode="Markdown")
        except Exception:  # thumbnail URL may be invalid
            await message_of(update).reply_text(caption, reply_markup=markup, parse_mode="Markdown")
        await _delete(status)
        return SELECT_ACTION

    def _caption(self, user_id: int, platform: str, preview: MediaPreview) -> str:
        prefix = PLATFORM_SPECS[platform].locale_prefix
        if platform == "spotify":
            return f"🎵 **{md(preview.title)}**\n👤 {md(preview.uploader)}\n⏱ {preview.duration_text}"
        key = f"{prefix}_track_panel" if not preview.is_playlist else f"{prefix}_playlist_panel"
        text = get_text(user_id, key)
        if text == key:  # no platform-specific panel: generic
            return (
                f"🎬 **{md(preview.title)}**\n"
                f"👤 {md(preview.uploader)}\n"
                f"⏱ {preview.duration_text}\n"
                f"👁 {preview.view_count:,}"
            )
        fields = {
            "title": md(preview.title),
            "channel": md(preview.uploader),
            "artist": md(preview.uploader),
            "duration": preview.duration_text,
            "views": preview.view_count,
            "likes": 0,
            "genre": "-",
            "plays": preview.view_count,
            "creator": md(preview.uploader),
            "tracks": preview.entry_count,
        }
        try:
            return text.format(**fields)
        except (KeyError, IndexError, ValueError):
            return text

    async def _spotify_preview(self, raw_url: str) -> MediaPreview:
        """Spotify provides metadata only; the audio is matched on YouTube."""
        url = self.downloads.validate(raw_url)
        info = await asyncio.to_thread(_spotify_oembed, url)
        title = (info.get("title") or "").split(" - song")[0].split(" | Spotify")[0].strip()
        if not title:
            raise DownloadError("could not read Spotify metadata")
        matches = await self.downloads.search(f"{title} audio", limit=1)
        if not matches:
            raise DownloadError("no YouTube match for Spotify track")
        match = matches[0]
        match_url = match.get("webpage_url") or match.get("url") or f"https://www.youtube.com/watch?v={match.get('id')}"
        return MediaPreview(
            platform="spotify",
            url=match_url,
            title=title,
            uploader=match.get("uploader") or match.get("channel") or "Unknown",
            duration=int(match.get("duration") or 0),
            thumbnail=info.get("thumbnail_url") or match.get("thumbnail"),
        )

    # -- callback ----------------------------------------------------------

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = query_of(update)
        await answer(query)
        user_id = user_of(update).id
        store = data_of(context)
        platform = store.get("platform")
        if platform is None:
            await query.edit_message_reply_markup(reply_markup=None)
            if query.message is not None and hasattr(query.message, "reply_text"):
                await query.message.reply_text(get_text(user_id, "bot_reset"))
            return ConversationHandler.END

        spec = PLATFORM_SPECS[platform]
        preview: MediaPreview | None = store.get(spec.data_key)
        if preview is None:
            if query.message is not None and hasattr(query.message, "reply_text"):
                await query.message.reply_text(get_text(user_id, "bot_reset"))
            return ConversationHandler.END

        _, mode, quality = (query.data or "").split("_")
        with contextlib.suppress(Exception):  # best-effort: the panel may already be gone
            await query.edit_message_reply_markup(reply_markup=None)

        if preview.is_playlist:
            return await self._playlist(update, context, preview, quality, mode)

        status = await context.bot.send_message(chat_of(update).id, "🚀 Initiating...")
        reporter = ProgressReporter(context.bot, chat_of(update).id, status.message_id)
        reporter.state.source = platform
        try:
            media = await self.downloads.download(user_id, preview, quality=quality, reporter=reporter)
        except NavaTagError as exc:
            logger.info("Download failed (%s): %s", type(exc).__name__, exc)
            await safe_edit(status, text=get_text(user_id, "yt_error"))
            self.registry.finish(user_id)
            return ConversationHandler.END
        try:
            await reporter.complete()
            if mode == "dir":
                await self._direct_send(update, context, media, reporter)
                return ConversationHandler.END

            # Hand the downloaded file to the editor as a proper session.
            from handlers.editor import EditorSession, show_panel

            data = data_of(context)
            data["editor"] = EditorSession(
                user_id=user_id,
                chat_id=chat_of(update).id,
                audio_path=media.path,
                workspace=media.workspace,
                filename=media.path.name,
            )
            await _delete(status)
            await show_panel(update, context, first=True)
            return SELECT_ACTION
        finally:
            if mode == "dir":
                media.workspace.cleanup()
                self.registry.finish(user_id)

    async def _direct_send(self, update, context, media: DownloadedMedia, reporter: ProgressReporter) -> None:
        user_id = user_of(update).id
        chat_id = chat_of(update).id
        caption = get_custom_caption(user_id)
        try:
            await send_audio(
                context.bot,
                chat_id,
                media.path,
                filename=media.path.name,
                reporter=reporter,
                caption=caption,
                title=media.title,
            )
        except Exception as exc:
            logger.warning("Direct send failed: %s", exc)
            await context.bot.send_message(chat_id, get_text(user_id, "send_error").format(e=type(exc).__name__))
            return
        channels = get_selected_channels(user_id)
        if channels:
            sent, failed = await deliver_to_channels(
                context.bot, channels, media.path, filename=media.path.name, caption=caption
            )
            if sent:
                await context.bot.send_message(chat_id, get_text(user_id, "fast_sent_channels").format(count=sent))
            if failed:
                logger.warning("Failed channels: %s", failed)

    async def _playlist(self, update, context, preview: MediaPreview, quality: str, mode: str):
        """Download a playlist entry by entry with a hard cap."""
        user_id = user_of(update).id
        chat_id = chat_of(update).id
        max_entries = self.downloads.max_playlist_entries
        status = await context.bot.send_message(
            chat_id, get_text(user_id, "playlist_started").format(total=preview.entry_count)
        )
        entries = await self.downloads.downloader.fetch_info_async(preview.url)
        items = [e for e in (entries.get("entries") or []) if e][:max_entries]
        ok = failed = 0
        for index, entry in enumerate(items, start=1):
            entry_url = entry.get("webpage_url") or entry.get("url")
            if not entry_url:
                failed += 1
                continue
            item_preview = MediaPreview(
                platform=preview.platform,
                url=entry_url,
                title=entry.get("title") or f"track {index}",
            )
            try:
                media = await self.downloads.download(user_id, item_preview, quality=quality)
                try:
                    await send_audio(context.bot, chat_id, media.path, filename=media.path.name, title=media.title)
                finally:
                    media.workspace.cleanup()
                ok += 1
            except NavaTagError as exc:
                logger.info("Playlist entry %s failed: %s", index, exc)
                failed += 1
            finally:
                self.registry.finish(user_id)
            with contextlib.suppress(Exception):  # best-effort progress update
                await status.edit_text(get_text(user_id, "sc_pl_progress").format(current=index, total=len(items)))
        if preview.entry_count > max_entries:
            await context.bot.send_message(chat_id, get_text(user_id, "download_capped").format(max=max_entries))
        await status.edit_text(get_text(user_id, "playlist_done").format(ok=ok, failed=failed))
        return ConversationHandler.END


def get_text_for(user_id: int):
    return lambda key, **kw: get_text(user_id, key, **kw)


async def _delete(message) -> None:
    with contextlib.suppress(Exception):  # best-effort
        await message.delete()
