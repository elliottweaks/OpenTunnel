"""Lightweight periodic health monitor for running MCP server sessions."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable

HealthCheckFn = Callable[[], Awaitable[None]]


class HealthMonitor:
    """Periodically invokes an async health check callback without busy polling."""

    def __init__(
        self,
        check_callback: HealthCheckFn,
        *,
        interval_seconds: float = 15.0,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("Health check interval must be greater than zero.")
        self._check_callback = check_callback
        self._interval_seconds = interval_seconds
        self._stop_event: asyncio.Event | None = None
        self._task: asyncio.Task[None] | None = None

    @property
    def is_running(self) -> bool:
        """Return True while the background monitor loop is active."""
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        """Start the periodic health monitoring task on the running event loop."""
        if self.is_running:
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._loop(), name="opentunnel-health-monitor")

    async def stop(self) -> None:
        """Stop the periodic health monitor cleanly."""
        if self._stop_event is not None:
            self._stop_event.set()
        task = self._task
        self._task = None
        if task is not None:
            if not task.done():
                task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def _loop(self) -> None:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self._interval_seconds)
                return
            except TimeoutError:
                pass
            if self._stop_event.is_set():
                return
            with contextlib.suppress(Exception):
                await self._check_callback()
