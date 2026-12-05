"""Official MCP Python SDK stdio client managing a single server session lifecycle."""

from __future__ import annotations

import asyncio
import contextlib
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

from opentunnel import APP_NAME, __version__
from opentunnel.configuration.settings import ServerConfig
from opentunnel.logging.logger import redact_sensitive_text
from opentunnel.mcp.discovery import DiscoverySnapshot, discover_capabilities
from opentunnel.mcp.transports import build_stdio_server_parameters

if TYPE_CHECKING:
    from mcp import ClientSession

UnexpectedExitCallback = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class ToolInvocationResult:
    """Structured result from invoking a tool on a live MCP server."""

    tool_name: str
    is_error: bool
    content: tuple[dict[str, Any], ...]
    text_output: str
    structured_content: dict[str, Any] | None = None


class McpClientError(RuntimeError):
    """Explicit error raised when an MCP connection or protocol operation fails."""


class McpStdioClient:
    """Manages one stdio MCP server process and ClientSession in a single owning task.

    Entering and exiting the official SDK's `stdio_client` and `ClientSession`
    context managers within the same asyncio task guarantees clean AnyIO
    cancel-scope unwinding and prevents orphaned child processes on Windows.
    """

    def __init__(
        self,
        config: ServerConfig,
        *,
        on_unexpected_exit: UnexpectedExitCallback | None = None,
        health_poll_interval: float = 1.0,
    ) -> None:
        self._config = config
        self._on_unexpected_exit = on_unexpected_exit
        self._health_poll_interval = health_poll_interval

        self._session: ClientSession | None = None
        self._discovery: DiscoverySnapshot | None = None
        self._runner_task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None
        self._ready_future: asyncio.Future[DiscoverySnapshot] | None = None
        self._stopping = False

        self._stderr_path: Path | None = None
        self._stderr_file: TextIO | None = None

    @property
    def is_connected(self) -> bool:
        """Return True if the MCP session is active and the runner task is alive."""
        return (
            self._session is not None
            and self._runner_task is not None
            and not self._runner_task.done()
        )

    @property
    def discovery(self) -> DiscoverySnapshot | None:
        """Return the last discovery snapshot from this session."""
        return self._discovery

    async def start(self, *, timeout_seconds: float = 15.0) -> DiscoverySnapshot:
        """Launch the stdio MCP server, initialize the session, and discover tools."""
        if self.is_connected and self._discovery is not None:
            return self._discovery

        params = build_stdio_server_parameters(self._config)
        loop = asyncio.get_running_loop()
        self._stopping = False
        self._stop_event = asyncio.Event()
        self._ready_future = loop.create_future()

        self._stderr_path = self._allocate_stderr_path()
        self._runner_task = asyncio.create_task(
            self._run_session(params),
            name=f"opentunnel-mcp-{self._config.server_id}",
        )

        try:
            snapshot = await asyncio.wait_for(self._ready_future, timeout=timeout_seconds)
            return snapshot
        except asyncio.CancelledError:
            with contextlib.suppress(Exception):
                await asyncio.shield(self.stop())
            raise
        except TimeoutError as exc:
            await self.stop()
            stderr_note = self._format_stderr_suffix()
            raise McpClientError(
                self._redact(
                    f"Timed out after {timeout_seconds:.1f}s initializing MCP server "
                    f"'{self._config.name}'.{stderr_note}"
                )
            ) from exc
        except Exception as exc:
            await self.stop()
            if isinstance(exc, McpClientError):
                raise
            stderr_note = self._format_stderr_suffix()
            raise McpClientError(
                self._redact(
                    f"Failed to start MCP server '{self._config.name}': {exc}{stderr_note}"
                )
            ) from exc

    async def _run_session(self, params: Any) -> None:
        from mcp import ClientSession, types
        from mcp.client.stdio import stdio_client

        assert self._stop_event is not None
        assert self._ready_future is not None
        assert self._stderr_path is not None

        initialized = False
        try:
            with self._stderr_path.open("w+", encoding="utf-8") as stderr_file:
                self._stderr_file = stderr_file
                async with (
                    stdio_client(params, errlog=stderr_file) as (read_stream, write_stream),
                    ClientSession(
                        read_stream,
                        write_stream,
                        client_info=types.Implementation(name=APP_NAME, version=__version__),
                    ) as session,
                ):
                    init_result = await session.initialize()
                    snapshot = await discover_capabilities(session, init_result)
                    self._session = session
                    self._discovery = snapshot
                    initialized = True

                    if not self._ready_future.done():
                        self._ready_future.set_result(snapshot)

                    # Monitor session liveness until stop is requested or transport dies.
                    await self._monitor_until_stopped(session, self._stop_event)
        except asyncio.CancelledError:
            if not self._ready_future.done():
                self._ready_future.set_exception(
                    McpClientError(f"Startup cancelled for MCP server '{self._config.name}'.")
                )
            raise
        except Exception as exc:
            stderr_note = self._format_stderr_suffix()
            reason = self._redact(f"{exc}{stderr_note}".strip())
            if not self._ready_future.done():
                self._ready_future.set_exception(
                    McpClientError(
                        f"MCP server '{self._config.name}' exited during startup: {reason}"
                    )
                )
            elif initialized and not self._stopping and self._on_unexpected_exit is not None:
                self._on_unexpected_exit(
                    f"MCP server '{self._config.name}' terminated unexpectedly: {reason}"
                )
        finally:
            self._session = None
            self._stderr_file = None
            self._cleanup_stderr_path()

    async def _monitor_until_stopped(
        self,
        session: ClientSession,
        stop_event: asyncio.Event,
    ) -> None:
        while not stop_event.is_set():
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=self._health_poll_interval)
                return
            except TimeoutError:
                pass

            if stop_event.is_set():
                return

            try:
                await asyncio.wait_for(session.send_ping(), timeout=5.0)
            except Exception as exc:
                if not stop_event.is_set():
                    raise McpClientError(f"Server connection lost ({exc})") from exc
                return

    async def ping(self, *, timeout_seconds: float = 5.0) -> bool:
        """Send an MCP ping request to verify the live server is responsive."""
        if not self.is_connected or self._session is None:
            return False
        try:
            await asyncio.wait_for(self._session.send_ping(), timeout=timeout_seconds)
            return True
        except Exception:
            return False

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        timeout_seconds: float = 30.0,
    ) -> ToolInvocationResult:
        """Invoke a tool on the active MCP server and return structured output."""
        if not self.is_connected or self._session is None:
            raise McpClientError(f"MCP server '{self._config.name}' is not running.")

        try:
            raw_result = await asyncio.wait_for(
                self._session.call_tool(
                    name,
                    arguments=arguments or {},
                    read_timeout_seconds=timeout_seconds,
                ),
                timeout=timeout_seconds + 1.0,
            )
        except TimeoutError as exc:
            raise McpClientError(
                f"Tool '{name}' on '{self._config.name}' timed out after {timeout_seconds:.1f}s."
            ) from exc
        except Exception as exc:
            raise McpClientError(
                self._redact(f"Tool '{name}' invocation failed on '{self._config.name}': {exc}")
            ) from exc

        from mcp import types

        if not isinstance(raw_result, types.CallToolResult):
            raise McpClientError(
                f"Unexpected response type for tool '{name}': {type(raw_result).__name__}"
            )

        content_dicts: list[dict[str, Any]] = []
        text_chunks: list[str] = []
        for block in raw_result.content:
            dumped = block.model_dump(mode="json", by_alias=True, exclude_none=True)
            content_dicts.append(dumped)
            if isinstance(block, types.TextContent):
                text_chunks.append(block.text)

        structured = (
            dict(raw_result.structured_content)
            if raw_result.structured_content is not None
            else None
        )

        return ToolInvocationResult(
            tool_name=name,
            is_error=bool(raw_result.is_error),
            content=tuple(content_dicts),
            text_output="\n".join(text_chunks),
            structured_content=structured,
        )

    async def stop(self, *, timeout_seconds: float = 5.0) -> None:
        """Gracefully shut down the MCP session and terminate the child subprocess."""
        self._stopping = True
        if self._stop_event is not None:
            self._stop_event.set()

        task = self._runner_task
        if task is not None:
            if not task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(task), timeout=timeout_seconds)
                except TimeoutError:
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await asyncio.wait_for(task, timeout=3.0)
                except (asyncio.CancelledError, Exception):
                    pass
            else:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
            self._runner_task = None

        self._session = None
        self._cleanup_stderr_path()

    def read_stderr_tail(self, *, max_chars: int = 1000) -> str:
        """Return redacted tail of captured subprocess stderr output."""
        if self._stderr_path is None or not self._stderr_path.exists():
            return ""
        try:
            if self._stderr_file is not None and not self._stderr_file.closed:
                self._stderr_file.flush()
            text = self._stderr_path.read_text(encoding="utf-8", errors="replace").strip()
            if len(text) > max_chars:
                text = text[-max_chars:]
            return self._redact(text)
        except OSError:
            return ""

    def _redact(self, text: str) -> str:
        return redact_sensitive_text(text, extra_values=self._config.env_vars.values())

    def _format_stderr_suffix(self) -> str:
        tail = self.read_stderr_tail(max_chars=400)
        if not tail:
            return ""
        first_lines = " | ".join(line.strip() for line in tail.splitlines()[-3:] if line.strip())
        return f" (stderr: {first_lines})" if first_lines else ""

    def _allocate_stderr_path(self) -> Path:
        self._cleanup_stderr_path()
        fd, raw_path = tempfile.mkstemp(
            prefix=f"opentunnel-stderr-{self._config.server_id}-",
            suffix=".log",
        )
        os.close(fd)
        return Path(raw_path)

    def _cleanup_stderr_path(self) -> None:
        if self._stderr_path is not None:
            with contextlib.suppress(OSError):
                self._stderr_path.unlink(missing_ok=True)
            self._stderr_path = None
