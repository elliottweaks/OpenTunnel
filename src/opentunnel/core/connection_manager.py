"""Real-time connection, SSE stream, HTTP request, and session history tracking."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import RLock
from typing import Literal

from opentunnel.logging.logger import redact_sensitive_text

SessionMonitorState = Literal["active", "active_sse", "closed", "terminated", "error"]
MonitorCallback = Callable[[], None]

_MAX_USER_AGENT_LEN = 120
_MAX_HISTORY_ENTRIES = 100


def sanitize_user_agent(raw_user_agent: str | None) -> str:
    """Return a clean, printable, secret-safe User-Agent display label."""
    if not raw_user_agent:
        return "MCP Client"
    cleaned = "".join(ch for ch in raw_user_agent.strip() if 32 <= ord(ch) < 127)
    cleaned = redact_sensitive_text(cleaned)
    if not cleaned:
        return "MCP Client"
    if len(cleaned) > _MAX_USER_AGENT_LEN:
        return cleaned[: _MAX_USER_AGENT_LEN - 3] + "..."
    return cleaned


def opaque_session_label(session_id: str) -> str:
    """Return a short opaque identifier for display without exposing full internal IDs."""
    cleaned = session_id.strip()
    if len(cleaned) <= 12:
        return cleaned
    return f"{cleaned[:12]}..."


@dataclass(frozen=True, slots=True)
class HttpRequestMetrics:
    """Discrete HTTP request counters (distinct from continuously connected sessions)."""

    total_requests: int = 0
    in_flight_requests: int = 0
    completed_requests: int = 0
    rejected_requests: int = 0
    failed_requests: int = 0


@dataclass(frozen=True, slots=True)
class ConnectionRecord:
    """Immutable snapshot of an active or historical MCP gateway session."""

    opaque_id: str
    client_address: str
    user_agent: str
    associated_target: str
    state: SessionMonitorState
    created_at: datetime
    last_activity_at: datetime
    request_count: int = 0
    error_count: int = 0
    active_sse_streams: int = 0
    last_error: str | None = None
    closed_at: datetime | None = None
    close_reason: str | None = None

    def duration_seconds(self, now: datetime | None = None) -> float:
        """Return elapsed duration in seconds (until closed_at if closed, else now)."""
        end = self.closed_at or now or datetime.now(UTC)
        return max(0.0, (end - self.created_at).total_seconds())


@dataclass(slots=True)
class _MutableSession:
    session_id: str
    opaque_id: str
    client_address: str
    user_agent: str
    associated_target: str
    created_at: datetime
    last_activity_at: datetime
    request_count: int = 0
    error_count: int = 0
    sse_stream_ids: set[str] = field(default_factory=set)
    last_error: str | None = None

    @property
    def active_sse_streams(self) -> int:
        return len(self.sse_stream_ids)

    def snapshot(
        self,
        *,
        state: SessionMonitorState | None = None,
        closed_at: datetime | None = None,
        close_reason: str | None = None,
    ) -> ConnectionRecord:
        stream_count = len(self.sse_stream_ids)
        effective_state: SessionMonitorState
        if state is not None:
            effective_state = state
        elif stream_count > 0:
            effective_state = "active_sse"
        else:
            effective_state = "active"
        return ConnectionRecord(
            opaque_id=self.opaque_id,
            client_address=self.client_address,
            user_agent=self.user_agent,
            associated_target=self.associated_target,
            state=effective_state,
            created_at=self.created_at,
            last_activity_at=self.last_activity_at,
            request_count=self.request_count,
            error_count=self.error_count,
            active_sse_streams=stream_count,
            last_error=self.last_error,
            closed_at=closed_at,
            close_reason=close_reason,
        )


@dataclass(frozen=True, slots=True)
class MonitoringSnapshot:
    """Consistent point-in-time view of all four connection monitoring categories."""

    active_sessions: tuple[ConnectionRecord, ...]
    historical_sessions: tuple[ConnectionRecord, ...]
    active_sse_streams: int
    http_metrics: HttpRequestMetrics


class ConnectionManager:
    """Tracks active MCP sessions, active SSE streams, HTTP requests, and session history.

    Never records bearer tokens, credential hashes, or sensitive request payloads.
    """

    def __init__(self, *, max_history: int = _MAX_HISTORY_ENTRIES) -> None:
        if max_history <= 0:
            raise ValueError("max_history must be positive.")
        self._lock = RLock()
        self._active: dict[str, _MutableSession] = {}
        self._history: deque[ConnectionRecord] = deque(maxlen=max_history)
        self._active_sse_streams: dict[str, str | None] = {}
        self._next_stream_seq = 0

        self._total_requests = 0
        self._in_flight_requests = 0
        self._completed_requests = 0
        self._rejected_requests = 0
        self._failed_requests = 0

        self._listeners: list[MonitorCallback] = []

    def on_changed(self, callback: MonitorCallback) -> None:
        """Subscribe to monitoring state updates."""
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def remove_listener(self, callback: MonitorCallback) -> None:
        """Unsubscribe a previously registered callback."""
        with self._lock:
            if callback in self._listeners:
                self._listeners.remove(callback)

    def snapshot(self) -> MonitoringSnapshot:
        """Return a consistent snapshot of active sessions, SSE streams, HTTP stats, and history."""
        with self._lock:
            active = tuple(entry.snapshot() for entry in self._active.values())
            history = tuple(reversed(self._history))
            metrics = HttpRequestMetrics(
                total_requests=self._total_requests,
                in_flight_requests=self._in_flight_requests,
                completed_requests=self._completed_requests,
                rejected_requests=self._rejected_requests,
                failed_requests=self._failed_requests,
            )
            return MonitoringSnapshot(
                active_sessions=active,
                historical_sessions=history,
                active_sse_streams=len(self._active_sse_streams),
                http_metrics=metrics,
            )

    @property
    def active_session_count(self) -> int:
        """Return count of currently active MCP sessions."""
        with self._lock:
            return len(self._active)

    @property
    def active_sse_stream_count(self) -> int:
        """Return count of currently open SSE streams."""
        with self._lock:
            return len(self._active_sse_streams)

    def active_session_ids(self) -> frozenset[str]:
        """Return the set of currently tracked active MCP session IDs."""
        with self._lock:
            return frozenset(self._active.keys())

    def has_active_streams(self, session_id: str) -> bool:
        """Return True if the session currently owns at least one open SSE stream."""
        with self._lock:
            entry = self._active.get(session_id)
            return entry is not None and len(entry.sse_stream_ids) > 0

    def begin_http_request(self) -> None:
        """Record arrival of a discrete HTTP request."""
        with self._lock:
            self._total_requests += 1
            self._in_flight_requests += 1
            listeners = tuple(self._listeners)
        self._notify(listeners)

    def finish_http_request(
        self,
        *,
        status_code: int,
        session_id: str | None = None,
        error_message: str | None = None,
    ) -> None:
        """Record completion of a discrete HTTP request and update per-session counters."""
        now = datetime.now(UTC)
        safe_error = redact_sensitive_text(error_message) if error_message else None
        with self._lock:
            self._in_flight_requests = max(0, self._in_flight_requests - 1)
            if status_code >= 500:
                self._failed_requests += 1
            elif status_code >= 400:
                self._rejected_requests += 1
            else:
                self._completed_requests += 1

            if session_id is not None and session_id in self._active:
                entry = self._active[session_id]
                entry.request_count += 1
                entry.last_activity_at = now
                if status_code >= 400 or safe_error is not None:
                    entry.error_count += 1
                    entry.last_error = safe_error or f"HTTP {status_code}"

            listeners = tuple(self._listeners)
        self._notify(listeners)

    def register_session(
        self,
        session_id: str,
        *,
        client_address: str,
        user_agent: str | None,
        associated_target: str,
        now: datetime | None = None,
    ) -> ConnectionRecord:
        """Register a newly initialized authenticated MCP session."""
        timestamp = now or datetime.now(UTC)
        with self._lock:
            existing = self._active.get(session_id)
            if existing is not None:
                existing.last_activity_at = timestamp
                return existing.snapshot()

            entry = _MutableSession(
                session_id=session_id,
                opaque_id=opaque_session_label(session_id),
                client_address=client_address or "127.0.0.1",
                user_agent=sanitize_user_agent(user_agent),
                associated_target=associated_target,
                created_at=timestamp,
                last_activity_at=timestamp,
                request_count=1,
            )
            self._active[session_id] = entry
            record = entry.snapshot()
            listeners = tuple(self._listeners)
        self._notify(listeners)
        return record

    def open_sse_stream(
        self,
        session_id: str | None,
        *,
        stream_id: str | None = None,
    ) -> str:
        """Register a unique open SSE stream idempotently and return its stream_id."""
        now = datetime.now(UTC)
        with self._lock:
            if stream_id is None:
                self._next_stream_seq += 1
                resolved_id = f"sse-{self._next_stream_seq}"
            else:
                resolved_id = stream_id

            if resolved_id in self._active_sse_streams:
                return resolved_id

            self._active_sse_streams[resolved_id] = session_id
            if session_id is not None and session_id in self._active:
                entry = self._active[session_id]
                entry.sse_stream_ids.add(resolved_id)
                entry.last_activity_at = now
            listeners = tuple(self._listeners)
        self._notify(listeners)
        return resolved_id

    def close_sse_stream(
        self,
        session_id: str | None = None,
        *,
        stream_id: str | None = None,
        error_message: str | None = None,
    ) -> bool:
        """Close a specific SSE stream idempotently without affecting unrelated streams.

        Returns True if an active stream was closed, or False if it was already closed
        (for example, by a prior `close_session()` or duplicate cleanup call).
        """
        now = datetime.now(UTC)
        safe_error = redact_sensitive_text(error_message) if error_message else None
        with self._lock:
            target_id: str | None = None
            target_session_id: str | None = session_id
            if stream_id is not None:
                if stream_id not in self._active_sse_streams:
                    return False
                target_id = stream_id
                target_session_id = self._active_sse_streams.pop(stream_id)
            else:
                # Backwards-compatible fallback when caller does not supply a stream_id.
                for candidate_id, owner_sid in self._active_sse_streams.items():
                    if owner_sid == session_id:
                        target_id = candidate_id
                        break
                if target_id is None:
                    return False
                target_session_id = self._active_sse_streams.pop(target_id)

            if target_session_id is not None and target_session_id in self._active:
                entry = self._active[target_session_id]
                entry.sse_stream_ids.discard(target_id)
                entry.last_activity_at = now
                if safe_error:
                    entry.error_count += 1
                    entry.last_error = safe_error
            listeners = tuple(self._listeners)
        self._notify(listeners)
        return True

    def close_session(
        self,
        session_id: str,
        *,
        state: SessionMonitorState = "closed",
        reason: str = "client_terminated",
        now: datetime | None = None,
    ) -> ConnectionRecord | None:
        """Move an active MCP session and its tracked SSE streams to historical connections."""
        timestamp = now or datetime.now(UTC)
        with self._lock:
            entry = self._active.pop(session_id, None)
            if entry is None:
                return None
            for owned_stream_id in entry.sse_stream_ids:
                self._active_sse_streams.pop(owned_stream_id, None)
            entry.sse_stream_ids.clear()
            record = entry.snapshot(state=state, closed_at=timestamp, close_reason=reason)
            self._history.append(record)
            listeners = tuple(self._listeners)
        self._notify(listeners)
        return record

    def close_all_sessions(
        self,
        *,
        state: SessionMonitorState = "terminated",
        reason: str = "gateway_stopped",
    ) -> tuple[ConnectionRecord, ...]:
        """Terminate and archive all currently active sessions (e.g. shutdown/rotation)."""
        now = datetime.now(UTC)
        with self._lock:
            if not self._active:
                if self._active_sse_streams:
                    self._active_sse_streams.clear()
                return ()
            archived: list[ConnectionRecord] = []
            for entry in self._active.values():
                entry.sse_stream_ids.clear()
                record = entry.snapshot(state=state, closed_at=now, close_reason=reason)
                self._history.append(record)
                archived.append(record)
            self._active.clear()
            self._active_sse_streams.clear()
            listeners = tuple(self._listeners)
        self._notify(listeners)
        return tuple(archived)

    @staticmethod
    def _notify(listeners: tuple[MonitorCallback, ...]) -> None:
        for callback in listeners:
            callback()
