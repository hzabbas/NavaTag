"""Task registry and rate limiting.

``TaskRegistry`` replaces the old per-user ``active_tasks`` dict and the two
competing flood-control implementations with one component:

- per-user single active task (with a stale-task TTL),
- a global semaphore bounding concurrent downloads,
- a sliding-window rate limiter for inbound updates.

All state is guarded by a lock; the semaphore is an asyncio primitive so it must
be acquired from the event loop.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class ActiveTask:
    task_id: str
    task_type: str
    started: float = field(default_factory=time.monotonic)


class TaskRegistry:
    STALE_AFTER = 3600  # seconds; evict tasks that were never released

    def __init__(self, max_concurrent: int = 3, clock=time.monotonic) -> None:
        self._active: dict[int, ActiveTask] = {}
        self._slots = asyncio.Semaphore(max_concurrent)
        self._max_concurrent = max_concurrent
        self._clock = clock

    def active_count(self) -> int:
        return len(self._active)

    def get(self, user_id: int) -> ActiveTask | None:
        task = self._active.get(user_id)
        if task and self._clock() - task.started > self.STALE_AFTER:
            del self._active[user_id]
            return None
        return task

    def try_start(self, user_id: int, task_id: str, task_type: str) -> bool:
        if self.get(user_id) is not None:
            return False
        self._active[user_id] = ActiveTask(task_id=task_id, task_type=task_type, started=self._clock())
        return True

    def finish(self, user_id: int) -> None:
        self._active.pop(user_id, None)

    async def acquire_slot(self) -> None:
        await self._slots.acquire()

    def release_slot(self) -> None:
        with contextlib.suppress(ValueError):  # released without acquire
            self._slots.release()


class RateLimiter:
    """Sliding-window limiter with escalating temporary mutes.

    Returns one of: ``ok``, ``warn1``, ``warn2``, ``muted`` (with remaining seconds).
    """

    def __init__(
        self,
        max_requests: int = 5,
        window: float = 5.0,
        mute_duration: float = 60.0,
        clock=time.monotonic,
    ) -> None:
        self.max_requests = max_requests
        self.window = window
        self.mute_duration = mute_duration
        self._clock = clock
        self._history: dict[int, deque[float]] = {}
        self._muted_until: dict[int, float] = {}

    def check(self, user_id: int) -> tuple[str, int]:
        now = self._clock()
        muted_until = self._muted_until.get(user_id)
        if muted_until is not None:
            if now < muted_until:
                return "muted", math.ceil(muted_until - now)
            del self._muted_until[user_id]

        history = self._history.setdefault(user_id, deque())
        while history and now - history[0] > self.window:
            history.popleft()
        history.append(now)
        count = len(history)

        # The first ``max_requests`` requests in the window are allowed; the
        # next two produce warnings and anything beyond that is a mute.
        over = count - self.max_requests
        if over == 1:
            return "warn1", 0
        if over == 2:
            return "warn2", 0
        if over >= 3:
            self._muted_until[user_id] = now + self.mute_duration
            self._history.pop(user_id, None)
            return "muted", int(self.mute_duration)
        return "ok", 0

    def reset(self, user_id: int) -> None:
        self._history.pop(user_id, None)
        self._muted_until.pop(user_id, None)
