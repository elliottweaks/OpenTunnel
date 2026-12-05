"""Decoupled application state and event observer hub for OpenTunnel."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from threading import RLock

from opentunnel.configuration.settings import (
    AppSettings,
    LogLevel,
    ServerConfig,
    validate_server_config,
    validate_settings,
)
from opentunnel.configuration.storage import ConfigSnapshot, ConfigStorage
from opentunnel.core.process_manager import ServerRuntimeInfo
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
        storage: ConfigStorage | None = None,
    ) -> None:
        self._lock = RLock()
        self._storage = storage
        self._settings = settings or AppSettings()
        validate_settings(self._settings)

        self._servers: dict[str, ServerConfig] = {}
        self._runtime: dict[str, ServerRuntimeInfo] = {}
        self._log_store = log_store or ActivityLogStore(
            max_entries=self._settings.logging.max_entries,
            min_level=self._settings.logging.level,
        )

        # Genuine runtime state
        self._gateway_running = False
        self._gateway_state = "stopped"
        self._gateway_error: str | None = None
        self._gateway_listening_address: str | None = None
        self._active_connections = 0
        self._auth_token_configured = False

        self._servers_listeners: list[StateCallback] = []
        self._settings_listeners: list[StateCallback] = []
        self._runtime_listeners: list[StateCallback] = []
        self._gateway_listeners: list[StateCallback] = []

        if self._storage is not None and settings is None:
            self._load_from_storage()

    def _load_from_storage(self) -> None:
        assert self._storage is not None
        result = self._storage.load()
        self._settings = result.snapshot.settings
        self._log_store.configure(
            max_entries=self._settings.logging.max_entries,
            min_level=self._settings.logging.level,
        )
        for server in result.snapshot.servers:
            self._servers[server.server_id] = server
            self._runtime[server.server_id] = ServerRuntimeInfo(server_id=server.server_id)
        if result.warning:
            self.log("WARNING", "Configuration", result.warning)
        elif result.loaded_from_disk:
            self.log(
                "INFO",
                "Configuration",
                f"Loaded {len(self._servers)} server configuration(s) from '{self._storage.path}'.",
            )

    def _persist_if_configured(self) -> None:
        if self._storage is None:
            return
        try:
            self._storage.save(self.snapshot())
        except OSError as exc:
            self.log("ERROR", "Configuration", f"Failed to persist configuration: {exc}")

    @property
    def storage(self) -> ConfigStorage | None:
        """Return the optional persistent configuration storage."""
        return self._storage

    @property
    def settings(self) -> AppSettings:
        """Return current validated application settings."""
        with self._lock:
            return self._settings

    @property
    def log_store(self) -> ActivityLogStore:
        """Return the structured activity log store."""
        return self._log_store

    @property
    def gateway_running(self) -> bool:
        """Return True only when the local HTTP gateway is actually running."""
        with self._lock:
            return self._gateway_running

    @property
    def gateway_state(self) -> str:
        """Return current lifecycle state of the HTTP gateway."""
        with self._lock:
            return self._gateway_state

    @property
    def gateway_error(self) -> str | None:
        """Return last gateway startup or runtime error, if any."""
        with self._lock:
            return self._gateway_error

    @property
    def gateway_listening_address(self) -> str:
        """Return active listening address if running, else configured address."""
        with self._lock:
            if self._gateway_running and self._gateway_listening_address:
                return self._gateway_listening_address
            return self._settings.gateway.listening_address

    def set_gateway_status(
        self,
        *,
        running: bool,
        state: str,
        error: str | None = None,
        listening_address: str | None = None,
    ) -> None:
        """Update real gateway runtime state and notify observers."""
        with self._lock:
            self._gateway_running = running
            self._gateway_state = state
            self._gateway_error = error
            self._gateway_listening_address = listening_address if running else None
            listeners = tuple(self._gateway_listeners)
        self._notify(listeners)

    @property
    def active_connections(self) -> int:
        """Return count of currently active MCP client connections."""
        with self._lock:
            return self._active_connections

    def set_active_connections(self, count: int) -> None:
        """Update real active MCP session count and notify observers."""
        with self._lock:
            self._active_connections = max(0, count)
            listeners = tuple(self._gateway_listeners)
        self._notify(listeners)

    @property
    def auth_token_configured(self) -> bool:
        """Return True only when an authentication token is stored in the OS keyring."""
        with self._lock:
            return self._auth_token_configured

    def set_auth_token_configured(self, configured: bool) -> None:
        """Update real authentication token configuration status and notify observers."""
        with self._lock:
            self._auth_token_configured = configured
            listeners = tuple(self._gateway_listeners)
        self._notify(listeners)

    def on_gateway_changed(self, callback: StateCallback) -> None:
        """Subscribe to gateway runtime, auth status, or connection count changes."""
        with self._lock:
            if callback not in self._gateway_listeners:
                self._gateway_listeners.append(callback)

    def runtime_info(self, server_id: str) -> ServerRuntimeInfo:
        """Return live runtime status for a configured server."""
        with self._lock:
            return self._runtime.get(server_id, ServerRuntimeInfo(server_id=server_id))

    def set_runtime_info(self, info: ServerRuntimeInfo) -> None:
        """Update live runtime status for a server and notify observers."""
        with self._lock:
            if info.server_id not in self._servers and info.state != "stopped":
                return
            self._runtime[info.server_id] = info
            listeners = tuple(self._runtime_listeners)
        self._notify(listeners)

    def is_server_running(self, server_id: str) -> bool:
        """Return True if the specified server process is currently running."""
        return self.runtime_info(server_id).state == "running"

    @property
    def running_server_count(self) -> int:
        """Return number of currently running MCP server processes."""
        with self._lock:
            return sum(
                1
                for server_id in self._servers
                if self._runtime.get(server_id, ServerRuntimeInfo(server_id=server_id)).state
                == "running"
            )

    @property
    def healthy_server_count(self) -> int:
        """Return number of running MCP servers currently reporting healthy."""
        with self._lock:
            return sum(
                1
                for server_id in self._servers
                if self._runtime.get(server_id, ServerRuntimeInfo(server_id=server_id)).state
                == "running"
                and self._runtime[server_id].healthy
            )

    def servers(self) -> tuple[ServerConfig, ...]:
        """Return all configured MCP servers in insertion order."""
        with self._lock:
            return tuple(self._servers.values())

    def get_server(self, server_id: str) -> ServerConfig:
        """Return a configured server by ID or raise KeyError."""
        with self._lock:
            if server_id not in self._servers:
                raise KeyError(f"Unknown server ID: {server_id!r}")
            return self._servers[server_id]

    def snapshot(self) -> ConfigSnapshot:
        """Return an immutable non-secret ConfigSnapshot of current settings and servers."""
        with self._lock:
            return ConfigSnapshot(settings=self._settings, servers=tuple(self._servers.values()))

    def apply_snapshot(self, snapshot: ConfigSnapshot) -> None:
        """Replace settings and server configurations from a validated ConfigSnapshot."""
        validate_settings(snapshot.settings)
        for server in snapshot.servers:
            validate_server_config(server)

        with self._lock:
            self._settings = snapshot.settings
            self._log_store.configure(
                max_entries=snapshot.settings.logging.max_entries,
                min_level=snapshot.settings.logging.level,
            )
            self._servers = {server.server_id: server for server in snapshot.servers}
            self._runtime = {
                server.server_id: self._runtime.get(
                    server.server_id, ServerRuntimeInfo(server_id=server.server_id)
                )
                for server in snapshot.servers
            }
            servers_listeners = tuple(self._servers_listeners)
            settings_listeners = tuple(self._settings_listeners)

        self._persist_if_configured()
        self.log(
            "INFO",
            "Configuration",
            f"Restored configuration ({len(snapshot.servers)} server(s)).",
        )
        self._notify(settings_listeners)
        self._notify(servers_listeners)

    def on_servers_changed(self, callback: StateCallback) -> None:
        """Subscribe to server configuration list changes."""
        with self._lock:
            if callback not in self._servers_listeners:
                self._servers_listeners.append(callback)

    def on_settings_changed(self, callback: StateCallback) -> None:
        """Subscribe to application settings changes."""
        with self._lock:
            if callback not in self._settings_listeners:
                self._settings_listeners.append(callback)

    def on_runtime_changed(self, callback: StateCallback) -> None:
        """Subscribe to live server runtime/health status changes."""
        with self._lock:
            if callback not in self._runtime_listeners:
                self._runtime_listeners.append(callback)

    def remove_listeners(self, callback: StateCallback) -> None:
        """Unsubscribe a callback from all state change channels."""
        with self._lock:
            for channel in (
                self._servers_listeners,
                self._settings_listeners,
                self._runtime_listeners,
                self._gateway_listeners,
            ):
                if callback in channel:
                    channel.remove(callback)

    def log(self, severity: LogLevel, component: str, message: str) -> LogEntry | None:
        """Record a structured secret-safe application event."""
        return self._log_store.record(severity, component, message)

    def add_server(self, config: ServerConfig) -> ServerConfig:
        """Validate and register a new MCP server configuration."""
        normalized = self._normalize_server(config)
        validate_server_config(normalized)
        with self._lock:
            if normalized.server_id in self._servers:
                raise ValueError(f"Server ID already exists: {normalized.server_id!r}")
            self._assert_unique_name(normalized.name)

            self._servers[normalized.server_id] = normalized
            self._runtime[normalized.server_id] = ServerRuntimeInfo(server_id=normalized.server_id)
            listeners = tuple(self._servers_listeners)

        self._persist_if_configured()
        self.log(
            "INFO",
            "Servers",
            f"Added MCP server configuration '{normalized.name}' ({normalized.transport}).",
        )
        self._notify(listeners)
        return normalized

    def update_server(self, config: ServerConfig) -> ServerConfig:
        """Validate and update an existing MCP server configuration."""
        normalized = self._normalize_server(config)
        validate_server_config(normalized)
        with self._lock:
            if normalized.server_id not in self._servers:
                raise KeyError(f"Unknown server ID: {normalized.server_id!r}")
            self._assert_unique_name(normalized.name, ignore_id=normalized.server_id)

            self._servers[normalized.server_id] = normalized
            listeners = tuple(self._servers_listeners)

        self._persist_if_configured()
        self.log("INFO", "Servers", f"Updated MCP server configuration '{normalized.name}'.")
        self._notify(listeners)
        return normalized

    def remove_server(self, server_id: str) -> ServerConfig:
        """Remove a configured MCP server by ID."""
        with self._lock:
            if server_id not in self._servers:
                raise KeyError(f"Unknown server ID: {server_id!r}")
            removed = self._servers.pop(server_id)
            self._runtime.pop(server_id, None)
            listeners = tuple(self._servers_listeners)

        self._persist_if_configured()
        self.log("INFO", "Servers", f"Removed MCP server configuration '{removed.name}'.")
        self._notify(listeners)
        return removed

    def update_settings(self, new_settings: AppSettings) -> AppSettings:
        """Validate and apply updated application settings."""
        validate_settings(new_settings)
        with self._lock:
            self._settings = new_settings
            self._log_store.configure(
                max_entries=new_settings.logging.max_entries,
                min_level=new_settings.logging.level,
            )
            listeners = tuple(self._settings_listeners)

        self._persist_if_configured()
        self.log(
            "INFO",
            "Settings",
            (
                f"Updated settings (gateway={new_settings.gateway.listening_address}, "
                f"log_level={new_settings.logging.level})."
            ),
        )
        self._notify(listeners)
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
    def _notify(listeners: tuple[StateCallback, ...]) -> None:
        for callback in listeners:
            callback()
