"""Real end-to-end integration tests for the authenticated MCP Streamable HTTP gateway."""

from __future__ import annotations

import asyncio
import contextlib
import socket
import sys
from pathlib import Path

import httpx2
import pytest
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client

from opentunnel.application.events import AppState
from opentunnel.configuration.settings import ServerConfig
from opentunnel.core.connection_manager import ConnectionManager
from opentunnel.core.server_manager import ServerManager
from opentunnel.gateway.server import GatewayError, GatewayServer
from opentunnel.gateway.session_registry import SessionRegistry
from opentunnel.mcp.proxy import McpProxy
from opentunnel.security.authentication import TokenAuthenticator
from opentunnel.security.credentials import InMemoryCredentialStore

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_SERVER = REPO_ROOT / "examples" / "example_mcp_server.py"


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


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


def _build_gateway_stack(
    *,
    max_sessions: int | None = 128,
    session_idle_timeout: float | None = 1800.0,
) -> tuple[
    AppState,
    ServerManager,
    TokenAuthenticator,
    SessionRegistry,
    ConnectionManager,
    GatewayServer,
    str,
]:
    state = AppState()
    server_manager = ServerManager(
        state,
        health_interval_seconds=60.0,
        session_poll_interval_seconds=0.3,
    )
    authenticator = TokenAuthenticator(InMemoryCredentialStore())
    token = authenticator.generate_token()
    state.set_auth_token_configured(True)
    registry = SessionRegistry(
        session_idle_timeout_seconds=session_idle_timeout,
        max_sessions=max_sessions,
    )
    conn_mgr = ConnectionManager()
    proxy = McpProxy(state, server_manager, registry)
    gateway = GatewayServer(
        state=state,
        proxy=proxy,
        authenticator=authenticator,
        session_registry=registry,
        connection_manager=conn_mgr,
        session_idle_timeout=session_idle_timeout,
        max_sessions=max_sessions,
    )
    return state, server_manager, authenticator, registry, conn_mgr, gateway, token


async def _raw_initialize_http(
    client: httpx2.AsyncClient,
    url: str,
    token: str,
) -> tuple[int, str | None]:
    """Perform a raw MCP initialize POST and return (status_code, mcp_session_id)."""
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "raw-test-client", "version": "1.0"},
        },
    }
    resp = await client.post(
        url,
        json=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        },
    )
    return resp.status_code, resp.headers.get("mcp-session-id")


