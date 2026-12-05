"""Decoupled application state and event observer hub for OpenTunnel."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from opentunnel.configuration.settings import (
    AppSettings,
    LogLevel,
    ServerConfig,
    validate_server_config,
    validate_settings,
)
from opentunnel.logging.logger import ActivityLogStore, LogEntry

StateCallback = Callable[[], None]


class AppState:
    """Central source of truth for real OpenTunnel application state.

    All GUI views read exclusively from this state container so no simulated
    statuses or hardcoded statistics exist in the presentation layer.
    """

    def __init__(
        self,
        settings: AppSettings | None = None,
        log_store: ActivityLogStore | None = None,
    ) -> None:
        self._settings = settings or AppSettings()
        validate_settings(self._settings)

        self._servers: dict[str, ServerConfig] = {}
        self._log_store = log_store or ActivityLogStore(
            max_entries=self._settings.logging.max_entries,
            min_level=self._settings.logging.level,
        )

        # Genuine runtime state (updated by future Phase 3 & 4 core/gateway services)
        self._gateway_running = False
        self._active_connections = 0
        self._auth_token_configured = False
        self._running_server_ids: set[str] = set()

        self._servers_listeners: list[StateCallback] = []
        self._settings_listeners: list[StateCallback] = []

    @property
    def settings(self) -> AppSettings:
        """Return current validated application settings."""
        return self._settings

    @property
    def log_store(self) -> ActivityLogStore:
        """Return the structured activity log store."""
        return self._log_store

    @property
    def gateway_running(self) -> bool:
        """Return True only when the local HTTP gateway is actually running."""
        return self._gateway_running

    @property
    def active_connections(self) -> int:
        """Return count of currently active MCP client connections."""
        return self._active_connections

    @property
    def auth_token_configured(self) -> bool:
        """Return True only when an authentication token is stored in the OS keyring."""
        return self._auth_token_configured

    def is_server_running(self, server_id: str) -> bool:
        """Return True if the specified server process is currently running."""
        return server_id in self._running_server_ids

    @property
    def running_server_count(self) -> int:
        """Return number of currently running MCP server processes."""
        return len(self._running_server_ids)

    def servers(self) -> tuple[ServerConfig, ...]:
        """Return all configured MCP servers in insertion order."""
        return tuple(self._servers.values())

    def get_server(self, server_id: str) -> ServerConfig:
        """Return a configured server by ID or raise KeyError."""
        if server_id not in self._servers:
            raise KeyError(f"Unknown server ID: {server_id!r}")
        return self._servers[server_id]

    def on_servers_changed(self, callback: StateCallback) -> None:
        """Subscribe to server configuration list changes."""
        if callback not in self._servers_listeners:
            self._servers_listeners.append(callback)

    def on_settings_changed(self, callback: StateCallback) -> None:
        """Subscribe to application settings changes."""
        if callback not in self._settings_listeners:
            self._settings_listeners.append(callback)

    def log(self, severity: LogLevel, component: str, message: str) -> LogEntry | None:
        """Record a structured secret-safe application event."""
        return self._log_store.record(severity, component, message)

    def add_server(self, config: ServerConfig) -> ServerConfig:
        """Validate and register a new MCP server configuration."""
        normalized = self._normalize_server(config)
        validate_server_config(normalized)
        if normalized.server_id in self._servers:
            raise ValueError(f"Server ID already exists: {normalized.server_id!r}")
        self._assert_unique_name(normalized.name)

        self._servers[normalized.server_id] = normalized
        self.log(
            "INFO",
            "Servers",
            f"Added MCP server configuration '{normalized.name}' ({normalized.transport}).",
        )
        self._notify(self._servers_listeners)
        return normalized

    def update_server(self, config: ServerConfig) -> ServerConfig:
        """Validate and update an existing MCP server configuration."""
        if config.server_id not in self._servers:
            raise KeyError(f"Unknown server ID: {config.server_id!r}")
        normalized = self._normalize_server(config)
        validate_server_config(normalized)
        self._assert_unique_name(normalized.name, ignore_id=normalized.server_id)

        self._servers[normalized.server_id] = normalized
        self.log("INFO", "Servers", f"Updated MCP server configuration '{normalized.name}'.")
        self._notify(self._servers_listeners)
        return normalized

    def remove_server(self, server_id: str) -> ServerConfig:
        """Remove a configured MCP server by ID."""
        if server_id not in self._servers:
            raise KeyError(f"Unknown server ID: {server_id!r}")
        removed = self._servers.pop(server_id)
        self._running_server_ids.discard(server_id)
        self.log("INFO", "Servers", f"Removed MCP server configuration '{removed.name}'.")
        self._notify(self._servers_listeners)
        return removed

    def update_settings(self, new_settings: AppSettings) -> AppSettings:
        """Validate and apply updated application settings."""
        validate_settings(new_settings)
        self._settings = new_settings
        self._log_store.configure(
            max_entries=new_settings.logging.max_entries,
            min_level=new_settings.logging.level,
        )
        self.log(
            "INFO",
            "Settings",
            (
                f"Updated settings (gateway={new_settings.gateway.listening_address}, "
                f"log_level={new_settings.logging.level})."
            ),
        )
        self._notify(self._settings_listeners)
        return self._settings

    def _assert_unique_name(self, name: str, *, ignore_id: str | None = None) -> None:
        candidate = name.casefold()
        for existing in self._servers.values():
            if existing.server_id == ignore_id:
                continue
            if existing.name.casefold() == candidate:
                raise ValueError(f"A server named '{name}' already exists.")

    @staticmethod
    def _normalize_server(config: ServerConfig) -> ServerConfig:
        working_dir = config.working_directory.strip() if config.working_directory else None
        cleaned_env = {k.strip(): v for k, v in config.env_vars.items() if k.strip()}
        cleaned_args = tuple(arg for arg in config.arguments if arg != "")
        return replace(
            config,
            name=config.name.strip(),
            executable=config.executable.strip(),
            arguments=cleaned_args,
            working_directory=working_dir or None,
            env_vars=cleaned_env,
        )

    @staticmethod
    def _notify(listeners: list[StateCallback]) -> None:
        for callback in tuple(listeners):
            callback()
