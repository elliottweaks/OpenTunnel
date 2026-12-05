"""Core MCP server lifecycle manager coordinating subprocesses, discovery, and health."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, datetime
from typing import Any

from opentunnel.application.events import AppState
from opentunnel.configuration.settings import LogLevel
from opentunnel.core.health_monitor import HealthMonitor
from opentunnel.core.process_manager import ServerRuntimeInfo
from opentunnel.mcp.client import McpClientError, McpStdioClient, ToolInvocationResult


class ServerManager:
    """Orchestrates live stdio MCP server processes, tool discovery, and health checks."""

    def __init__(
        self,
        state: AppState,
        *,
        health_interval_seconds: float = 15.0,
        session_poll_interval_seconds: float = 1.0,
    ) -> None:
        self._state = state
        self._session_poll_interval_seconds = session_poll_interval_seconds
        self._clients: dict[str, McpStdioClient] = {}
        self._starting_clients: dict[str, McpStdioClient] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._health_monitor = HealthMonitor(
            self._check_all_running_health,
            interval_seconds=health_interval_seconds,
        )

    def _lock_for(self, server_id: str) -> asyncio.Lock:
        lock = self._locks.get(server_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[server_id] = lock
        return lock

    def runtime_info(self, server_id: str) -> ServerRuntimeInfo:
        """Return live runtime info for the specified server ID."""
        return self._state.runtime_info(server_id)

    async def start_server(
        self,
        server_id: str,
        *,
        timeout_seconds: float = 15.0,
    ) -> ServerRuntimeInfo:
        """Start a configured MCP server, initialize its MCP session, and discover tools."""
        async with self._lock_for(server_id):
            config = self._state.get_server(server_id)
            existing = self._clients.get(server_id)
            if existing is not None and existing.is_connected:
                return self._state.runtime_info(server_id)

            client = McpStdioClient(
                config,
                on_unexpected_exit=lambda reason: self._handle_unexpected_exit(server_id, reason),
                health_poll_interval=self._session_poll_interval_seconds,
            )
            self._starting_clients[server_id] = client
            self._state.set_runtime_info(
                ServerRuntimeInfo(server_id=server_id, state="starting", healthy=False)
            )
            self._state.log("INFO", "Servers", f"Starting MCP server '{config.name}'...")

            try:
                discovery = await client.start(timeout_seconds=timeout_seconds)
            except asyncio.CancelledError:
                self._starting_clients.pop(server_id, None)
                with contextlib.suppress(Exception):
                    await asyncio.shield(client.stop())
                self._state.set_runtime_info(
                    ServerRuntimeInfo(server_id=server_id, state="stopped", healthy=False)
                )
                self._state.log(
                    "INFO", "Servers", f"Cancelled startup for MCP server '{config.name}'."
                )
                raise
            except Exception as exc:
                self._starting_clients.pop(server_id, None)
                error_msg = str(exc)
                failed_info = ServerRuntimeInfo(
                    server_id=server_id,
                    state="error",
                    last_error=error_msg,
                    healthy=False,
                )
                self._state.set_runtime_info(failed_info)
                self._state.log("ERROR", "Servers", error_msg)
                raise McpClientError(error_msg) from exc

            self._starting_clients.pop(server_id, None)
            now = datetime.now(UTC)
            self._clients[server_id] = client
            running_info = ServerRuntimeInfo(
                server_id=server_id,
                state="running",
                discovery=discovery,
                last_error=None,
                started_at=now,
                last_health_check_at=now,
                healthy=True,
            )
            self._state.set_runtime_info(running_info)
            self._state.log(
                "INFO",
                "Servers",
                (
                    f"Started MCP server '{config.name}' "
                    f"(protocol={discovery.protocol_version}, tools={len(discovery.tools)})."
                ),
            )
            for tool in discovery.tools:
                for warning in tool.schema_warnings:
                    self._state.log(
                        "WARNING",
                        "Discovery",
                        f"Server '{config.name}' tool '{tool.name}': {warning}",
                    )
            self._health_monitor.start()
            return running_info

    async def stop_server(
        self,
        server_id: str,
        *,
        timeout_seconds: float = 5.0,
    ) -> ServerRuntimeInfo:
        """Gracefully stop a running or starting MCP server and release its subprocess."""
        # If startup is in progress, stop the starting client immediately to unblock start_server.
        starting_client = self._starting_clients.pop(server_id, None)
        if starting_client is not None:
            await starting_client.stop(timeout_seconds=timeout_seconds)

        async with self._lock_for(server_id):
            client = self._clients.pop(server_id, None)
            server_name = self._safe_server_name(server_id)

            if client is not None:
                self._state.set_runtime_info(
                    ServerRuntimeInfo(
                        server_id=server_id,
                        state="stopping",
                        discovery=client.discovery,
                        healthy=False,
                    )
                )
                await client.stop(timeout_seconds=timeout_seconds)
                self._state.log("INFO", "Servers", f"Stopped MCP server '{server_name}'.")
            elif starting_client is not None:
                self._state.log(
                    "INFO", "Servers", f"Aborted startup for MCP server '{server_name}'."
                )

            stopped_info = ServerRuntimeInfo(server_id=server_id, state="stopped", healthy=False)
            self._state.set_runtime_info(stopped_info)
            if not self._clients:
                await self._health_monitor.stop()
            return stopped_info

    async def restart_server(
        self,
        server_id: str,
        *,
        timeout_seconds: float = 15.0,
    ) -> ServerRuntimeInfo:
        """Stop and re-launch a configured MCP server."""
        await self.stop_server(server_id)
        return await self.start_server(server_id, timeout_seconds=timeout_seconds)

    async def call_tool(
        self,
        server_id: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        timeout_seconds: float = 30.0,
    ) -> ToolInvocationResult:
        """Invoke a discovered tool on a running MCP server."""
        client = self._clients.get(server_id)
        if client is None or not client.is_connected:
            server_name = self._safe_server_name(server_id)
            raise McpClientError(f"MCP server '{server_name}' is not running.")

        server_name = self._safe_server_name(server_id)
        result = await client.call_tool(
            tool_name,
            arguments=arguments,
            timeout_seconds=timeout_seconds,
        )
        level: LogLevel = "WARNING" if result.is_error else "INFO"
        self._state.log(
            level,
            "MCP",
            f"Invoked tool '{tool_name}' on '{server_name}' (is_error={result.is_error}).",
        )
        return result

    async def check_health(self, server_id: str, *, timeout_seconds: float = 5.0) -> bool:
        """Run an explicit MCP ping health check for a running server."""
        client = self._clients.get(server_id)
        if client is None or not client.is_connected:
            return False

        ok = await client.ping(timeout_seconds=timeout_seconds)
        current = self._state.runtime_info(server_id)
        if current.state == "running":
            self._state.set_runtime_info(
                ServerRuntimeInfo(
                    server_id=server_id,
                    state="running",
                    discovery=current.discovery,
                    last_error=None if ok else "Health ping did not respond in time.",
                    started_at=current.started_at,
                    last_health_check_at=datetime.now(UTC),
                    healthy=ok,
                )
            )
        return ok

    async def stop_all(self, *, timeout_seconds: float = 5.0) -> None:
        """Gracefully terminate all running and starting MCP servers and stop monitoring."""
        await self._health_monitor.stop()
        active_ids = list(set(self._clients.keys()) | set(self._starting_clients.keys()))
        if not active_ids:
            return
        await asyncio.gather(
            *(
                self.stop_server(server_id, timeout_seconds=timeout_seconds)
                for server_id in active_ids
            ),
            return_exceptions=True,
        )

    async def _check_all_running_health(self) -> None:
        running_ids = list(self._clients.keys())
        if not running_ids:
            return
        await asyncio.gather(
            *(self.check_health(server_id) for server_id in running_ids),
            return_exceptions=True,
        )

    def _handle_unexpected_exit(self, server_id: str, reason: str) -> None:
        self._clients.pop(server_id, None)
        self._state.set_runtime_info(
            ServerRuntimeInfo(
                server_id=server_id,
                state="error",
                last_error=reason,
                healthy=False,
            )
        )
        self._state.log("ERROR", "Servers", reason)

    def _safe_server_name(self, server_id: str) -> str:
        try:
            return self._state.get_server(server_id).name
        except KeyError:
            return server_id
