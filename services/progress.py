"""Progress reporting for downloads and uploads.

A ``ProgressReporter`` owns one Telegram status message and edits it at most
once every ``interval`` seconds. It is updated from worker threads through a
thread-safe ``notify`` method that schedules edits on the event loop and keeps
at most one edit in flight (no unbounded pending coroutines).
"""

from __future__ import annotations

import asyncio
import math
import time
from dataclasses import dataclass, field
from typing import Any

from logging_setup import get_logger

logger = get_logger(__name__)


def format_size(size: float | int | None) -> str:
    if not size or size < 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    index = min(int(math.floor(math.log(size, 1024))), len(units) - 1) if size >= 1 else 0
    return f"{round(size / math.pow(1024, index), 2)} {units[index]}"


def format_time(seconds: float | None) -> str:
    if not seconds or seconds < 0:
        return "00:00"
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


@dataclass
class ProgressState:
    operation: str = "Processing"
    title: str = "Unknown"
    source: str = "Unknown"
    status: str = "Starting..."
    total: int = 0
    done: int = 0
    speed: float = 0
    eta: float = 0
    started: float = field(default_factory=time.monotonic)
    finished: bool = False
    cancelled: bool = False


class ProgressReporter:
    def __init__(self, bot, chat_id: int, message_id: int | None = None, *, interval: float = 2.0) -> None:
        self.bot = bot
        self.chat_id = chat_id
        self.message_id = message_id
        self.interval = interval
        self.state = ProgressState()
        self._last_edit = 0.0
        self._edit_in_flight = False
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    # -- text ------------------------------------------------------------

    def render(self) -> str:
        s = self.state
        sep = "━━━━━━━━━━━━━━━━━━━━"
        if s.cancelled:
            return f"{sep}\n❌ Cancelled\n{sep}"
        if s.finished:
            elapsed = max(time.monotonic() - s.started, 0.001)
            return (
                f"{sep}\n✅ Completed\n🎵 {s.title}\n📦 {format_size(s.total)}\n"
                f"⚡ {format_size(s.total / elapsed)}/s\n⏱ {format_time(elapsed)}\n{sep}"
            )
        percent = min(100, max(0, int(s.done / s.total * 100))) if s.total else 0
        bar = "█" * (percent // 10) + "░" * (10 - percent // 10)
        return (
            f"{sep}\n🚀 {s.operation}\n🎵 {s.title}\n🌐 {s.source}\n"
            f"📦 {format_size(s.done)} / {format_size(s.total)}\n⚡ {format_size(s.speed)}/s\n"
            f"📈 {percent}%\n{bar}\n⏱ ETA {format_time(s.eta)}\n"
            f"🕒 {format_time(time.monotonic() - s.started)}\n🔄 {s.status}\n{sep}"
        )

    # -- edits -----------------------------------------------------------

    async def _edit(self) -> None:
        try:
            if self.message_id:
                await self.bot.edit_message_text(
                    chat_id=self.chat_id, message_id=self.message_id, text=self.render()
                )
            else:
                message = await self.bot.send_message(chat_id=self.chat_id, text=self.render())
                self.message_id = message.message_id
        except Exception as exc:  # noqa: BLE001 - progress must never break the task
            logger.debug("Progress edit failed: %s", exc)
        finally:
            self._edit_in_flight = False

    def _schedule_edit(self) -> None:
        if self._edit_in_flight or self._loop is None or self._loop.is_closed():
            return
        self._edit_in_flight = True
        asyncio.run_coroutine_threadsafe(self._edit(), self._loop)

    async def force_update(self) -> None:
        self._last_edit = time.monotonic()
        await self._edit()

    # -- thread-safe updates (called from yt-dlp hooks) -------------------

    def notify(
        self,
        *,
        done: int | None = None,
        total: int | None = None,
        speed: float | None = None,
        eta: float | None = None,
        status: str | None = None,
    ) -> None:
        s = self.state
        if done is not None:
            s.done = done
        if total:
            s.total = total
        if speed is not None:
            s.speed = speed
        if eta is not None:
            s.eta = eta
        if status:
            s.status = status
        now = time.monotonic()
        if now - self._last_edit >= self.interval:
            self._last_edit = now
            self._schedule_edit()

    def yt_dlp_hook(self, data: dict[str, Any]) -> None:
        if data.get("status") == "downloading":
            self.notify(
                done=data.get("downloaded_bytes", 0),
                total=data.get("total_bytes") or data.get("total_bytes_estimate", 0),
                speed=data.get("speed") or 0,
                eta=data.get("eta") or 0,
                status="Downloading...",
            )
        elif data.get("status") == "finished":
            total = data.get("total_bytes") or self.state.total or data.get("downloaded_bytes", 0)
            self.notify(done=total, total=total, speed=0, eta=0, status="Processing...")

    # -- terminal states --------------------------------------------------

    async def complete(self) -> None:
        self.state.finished = True
        self.state.eta = 0
        await self.force_update()

    async def cancel(self) -> None:
        self.state.cancelled = True
        await self.force_update()


class UploadReader:
    """File wrapper reporting upload progress to a ``ProgressReporter``.

    PTB reads the file object synchronously from the event loop, so updates here
    are cheap attribute writes plus a throttled scheduled edit.
    """

    def __init__(self, path: str, reporter: ProgressReporter) -> None:
        import os

        self._file = open(path, "rb")
        self._size = os.path.getsize(path)
        self._uploaded = 0
        self.reporter = reporter
        s = reporter.state
        s.operation = "Uploading"
        s.status = "Uploading to Telegram..."
        s.total = self._size
        s.done = 0
        s.started = time.monotonic()

    def read(self, size: int = -1) -> bytes:
        data = self._file.read(size)
        if data:
            self._uploaded += len(data)
            self.reporter.notify(done=self._uploaded, status="Uploading to Telegram...")
        return data

    def seek(self, offset: int, whence: int = 0) -> int:
        if offset == 0 and whence == 0:
            self._uploaded = 0
            self.reporter.state.done = 0
        return self._file.seek(offset, whence)

    def __getattr__(self, name: str):
        return getattr(self._file, name)

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> UploadReader:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
