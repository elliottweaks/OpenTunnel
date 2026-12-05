"""Compatibility tests verifying mcp 2.3.x adapter assumptions stay valid."""

from __future__ import annotations

import importlib.metadata

import pytest
from mcp.server.connection import Connection
from mcp.server.lowlevel.server import Server
from mcp.server.session import ServerSession
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager

from opentunnel.mcp.sdk_compat import (
    SUPPORTED_MCP_MINOR,
    McpSdkCompatibilityError,
    extract_connection_session_id,
    get_active_session_ids,
    terminate_session_manager_transports,
    terminate_session_transport,
    verify_sdk_compatibility,
)


def test_pinned_mcp_sdk_version_is_verified_2_3_series() -> None:
    """Verify the installed MCP SDK satisfies the pinned 2.3.x compatibility contract."""
    version = importlib.metadata.version("mcp")
    parts = [int(p) for p in version.split(".")[:2]]
    assert tuple(parts) == SUPPORTED_MCP_MINOR

    server: Server[None] = Server("compat-verify")
    manager = StreamableHTTPSessionManager(app=server)
    assert verify_sdk_compatibility(manager) == version


def test_extract_connection_session_id_reads_sdk_connection() -> None:
    """extract_connection_session_id extracts session_id from a real mcp 2.3.x ServerSession."""

    class _DummyOutbound:
        pass

    conn = Connection.for_loop(_DummyOutbound(), session_id="sdk-compat-session-123")  # type: ignore[arg-type]
    session = ServerSession(_DummyOutbound(), conn)  # type: ignore[arg-type]

    assert extract_connection_session_id(session) == "sdk-compat-session-123"


async def test_terminate_session_manager_transports_handles_real_manager() -> None:
    """terminate_session_manager_transports cleanly terminates active transports on real manager."""
    server: Server[None] = Server("compat-test")
    manager = StreamableHTTPSessionManager(app=server)

    class _FakeTransport:
        def __init__(self) -> None:
            self.terminated = False

        async def terminate(self) -> None:
            self.terminated = True

    t1 = _FakeTransport()
    t2 = _FakeTransport()
    manager._server_instances["s1"] = t1  # type: ignore[assignment]
    manager._server_instances["s2"] = t2  # type: ignore[assignment]

    assert get_active_session_ids(manager) == frozenset({"s1", "s2"})
    assert await terminate_session_transport(manager, "s1") is True
    assert t1.terminated is True
    assert get_active_session_ids(manager) == frozenset({"s2"})
    assert await terminate_session_transport(manager, "missing") is False

    count = await terminate_session_manager_transports(manager)
    assert count == 1
    assert t2.terminated is True
    assert len(manager._server_instances) == 0


async def test_sdk_compat_fails_closed_on_unsupported_version_or_missing_internals() -> None:
    """Incompatible SDK versions or missing private attributes fail closed with explicit errors."""
    for bad_version in ("2.2.0", "2.4.0", "3.0.0", "unknown"):
        with pytest.raises(McpSdkCompatibilityError):
            verify_sdk_compatibility(installed_version=bad_version)

    class _BrokenManager:
        pass

    broken = _BrokenManager()
    with pytest.raises(McpSdkCompatibilityError, match="_server_instances"):
        verify_sdk_compatibility(broken)  # type: ignore[arg-type]
    with pytest.raises(McpSdkCompatibilityError, match="_server_instances"):
        get_active_session_ids(broken)  # type: ignore[arg-type]
    with pytest.raises(McpSdkCompatibilityError, match="_server_instances"):
        await terminate_session_transport(broken, "s1")  # type: ignore[arg-type]
    with pytest.raises(McpSdkCompatibilityError, match="_server_instances"):
        await terminate_session_manager_transports(broken)  # type: ignore[arg-type]

    class _MissingOwnersManager:
        def __init__(self) -> None:
            self._server_instances: dict[str, object] = {}

    with pytest.raises(McpSdkCompatibilityError, match="_session_owners"):
        verify_sdk_compatibility(_MissingOwnersManager())  # type: ignore[arg-type]

    class _BrokenSession:
        pass

    with pytest.raises(McpSdkCompatibilityError, match="_connection"):
        extract_connection_session_id(_BrokenSession())  # type: ignore[arg-type]

    server: Server[None] = Server("broken-transport-test")
    manager = StreamableHTTPSessionManager(app=server)
    manager._server_instances["bad-t"] = object()  # type: ignore[assignment]
    with pytest.raises(McpSdkCompatibilityError, match="terminate"):
        await terminate_session_transport(manager, "bad-t")
