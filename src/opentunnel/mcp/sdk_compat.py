"""Compatibility adapter encapsulating internal MCP Python SDK 2.3.x attribute access.

All private attribute accesses into the upstream `mcp` package MUST remain isolated
in this module and covered by `tests/unit/test_sdk_compat.py` so SDK upgrades are
caught immediately in one place.
"""

from __future__ import annotations

import asyncio
import importlib.metadata
import inspect
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from mcp.server.session import ServerSession
    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager

SUPPORTED_MCP_MINOR: tuple[int, int] = (2, 3)
_SEMVER_PREFIX_RE = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?")


class McpSdkCompatibilityError(RuntimeError):
    """Raised when the installed MCP Python SDK lacks required private/transport contracts."""


def _parse_major_minor(version_str: str) -> tuple[int, int]:
    match = _SEMVER_PREFIX_RE.match(version_str.strip())
    if match is None:
        raise McpSdkCompatibilityError(f"Unrecognized MCP SDK version string: {version_str!r}")
    return (int(match.group(1)), int(match.group(2)))


def _require_session_manager_internals(
    session_manager: Any,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate and return `(instances, owners)` from StreamableHTTPSessionManager."""
    instances: Any = getattr(session_manager, "_server_instances", None)
    if not isinstance(instances, dict):
        raise McpSdkCompatibilityError(
            "Installed MCP SDK StreamableHTTPSessionManager does not expose expected "
            "`_server_instances` dict; refusing to operate with broken session lifecycle."
        )
    owners: Any = getattr(session_manager, "_session_owners", None)
    if not isinstance(owners, dict):
        raise McpSdkCompatibilityError(
            "Installed MCP SDK StreamableHTTPSessionManager does not expose expected "
            "`_session_owners` dict; refusing to operate with broken session ownership."
        )
    return instances, owners


def verify_sdk_compatibility(
    session_manager: StreamableHTTPSessionManager | None = None,
    *,
    installed_version: str | None = None,
) -> str:
    """Fail-closed runtime verification of MCP SDK version and private adapter contracts.

    Verifies:
    1. Installed `mcp` package matches the verified `2.3.x` minor series.
    2. `StreamableHTTPSessionManager.__init__` accepts `session_idle_timeout` and `max_sessions`.
    3. `StreamableHTTPServerTransport` provides callable `.terminate()`.
    4. `Connection` provides `session_id`.
    5. When `session_manager` is supplied, `_server_instances` and `_session_owners` are dicts.
    """
    version = (
        installed_version if installed_version is not None else importlib.metadata.version("mcp")
    )
    major_minor = _parse_major_minor(version)
    if major_minor != SUPPORTED_MCP_MINOR:
        raise McpSdkCompatibilityError(
            f"Unsupported MCP Python SDK version {version!r}. OpenTunnel requires "
            f"mcp>={SUPPORTED_MCP_MINOR[0]}.{SUPPORTED_MCP_MINOR[1]}.0,"
            f"<{SUPPORTED_MCP_MINOR[0]}.{SUPPORTED_MCP_MINOR[1] + 1}.0 "
            "because session lifecycle coordination depends on verified 2.3.x internals."
        )

    try:
        from mcp.server.connection import Connection
        from mcp.server.streamable_http import StreamableHTTPServerTransport
        from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
    except Exception as exc:
        raise McpSdkCompatibilityError(
            f"Installed MCP Python SDK is missing expected server transport modules: {exc}"
        ) from exc

    init_params = inspect.signature(StreamableHTTPSessionManager.__init__).parameters
    for required_param in ("session_idle_timeout", "max_sessions", "max_request_body_size"):
        if required_param not in init_params:
            raise McpSdkCompatibilityError(
                f"MCP SDK StreamableHTTPSessionManager missing required parameter "
                f"'{required_param}'."
            )

    if not callable(getattr(StreamableHTTPServerTransport, "terminate", None)):
        raise McpSdkCompatibilityError(
            "MCP SDK StreamableHTTPServerTransport missing callable `terminate()`."
        )

    conn_params = inspect.signature(Connection.for_loop).parameters
    if "session_id" not in conn_params:
        raise McpSdkCompatibilityError(
            "MCP SDK Connection.for_loop() missing expected `session_id` parameter."
        )

    if session_manager is not None:
        _require_session_manager_internals(session_manager)

    return version


def extract_connection_session_id(server_session: ServerSession) -> str | None:
    """Return the active MCP session ID from an official SDK `ServerSession`.

    Why this adapter is needed:
        In `mcp 2.3.x`, `ServerSession` stores its owning `Connection` on the private
        attribute `_connection`, and `Connection.session_id` carries the authoritative
        session ID passed into `serve_loop(..., session_id=...)`. `ServerSession` does
        not yet expose a public `.session_id` property, and `JSONRPCDispatcher` may
        execute handlers under a message-scoped `ContextVar` rather than the transport
        task's `ContextVar`.

    Raises `McpSdkCompatibilityError` if `server_session` no longer exposes `_connection`.
    """
    if not hasattr(server_session, "_connection"):
        raise McpSdkCompatibilityError(
            "Installed MCP SDK ServerSession no longer exposes expected `_connection` attribute."
        )
    connection: Any = getattr(server_session, "_connection", None)
    if connection is None:
        return None
    if not hasattr(connection, "session_id"):
        raise McpSdkCompatibilityError(
            "Installed MCP SDK Connection no longer exposes expected `session_id` attribute."
        )
    raw_sid: Any = getattr(connection, "session_id", None)
    if isinstance(raw_sid, str) and raw_sid.strip():
        return raw_sid.strip()
    return None


def get_active_session_ids(
    session_manager: StreamableHTTPSessionManager,
) -> frozenset[str]:
    """Return the set of currently active session IDs tracked by `StreamableHTTPSessionManager`.

    Raises `McpSdkCompatibilityError` if internal tracking dicts are missing.
    """
    instances, _ = _require_session_manager_internals(session_manager)
    return frozenset(sid for sid in instances if isinstance(sid, str))


async def terminate_session_transport(
    session_manager: StreamableHTTPSessionManager,
    session_id: str,
) -> bool:
    """Terminate and remove a single active session transport from `StreamableHTTPSessionManager`.

    Raises `McpSdkCompatibilityError` if internal tracking dicts or `.terminate()` are missing.
    Returns True if a live transport was found and terminated, else False.
    """
    instances, owners = _require_session_manager_internals(session_manager)

    transport = instances.pop(session_id, None)
    owners.pop(session_id, None)

    if transport is None:
        return False

    terminate_fn = getattr(transport, "terminate", None)
    if not callable(terminate_fn):
        raise McpSdkCompatibilityError(
            "MCP SDK session transport does not expose callable `terminate()`."
        )
    await terminate_fn()
    return True


async def terminate_session_manager_transports(
    session_manager: StreamableHTTPSessionManager,
) -> int:
    """Actively terminate all live transports held by a `StreamableHTTPSessionManager`.

    Raises `McpSdkCompatibilityError` if internal tracking dicts are missing.
    Returns the number of active session transports terminated.
    """
    instances, owners = _require_session_manager_internals(session_manager)
    if not instances:
        owners.clear()
        return 0

    transports = list(instances.values())
    instances.clear()
    owners.clear()

    async def _terminate_one(transport: Any) -> bool:
        terminate_fn = getattr(transport, "terminate", None)
        if not callable(terminate_fn):
            raise McpSdkCompatibilityError(
                "MCP SDK session transport does not expose callable `terminate()`."
            )
        try:
            await terminate_fn()
            return True
        except Exception:
            return False

    results = await asyncio.gather(
        *(_terminate_one(t) for t in transports),
        return_exceptions=False,
    )
    return sum(1 for ok in results if ok)
