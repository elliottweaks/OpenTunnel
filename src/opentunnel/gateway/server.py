"""Uvicorn-hosted localhost-only MCP Streamable HTTP gateway lifecycle manager."""

from __future__ import annotations

import asyncio
import contextlib
import socket
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from opentunnel.application.events import AppState
from opentunnel.core.connection_manager import ConnectionManager
from opentunnel.gateway.session_registry import DEFAULT_MAX_ACTIVE_SESSIONS, SessionRegistry
from opentunnel.security.authentication import TokenAuthenticator
from opentunnel.security.credentials import CredentialStorageError
from opentunnel.security.permissions import (
    DEFAULT_MAX_REQUEST_BODY_SIZE,
    GatewayBindPolicyError,
    validate_gateway_bind_host,
    validate_gateway_port,
)

if TYPE_CHECKING:
    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
    from uvicorn import Server as UvicornServer

    from opentunnel.core.server_manager import ServerManager
    from opentunnel.mcp.proxy import McpProxy

GatewayState = Literal["stopped", "starting", "running", "stopping", "error"]


class GatewayError(RuntimeError):
    """Raised when the local MCP HTTP gateway cannot start or transition safely."""


@dataclass(frozen=True, slots=True)
class GatewayRuntimeInfo:
    """Immutable snapshot of the HTTP gateway's live runtime state."""

    state: GatewayState = "stopped"
    host: str = "127.0.0.1"
    port: int = 8765
    last_error: str | None = None

    @property
    def listening_address(self) -> str:
        """Return formatted host:port listening address."""
        return f"{self.host}:{self.port}"


def _create_embedded_uvicorn_server(
    *,
    app: Any,
    host: str,
    port: int,
) -> UvicornServer:
    """Lazily import Uvicorn and build a worker-thread-safe embedded server instance."""
    import uvicorn

    class _EmbeddedUvicornServer(uvicorn.Server):
        """Uvicorn server safe for running inside AsyncRuntimeBridge's background thread."""

        def install_signal_handlers(self) -> None:
            # Signal handlers can only be installed on the main thread; lifecycle is explicit.
            return

    config = uvicorn.Config(
        app=app,
        host=host,
        port=port,
        log_config=None,
        access_log=False,
        lifespan="on",
        timeout_graceful_shutdown=5,
    )
    return _EmbeddedUvicornServer(config)


