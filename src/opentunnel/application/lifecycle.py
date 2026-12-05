"""Dedicated background asyncio runtime thread for non-blocking GUI execution."""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import Coroutine
from concurrent.futures import Future
from typing import TYPE_CHECKING, TypeVar

from opentunnel.core.server_manager import ServerManager

if TYPE_CHECKING:
    from opentunnel.gateway.server import GatewayServer

T = TypeVar("T")


class AsyncRuntimeBridge:
    """Hosts a single background asyncio event loop for subprocess, MCP, and gateway tasks.

    Shutdown order is strictly enforced:
    1. Gateway shutdown (stops accepting requests & closes active MCP/SSE sessions)
    2. Upstream MCP server shutdown (terminates all stdio child processes)
    3. Asyncio runtime thread shutdown
    """

    def __init__(
        self,
        server_manager: ServerManager,
        gateway_server: GatewayServer | None = None,
    ) -> None:
        self._server_manager = server_manager
        self._gateway_server = gateway_server
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._closed = False

    @property
    def is_running(self) -> bool:
        """Return True when the background asyncio loop thread is active."""
        return self._thread is not None and self._thread.is_alive() and not self._closed

    def start(self) -> None:
        """Start the background asyncio loop thread if not already running."""
        with self._lock:
            if self.is_running:
                return
            self._closed = False
            self._ready.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="opentunnel-asyncio-runtime",
                daemon=True,
            )
            self._thread.start()
        self._ready.wait(timeout=5.0)

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            pending = [task for task in asyncio.all_tasks(loop) if not task.done()]
            for task in pending:
                task.cancel()
            if pending:
                with contextlib.suppress(Exception):
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            with contextlib.suppress(Exception):
                loop.run_until_complete(loop.shutdown_asyncgens())
            loop.close()

    def submit(self, coro: Coroutine[object, object, T]) -> Future[T]:
        """Schedule a coroutine on the background asyncio loop and return a Future."""
        if not self.is_running:
            self.start()
        assert self._loop is not None
        return asyncio.run_coroutine_threadsafe(coro, self._loop)

    def shutdown(self, *, timeout_seconds: float = 10.0) -> None:
        """Gracefully stop gateway, then all MCP servers, then the asyncio runtime thread."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            loop = self._loop
            thread = self._thread

        if loop is not None and loop.is_running():
            stop_future = asyncio.run_coroutine_threadsafe(
                self._ordered_shutdown(),
                loop,
            )
            with contextlib.suppress(Exception):
                stop_future.result(timeout=timeout_seconds)
            loop.call_soon_threadsafe(loop.stop)

        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout_seconds)

    async def _ordered_shutdown(self) -> None:
        if self._gateway_server is not None:
            with contextlib.suppress(Exception):
                await self._gateway_server.stop(reason="application_shutdown")
        await self._server_manager.stop_all()
