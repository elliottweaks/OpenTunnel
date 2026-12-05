"""Pure-ASGI security, authentication, session ownership, and connection monitoring middleware.

All middleware classes implement the raw ASGI protocol (`__call__(scope, receive, send)`)
rather than Starlette's `BaseHTTPMiddleware` so SSE streams and streamed request bodies
operate without buffering regressions.
"""

from __future__ import annotations

import json
import re
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from threading import RLock
from typing import Any

from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from opentunnel.application.events import AppState
from opentunnel.core.connection_manager import ConnectionManager
from opentunnel.gateway.session_registry import (
    RoutingScope,
    SessionOwnershipError,
    SessionRegistry,
    bind_validated_session,
)
from opentunnel.logging.logger import redact_sensitive_text
from opentunnel.security.authentication import TokenAuthenticator
from opentunnel.security.permissions import (
    DEFAULT_MAX_REQUEST_BODY_SIZE,
    MAX_CONFIGURABLE_REQUEST_BODY_SIZE,
    build_allowed_hosts,
    build_allowed_origins,
)

__all__ = [
    "DEFAULT_MAX_REQUEST_BODY_SIZE",
    "MAX_CONFIGURABLE_REQUEST_BODY_SIZE",
    "MAX_LOGGED_HEADER_LENGTH",
    "BearerAuthMiddleware",
    "ConnectionMonitoringMiddleware",
    "LocalSecurityMiddleware",
    "RejectionLogLimiter",
    "SessionOwnershipMiddleware",
    "sanitize_header_for_log",
]

MAX_LOGGED_HEADER_LENGTH = 128

_HOST_SYNTAX_PATTERN = re.compile(r"^[A-Za-z0-9.-]+(?::[0-9]{1,5})?$")
_ORIGIN_SYNTAX_PATTERN = re.compile(r"^https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?$")


def sanitize_header_for_log(raw_value: str, *, max_length: int = MAX_LOGGED_HEADER_LENGTH) -> str:
    """Return a bounded, single-line, secret-safe printable representation of an HTTP header."""
    if max_length < 8:
        raise ValueError("max_length must be at least 8.")
    safe_chars: list[str] = []
    for ch in raw_value:
        code = ord(ch)
        if 32 <= code < 127:
            safe_chars.append(ch)
        else:
            safe_chars.append(f"\\x{code:02x}")
    cleaned = redact_sensitive_text("".join(safe_chars))
    if len(cleaned) > max_length:
        return cleaned[: max_length - 3] + "..."
    return cleaned


@dataclass(slots=True)
class _LogBucket:
    window_start: float
    emitted: int = 0
    suppressed: int = 0