def _bind_exclusive_loopback_socket(host: str, port: int) -> socket.socket:
    """Create and bind an exclusive IPv4 loopback TCP socket for Uvicorn."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, port))
        sock.listen(128)
        sock.setblocking(False)
        return sock
    except Exception:
        sock.close()
        raise


class GatewayServer:
    """Manages the authenticated localhost-only MCP Streamable HTTP gateway lifecycle.

    Constructs a fresh `OpenTunnelMcpServer`, `StreamableHTTPSessionManager`,
    `Starlette` app, and `uvicorn.Server` on every start/restart.
    """

    def __init__(
        self,
        *,
        state: AppState,
        authenticator: TokenAuthenticator,
        session_registry: SessionRegistry,
        connection_manager: ConnectionManager,
        proxy: McpProxy | None = None,
        server_manager: ServerManager | None = None,
        max_request_body_size: int = DEFAULT_MAX_REQUEST_BODY_SIZE,
        session_idle_timeout: float | None = 1800.0,
        max_sessions: int | None = DEFAULT_MAX_ACTIVE_SESSIONS,
        session_sweep_interval: float | None = None,
    ) -> None:
        if proxy is None and server_manager is None:
            raise ValueError("Either 'proxy' or 'server_manager' must be provided.")
        if session_idle_timeout is not None and session_idle_timeout <= 0:
            raise ValueError("session_idle_timeout must be positive or None.")
        if max_sessions is not None and max_sessions <= 0:
            raise ValueError("max_sessions must be positive or None.")
        if session_sweep_interval is not None and session_sweep_interval <= 0:
            raise ValueError("session_sweep_interval must be positive or None.")
        self._state = state
        self._proxy: McpProxy | None = proxy
        self._server_manager: ServerManager | None = server_manager
        self._authenticator = authenticator
        self._session_registry = session_registry
        self._connection_manager = connection_manager
        self._max_request_body_size = max_request_body_size
        self._session_idle_timeout = session_idle_timeout
        self._max_sessions = max_sessions
        self._session_sweep_interval = session_sweep_interval

        self._lock = asyncio.Lock()
        self._accepting_requests = False
        self._uvicorn_server: UvicornServer | None = None
        self._serve_task: asyncio.Task[None] | None = None
        self._sweeper_task: asyncio.Task[None] | None = None
        self._session_manager: StreamableHTTPSessionManager | None = None
        self._socket: socket.socket | None = None
        self._runtime = GatewayRuntimeInfo(
            state="stopped",
            host=state.settings.gateway.host,
            port=state.settings.gateway.port,
        )

    @property
    def proxy(self) -> McpProxy:
        """Return the MCP proxy instance, constructing it lazily on first use."""
        if self._proxy is None:
            assert self._server_manager is not None
            from opentunnel.mcp.proxy import McpProxy

            self._proxy = McpProxy(self._state, self._server_manager, self._session_registry)
        return self._proxy

    @property
    def runtime_info(self) -> GatewayRuntimeInfo:
        """Return current gateway runtime snapshot."""
        return self._runtime

    @property
    def is_running(self) -> bool:
        """Return True when the gateway HTTP server is actively listening."""
        return (
            self._runtime.state == "running"
            and self._serve_task is not None
            and not self._serve_task.done()
        )

    def _set_runtime(self, info: GatewayRuntimeInfo) -> None:
        self._runtime = info
        self._state.set_gateway_status(
            running=(info.state == "running"),
            state=info.state,
            error=info.last_error,
            listening_address=info.listening_address,
        )

    async def start(
        self,
        *,
        host: str | None = None,
        port: int | None = None,
        startup_timeout_seconds: float = 10.0,
    ) -> GatewayRuntimeInfo:
        """Validate security prerequisites, bind loopback socket, and start the HTTP gateway."""
        async with self._lock:
            if self.is_running:
                return self._runtime

            target_host = self._state.settings.gateway.host if host is None else host
            target_port = self._state.settings.gateway.port if port is None else port

            # 1. Enforce strict loopback-only bind policy at the gateway engine layer
            try:
                validated_host = validate_gateway_bind_host(target_host)
                validated_port = validate_gateway_port(target_port)
            except GatewayBindPolicyError as exc:
                self._fail_startup(
                    target_host, target_port if isinstance(target_port, int) else 0, str(exc)
                )
                raise GatewayError(str(exc)) from exc

            # 2. Verify secure credential storage and configured bearer token (fail closed)
            auth_status = self._authenticator.status
            if not auth_status.storage_available or auth_status.recovery_required:
                detail = (
                    auth_status.storage_error
                    or "Secure OS credential storage is unavailable; gateway startup refused."
                )
                self._fail_startup(validated_host, validated_port, detail)
                raise GatewayError(detail)
            if not auth_status.is_configured:
                detail = (
                    "Gateway authentication token is not configured. Generate a bearer token "
                    "in Security before starting the gateway."
                )
                self._fail_startup(validated_host, validated_port, detail)
                raise GatewayError(detail)

            self._set_runtime(
                GatewayRuntimeInfo(state="starting", host=validated_host, port=validated_port)
            )
            self._state.log(
                "INFO",
                "Gateway",
                f"Starting Streamable HTTP gateway on {validated_host}:{validated_port}...",
            )

            # 3. Pre-bind exclusive loopback socket to catch port conflicts cleanly
            sock: socket.socket | None = None
            try:
                sock = _bind_exclusive_loopback_socket(validated_host, validated_port)
            except OSError as exc:
                detail = f"Failed to bind {validated_host}:{validated_port} ({exc})."
                self._fail_startup(validated_host, validated_port, detail)
                raise GatewayError(detail) from exc

            # 4. Construct fresh MCP server, StreamableHTTPSessionManager, Starlette & Uvicorn
            try:
                from opentunnel.gateway.routes import build_gateway_asgi_app

                proxy = self.proxy
                self._session_registry.configure_limits(
                    session_idle_timeout_seconds=self._session_idle_timeout,
                    max_sessions=self._max_sessions,
                )
                self._accepting_requests = True
                app, session_manager = build_gateway_asgi_app(
                    port=validated_port,
                    state=self._state,
                    proxy=proxy,
                    authenticator=self._authenticator,
                    session_registry=self._session_registry,
                    connection_manager=self._connection_manager,
                    max_request_body_size=self._max_request_body_size,
                    session_idle_timeout=self._session_idle_timeout,
                    max_sessions=self._max_sessions,
                    is_accepting_requests=lambda: self._accepting_requests,
                )
                server = _create_embedded_uvicorn_server(
                    app=app,
                    host=validated_host,
                    port=validated_port,
                )

                loop = asyncio.get_running_loop()
                proxy.attach_event_loop(loop)

                self._socket = sock
                self._session_manager = session_manager
                self._uvicorn_server = server
                self._serve_task = asyncio.create_task(
                    server.serve(sockets=[sock]),
                    name="opentunnel-gateway-uvicorn",
                )

                # Wait until Uvicorn confirms the socket is serving or exits with error
                deadline = loop.time() + startup_timeout_seconds
                while not server.started:
                    if self._serve_task.done():
                        exc_opt = self._serve_task.exception()
                        raise GatewayError(
                            f"Gateway exited during startup: {exc_opt or 'unknown error'}"
                        )
                    if loop.time() >= deadline:
                        raise GatewayError("Timed out waiting for HTTP gateway to start.")
                    await asyncio.sleep(0.02)

                self._sweeper_task = asyncio.create_task(
                    self._run_session_sweeper(session_manager),
                    name="opentunnel-gateway-session-sweeper",
                )
            except Exception as exc:
                await self._cleanup_after_failure()
                detail = str(exc)
                self._fail_startup(validated_host, validated_port, detail)
                if isinstance(exc, GatewayError):
                    raise
                raise GatewayError(detail) from exc

            running_info = GatewayRuntimeInfo(
                state="running",
                host=validated_host,
                port=validated_port,
                last_error=None,
            )
            self._set_runtime(running_info)
            self._state.log(
                "INFO",
                "Gateway",
                f"Streamable HTTP gateway listening on http://{validated_host}:{validated_port}/mcp",
            )
            return running_info

    async def stop(self, *, reason: str = "gateway_stopped") -> GatewayRuntimeInfo:
        """Stop accepting requests, terminate active sessions & SSE streams, and close server."""
        async with self._lock:
            return await self._stop_unlocked(reason=reason)

    async def _stop_unlocked(self, *, reason: str) -> GatewayRuntimeInfo:
        self._accepting_requests = False
        host = self._runtime.host
        port = self._runtime.port

        if self._uvicorn_server is None and self._serve_task is None:
            self._session_registry.invalidate_all()
            self._connection_manager.close_all_sessions(state="terminated", reason=reason)
            stopped = GatewayRuntimeInfo(state="stopped", host=host, port=port)
            self._set_runtime(stopped)
            return stopped

        self._set_runtime(GatewayRuntimeInfo(state="stopping", host=host, port=port))

        # 0. Stop periodic session reconciliation sweeper cleanly before tearing down transports
        await self._stop_sweeper()

        # 1. Actively terminate live MCP sessions & open SSE streams first
        if self._session_manager is not None:
            from opentunnel.mcp.sdk_compat import terminate_session_manager_transports

            with contextlib.suppress(Exception):
                await terminate_session_manager_transports(self._session_manager)

        self._session_registry.invalidate_all()
        self._connection_manager.close_all_sessions(state="terminated", reason=reason)
        if self._proxy is not None:
            self._proxy.detach_event_loop()

        # 2. Gracefully shut down Uvicorn (unwinds Starlette lifespan & closes socket)
        server = self._uvicorn_server
        task = self._serve_task
        if server is not None:
            server.should_exit = True
        if task is not None and not task.done():
            try:
                await asyncio.wait_for(task, timeout=6.0)
            except TimeoutError:
                if server is not None:
                    server.force_exit = True
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await asyncio.wait_for(task, timeout=3.0)
            except (asyncio.CancelledError, Exception):
                pass

        self._close_socket()
        self._uvicorn_server = None
        self._serve_task = None
        self._session_manager = None

        stopped = GatewayRuntimeInfo(state="stopped", host=host, port=port)
        self._set_runtime(stopped)
        self._state.log("INFO", "Gateway", f"Stopped Streamable HTTP gateway ({reason}).")
        return stopped

    async def rotate_token_safely(self) -> str:
        """Rotate gateway bearer token, terminating existing sessions and restarting cleanly.

        Follows fail-closed transition semantics:
        1. Stops the gateway (stopping new requests + terminating all MCP sessions/SSE streams).
        2. Rotates & verifies the new salted token digest in OS keyring.
        3. If storage fails, keeps gateway stopped and raises CredentialStorageError.
        4. If previously running and verification succeeded, restarts with a fresh session manager.
        """
        was_running = self.is_running
        host = self._runtime.host
        port = self._runtime.port

        if was_running:
            await self.stop(reason="token_rotated")
        else:
            self._session_registry.invalidate_all()
            self._connection_manager.close_all_sessions(state="terminated", reason="token_rotated")

        try:
            new_token = self._authenticator.rotate_token()
        except CredentialStorageError:
            self._state.set_auth_token_configured(False)
            self._state.log(
                "ERROR",
                "Security",
                "Token rotation failed in OS keyring; gateway kept stopped (fail-closed).",
            )
            raise

        self._state.set_auth_token_configured(True)
        self._state.log("INFO", "Security", "Rotated gateway authentication token.")

        if was_running:
            await self.start(host=host, port=port)
        return new_token

    async def revoke_token_safely(self) -> None:
        """Revoke gateway bearer token, stopping the gateway and terminating all sessions."""
        if self.is_running:
            await self.stop(reason="token_revoked")
        else:
            self._session_registry.invalidate_all()
            self._connection_manager.close_all_sessions(state="terminated", reason="token_revoked")

        try:
            self._authenticator.revoke_token()
        except CredentialStorageError:
            self._state.set_auth_token_configured(False)
            self._state.log(
                "ERROR",
                "Security",
                "Token revocation hit OS keyring error; sessions terminated and gateway stopped.",
            )
            raise

        self._state.set_auth_token_configured(False)
        self._state.log("INFO", "Security", "Revoked gateway authentication token.")

    async def _cleanup_after_failure(self) -> None:
        self._accepting_requests = False
        await self._stop_sweeper()
        if self._session_manager is not None:
            from opentunnel.mcp.sdk_compat import terminate_session_manager_transports

            with contextlib.suppress(Exception):
                await terminate_session_manager_transports(self._session_manager)
        if self._uvicorn_server is not None:
            self._uvicorn_server.should_exit = True
        if self._serve_task is not None and not self._serve_task.done():
            self._serve_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(self._serve_task, timeout=2.0)
        self._close_socket()
        if self._proxy is not None:
            self._proxy.detach_event_loop()
        self._uvicorn_server = None
        self._serve_task = None
        self._session_manager = None

    async def _stop_sweeper(self) -> None:
        task = self._sweeper_task
        self._sweeper_task = None
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(task, timeout=2.0)

    def _effective_sweep_interval(self) -> float:
        if self._session_sweep_interval is not None:
            return self._session_sweep_interval
        if self._session_idle_timeout is not None:
            return min(15.0, max(0.05, self._session_idle_timeout / 4.0))
        return 15.0

    async def _run_session_sweeper(
        self,
        session_manager: StreamableHTTPSessionManager,
    ) -> None:
        """Periodically reconcile SDK session lifecycle with SessionRegistry & ConnectionManager."""
        interval = self._effective_sweep_interval()
        while self._accepting_requests:
            await asyncio.sleep(interval)
            if not self._accepting_requests:
                return
            await self.reconcile_sessions_once(session_manager)

    async def reconcile_sessions_once(
        self,
        session_manager: StreamableHTTPSessionManager | None = None,
    ) -> int:
        """Reconcile expired/ended SDK sessions with SessionRegistry and ConnectionManager.

        Coordinated lifecycle rules:
        1. Sessions already discarded by the official SDK's `idle_scope` or crash cleanup are
           removed from SessionRegistry and archived in ConnectionManager (`idle_timeout`).
        2. Sessions still alive in the SDK with an open SSE stream have their registry activity
           refreshed so actively streaming clients are never prematurely invalidated.
        3. Sessions idle past `session_idle_timeout + grace` with no active SSE stream are
           terminated through the SDK transport first, then removed from both registries.
        """
        manager = session_manager or self._session_manager
        if manager is None:
            return 0

        from opentunnel.mcp.sdk_compat import (
            get_active_session_ids,
            terminate_session_transport,
        )

        live_sdk_ids = get_active_session_ids(manager)
        reaped = 0

        # 1. Reconcile sessions that the official SDK has already discarded/expired
        tracked_ids = (
            self._session_registry.session_ids() | self._connection_manager.active_session_ids()
        )
        for sid in tracked_ids - live_sdk_ids:
            self._session_registry.remove_session(sid)
            self._connection_manager.close_session(
                sid,
                state="closed",
                reason="idle_timeout",
            )
            reaped += 1

        # 2. Preserve actively streaming SDK sessions in SessionRegistry
        for sid in live_sdk_ids:
            if self._connection_manager.has_active_streams(sid):
                self._session_registry.touch_session(sid)

        # 3. Coordinated safety-net expiry for idle non-streaming sessions past timeout + grace
        for sid in self._session_registry.expired_session_ids(grace_seconds=0.15):
            if self._connection_manager.has_active_streams(sid):
                self._session_registry.touch_session(sid)
                continue
            if sid in live_sdk_ids:
                with contextlib.suppress(Exception):
                    await terminate_session_transport(manager, sid)
            self._session_registry.remove_session(sid)
            self._connection_manager.close_session(
                sid,
                state="closed",
                reason="idle_timeout",
            )
            reaped += 1

        return reaped

    def _close_socket(self) -> None:
        if self._socket is not None:
            with contextlib.suppress(OSError):
                self._socket.close()
            self._socket = None

    def _fail_startup(self, host: str, port: int, detail: str) -> None:
        self._accepting_requests = False
        self._set_runtime(
            GatewayRuntimeInfo(state="error", host=host, port=port, last_error=detail)
        )
        self._state.log("ERROR", "Gateway", detail)