async def test_streamable_http_auth_routing_and_cross_route_session_isolation() -> None:
    """Real MCP Streamable HTTP client authenticates, routes tools, and blocks session reuse."""
    state, server_manager, _auth, _reg, conn_mgr, gateway, token = _build_gateway_stack()
    alpha = state.add_server(
        _make_example_server("Alpha MCP", env_vars={"OPENTUNNEL_DEMO_TAG": "alpha-http"})
    )
    beta = state.add_server(
        _make_example_server("Beta MCP", env_vars={"OPENTUNNEL_DEMO_TAG": "beta-http"})
    )
    port = _free_loopback_port()
    base_url = f"http://127.0.0.1:{port}"

    try:
        await server_manager.start_server(alpha.server_id, timeout_seconds=15.0)
        await server_manager.start_server(beta.server_id, timeout_seconds=15.0)
        info = await gateway.start(host="127.0.0.1", port=port)
        assert info.state == "running"
        assert state.gateway_running is True

        # 1. Verify /health and /mcp require valid bearer auth
        async with httpx2.AsyncClient() as http:
            for endpoint in ("/health", "/mcp", f"/servers/{alpha.server_id}/mcp"):
                r_missing = await http.get(f"{base_url}{endpoint}")
                assert r_missing.status_code == 401
                assert "Bearer" in r_missing.headers.get("www-authenticate", "")
                assert token not in r_missing.text

                r_wrong = await http.get(
                    f"{base_url}{endpoint}",
                    headers={"Authorization": "Bearer ot_wrongtoken_0123456789abcdef"},
                )
                assert r_wrong.status_code == 401

            r_health = await http.get(
                f"{base_url}/health",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r_health.status_code == 200
            assert r_health.json()["running_servers"] == 2

        # 2. Real MCP Streamable HTTP client on aggregated /mcp
        async with (
            httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as mcp_http,
            streamable_http_client(f"{base_url}/mcp", http_client=mcp_http) as streams,
            ClientSession(streams[0], streams[1]) as session,
        ):
            init_res = await session.initialize()
            assert init_res.capabilities.tools is not None
            assert init_res.capabilities.tools.list_changed is True
            assert init_res.capabilities.resources is None
            assert init_res.capabilities.prompts is None

            tools = {t.name for t in (await session.list_tools()).tools}
            assert "alpha_mcp__echo" in tools
            assert "beta_mcp__add_numbers" in tools

            res_echo = await session.call_tool("alpha_mcp__echo", {"message": "via-http"})
            assert isinstance(res_echo, types.CallToolResult)
            assert res_echo.is_error is False
            assert "via-http" in str(res_echo.content)

            res_add = await session.call_tool("beta_mcp__add_numbers", {"a": 14, "b": 28})
            assert isinstance(res_add, types.CallToolResult)
            assert res_add.is_error is False
            assert "42" in str(res_add.content)

            assert conn_mgr.active_session_count >= 1

        # 3. Real MCP Streamable HTTP client on per-server /servers/{alpha}/mcp
        async with (
            httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as scoped_http,
            streamable_http_client(
                f"{base_url}/servers/{alpha.server_id}/mcp", http_client=scoped_http
            ) as streams,
            ClientSession(streams[0], streams[1]) as session,
        ):
            await session.initialize()
            scoped_tools = {t.name for t in (await session.list_tools()).tools}
            assert {"echo", "add_numbers", "server_info", "failing_tool"} <= scoped_tools
            assert "beta_mcp__echo" not in scoped_tools

            res_info = await session.call_tool("server_info", {})
            assert isinstance(res_info, types.CallToolResult)
            assert res_info.structured_content is not None
            assert res_info.structured_content["demo_tag"] == "alpha-http"

        # 4. Cross-route & cross-server session reuse over actual HTTP GET/POST/DELETE
        async with httpx2.AsyncClient() as http:
            status_a, sid_a = await _raw_initialize_http(
                http, f"{base_url}/servers/{alpha.server_id}/mcp", token
            )
            assert status_a == 200
            assert sid_a is not None

            headers_reuse = {
                "Authorization": f"Bearer {token}",
                "Mcp-Session-Id": sid_a,
                "Accept": "application/json, text/event-stream",
            }
            list_payload = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}

            # Reuse /servers/alpha/mcp session on /mcp -> rejected 404 on POST, GET, DELETE
            assert (
                await http.post(f"{base_url}/mcp", json=list_payload, headers=headers_reuse)
            ).status_code == 404
            assert (await http.get(f"{base_url}/mcp", headers=headers_reuse)).status_code == 404
            assert (await http.delete(f"{base_url}/mcp", headers=headers_reuse)).status_code == 404

            # Reuse /servers/alpha/mcp session on /servers/beta/mcp -> rejected 404
            assert (
                await http.post(
                    f"{base_url}/servers/{beta.server_id}/mcp",
                    json=list_payload,
                    headers=headers_reuse,
                )
            ).status_code == 404

            # Unknown session ID -> rejected 404
            unknown_headers = {**headers_reuse, "Mcp-Session-Id": "nonexistent-session-9999"}
            assert (
                await http.post(f"{base_url}/mcp", json=list_payload, headers=unknown_headers)
            ).status_code == 404

            # Clean DELETE on original route succeeds and archives session
            assert (
                await http.delete(
                    f"{base_url}/servers/{alpha.server_id}/mcp", headers=headers_reuse
                )
            ).status_code in (200, 202, 204)
    finally:
        await gateway.stop()
        await server_manager.stop_all()


