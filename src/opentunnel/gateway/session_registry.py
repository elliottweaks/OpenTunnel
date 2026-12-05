"""Explicit MCP session ownership and cross-route isolation registry."""

from __future__ import annotations

import contextlib
import re
from collections.abc import Iterator
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import RLock
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from mcp.server.session import ServerSession

SessionRejectionReason = Literal[
    "invalid_session_id",
    "invalid_method",
    "unknown_session",
    "expired_session",
    "route_mismatch",
    "token_generation_mismatch",
    "capacity_exceeded",
]

DEFAULT_MAX_ACTIVE_SESSIONS = 128
ALLOWED_MCP_HTTP_METHODS: frozenset[str] = frozenset({"GET", "POST", "DELETE"})
_SCOPED_SERVER_PATH_PATTERN = re.compile(r"^/servers/([A-Za-z0-9_-]+)/mcp$")
_SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{4,256}$")


class SessionOwnershipError(PermissionError):
    """Raised when an MCP session fails ownership, route, expiry, or credential validation."""

    def __init__(self, reason: SessionRejectionReason, message: str) -> None:
        super().__init__(message)
        self.reason: SessionRejectionReason = reason


@dataclass(frozen=True, slots=True)
class RoutingScope:
    """Canonical endpoint and upstream routing scope bound to an MCP session."""

    endpoint: str
    server_id: str | None = None

    @property
    def is_aggregated(self) -> bool:
        """Return True when this scope targets the aggregated '/mcp' endpoint."""
        return self.server_id is None

    @classmethod
    def aggregated(cls) -> RoutingScope:
        """Build the routing scope for the aggregated '/mcp' endpoint."""
        return cls(endpoint="/mcp", server_id=None)

    @classmethod
    def for_server(cls, server_id: str) -> RoutingScope:
        """Build the routing scope for '/servers/{server_id}/mcp'."""
        cleaned = server_id.strip()
        if not cleaned or not re.fullmatch(r"[A-Za-z0-9_-]+", cleaned):
            raise ValueError(f"Invalid server_id for routing scope: {server_id!r}")
        return cls(endpoint=f"/servers/{cleaned}/mcp", server_id=cleaned)

    @classmethod
    def from_path(cls, path: str) -> RoutingScope:
        """Parse an HTTP path into a canonical RoutingScope or raise ValueError."""
        normalized = path.rstrip("/") or "/"
        if normalized == "/mcp":
            return cls.aggregated()
        match = _SCOPED_SERVER_PATH_PATTERN.match(normalized)
        if match is not None:
            return cls.for_server(match.group(1))
        raise ValueError(f"Unsupported MCP endpoint path: {path!r}")


@dataclass(frozen=True, slots=True)
class BoundSession:
    """Immutable snapshot of a registered MCP session and its ownership binding."""

    session_id: str
    scope: RoutingScope
    token_generation: int
    created_at: datetime
    last_activity_at: datetime
    expires_at: datetime | None = None


@dataclass(slots=True)
class _SessionRecord:
    """Mutable internal registry entry holding ownership metadata and optional live session."""

    session_id: str
    scope: RoutingScope
    token_generation: int
    created_at: datetime
    last_activity_at: datetime
    server_session: ServerSession | None = None

    def to_bound(self, idle_timeout_seconds: float | None) -> BoundSession:
        expires_at = (
            self.last_activity_at + timedelta(seconds=idle_timeout_seconds)
            if idle_timeout_seconds is not None
            else None
        )
        return BoundSession(
            session_id=self.session_id,
            scope=self.scope,
            token_generation=self.token_generation,
            created_at=self.created_at,
            last_activity_at=self.last_activity_at,
            expires_at=expires_at,
        )


# Request-scoped ContextVar populated ONLY after explicit SessionRegistry ownership validation.
_validated_session_var: ContextVar[BoundSession | None] = ContextVar(
    "opentunnel_validated_mcp_session",
    default=None,
)


def current_validated_session() -> BoundSession | None:
    """Return the request-scoped BoundSession set after ownership validation, if any."""
    return _validated_session_var.get()


@contextlib.contextmanager
def bind_validated_session(session: BoundSession) -> Iterator[None]:
    """Bind a previously validated BoundSession for the duration of a single request."""
    token = _validated_session_var.set(session)
    try:
        yield
    finally:
        _validated_session_var.reset(token)


