"""Structured, secret-safe activity logging for OpenTunnel."""

from __future__ import annotations

import re
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import RLock

from opentunnel.configuration.settings import LogLevel

_SEVERITY_RANK: dict[LogLevel, int] = {
    "DEBUG": 10,
    "INFO": 20,
    "WARNING": 30,
    "ERROR": 40,
}

_AUTH_HEADER_PATTERN = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9\-._~+/]+=*")
_OPENTUNNEL_TOKEN_PATTERN = re.compile(r"\bot_[A-Za-z0-9_-]{16,}\b")
_QUOTED_SECRET_PATTERN = re.compile(
    r"""(?i)(["']?\b(?:token|password|passwd|secret|api[_-]?key|access[_-]?key|auth[_-]?token)\b["']?"""
    r"""\s*[:=]\s*)(["'])([^"']+)\2"""
)
_UNQUOTED_SECRET_PATTERN = re.compile(
    r"(?i)\b(token|password|passwd|secret|api[_-]?key|access[_-]?key|auth[_-]?token)"
    r"(\s*[:=]\s*)([^\s,;\"']+)"
)


def redact_sensitive_text(message: str, *, extra_values: Iterable[str] = ()) -> str:
    """Redact common credential patterns (quoted or unquoted), ot_ tokens, and extra values."""
    redacted = _AUTH_HEADER_PATTERN.sub(r"\1 [REDACTED]", message)
    redacted = _OPENTUNNEL_TOKEN_PATTERN.sub("[REDACTED]", redacted)
    redacted = _QUOTED_SECRET_PATTERN.sub(r"\1\2[REDACTED]\2", redacted)
    redacted = _UNQUOTED_SECRET_PATTERN.sub(r"\1\2[REDACTED]", redacted)
    for raw in extra_values:
        if len(raw) >= 6 and raw in redacted:
            redacted = redacted.replace(raw, "[REDACTED]")
    return redacted


@dataclass(frozen=True, slots=True)
class LogEntry:
    """Single immutable structured application event."""

    timestamp: datetime
    severity: LogLevel
    component: str
    message: str

    def formatted_timestamp(self) -> str:
        """Return timestamp formatted in local time (YYYY-MM-DD HH:MM:SS)."""
        return self.timestamp.astimezone().strftime("%Y-%m-%d %H:%M:%S")


LogListener = Callable[[LogEntry], None]


class ActivityLogStore:
    """Thread-safe bounded in-memory store for secret-safe application events."""

    def __init__(self, *, max_entries: int = 1000, min_level: LogLevel = "INFO") -> None:
        self._lock = RLock()
        self._max_entries = max_entries
        self._min_level: LogLevel = min_level
        self._entries: deque[LogEntry] = deque(maxlen=max_entries)
        self._listeners: list[LogListener] = []

    @property
    def max_entries(self) -> int:
        """Return maximum number of entries retained in memory."""
        with self._lock:
            return self._max_entries

    @property
    def min_level(self) -> LogLevel:
        """Return minimum severity level recorded by the store."""
        with self._lock:
            return self._min_level

    def configure(self, *, max_entries: int, min_level: LogLevel) -> None:
        """Update retention size and minimum severity level."""
        with self._lock:
            self._min_level = min_level
            if max_entries != self._max_entries:
                self._max_entries = max_entries
                self._entries = deque(self._entries, maxlen=max_entries)

    def add_listener(self, listener: LogListener) -> None:
        """Register a callback invoked whenever a new entry is recorded."""
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def remove_listener(self, listener: LogListener) -> None:
        """Unregister a previously registered callback."""
        with self._lock:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def record(self, severity: LogLevel, component: str, message: str) -> LogEntry | None:
        """Record a redacted log entry if it meets the minimum severity level."""
        with self._lock:
            if _SEVERITY_RANK[severity] < _SEVERITY_RANK[self._min_level]:
                return None
            entry = LogEntry(
                timestamp=datetime.now(UTC),
                severity=severity,
                component=component.strip() or "Application",
                message=redact_sensitive_text(message.strip()),
            )
            self._entries.append(entry)
            listeners = tuple(self._listeners)

        for listener in listeners:
            listener(entry)
        return entry

    def entries(self) -> tuple[LogEntry, ...]:
        """Return all stored entries in chronological order."""
        with self._lock:
            return tuple(self._entries)

    def recent(self, limit: int = 8) -> tuple[LogEntry, ...]:
        """Return up to `limit` most recent entries, newest first."""
        with self._lock:
            items = list(self._entries)[-limit:]
            items.reverse()
            return tuple(items)

    def components(self) -> tuple[str, ...]:
        """Return sorted unique component names present in the store."""
        with self._lock:
            return tuple(sorted({entry.component for entry in self._entries}))

    def filter_entries(
        self,
        *,
        severity: str = "ALL",
        component: str = "ALL",
        query: str = "",
    ) -> tuple[LogEntry, ...]:
        """Return entries matching severity, component, and case-insensitive search text."""
        normalized_query = query.strip().lower()
        with self._lock:
            result: list[LogEntry] = []
            for entry in self._entries:
                if severity != "ALL" and entry.severity != severity:
                    continue
                if component != "ALL" and entry.component != component:
                    continue
                if normalized_query and (
                    normalized_query not in entry.message.lower()
                    and normalized_query not in entry.component.lower()
                    and normalized_query not in entry.severity.lower()
                ):
                    continue
                result.append(entry)
            return tuple(result)

    def clear(self) -> None:
        """Clear all in-memory log entries."""
        with self._lock:
            self._entries.clear()
