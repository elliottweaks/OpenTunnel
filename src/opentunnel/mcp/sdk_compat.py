"""Compatibility adapter encapsulating internal MCP Python SDK 2.3.x attribute access.

All private attribute accesses into the upstream `mcp` package MUST remain isolated
in this module and covered by `tests/unit/test_sdk_compat.py` so SDK upgrades are
caught immediately in one place.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from mcp.server.session import ServerSession
    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager


def extract_connection_session_id(server_session: ServerSession) -> str | None:
    """Return the active MCP session ID from an official SDK `ServerSession`.

    Why this adapter is needed:
        In `mcp 2.3.0`, `ServerSession` stores its owning `Connection` on the private
        attribute `_connection`, and `Connection.session_id` carries the authoritative
        session ID passed into `serve_loop(..., session_id=...)`. `ServerSession` does
        not yet expose a public `.session_id` property, and `JSONRPCDispatcher` may
        execute handlers under a message-scoped `ContextVar` rather than the transport
        task's `ContextVar`.
    """
    connection: Any = getattr(server_session, "_connection", None)
    if connection is None:
        return None
    raw_sid: Any = getattr(connection, "session_id", None)
    if isinstance(raw_sid, str) and raw_sid.strip():
        return raw_sid.strip()
    return None


async def terminate_session_manager_transports(
    session_manager: StreamableHTTPSessionManager,
) -> int:
    """Actively terminate all live transports held by a `StreamableHTTPSessionManager`.

    Why this adapter is needed:
        In `mcp 2.3.0`, `StreamableHTTPSessionManager` tracks active stateful sessions
        in its internal `_server_instances` mapping (`dict[str, StreamableHTTPServerTransport]`)
        and exposes `StreamableHTTPServerTransport.terminate()` to close all open SSE
        and request streams immediately, but does not provide a public `terminate_all()`
        method outside tearing down the entire ASGI lifespan.

    Returns:
        The number of active session transports terminated.
    """
    instances: Any = getattr(session_manager, "_server_instances", None)
    if not isinstance(instances, dict) or not instances:
        return 0

    transports = list(instances.values())
    instances.clear()

    owners: Any = getattr(session_manager, "_session_owners", None)
    if isinstance(owners, dict):
        owners.clear()

    async def _terminate_one(transport: Any) -> bool:
        terminate_fn = getattr(transport, "terminate", None)
        if callable(terminate_fn):
            try:
                await terminate_fn()
                return True
            except Exception:
                return False
        return False

    results = await asyncio.gather(
        *(_terminate_one(t) for t in transports),
        return_exceptions=False,
    )
    return sum(1 for ok in results if ok)
