"""Compatibility tests verifying mcp 2.3.x adapter assumptions stay valid."""

from __future__ import annotations

import importlib.metadata

from mcp.server.connection import Connection
from mcp.server.lowlevel.server import Server
from mcp.server.session import ServerSession
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager

from opentunnel.mcp.sdk_compat import (
    extract_connection_session_id,
    terminate_session_manager_transports,
)


def test_pinned_mcp_sdk_version_is_2x() -> None:
    """Verify the installed MCP SDK satisfies the pinned 2.x compatibility contract."""
    version = importlib.metadata.version("mcp")
    major = int(version.split(".", 1)[0])
    assert major == 2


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

    count = await terminate_session_manager_transports(manager)
    assert count == 2
    assert t1.terminated is True
    assert t2.terminated is True
    assert len(manager._server_instances) == 0