async def test_token_rotation_and_revocation_terminate_sessions_and_sse_streams() -> None:
    """Rotating or revoking credentials terminates open SSE streams and invalidates old sessions."""
    state, server_manager, _auth, _reg, conn_mgr, gateway, old_token = _build_gateway_stack()
    srv = state.add_server(_make_example_server("Steady MCP"))
    port = _free_loopback_port()
    base_url = f"http://127.0.0.1:{port}"

    try:
        await server_manager.start_server(srv.server_id, timeout_seconds=15.0)
        await gateway.start(host="127.0.0.1", port=port)

        async with httpx2.AsyncClient(timeout=10.0) as http:
            status_code, old_sid = await _raw_initialize_http(http, f"{base_url}/mcp", old_token)
            assert status_code == 200
            assert old_sid is not None

            # Open an active SSE GET stream on the established session
            sse_opened = asyncio.Event()
            sse_closed = asyncio.Event()

            async def _hold_sse_stream() -> None:
                try:
                    async with http.stream(
                        "GET",
                        f"{base_url}/mcp",
                        headers={
                            "Authorization": f"Bearer {old_token}",
                            "Mcp-Session-Id": old_sid,
                            "Accept": "text/event-stream",
                        },
                    ) as resp:
                        assert resp.status_code == 200
                        sse_opened.set()
                        async for _chunk in resp.aiter_bytes():
                            pass
                except Exception:
                    pass
                finally:
                    sse_closed.set()

            sse_task = asyncio.create_task(_hold_sse_stream())
            await asyncio.wait_for(sse_opened.wait(), timeout=5.0)
            # Wait briefly for monitoring to register the live SSE stream
            for _ in range(25):
                if conn_mgr.active_sse_stream_count >= 1:
                    break
                await asyncio.sleep(0.05)
            assert conn_mgr.active_sse_stream_count >= 1

            # Rotate token -> active SSE stream terminates, old token -> 401, old SID -> 404
            new_token = await gateway.rotate_token_safely()
            assert new_token != old_token
            await asyncio.wait_for(sse_closed.wait(), timeout=5.0)
            await sse_task
            assert gateway.is_running is True
            assert conn_mgr.active_session_count == 0
            assert conn_mgr.active_sse_stream_count == 0

            # Old token rejected with 401
            r_old = await http.get(
                f"{base_url}/health",
                headers={"Authorization": f"Bearer {old_token}"},
            )
            assert r_old.status_code == 401

            # New token + old session ID rejected with 404 (forces fresh session)
            r_old_sid = await http.post(
                f"{base_url}/mcp",
                json={"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}},
                headers={
                    "Authorization": f"Bearer {new_token}",
                    "Mcp-Session-Id": old_sid,
                    "Accept": "application/json, text/event-stream",
                },
            )
            assert r_old_sid.status_code == 404

        # Fresh MCP client with new token works seamlessly
        async with (
            httpx2.AsyncClient(headers={"Authorization": f"Bearer {new_token}"}) as new_http,
            streamable_http_client(f"{base_url}/mcp", http_client=new_http) as streams,
            ClientSession(streams[0], streams[1]) as session,
        ):
            await session.initialize()
            res = await session.call_tool("steady_mcp__echo", {"message": "post-rotation"})
            assert isinstance(res, types.CallToolResult)
            assert "post-rotation" in str(res.content)

            # Revoke token -> stops gateway & terminates active sessions
            await gateway.revoke_token_safely()
            assert gateway.is_running is False
            assert conn_mgr.active_session_count == 0
            assert conn_mgr.active_sse_stream_count == 0

        # Cannot restart gateway without a configured token
        with pytest.raises(GatewayError, match="not configured"):
            await gateway.start(host="127.0.0.1", port=port)
    finally:
        await gateway.stop()
        await server_manager.stop_all()


async def test_concurrent_http_clients_upstream_crash_recovery_and_disconnects() -> None:
    """Concurrent HTTP clients, upstream crash recovery, and abrupt SSE disconnect work safely."""
    state, server_manager, _auth, _reg, conn_mgr, gateway, token = _build_gateway_stack()
    healthy = state.add_server(_make_example_server("Healthy HTTP MCP"))
    crashing = state.add_server(
        _make_example_server("Crash HTTP MCP", extra_args=("--crash-after-ms", "700"))
    )
    port = _free_loopback_port()
    base_url = f"http://127.0.0.1:{port}"

    try:
        await server_manager.start_server(healthy.server_id, timeout_seconds=15.0)
        await gateway.start(host="127.0.0.1", port=port)

        async def _run_client(client_idx: int) -> str:
            async with (
                httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http_client,
                streamable_http_client(f"{base_url}/mcp", http_client=http_client) as streams,
                ClientSession(streams[0], streams[1]) as session,
            ):
                await session.initialize()
                res = await session.call_tool(
                    "healthy_http_mcp__echo", {"message": f"client-{client_idx}"}
                )
                assert isinstance(res, types.CallToolResult)
                assert res.is_error is False
                return str(res.content)

        outputs = await asyncio.gather(*(_run_client(i) for i in range(4)))
        for idx, text in enumerate(outputs):
            assert f"client-{idx}" in text

        # Start crashing upstream -> verify crash isolates healthy upstream & restart recovers
        await server_manager.start_server(crashing.server_id, timeout_seconds=15.0)
        for _ in range(40):
            if state.runtime_info(crashing.server_id).state == "error":
                break
            await asyncio.sleep(0.2)
        assert state.runtime_info(crashing.server_id).state == "error"

        # Healthy upstream still serves over HTTP without restarting gateway
        assert "client-99" in await _run_client(99)

        # Abrupt SSE disconnect decrements active_sse_stream_count cleanly back to 0
        async with httpx2.AsyncClient(timeout=10.0) as http:
            status_code, sid = await _raw_initialize_http(http, f"{base_url}/mcp", token)
            assert status_code == 200
            assert sid is not None

            async def _abrupt_sse() -> None:
                async with http.stream(
                    "GET",
                    f"{base_url}/mcp",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Mcp-Session-Id": sid,
                        "Accept": "text/event-stream",
                    },
                ) as resp:
                    assert resp.status_code == 200
                    await asyncio.sleep(30.0)

            sse_task = asyncio.create_task(_abrupt_sse())
            for _ in range(30):
                if conn_mgr.active_sse_stream_count >= 1:
                    break
                await asyncio.sleep(0.05)
            assert conn_mgr.active_sse_stream_count >= 1

            sse_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await sse_task

            for _ in range(40):
                if conn_mgr.active_sse_stream_count == 0:
                    break
                await asyncio.sleep(0.05)
            assert conn_mgr.active_sse_stream_count == 0
    finally:
        await gateway.stop()
        await server_manager.stop_all()


