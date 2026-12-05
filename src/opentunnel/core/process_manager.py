"""Runtime status models for locally managed MCP server processes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from opentunnel.mcp.discovery import DiscoverySnapshot

ServerRuntimeState = Literal["stopped", "starting", "running", "stopping", "error"]


@dataclass(frozen=True, slots=True)
class ServerRuntimeInfo:
    """Immutable snapshot of a managed MCP server's live process and session status."""

    server_id: str
    state: ServerRuntimeState = "stopped"
    discovery: DiscoverySnapshot | None = None
    last_error: str | None = None
    started_at: datetime | None = None
    last_health_check_at: datetime | None = None
    healthy: bool = False

    @property
    def tool_count(self) -> int:
        """Return number of discovered tools if a discovery snapshot exists."""
        return len(self.discovery.tools) if self.discovery is not None else 0
