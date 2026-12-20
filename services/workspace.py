"""Per-task temporary workspaces (ADR-0004).

Each task gets ``<download_root>/<task_id>/`` so concurrent users can never
collide, and cleanup only ever deletes that task's directory.
"""

from __future__ import annotations

import os
import shutil
import time
import uuid
from pathlib import Path

from logging_setup import get_logger

logger = get_logger(__name__)


class TaskWorkspace:
    """A temporary directory owned by exactly one task."""

    def __init__(self, root: Path, task_id: str | None = None) -> None:
        self.root = Path(root)
        self.task_id = task_id or uuid.uuid4().hex
        self.path = self.root / self.task_id
        self.path.mkdir(parents=True, exist_ok=False)

    def file(self, name: str) -> Path:
        """Return a path inside the workspace, rejecting traversal."""
        candidate = (self.path / name).resolve()
        if self.path.resolve() not in candidate.parents and candidate != self.path.resolve():
            raise ValueError(f"unsafe filename: {name!r}")
        return candidate

    def url_for(self, name: str) -> str:
        return self.file(name).as_uri()

    def cleanup(self) -> None:
        """Delete the workspace. Errors are logged, never raised."""
        try:
            if self.path.exists():
                shutil.rmtree(self.path, ignore_errors=False)
        except OSError as exc:
            logger.warning("Could not remove workspace %s: %s", self.path, exc)

    def __enter__(self) -> TaskWorkspace:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.cleanup()


def cleanup_stale_workspaces(root: Path, ttl_hours: int, now: float | None = None) -> int:
    """Delete task directories older than ``ttl_hours``. Returns the count removed."""
    root = Path(root)
    if not root.exists():
        return 0
    cutoff = (now if now is not None else time.time()) - ttl_hours * 3600
    removed = 0
    for entry in root.iterdir():
        try:
            if entry.is_dir() and entry.stat().st_mtime < cutoff:
                shutil.rmtree(entry, ignore_errors=True)
                removed += 1
        except OSError as exc:
            logger.warning("Stale cleanup failed for %s: %s", entry, exc)
    return removed
