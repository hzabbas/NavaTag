"""Task registry, rate limiter and workspace tests."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from services.tasks import RateLimiter, TaskRegistry
from services.workspace import TaskWorkspace, cleanup_stale_workspaces


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_rate_limiter_escalates_and_mutes():
    clock = Clock()
    limiter = RateLimiter(max_requests=3, window=5, mute_duration=60, clock=clock)
    results = []
    for _ in range(7):
        clock.advance(0.1)
        results.append(limiter.check(1)[0])
    # 3 allowed, then two warnings, then a mute (repeated while muted).
    assert results == ["ok", "ok", "ok", "warn1", "warn2", "muted", "muted"]
    clock.advance(61)
    assert limiter.check(1)[0] == "ok"


def test_rate_limiter_is_per_user():
    clock = Clock()
    limiter = RateLimiter(max_requests=2, window=5, clock=clock)
    limiter.check(1)  # ok
    limiter.check(1)  # ok
    assert limiter.check(1)[0] == "warn1"  # user 1 is over the limit
    assert limiter.check(2)[0] == "ok"  # user 2 is unaffected


def test_rate_limiter_window_expiry():
    clock = Clock()
    limiter = RateLimiter(max_requests=2, window=5, clock=clock)
    assert limiter.check(1)[0] == "ok"
    assert limiter.check(1)[0] == "ok"
    assert limiter.check(1)[0] == "warn1"
    clock.advance(6)
    assert limiter.check(1)[0] == "ok"


def test_task_registry_single_task_per_user():
    registry = TaskRegistry(clock=Clock())
    assert registry.try_start(1, "a", "download") is True
    assert registry.try_start(1, "b", "download") is False
    registry.finish(1)
    assert registry.try_start(1, "c", "download") is True


def test_task_registry_evicts_stale_tasks():
    clock = Clock()
    registry = TaskRegistry(clock=clock)
    registry.try_start(1, "a", "download")
    clock.advance(TaskRegistry.STALE_AFTER + 1)
    assert registry.try_start(1, "b", "download") is True


async def test_task_registry_semaphore():
    registry = TaskRegistry(max_concurrent=1)
    await registry.acquire_slot()
    registry.release_slot()
    await registry.acquire_slot()  # would hang if the slot leaked
    registry.release_slot()


def test_workspace_isolated_and_cleaned(tmp_path: Path):
    ws1 = TaskWorkspace(tmp_path)
    ws2 = TaskWorkspace(tmp_path)
    assert ws1.path != ws2.path
    (ws1.path / "a.mp3").write_bytes(b"x")
    ws1.cleanup()
    assert not ws1.path.exists()
    assert ws2.path.exists()
    ws2.cleanup()


def test_workspace_rejects_traversal(tmp_path: Path):
    ws = TaskWorkspace(tmp_path)
    with pytest.raises(ValueError):
        ws.file("../escape.mp3")
    ws.cleanup()


def test_stale_cleanup_only_removes_old_dirs(tmp_path: Path):
    old = TaskWorkspace(tmp_path)
    new = TaskWorkspace(tmp_path)
    past = time.time() - 10 * 3600
    import os

    os.utime(old.path, (past, past))
    removed = cleanup_stale_workspaces(tmp_path, ttl_hours=6)
    assert removed == 1
    assert not old.path.exists()
    assert new.path.exists()
    new.cleanup()