async def test_gateway_port_conflict_restart_and_socket_cleanup() -> None:
    """Port conflicts fail cleanly, restarts create fresh managers, and stop releases the socket."""
    _state, server_manager, _auth, _reg, _conn, gateway, token = _build_gateway_stack()
    port = _free_loopback_port()

    # Occupy the port to force a real bind conflict
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    blocker.bind(("127.0.0.1", port))
    blocker.listen(1)

    try:
        with pytest.raises(GatewayError, match="Failed to bind"):
            await gateway.start(host="127.0.0.1", port=port)
        assert gateway.runtime_info.state == "error"
        assert gateway.is_running is False
    finally:
        blocker.close()

    # Start -> stop -> verify socket released -> restart cleanly with fresh session manager
    try:
        await gateway.start(host="127.0.0.1", port=port)
        assert gateway.is_running is True
        await gateway.stop()
        assert gateway.is_running is False

        # Socket must be immediately bindable again (no leaked socket)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", port))

        # Second start verifies a fresh StreamableHTTPSessionManager is constructed
        await gateway.start(host="127.0.0.1", port=port)
        async with httpx2.AsyncClient() as http:
            resp = await http.get(
                f"http://127.0.0.1:{port}/health",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code == 200
    finally:
        await gateway.stop()
        await server_manager.stop_all()


async def test_session_capacity_limit_concurrent_boundary_and_delete_recovery() -> None:
    """Gateway enforces max_sessions atomically under concurrent initializes and frees on DELETE."""
    from opentunnel.mcp.sdk_compat import get_active_session_ids

    _state, server_manager, _auth, registry, conn_mgr, gateway, token = _build_gateway_stack(
        max_sessions=2,
        session_idle_timeout=60.0,
    )
    port = _free_loopback_port()
    await gateway.start(host="127.0.0.1", port=port)
    base_url = f"http://127.0.0.1:{port}"

    try:
        async with httpx2.AsyncClient() as http:
            # Launch 5 simultaneous opening POST /mcp requests against max_sessions=2
            results = await asyncio.gather(
                *(_raw_initialize_http(http, f"{base_url}/mcp", token) for _ in range(5))
            )
            succeeded = [sid for status, sid in results if status == 200 and sid is not None]
            rejected = [status for status, _ in results if status == 503]

            assert len(succeeded) == 2
            assert len(rejected) == 3

            # Official SDK, SessionRegistry, and ConnectionManager must all match exactly
            assert gateway._session_manager is not None
            sdk_ids = get_active_session_ids(gateway._session_manager)
            assert sdk_ids == frozenset(succeeded)
            assert registry.session_ids() == frozenset(succeeded)
            assert conn_mgr.active_session_ids() == frozenset(succeeded)

            # Explicit DELETE frees one slot -> a 3rd client can now initialize cleanly
            del_resp = await http.delete(
                f"{base_url}/mcp",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Mcp-Session-Id": succeeded[0],
                },
            )
            assert del_resp.status_code in (200, 204)
            assert succeeded[0] not in registry.session_ids()
            assert succeeded[0] not in conn_mgr.active_session_ids()

            status_3, sid_3 = await _raw_initialize_http(http, f"{base_url}/mcp", token)
            assert status_3 == 200 and sid_3 is not None
            assert len(registry.session_ids()) == 2
            assert get_active_session_ids(gateway._session_manager) == registry.session_ids()
    finally:
        await gateway.stop()
        await server_manager.stop_all()