class SessionRegistry:
    """Authoritative thread-safe registry binding MCP sessions to endpoint & token generation.

    Security invariants:
    - Every initialized MCP session ID is permanently bound to its originating endpoint,
      routing scope, and authenticated token generation.
    - Every subsequent GET, POST, and DELETE request must pass `validate_request()`.
    - Cross-route and cross-server reuse, expired sessions, unknown session IDs, and
      invalidated credential generations are rejected explicitly.
    """

    def __init__(
        self,
        *,
        session_idle_timeout_seconds: float | None = 1800.0,
        max_sessions: int | None = DEFAULT_MAX_ACTIVE_SESSIONS,
    ) -> None:
        if session_idle_timeout_seconds is not None and session_idle_timeout_seconds <= 0:
            raise ValueError("session_idle_timeout_seconds must be positive or None.")
        if max_sessions is not None and max_sessions <= 0:
            raise ValueError("max_sessions must be positive or None.")
        self._lock = RLock()
        self._idle_timeout = session_idle_timeout_seconds
        self._max_sessions = max_sessions
        self._sessions: dict[str, _SessionRecord] = {}

    @property
    def session_idle_timeout_seconds(self) -> float | None:
        """Return configured idle timeout in seconds, or None if disabled."""
        return self._idle_timeout

    @property
    def max_sessions(self) -> int | None:
        """Return configured maximum number of concurrent active sessions, or None if unlimited."""
        return self._max_sessions

    def configure_limits(
        self,
        *,
        session_idle_timeout_seconds: float | None,
        max_sessions: int | None,
    ) -> None:
        """Synchronize session idle timeout and capacity limits with GatewayServer."""
        if session_idle_timeout_seconds is not None and session_idle_timeout_seconds <= 0:
            raise ValueError("session_idle_timeout_seconds must be positive or None.")
        if max_sessions is not None and max_sessions <= 0:
            raise ValueError("max_sessions must be positive or None.")
        with self._lock:
            self._idle_timeout = session_idle_timeout_seconds
            self._max_sessions = max_sessions

    def session_ids(self) -> frozenset[str]:
        """Return all currently stored session IDs without modifying registry state."""
        with self._lock:
            return frozenset(self._sessions.keys())

    def touch_session(self, session_id: str, *, now: datetime | None = None) -> bool:
        """Refresh last_activity_at for an actively streaming session so it is not expired."""
        timestamp = now or datetime.now(UTC)
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None:
                return False
            record.last_activity_at = timestamp
            return True

    def register_session(
        self,
        session_id: str,
        *,
        scope: RoutingScope,
        token_generation: int,
        server_session: ServerSession | None = None,
        now: datetime | None = None,
        enforce_capacity: bool = True,
    ) -> BoundSession:
        """Bind a newly initialized MCP session ID to its endpoint, scope, and token generation."""
        self._validate_session_id_format(session_id)
        if token_generation <= 0:
            raise ValueError("token_generation must be a positive integer.")

        timestamp = now or datetime.now(UTC)
        with self._lock:
            existing = self._sessions.get(session_id)
            if existing is not None:
                if existing.scope != scope or existing.token_generation != token_generation:
                    raise SessionOwnershipError(
                        "route_mismatch",
                        "Session ID is already registered to a different route or credential.",
                    )
                if server_session is not None:
                    existing.server_session = server_session
                existing.last_activity_at = timestamp
                return existing.to_bound(self._idle_timeout)

            if (
                enforce_capacity
                and self._max_sessions is not None
                and len(self._sessions) >= self._max_sessions
            ):
                self.purge_expired(timestamp)
                if len(self._sessions) >= self._max_sessions:
                    raise SessionOwnershipError(
                        "capacity_exceeded",
                        "Maximum number of active MCP sessions reached.",
                    )

            record = _SessionRecord(
                session_id=session_id,
                scope=scope,
                token_generation=token_generation,
                created_at=timestamp,
                last_activity_at=timestamp,
                server_session=server_session,
            )
            self._sessions[session_id] = record
            return record.to_bound(self._idle_timeout)

    def attach_server_session(self, session_id: str, server_session: ServerSession) -> None:
        """Attach the live MCP ServerSession for downstream tool-list notifications."""
        with self._lock:
            record = self._sessions.get(session_id)
            if record is not None:
                record.server_session = server_session

    def validate_request(
        self,
        session_id: str,
        *,
        endpoint: str,
        method: str,
        token_generation: int,
        now: datetime | None = None,
    ) -> BoundSession:
        """Validate session ownership on every GET, POST, and DELETE request."""
        self._validate_session_id_format(session_id)
        normalized_method = method.upper()
        if normalized_method not in ALLOWED_MCP_HTTP_METHODS:
            raise SessionOwnershipError(
                "invalid_method",
                f"Unsupported HTTP method for MCP session: {method!r}",
            )

        normalized_endpoint = endpoint.rstrip("/") or "/"
        timestamp = now or datetime.now(UTC)

        with self._lock:
            record = self._sessions.get(session_id)
            if record is None:
                raise SessionOwnershipError("unknown_session", "Session not found.")

            if self._is_expired(record, timestamp):
                self._sessions.pop(session_id, None)
                raise SessionOwnershipError("expired_session", "Session has expired.")

            if record.scope.endpoint != normalized_endpoint:
                raise SessionOwnershipError(
                    "route_mismatch",
                    "Session is bound to a different MCP endpoint.",
                )

            if record.token_generation != token_generation:
                raise SessionOwnershipError(
                    "token_generation_mismatch",
                    "Session credential generation is no longer valid.",
                )

            record.last_activity_at = timestamp
            return record.to_bound(self._idle_timeout)

    def resolve_scope(
        self,
        session_id: str,
        *,
        expected_token_generation: int | None = None,
        now: datetime | None = None,
    ) -> RoutingScope:
        """Resolve authoritative RoutingScope for a session directly from the registry."""
        self._validate_session_id_format(session_id)
        timestamp = now or datetime.now(UTC)

        with self._lock:
            record = self._sessions.get(session_id)
            if record is None:
                raise SessionOwnershipError("unknown_session", "Session not found.")
            if self._is_expired(record, timestamp):
                self._sessions.pop(session_id, None)
                raise SessionOwnershipError("expired_session", "Session has expired.")
            if (
                expected_token_generation is not None
                and record.token_generation != expected_token_generation
            ):
                raise SessionOwnershipError(
                    "token_generation_mismatch",
                    "Session credential generation is no longer valid.",
                )
            return record.scope

    def get_session(self, session_id: str) -> BoundSession | None:
        """Return BoundSession snapshot if registered and non-expired, else None."""
        now = datetime.now(UTC)
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None:
                return None
            if self._is_expired(record, now):
                self._sessions.pop(session_id, None)
                return None
            return record.to_bound(self._idle_timeout)

    def remove_session(self, session_id: str) -> BoundSession | None:
        """Remove session ownership on explicit termination or disconnect."""
        with self._lock:
            record = self._sessions.pop(session_id, None)
            return record.to_bound(self._idle_timeout) if record is not None else None

    def invalidate_generation(self, token_generation: int) -> tuple[BoundSession, ...]:
        """Invalidate and remove all sessions bound to the given credential generation."""
        with self._lock:
            removed: list[BoundSession] = []
            for sid in list(self._sessions.keys()):
                record = self._sessions[sid]
                if record.token_generation == token_generation:
                    self._sessions.pop(sid, None)
                    removed.append(record.to_bound(self._idle_timeout))
            return tuple(removed)

    def invalidate_all(self) -> tuple[BoundSession, ...]:
        """Invalidate and remove all registered sessions (e.g. on rotation/revocation/shutdown)."""
        with self._lock:
            removed = tuple(
                record.to_bound(self._idle_timeout) for record in self._sessions.values()
            )
            self._sessions.clear()
            return removed

    def expired_session_ids(
        self,
        *,
        now: datetime | None = None,
        grace_seconds: float = 0.0,
    ) -> tuple[str, ...]:
        """Return IDs of sessions whose idle duration exceeds timeout + grace without removing."""
        if self._idle_timeout is None:
            return ()
        timestamp = now or datetime.now(UTC)
        threshold = self._idle_timeout + max(0.0, grace_seconds)
        with self._lock:
            return tuple(
                sid
                for sid, record in self._sessions.items()
                if (timestamp - record.last_activity_at).total_seconds() >= threshold
            )

    def purge_expired(self, now: datetime | None = None) -> tuple[BoundSession, ...]:
        """Remove and return all sessions that have exceeded idle timeout."""
        timestamp = now or datetime.now(UTC)
        with self._lock:
            expired: list[BoundSession] = []
            for sid in list(self._sessions.keys()):
                record = self._sessions[sid]
                if self._is_expired(record, timestamp):
                    self._sessions.pop(sid, None)
                    expired.append(record.to_bound(self._idle_timeout))
            return tuple(expired)

    def active_sessions(self, *, now: datetime | None = None) -> tuple[BoundSession, ...]:
        """Return snapshots of all currently active non-expired sessions."""
        timestamp = now or datetime.now(UTC)
        with self._lock:
            self.purge_expired(timestamp)
            return tuple(record.to_bound(self._idle_timeout) for record in self._sessions.values())

    def affected_live_sessions(
        self,
        server_id: str | None = None,
    ) -> tuple[tuple[BoundSession, ServerSession], ...]:
        """Return live (BoundSession, ServerSession) pairs affected by an upstream server change.

        Aggregated '/mcp' sessions are always affected. Scoped '/servers/{id}/mcp' sessions
        are affected only when `server_id` matches their bound server (or `server_id is None`).
        """
        now = datetime.now(UTC)
        with self._lock:
            self.purge_expired(now)
            targets: list[tuple[BoundSession, ServerSession]] = []
            for record in self._sessions.values():
                if record.server_session is None:
                    continue
                if (
                    server_id is None
                    or record.scope.is_aggregated
                    or record.scope.server_id == server_id
                ):
                    targets.append((record.to_bound(self._idle_timeout), record.server_session))
            return tuple(targets)

    def _is_expired(self, record: _SessionRecord, now: datetime) -> bool:
        if self._idle_timeout is None:
            return False
        return (now - record.last_activity_at).total_seconds() >= self._idle_timeout

    @staticmethod
    def _validate_session_id_format(session_id: str) -> None:
        if not isinstance(session_id, str) or not _SESSION_ID_PATTERN.match(session_id):
            raise SessionOwnershipError("invalid_session_id", "Invalid MCP session ID format.")
