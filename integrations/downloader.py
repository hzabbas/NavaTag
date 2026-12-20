"""yt-dlp adapter: the single place that configures extraction and download.

All option sets are built here so platforms cannot drift apart (ADR-0003).
Every method is synchronous; async wrappers run them in a worker thread.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yt_dlp

from errors import DownloadError
from logging_setup import get_logger

logger = get_logger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


@dataclass(frozen=True)
class DownloadOptions:
    cookies_file: Path | None = None
    max_playlist_entries: int = 20
    max_filesize: int | None = None
    socket_timeout: int = 20


class Downloader:
    """Thin, testable wrapper around ``yt_dlp.YoutubeDL``."""

    def __init__(self, options: DownloadOptions | None = None) -> None:
        self.options = options or DownloadOptions()

    def _base_opts(self) -> dict[str, Any]:
        opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "socket_timeout": self.options.socket_timeout,
            "noplaylist": False,
            "playlistend": self.options.max_playlist_entries,
            "http_headers": {"User-Agent": USER_AGENT},
            # Never let yt-dlp write into arbitrary locations.
            "paths": {},
        }
        if self.options.cookies_file and self.options.cookies_file.exists():
            opts["cookiefile"] = str(self.options.cookies_file)
        if self.options.max_filesize:
            opts["max_filesize"] = self.options.max_filesize
        return opts

    # -- metadata -------------------------------------------------------

    def fetch_info(self, url: str, *, flat: bool = False) -> dict[str, Any]:
        opts = self._base_opts()
        opts.update({"skip_download": True})
        if flat:
            opts["extract_flat"] = "in_playlist"
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as exc:
            raise DownloadError("extraction failed", detail=str(exc)) from exc
        if not info:
            raise DownloadError("no media information returned")
        return info

    async def fetch_info_async(self, url: str, *, flat: bool = False) -> dict[str, Any]:
        return await asyncio.to_thread(self.fetch_info, url, flat=flat)

    def search(self, query: str, limit: int = 15) -> list[dict[str, Any]]:
        opts = self._base_opts()
        opts.update({"skip_download": True, "extract_flat": "in_playlist"})
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                result = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
        except yt_dlp.utils.DownloadError as exc:
            raise DownloadError("search failed", detail=str(exc)) from exc
        entries = (result or {}).get("entries") or []
        return [e for e in entries if e and e.get("duration")]

    async def search_async(self, query: str, limit: int = 15) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self.search, query, limit)

    # -- download -------------------------------------------------------

    def download(
        self,
        url: str,
        output_stem: Path,
        *,
        quality: str = "320",
        progress_hook: Callable[[dict[str, Any]], None] | None = None,
    ) -> Path:
        """Download the best audio and convert it to MP3 at ``output_stem``.mp3."""
        opts = self._base_opts()
        opts.update(
            {
                "format": "bestaudio/best",
                "outtmpl": f"{output_stem}.%(ext)s",
                "writethumbnail": True,
                "postprocessors": [
                    {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": quality},
                    {"key": "FFmpegMetadata", "add_metadata": True},
                    {"key": "EmbedThumbnail", "already_have_thumbnail": False},
                ],
                "postprocessor_args": {"ffmpeg": ["-id3v2_version", "3"]},
            }
        )
        if progress_hook is not None:
            opts["progress_hooks"] = [progress_hook]
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
        except yt_dlp.utils.DownloadError as exc:
            raise DownloadError("download failed", detail=str(exc)) from exc

        expected = output_stem.with_suffix(".mp3")
        if not expected.exists():
            candidates = list(output_stem.parent.glob(output_stem.name + ".*"))
            audio = [
                c for c in candidates if c.suffix.lower() in {".mp3", ".m4a", ".opus", ".ogg", ".webm", ".wav", ".flac"}
            ]
            if not audio:
                raise DownloadError("download produced no audio file")
            expected = audio[0]
        return expected

    async def download_async(
        self,
        url: str,
        output_stem: Path,
        *,
        quality: str = "320",
        progress_hook: Callable[[dict[str, Any]], None] | None = None,
    ) -> Path:
        return await asyncio.to_thread(self.download, url, output_stem, quality=quality, progress_hook=progress_hook)
