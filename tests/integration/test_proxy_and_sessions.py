"""Real end-to-end MCP proxy, session-isolation, and tool-list notification integration tests."""

from __future__ import annotations

import asyncio
import contextlib
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession, types
from mcp.server.runner import serve_loop
from mcp.shared.memory import create_client_server_memory_streams

from opentunnel.application.events import AppState
from opentunnel.configuration.settings import ServerConfig
from opentunnel.core.server_manager import ServerManager
from opentunnel.gateway.session_registry import (
    RoutingScope,
    SessionOwnershipError,
    SessionRegistry,
    bind_validated_session,
)
from opentunnel.mcp.proxy import McpProxy

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_SERVER = REPO_ROOT / "examples" / "example_mcp_server.py"


def _make_example_server(
    name: str,
    *,
    extra_args: tuple[str, ...] = (),
    env_vars: dict[str, str] | None = None,
) -> ServerConfig:
    return ServerConfig(
        name=name,
        executable=sys.executable,
        arguments=(str(EXAMPLE_SERVER), *extra_args),
        working_directory=str(REPO_ROOT),
        env_vars=env_vars or {},
    )


@contextlib.asynccontextmanager
async def _open_proxy_client_session(
    proxy: McpProxy,
    registry: SessionRegistry,
    *,
    session_id: str,
    scope: RoutingScope,
    token_generation: int = 1,
    notifications: list[str] | None = None,
) -> AsyncIterator[tuple[ClientSession, types.InitializeResult]]:
    """Connect a real official MCP ClientSession to OpenTunnelMcpServer bound to a scope."""
    bound = registry.register_session(
        session_id,
        scope=scope,
        token_generation=token_generation,
    )
    mcp_server = proxy.create_mcp_server()
    received = notifications if notifications is not None else []

    async def _message_handler(message: Any) -> None:
        method = getattr(message, "method", None)
        if isinstance(method, str):
            received.append(method)

    async with create_client_server_memory_streams() as (client_streams, server_streams):
        client_read, client_write = client_streams
        server_read, server_write = server_streams

        async def _drive_server() -> None:
            with bind_validated_session(bound):
                await serve_loop(
                    mcp_server,
                    server_read,
                    server_write,
                    lifespan_state=None,
                    session_id=session_id,
                )

        server_task = asyncio.create_task(_drive_server())
        try:
            async with ClientSession(
                client_read,
                client_write,
                message_handler=_message_handler,
            ) as client_session:
                init_result = await client_session.initialize()
                # Yield control briefly so notifications/initialized registers ServerSession.
                await asyncio.sleep(0.05)
                yield client_session, init_result
        finally:
            server_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await server_task
            registry.remove_session(session_id)


async def test_multi_upstream_routing_isolation_and_concurrent_sessions() -> None:
    """Real stdio upstreams route cleanly across aggregated and per-server MCP sessions."""
    state = AppState()
    manager = ServerManager(state, health_interval_seconds=60.0)
    registry = SessionRegistry()
    proxy = McpProxy(state, manager, registry)
    proxy.attach_event_loop(asyncio.get_running_loop())

    alpha = state.add_server(
        _make_example_server("Alpha MCP", env_vars={"OPENTUNNEL_DEMO_TAG": "alpha-tag"})
    )
    beta = state.add_server(
        _make_example_server("Beta MCP", env_vars={"OPENTUNNEL_DEMO_TAG": "beta-tag"})
    )

    try:
        await manager.start_server(alpha.server_id, timeout_seconds=15.0)
        await manager.start_server(beta.server_id, timeout_seconds=15.0)

        async with (
            _open_proxy_client_session(
                proxy, registry, session_id="sess-agg-001", scope=RoutingScope.aggregated()
            ) as (agg_client, agg_init),
            _open_proxy_client_session(
                proxy,
                registry,
                session_id="sess-alpha-002",
                scope=RoutingScope.for_server(alpha.server_id),
            ) as (alpha_client, _),
            _open_proxy_client_session(
                proxy,
                registry,
                session_id="sess-beta-003",
                scope=RoutingScope.for_server(beta.server_id),
            ) as (beta_client, _),
        ):
            # Honest capability advertisement
            assert agg_init.capabilities.tools is not None
            assert agg_init.capabilities.tools.list_changed is True
            assert agg_init.capabilities.resources is None
            assert agg_init.capabilities.prompts is None

            # Cross-route and cross-server validation rejected at registry level
            with pytest.raises(SessionOwnershipError) as exc_cross:
                registry.validate_request(
                    "sess-alpha-002", endpoint="/mcp", method="POST", token_generation=1
                )
            assert exc_cross.value.reason == "route_mismatch"

            with pytest.raises(SessionOwnershipError) as exc_other:
                registry.validate_request(
                    "sess-alpha-002",
                    endpoint=f"/servers/{beta.server_id}/mcp",
                    method="GET",
                    token_generation=1,
                )
            assert exc_other.value.reason == "route_mismatch"

            # Aggregated /mcp lists both servers' namespaced tools
            agg_tools = {tool.name for tool in (await agg_client.list_tools()).tools}
            assert "alpha_mcp__echo" in agg_tools
            assert "beta_mcp__echo" in agg_tools
            assert "alpha_mcp__add_numbers" in agg_tools
            assert "beta_mcp__add_numbers" in agg_tools

            # Per-server endpoints expose ONLY unmodified original tool names
            alpha_tools = {tool.name for tool in (await alpha_client.list_tools()).tools}
            assert {"echo", "add_numbers", "server_info", "failing_tool"} <= alpha_tools
            assert "beta_mcp__echo" not in alpha_tools

            # Concurrent invocations across all three sessions with zero cross-talk
            res_agg_a, res_agg_b, res_alpha, res_beta = await asyncio.gather(
                agg_client.call_tool("alpha_mcp__server_info", {}),
                agg_client.call_tool("beta_mcp__server_info", {}),
                alpha_client.call_tool("add_numbers", {"a": 10, "b": 5}),
                beta_client.call_tool("echo", {"message": "beta-only"}),
            )
            assert isinstance(res_agg_a, types.CallToolResult)
            assert isinstance(res_agg_b, types.CallToolResult)
            assert isinstance(res_alpha, types.CallToolResult)
            assert isinstance(res_beta, types.CallToolResult)
            assert res_agg_a.structured_content is not None
            assert res_agg_a.structured_content["demo_tag"] == "alpha-tag"
            assert res_agg_b.structured_content is not None
            assert res_agg_b.structured_content["demo_tag"] == "beta-tag"
            assert res_alpha.is_error is False
            assert "15" in str(res_alpha.content)
            assert res_beta.is_error is False
            assert "beta-only" in str(res_beta.content)
    finally:
        proxy.detach_event_loop()
        await manager.stop_all()