async def test_coordinated_idle_expiry_preserves_active_sessions_and_restarts_cleanly() -> None:
    """Idle sessions expire consistently across SDK/registries while active SSE sessions survive."""
    from opentunnel.mcp.sdk_compat import get_active_session_ids

    _state, server_manager, _auth, registry, conn_mgr, gateway, token = _build_gateway_stack(
        max_sessions=8,
        session_idle_timeout=0.35,
    )
    port = _free_loopback_port()
    await gateway.start(host="127.0.0.1", port=port)
    base_url = f"http://127.0.0.1:{port}"

    try:
        async with httpx2.AsyncClient() as http:
            # Session 1: initialized and left completely idle (no GET SSE stream, no requests)
            status_idle, idle_sid = await _raw_initialize_http(http, f"{base_url}/mcp", token)
            assert status_idle == 200 and idle_sid is not None

            # Session 2: initialized AND holds an active persistent GET SSE stream
            status_active, active_sid = await _raw_initialize_http(http, f"{base_url}/mcp", token)
            assert status_active == 200 and active_sid is not None

            sse_open = asyncio.Event()

            async def _hold_active_sse() -> None:
                async with http.stream(
                    "GET",
                    f"{base_url}/mcp",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "text/event-stream",
                        "Mcp-Session-Id": active_sid,
                    },
                    timeout=10.0,
                ) as resp:
                    assert resp.status_code == 200
                    sse_open.set()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        async for _ in resp.aiter_bytes():
                            pass

            sse_task = asyncio.create_task(_hold_active_sse())
            await asyncio.wait_for(sse_open.wait(), timeout=5.0)

            try:
                # Wait for idle_sid to expire via SDK idle_scope + coordinated sweeper
                for _ in range(30):
                    if (
                        idle_sid not in registry.session_ids()
                        and idle_sid not in conn_mgr.active_session_ids()
                    ):
                        break
                    await asyncio.sleep(0.05)

                assert gateway._session_manager is not None
                sdk_ids = get_active_session_ids(gateway._session_manager)

                # Idle session must be gone from SDK, SessionRegistry, and ConnectionManager
                assert idle_sid not in sdk_ids
                assert idle_sid not in registry.session_ids()
                assert idle_sid not in conn_mgr.active_session_ids()
                assert any(
                    rec.close_reason == "idle_timeout"
                    for rec in conn_mgr.snapshot().historical_sessions
                )

                # Reusing expired idle_sid returns 404
                reused = await http.post(
                    f"{base_url}/mcp",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                        "Accept": "application/json, text/event-stream",
                        "Mcp-Session-Id": idle_sid,
                    },
                    json={"jsonrpc": "2.0", "id": 9, "method": "tools/list", "params": {}},
                )
                assert reused.status_code == 404

                # Active streaming session MUST still be preserved in SDK and registries!
                assert active_sid in sdk_ids
                assert active_sid in registry.session_ids()
                assert active_sid in conn_mgr.active_session_ids()
                assert conn_mgr.active_sse_stream_count >= 1

                # Active session can still invoke tools/list cleanly
                active_resp = await http.post(
                    f"{base_url}/mcp",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                        "Accept": "application/json, text/event-stream",
                        "Mcp-Session-Id": active_sid,
                    },
                    json={"jsonrpc": "2.0", "id": 10, "method": "tools/list", "params": {}},
                )
                assert active_resp.status_code == 200
            finally:
                sse_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await sse_task

            # Gateway shutdown while sweeper is running cleanly cancels sweeper and clears state
            assert gateway._sweeper_task is not None
            await gateway.stop()
            assert gateway._sweeper_task is None
            assert registry.session_ids() == frozenset()
            assert conn_mgr.active_session_count == 0
            assert conn_mgr.active_sse_stream_count == 0

            # Gateway restart creates a fresh sweeper and session manager cleanly
            await gateway.start(host="127.0.0.1", port=port)
            assert gateway._sweeper_task is not None
            assert not gateway._sweeper_task.done()
            status_new, new_sid = await _raw_initialize_http(http, f"{base_url}/mcp", token)
            assert status_new == 200 and new_sid is not None
    finally:
        await gateway.stop()
        await server_manager.stop_all()
