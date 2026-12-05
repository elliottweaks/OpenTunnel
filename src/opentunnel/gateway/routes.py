"""Starlette routes and ASGI application assembly for the OpenTunnel MCP gateway."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator, Callable

from mcp.server.streamable_http_manager import (
    StreamableHTTPASGIApp,
    StreamableHTTPSessionManager,
)
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import ASGIApp

from opentunnel.application.events import AppState
from opentunnel.core.connection_manager import ConnectionManager
from opentunnel.gateway.middleware import (
    DEFAULT_MAX_REQUEST_BODY_SIZE,
    BearerAuthMiddleware,
    ConnectionMonitoringMiddleware,
    LocalSecurityMiddleware,
    RejectionLogLimiter,
    SessionOwnershipMiddleware,
)
from opentunnel.gateway.session_registry import DEFAULT_MAX_ACTIVE_SESSIONS, SessionRegistry
from opentunnel.mcp.proxy import McpProxy
from opentunnel.mcp.sdk_compat import verify_sdk_compatibility
from opentunnel.security.authentication import TokenAuthenticator
from opentunnel.security.permissions import build_allowed_hosts, build_allowed_origins


def build_gateway_asgi_app(
    *,
    port: int,
    state: AppState,
    proxy: McpProxy,
    authenticator: TokenAuthenticator,
    session_registry: SessionRegistry,
    connection_manager: ConnectionManager,
    max_request_body_size: int = DEFAULT_MAX_REQUEST_BODY_SIZE,
    session_idle_timeout: float | None = 1800.0,
    max_sessions: int | None = DEFAULT_MAX_ACTIVE_SESSIONS,
    is_accepting_requests: Callable[[], bool] | None = None,
) -> tuple[ASGIApp, StreamableHTTPSessionManager]:
    """Construct a fresh Starlette + StreamableHTTPSessionManager ASGI application.

    Middleware order (outermost to innermost):
    1. LocalSecurityMiddleware (Host, Origin, CORS, framing, streaming body limit)
    2. BearerAuthMiddleware (mandatory constant-time bearer auth on all routes)
    3. SessionOwnershipMiddleware (explicit SessionRegistry validation)
    4. ConnectionMonitoringMiddleware (HTTP request + live SSE stream tracking)
    5. Starlette routes -> official StreamableHTTPASGIApp & authenticated /health
    """
    mcp_server = proxy.create_mcp_server()
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=sorted(build_allowed_hosts(port)),
        allowed_origins=sorted(build_allowed_origins(port)),
    )
    session_manager = StreamableHTTPSessionManager(
        app=mcp_server,
        json_response=False,
        stateless=False,
        security_settings=transport_security,
        session_idle_timeout=session_idle_timeout,
        max_request_body_size=max_request_body_size,
        max_sessions=max_sessions,
    )
    verify_sdk_compatibility(session_manager)
    mcp_asgi_app = StreamableHTTPASGIApp(session_manager)

    async def health_endpoint(request: Request) -> JSONResponse:
        del request
        snap = connection_manager.snapshot()
        return JSONResponse(
            {
                "status": "ok",
                "running_servers": state.running_server_count,
                "active_sessions": len(snap.active_sessions),
                "active_sse_streams": snap.active_sse_streams,
            }
        )

    @contextlib.asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        async with session_manager.run():
            yield

    routes = [
        Route("/mcp", endpoint=mcp_asgi_app, methods=["GET", "POST", "DELETE"]),
        Route(
            "/servers/{server_id:str}/mcp",
            endpoint=mcp_asgi_app,
            methods=["GET", "POST", "DELETE"],
        ),
        Route("/health", endpoint=health_endpoint, methods=["GET"]),
    ]

    starlette_app = Starlette(debug=False, routes=routes, lifespan=lifespan)

    # Wrap innermost -> outermost so requests traverse 1 -> 2 -> 3 -> 4 -> 5
    shared_log_limiter = RejectionLogLimiter()
    wrapped: ASGIApp = ConnectionMonitoringMiddleware(
        starlette_app,
        connection_manager=connection_manager,
    )
    wrapped = SessionOwnershipMiddleware(
        wrapped,
        session_registry=session_registry,
        state=state,
        connection_manager=connection_manager,
        log_limiter=shared_log_limiter,
    )
    wrapped = BearerAuthMiddleware(
        wrapped,
        authenticator=authenticator,
        connection_manager=connection_manager,
        state=state,
        log_limiter=shared_log_limiter,
    )
    wrapped = LocalSecurityMiddleware(
        wrapped,
        port=port,
        max_request_body_size=max_request_body_size,
        connection_manager=connection_manager,
        is_accepting_requests=is_accepting_requests,
        state=state,
        log_limiter=shared_log_limiter,
    )
    return wrapped, session_manager