async def test_tool_list_notifications_on_start_stop_crash_and_restart() -> None:
    """Connected MCP clients receive tools/list_changed notifications on lifecycle transitions."""
    state = AppState()
    manager = ServerManager(
        state,
        health_interval_seconds=60.0,
        session_poll_interval_seconds=0.3,
    )
    registry = SessionRegistry()
    proxy = McpProxy(state, manager, registry)
    proxy.attach_event_loop(asyncio.get_running_loop())

    steady = state.add_server(_make_example_server("Steady MCP"))
    dynamic = state.add_server(_make_example_server("Dynamic MCP"))
    crashing = state.add_server(
        _make_example_server("Crash MCP", extra_args=("--crash-after-ms", "700"))
    )

    agg_notifs: list[str] = []
    steady_notifs: list[str] = []

    async def _wait_for_count(items: list[str], minimum: int, timeout: float = 5.0) -> None:
        deadline = asyncio.get_running_loop().time() + timeout
        while len(items) < minimum:
            if asyncio.get_running_loop().time() >= deadline:
                raise AssertionError(f"Expected >= {minimum} notifications, got {items!r}")
            await asyncio.sleep(0.05)

    try:
        await manager.start_server(steady.server_id, timeout_seconds=15.0)

        async with (
            _open_proxy_client_session(
                proxy,
                registry,
                session_id="sess-notif-agg",
                scope=RoutingScope.aggregated(),
                notifications=agg_notifs,
            ) as (agg_client, _),
            _open_proxy_client_session(
                proxy,
                registry,
                session_id="sess-notif-steady",
                scope=RoutingScope.for_server(steady.server_id),
                notifications=steady_notifs,
            ) as (steady_client, _),
        ):
            # 1. Start dynamic upstream -> aggregated client notified; unrelated steady client NOT
            await manager.start_server(dynamic.server_id, timeout_seconds=15.0)
            await _wait_for_count(agg_notifs, 1)
            assert agg_notifs[-1] == "notifications/tools/list_changed"
            assert steady_notifs == []
            assert "dynamic_mcp__echo" in {t.name for t in (await agg_client.list_tools()).tools}

            # 2. Stop dynamic upstream -> notification delivered and tools removed
            before_stop = len(agg_notifs)
            await manager.stop_server(dynamic.server_id)
            await _wait_for_count(agg_notifs, before_stop + 1)
            assert "dynamic_mcp__echo" not in {
                t.name for t in (await agg_client.list_tools()).tools
            }

            # 3. Restart dynamic upstream -> notification delivered and tools restored
            before_restart = len(agg_notifs)
            await manager.restart_server(dynamic.server_id, timeout_seconds=15.0)
            await _wait_for_count(agg_notifs, before_restart + 1)
            assert "dynamic_mcp__echo" in {t.name for t in (await agg_client.list_tools()).tools}

            # 4. Unexpected crash -> notification delivered on start and again on crash;
            #    steady upstream stays completely unaffected and callable!
            before_crash_start = len(agg_notifs)
            await manager.start_server(crashing.server_id, timeout_seconds=15.0)
            await _wait_for_count(agg_notifs, before_crash_start + 1)

            before_crash = len(agg_notifs)
            await _wait_for_count(agg_notifs, before_crash + 1, timeout=10.0)
            assert state.runtime_info(crashing.server_id).state == "error"
            assert "crash_mcp__echo" not in {t.name for t in (await agg_client.list_tools()).tools}

            # Calling crashed server fails cleanly; healthy steady server still succeeds
            crashed_res = await agg_client.call_tool("crash_mcp__echo", {"message": "nope"})
            assert isinstance(crashed_res, types.CallToolResult)
            assert crashed_res.is_error is True

            steady_res = await steady_client.call_tool("echo", {"message": "healthy"})
            assert isinstance(steady_res, types.CallToolResult)
            assert steady_res.is_error is False
            assert "healthy" in str(steady_res.content)
            # Ensure no resource/prompt notifications were ever emitted
            assert all(n == "notifications/tools/list_changed" for n in agg_notifs)
    finally:
        proxy.detach_event_loop()
        await manager.stop_all()
