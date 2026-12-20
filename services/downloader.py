"""The single download pipeline used by every platform (ADR-0003).

Flow: validate URL -> fetch preview metadata -> (user confirms) -> acquire a
task slot -> download into a per-task workspace -> return ``DownloadedMedia``
for the editor or direct delivery. Cleanup is the caller's job through
``DownloadedMedia.workspace``.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from errors import DownloadError, UrlRejected
from integrations.downloader import Downloader
from integrations.url_guard import UrlValidationError, validate_platform_url
from logging_setup import get_logger
from services.progress import ProgressReporter
from services.tasks import TaskRegistry
from services.workspace import TaskWorkspace

logger = get_logger(__name__)


@dataclass
class MediaPreview:
    platform: str
    url: str
    title: str
    uploader: str = "Unknown"
    duration: int = 0
    view_count: int = 0
    thumbnail: str | None = None
    is_playlist: bool = False
    entry_count: int = 1
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def duration_text(self) -> str:
        minutes, seconds = divmod(int(self.duration or 0), 60)
        return f"{minutes}:{seconds:02d}"


@dataclass
class DownloadedMedia:
    platform: str
    title: str
    path: Path
    workspace: TaskWorkspace
    preview: MediaPreview


def _clean_title(title: str) -> str:
    cleaned = "".join(c for c in (title or "") if c.isalnum() or c in " -_()[].")
    return cleaned.strip()[:120] or "audio"


class DownloadService:
    def __init__(
        self,
        downloader: Downloader,
        registry: TaskRegistry,
        download_root: Path,
        *,
        max_upload_mb: int = 2000,
        max_playlist_entries: int = 20,
    ) -> None:
        self.downloader = downloader
        self.registry = registry
        self.download_root = Path(download_root)
        self.max_upload_mb = max_upload_mb
        self.max_playlist_entries = max_playlist_entries

    # -- validation / preview ---------------------------------------------

    def validate(self, raw_url: str) -> str:
        try:
            return validate_platform_url(raw_url).url
        except UrlValidationError as exc:
            raise UrlRejected(str(exc)) from exc

    async def preview(self, raw_url: str) -> MediaPreview:
        url = self.validate(raw_url)
        info = await self.downloader.fetch_info_async(url)
        entries = info.get("entries")
        if entries or info.get("_type") == "playlist":
            entries = entries or []
            return MediaPreview(
                platform="playlist",
                url=url,
                title=info.get("title") or "Playlist",
                uploader=info.get("uploader") or "Unknown",
                thumbnail=info.get("thumbnail"),
                is_playlist=True,
                entry_count=len(entries) or int(info.get("playlist_count") or 0),
            )
        return MediaPreview(
            platform=info.get("extractor_key", "").lower() or "media",
            url=url,
            title=(info.get("title") or "Unknown").replace("\n", " ")[:80],
            uploader=info.get("uploader") or info.get("channel") or "Unknown",
            duration=int(info.get("duration") or 0),
            view_count=int(info.get("view_count") or 0),
            thumbnail=info.get("thumbnail"),
        )

    # -- download ---------------------------------------------------------

    async def download(
        self,
        user_id: int,
        preview: MediaPreview,
        *,
        quality: str = "320",
        reporter: ProgressReporter | None = None,
    ) -> DownloadedMedia:
        """Download one media item into a fresh workspace.

        Raises:
            QuotaExceeded / TaskAlreadyActive: if the user already has a task.
            DownloadError: on extraction failure.
        """
        if not self.registry.try_start(user_id, task_id=preview.url[:40], task_type=preview.platform):
            from errors import TaskAlreadyActive

            raise TaskAlreadyActive("user already has an active task")

        workspace = TaskWorkspace(self.download_root)
        await self.registry.acquire_slot()
        try:
            stem = workspace.file(_clean_title(preview.title))
            if reporter is not None:
                reporter.bind_loop(asyncio.get_running_loop())
                reporter.state.title = preview.title
                reporter.state.source = preview.platform
                reporter.state.operation = "Downloading"
            path = await self.downloader.download_async(
                preview.url,
                stem,
                quality=quality,
                progress_hook=reporter.yt_dlp_hook if reporter is not None else None,
            )
            size_mb = path.stat().st_size / (1024 * 1024)
            if size_mb > self.max_upload_mb:
                raise DownloadError(f"file is {size_mb:.0f} MB, above the {self.max_upload_mb} MB limit")
            return DownloadedMedia(
                platform=preview.platform,
                title=preview.title,
                path=path,
                workspace=workspace,
                preview=preview,
            )
        except Exception:
            workspace.cleanup()
            raise
        finally:
            self.registry.release_slot()

    async def search(self, query: str, limit: int = 15) -> list[dict[str, Any]]:
        return await self.downloader.search_async(query, limit)