class RejectionLogLimiter:
    """Bounded per-category log coalescer preventing rejection floods from filling ActivityLogStore.

    Never suppresses HTTP rejections or monitoring metrics; only bounds repetitive log entries.
    """

    def __init__(
        self,
        *,
        window_seconds: float = 10.0,
        burst_limit: int = 5,
        max_buckets: int = 64,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive.")
        if burst_limit <= 0:
            raise ValueError("burst_limit must be positive.")
        if max_buckets <= 0:
            raise ValueError("max_buckets must be positive.")
        self._window_seconds = window_seconds
        self._burst_limit = burst_limit
        self._max_buckets = max_buckets
        self._clock = clock
        self._lock = RLock()
        self._buckets: OrderedDict[str, _LogBucket] = OrderedDict()

    @property
    def bucket_count(self) -> int:
        """Return number of tracked rate-limit buckets (bounded by max_buckets)."""
        with self._lock:
            return len(self._buckets)

    def format_if_allowed(self, bucket_key: str, message: str) -> str | None:
        """Return the log message (with optional suppression summary) or None if throttled."""
        now = self._clock()
        with self._lock:
            bucket = self._buckets.get(bucket_key)
            if bucket is None:
                if len(self._buckets) >= self._max_buckets:
                    self._buckets.popitem(last=False)
                bucket = _LogBucket(window_start=now, emitted=1, suppressed=0)
                self._buckets[bucket_key] = bucket
                return message

            self._buckets.move_to_end(bucket_key)
            if (now - bucket.window_start) >= self._window_seconds:
                prior_suppressed = bucket.suppressed
                bucket.window_start = now
                bucket.emitted = 1
                bucket.suppressed = 0
                if prior_suppressed > 0:
                    return (
                        f"{message} "
                        f"(suppressed {prior_suppressed} similar rejection log(s) in prior window)"
                    )
                return message

            if bucket.emitted < self._burst_limit:
                bucket.emitted += 1
                return message

            bucket.suppressed += 1
            return None


class _PayloadTooLargeError(Exception):
    """Internal control-flow signal raised when a streamed body exceeds max size."""


def _raw_header_values(scope: Scope, header_name: bytes) -> list[str]:
    """Extract all raw header values for header_name (preserving duplicates)."""
    target = header_name.lower()
    values: list[str] = []
    for raw_key, raw_val in scope.get("headers", ()):
        if raw_key.lower() == target:
            values.append(raw_val.decode("latin-1"))
    return values


def _first_header(headers: list[tuple[bytes, bytes]], header_name: bytes) -> str | None:
    target = header_name.lower()
    for raw_key, raw_val in headers:
        if raw_key.lower() == target:
            return raw_val.decode("latin-1")
    return None


async def _send_json_error(
    send: Send,
    status_code: int,
    error_code: str,
    detail: str,
    *,
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    body = json.dumps({"error": error_code, "detail": detail}).encode("utf-8")
    headers: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
        (b"cache-control", b"no-store"),
        (b"x-content-type-options", b"nosniff"),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    await send({"type": "http.response.start", "status": status_code, "headers": headers})
    await send({"type": "http.response.body", "body": body, "more_body": False})


def _client_address_from_scope(scope: Scope) -> str:
    client = scope.get("client")
    if isinstance(client, tuple) and len(client) >= 2:
        return f"{client[0]}:{client[1]}"
    return "127.0.0.1"


class LocalSecurityMiddleware:
    """Layer 1: Strict Host/Origin/CORS validation and streaming request-size enforcement."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        port: int,
        max_request_body_size: int = DEFAULT_MAX_REQUEST_BODY_SIZE,
        connection_manager: ConnectionManager | None = None,
        is_accepting_requests: Callable[[], bool] | None = None,
        state: AppState | None = None,
        log_limiter: RejectionLogLimiter | None = None,
    ) -> None:
        if not (1024 <= max_request_body_size <= MAX_CONFIGURABLE_REQUEST_BODY_SIZE):
            raise ValueError(
                f"max_request_body_size must be between 1024 and "
                f"{MAX_CONFIGURABLE_REQUEST_BODY_SIZE} bytes."
            )
        self._app = app
        self._allowed_hosts = {h.lower() for h in build_allowed_hosts(port)}
        self._allowed_origins = {o.lower() for o in build_allowed_origins(port)}
        self._max_request_body_size = max_request_body_size
        self._connection_manager = connection_manager
        self._is_accepting_requests = is_accepting_requests
        self._state = state
        self._log_limiter = log_limiter or RejectionLogLimiter()

    def _record_rejection(self, status_code: int, message: str, *, category: str = "http") -> None:
        if self._connection_manager is not None:
            self._connection_manager.begin_http_request()
            self._connection_manager.finish_http_request(
                status_code=status_code,
                error_message=message,
            )
        if self._state is not None:
            formatted = self._log_limiter.format_if_allowed(
                f"{category}:{status_code}",
                f"Gateway rejected request ({status_code}): {message}",
            )
            if formatted is not None:
                self._state.log("WARNING", "Security", formatted)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        if self._is_accepting_requests is not None and not self._is_accepting_requests():
            self._record_rejection(503, "Gateway is shutting down or transitioning credentials.")
            await _send_json_error(
                send,
                503,
                "service_unavailable",
                "Gateway is not accepting requests during shutdown or credential transition.",
            )
            return

        # 1. Host header validation (missing, duplicate, malformed -> 421/400; disallowed -> 421)
        host_headers = _raw_header_values(scope, b"host")
        if len(host_headers) == 0:
            self._record_rejection(421, "Missing Host header.")
            await _send_json_error(send, 421, "invalid_host", "Missing Host header.")
            return
        if len(host_headers) > 1:
            self._record_rejection(421, "Duplicate Host headers detected.")
            await _send_json_error(
                send, 421, "invalid_host", "Duplicate Host headers are not allowed."
            )
            return

        host_value = host_headers[0]
        if (
            not host_value
            or host_value != host_value.strip()
            or not _HOST_SYNTAX_PATTERN.match(host_value)
            or host_value.lower() not in self._allowed_hosts
        ):
            safe_host = sanitize_header_for_log(host_value)
            self._record_rejection(
                421, f"Disallowed or malformed Host header: {safe_host}", category="host"
            )
            await _send_json_error(send, 421, "invalid_host", "Invalid or disallowed Host header.")
            return

        # 2. Origin header validation & non-permissive CORS policy
        origin_headers = _raw_header_values(scope, b"origin")
        if len(origin_headers) > 1:
            self._record_rejection(403, "Duplicate Origin headers detected.", category="origin")
            await _send_json_error(send, 403, "forbidden_origin", "Duplicate Origin headers.")
            return
        if len(origin_headers) == 1:
            origin_value = origin_headers[0]
            if (
                not _ORIGIN_SYNTAX_PATTERN.match(origin_value)
                or origin_value.lower() not in self._allowed_origins
            ):
                safe_origin = sanitize_header_for_log(origin_value)
                self._record_rejection(
                    403, f"Disallowed Origin header: {safe_origin}", category="origin"
                )
                await _send_json_error(
                    send,
                    403,
                    "forbidden_origin",
                    "Cross-origin requests are not permitted.",
                )
                return

        if scope.get("method", "").upper() == "OPTIONS":
            self._record_rejection(
                405, "OPTIONS preflight rejected (no permissive CORS).", category="cors"
            )
            await _send_json_error(send, 405, "method_not_allowed", "Method not allowed.")
            return

        # 3. Framing / request-smuggling checks & declared Content-Length validation
        cl_headers = _raw_header_values(scope, b"content-length")
        te_headers = _raw_header_values(scope, b"transfer-encoding")
        if cl_headers and te_headers:
            self._record_rejection(
                400,
                "Conflicting Content-Length and Transfer-Encoding headers.",
                category="framing",
            )
            await _send_json_error(
                send,
                400,
                "bad_request",
                "Conflicting Content-Length and Transfer-Encoding headers are not allowed.",
            )
            return
        if len(te_headers) > 1:
            self._record_rejection(400, "Duplicate Transfer-Encoding headers.", category="framing")
            await _send_json_error(send, 400, "bad_request", "Duplicate Transfer-Encoding headers.")
            return
        if len(cl_headers) > 1:
            self._record_rejection(400, "Duplicate Content-Length headers.", category="framing")
            await _send_json_error(send, 400, "bad_request", "Duplicate Content-Length headers.")
            return
        if len(cl_headers) == 1:
            try:
                declared_length = int(cl_headers[0].strip())
                if declared_length < 0:
                    raise ValueError("negative")
            except ValueError:
                self._record_rejection(400, "Malformed Content-Length header.")
                await _send_json_error(send, 400, "bad_request", "Invalid Content-Length header.")
                return
            if declared_length > self._max_request_body_size:
                self._record_rejection(413, f"Content-Length {declared_length} exceeds limit.")
                await _send_json_error(
                    send,
                    413,
                    "payload_too_large",
                    "Request body exceeds maximum allowed size.",
                )
                return

        # 4. Streaming byte-counting receive wrapper + safe response headers
        bytes_received = 0
        oversized_triggered = False
        response_started = False

        async def _limited_receive() -> Message:
            nonlocal bytes_received, oversized_triggered
            message = await receive()
            if message["type"] == "http.request":
                chunk = message.get("body", b"")
                bytes_received += len(chunk)
                if bytes_received > self._max_request_body_size:
                    oversized_triggered = True
                    raise _PayloadTooLargeError()
            return message

        async def _safe_send(message: Message) -> None:
            nonlocal response_started
            if oversized_triggered and not response_started:
                # Suppress any inner 500 caused by _PayloadTooLargeError so we emit exact 413.
                return
            if message["type"] == "http.response.start":
                response_started = True
                headers = list(message.get("headers", []))
                existing_keys = {k.lower() for k, _ in headers}
                if b"cache-control" not in existing_keys:
                    headers.append((b"cache-control", b"no-store"))
                if b"x-content-type-options" not in existing_keys:
                    headers.append((b"x-content-type-options", b"nosniff"))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self._app(scope, _limited_receive, _safe_send)
        except _PayloadTooLargeError:
            if not response_started:
                self._record_rejection(413, "Streamed request body exceeded maximum allowed size.")
                await _send_json_error(
                    send,
                    413,
                    "payload_too_large",
                    "Request body exceeds maximum allowed size.",
                )
            return

        if oversized_triggered and not response_started:
            self._record_rejection(413, "Streamed request body exceeded maximum allowed size.")
            await _send_json_error(
                send,
                413,
                "payload_too_large",
                "Request body exceeds maximum allowed size.",
            )


class BearerAuthMiddleware:
    """Layer 2: Mandatory constant-time bearer-token authentication on every route."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        authenticator: TokenAuthenticator,
        connection_manager: ConnectionManager | None = None,
        state: AppState | None = None,
        log_limiter: RejectionLogLimiter | None = None,
    ) -> None:
        self._app = app
        self._authenticator = authenticator
        self._connection_manager = connection_manager
        self._state = state
        self._log_limiter = log_limiter or RejectionLogLimiter()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        auth_headers = _raw_header_values(scope, b"authorization")
        auth_header = auth_headers[0] if len(auth_headers) == 1 else None

        if not self._authenticator.verify_bearer_token(auth_header):
            if self._connection_manager is not None:
                self._connection_manager.begin_http_request()
                self._connection_manager.finish_http_request(
                    status_code=401,
                    error_message="Unauthorized request rejected.",
                )
            if self._state is not None:
                safe_path = sanitize_header_for_log(str(scope.get("path", "/")))
                formatted = self._log_limiter.format_if_allowed(
                    "auth:401",
                    f"Rejected unauthenticated request to {safe_path}.",
                )
                if formatted is not None:
                    self._state.log("WARNING", "Security", formatted)
            await _send_json_error(
                send,
                401,
                "unauthorized",
                "Valid bearer token authentication is required.",
                extra_headers=[(b"www-authenticate", b'Bearer realm="OpenTunnel"')],
            )
            return

        token_generation = self._authenticator.token_generation
        scope["opentunnel_token_generation"] = token_generation
        await self._app(scope, receive, send)


class SessionOwnershipMiddleware:
    """Layer 3: Explicit MCP session-to-route and credential-generation ownership validation."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        session_registry: SessionRegistry,
        state: AppState,
        connection_manager: ConnectionManager | None = None,
        log_limiter: RejectionLogLimiter | None = None,
    ) -> None:
        self._app = app
        self._registry = session_registry
        self._state = state
        self._connection_manager = connection_manager
        self._log_limiter = log_limiter or RejectionLogLimiter()

    def _record_rejection(self, status_code: int, message: str) -> None:
        if self._connection_manager is not None:
            self._connection_manager.begin_http_request()
            self._connection_manager.finish_http_request(
                status_code=status_code,
                error_message=message,
            )
        formatted = self._log_limiter.format_if_allowed(f"session:{status_code}", message)
        if formatted is not None:
            self._state.log("WARNING", "Security", formatted)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        path = str(scope.get("path", "/"))
        if path == "/health":
            await self._app(scope, receive, send)
            return

        try:
            route_scope = RoutingScope.from_path(path)
        except ValueError:
            await self._app(scope, receive, send)
            return

        # Verify target server exists for per-server scoped endpoints
        if route_scope.server_id is not None:
            try:
                target_server = self._state.get_server(route_scope.server_id)
                target_label = target_server.name
            except KeyError:
                self._record_rejection(404, f"Unknown upstream server route: {path}")
                await _send_json_error(send, 404, "server_not_found", "MCP server not found.")
                return
        else:
            target_label = "/mcp (Aggregated)"

        method = str(scope.get("method", "GET")).upper()
        token_generation = int(scope.get("opentunnel_token_generation", 0))
        if token_generation <= 0:
            self._record_rejection(401, "Missing authenticated token generation.")
            await _send_json_error(send, 401, "unauthorized", "Authentication required.")
            return

        # Populate opaque, token-free SDK AuthenticatedUser for defense-in-depth _session_owners
        scope["user"] = AuthenticatedUser(
            AccessToken(
                token="",
                client_id=f"gen:{token_generation}|route:{route_scope.endpoint}",
                scopes=[],
            )
        )
        scope["opentunnel_route_scope"] = route_scope
        scope["opentunnel_target_label"] = target_label

        sid_headers = _raw_header_values(scope, b"mcp-session-id")
        if len(sid_headers) > 1:
            self._record_rejection(400, "Duplicate Mcp-Session-Id headers.")
            await _send_json_error(send, 400, "bad_request", "Duplicate Mcp-Session-Id headers.")
            return

        incoming_sid = (
            sid_headers[0].strip() if len(sid_headers) == 1 and sid_headers[0].strip() else None
        )

        # Existing session path (GET, POST, or DELETE carrying Mcp-Session-Id)
        if incoming_sid is not None:
            try:
                bound = self._registry.validate_request(
                    incoming_sid,
                    endpoint=route_scope.endpoint,
                    method=method,
                    token_generation=token_generation,
                )
            except SessionOwnershipError as exc:
                self._record_rejection(
                    404,
                    f"Rejected MCP session request ({exc.reason}) on {route_scope.endpoint}.",
                )
                await _send_json_error(send, 404, "session_not_found", "Session not found.")
                return

            scope["opentunnel_session_id"] = incoming_sid
            scope["opentunnel_bound_session"] = bound

            delete_succeeded = False

            async def _track_delete_send(message: Message) -> None:
                nonlocal delete_succeeded
                if (
                    method == "DELETE"
                    and message["type"] == "http.response.start"
                    and int(message.get("status", 500)) < 400
                ):
                    delete_succeeded = True
                await send(message)

            with bind_validated_session(bound):
                await self._app(scope, receive, _track_delete_send)

            if delete_succeeded:
                self._registry.remove_session(incoming_sid)
                if self._connection_manager is not None:
                    self._connection_manager.close_session(
                        incoming_sid,
                        state="closed",
                        reason="client_terminated",
                    )
            return

        # No Mcp-Session-Id header: only opening POST initialize is permitted
        if method != "POST":
            self._record_rejection(400, f"{method} {route_scope.endpoint} missing Mcp-Session-Id.")
            await _send_json_error(
                send,
                400,
                "missing_session_id",
                "Mcp-Session-Id header is required for GET and DELETE requests.",
            )
            return

        client_addr = _client_address_from_scope(scope)
        ua_headers = _raw_header_values(scope, b"user-agent")
        user_agent = ua_headers[0] if ua_headers else None

        async def _capture_opening_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
                if status_code < 400:
                    resp_headers = list(message.get("headers", []))
                    new_sid = _first_header(resp_headers, b"mcp-session-id")
                    if new_sid:
                        bound = self._registry.register_session(
                            new_sid,
                            scope=route_scope,
                            token_generation=token_generation,
                            enforce_capacity=False,
                        )
                        scope["opentunnel_session_id"] = new_sid
                        scope["opentunnel_bound_session"] = bound
                        if self._connection_manager is not None:
                            self._connection_manager.register_session(
                                new_sid,
                                client_address=client_addr,
                                user_agent=user_agent,
                                associated_target=target_label,
                            )
            await send(message)

        await self._app(scope, receive, _capture_opening_send)


class ConnectionMonitoringMiddleware:
    """Layer 4: Tracks discrete HTTP requests and live SSE streams accurately."""

    def __init__(self, app: ASGIApp, *, connection_manager: ConnectionManager) -> None:
        self._app = app
        self._manager = connection_manager

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        self._manager.begin_http_request()
        status_code = 500
        sse_stream_id: str | None = None
        sse_session_id: str | None = None
        error_msg: str | None = None

        async def _monitored_send(message: Message) -> None:
            nonlocal status_code, sse_stream_id, sse_session_id
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
                headers = list(message.get("headers", []))
                content_type = (_first_header(headers, b"content-type") or "").lower()
                if "text/event-stream" in content_type and sse_stream_id is None:
                    sse_session_id = scope.get("opentunnel_session_id") or _first_header(
                        headers, b"mcp-session-id"
                    )
                    sse_stream_id = self._manager.open_sse_stream(sse_session_id)
            await send(message)

        try:
            await self._app(scope, receive, _monitored_send)
        except BaseException as exc:
            error_msg = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            if sse_stream_id is not None:
                self._manager.close_sse_stream(
                    sse_session_id,
                    stream_id=sse_stream_id,
                    error_message=error_msg,
                )
            sid: Any = scope.get("opentunnel_session_id")
            self._manager.finish_http_request(
                status_code=status_code,
                session_id=sid if isinstance(sid, str) else None,
                error_message=error_msg,
            )
