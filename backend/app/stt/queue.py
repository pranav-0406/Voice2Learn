"""How many recordings are recognised at once.

Recognition keeps a processor busy for seconds. Without a limit, a class that speaks at the same
moment would fill every server thread, and lessons would stop loading for everyone.
"""

import asyncio
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

# How soon a waiting request notices its turn, or that the learner has gone.
CHECK_SECONDS = 0.05


class SpeechBusyError(Exception):
    """Raised when the queue is full. The same recording can be sent again."""


class ClientLeftError(Exception):
    """Raised when the learner went on speaking, stopped or left before their turn came."""


class SpeechQueue:
    """First come, first served. It belongs to one server process and its event loop."""

    def __init__(self, at_once: int, may_wait: int) -> None:
        self._at_once = at_once
        self._may_wait = may_wait
        self._running = 0
        self._line: deque[object] = deque()

    @asynccontextmanager
    async def place(self, has_left: Callable[[], Awaitable[bool]]) -> AsyncIterator[None]:
        if self._running + len(self._line) >= self._at_once + self._may_wait:
            raise SpeechBusyError
        ticket = object()
        self._line.append(ticket)
        try:
            while self._line[0] is not ticket or self._running >= self._at_once:
                await asyncio.sleep(CHECK_SECONDS)
                if await has_left():
                    raise ClientLeftError
        finally:
            self._line.remove(ticket)
        # Nothing can run between leaving the line and here, so the count is always right.
        self._running += 1
        try:
            yield
        finally:
            self._running -= 1
