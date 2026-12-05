"""Atomic JSON persistence, validation, and backup/restore for OpenTunnel configuration."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from opentunnel.configuration.settings import (
    AppSettings,
    GatewaySettings,
    LoggingSettings,
    LogLevel,
    ServerConfig,
    ThemeMode,
    default_config_dir,
    validate_server_config,
    validate_settings,
)

CONFIG_SCHEMA_VERSION = 1
DEFAULT_CONFIG_FILENAME = "config.json"


@dataclass(frozen=True, slots=True)
class ConfigSnapshot:
    """Complete non-secret configuration state persisted to disk."""

    settings: AppSettings
    servers: tuple[ServerConfig, ...] = ()
    schema_version: int = CONFIG_SCHEMA_VERSION


@dataclass(frozen=True, slots=True)
class LoadResult:
    """Result of loading configuration from disk, including corruption recovery details."""

    snapshot: ConfigSnapshot
    loaded_from_disk: bool
    warning: str | None = None
    corrupt_backup_path: Path | None = None


def serialize_snapshot(snapshot: ConfigSnapshot) -> dict[str, Any]:
    """Serialize a validated ConfigSnapshot to a JSON-compatible dictionary."""
    validate_settings(snapshot.settings)
    for server in snapshot.servers:
        validate_server_config(server)

    return {
        "schema_version": CONFIG_SCHEMA_VERSION,
        "settings": {
            "gateway": {
                "host": snapshot.settings.gateway.host,
                "port": snapshot.settings.gateway.port,
                "require_authentication": snapshot.settings.gateway.require_authentication,
            },
            "logging": {
                "level": snapshot.settings.logging.level,
                "max_entries": snapshot.settings.logging.max_entries,
            },
            "start_minimized": snapshot.settings.start_minimized,
            "auto_start_servers": snapshot.settings.auto_start_servers,
            "theme": snapshot.settings.theme,
        },
        "servers": [
            {
                "server_id": server.server_id,
                "name": server.name,
                "executable": server.executable,
                "arguments": list(server.arguments),
                "working_directory": server.working_directory,
                "env_vars": dict(server.env_vars),
                "transport": server.transport,
                "enabled": server.enabled,
            }
            for server in snapshot.servers
        ],
    }


def deserialize_snapshot(data: Any) -> ConfigSnapshot:
    """Parse and validate a ConfigSnapshot from a decoded JSON object."""
    if not isinstance(data, dict):
        raise ValueError("Configuration root must be a JSON object.")

    version = data.get("schema_version")
    if version != CONFIG_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported configuration schema_version: {version!r} "
            f"(expected {CONFIG_SCHEMA_VERSION})."
        )

    raw_settings = data.get("settings")
    if not isinstance(raw_settings, dict):
        raise ValueError("Configuration 'settings' must be a JSON object.")

    raw_gateway = raw_settings.get("gateway")
    if not isinstance(raw_gateway, dict):
        raise ValueError("Configuration 'settings.gateway' must be a JSON object.")

    raw_logging = raw_settings.get("logging")
    if not isinstance(raw_logging, dict):
        raise ValueError("Configuration 'settings.logging' must be a JSON object.")

    host = raw_gateway.get("host", "127.0.0.1")
    port = raw_gateway.get("port", 8765)
    require_auth = raw_gateway.get("require_authentication", True)
    if not isinstance(host, str):
        raise ValueError("Gateway host must be a string.")
    if isinstance(port, bool) or not isinstance(port, int):
        raise ValueError("Gateway port must be an integer.")
    if not isinstance(require_auth, bool):
        raise ValueError("Gateway require_authentication must be a boolean.")

    level = raw_logging.get("level", "INFO")
    max_entries = raw_logging.get("max_entries", 1000)
    if not isinstance(level, str) or level not in ("DEBUG", "INFO", "WARNING", "ERROR"):
        raise ValueError(f"Unsupported logging level: {level!r}.")
    if isinstance(max_entries, bool) or not isinstance(max_entries, int):
        raise ValueError("Logging max_entries must be an integer.")

    start_minimized = raw_settings.get("start_minimized", False)
    auto_start_servers = raw_settings.get("auto_start_servers", False)
    theme = raw_settings.get("theme", "dark")
    if not isinstance(start_minimized, bool) or not isinstance(auto_start_servers, bool):
        raise ValueError("Startup preference flags must be booleans.")
    if theme != "dark":
        raise ValueError(f"Unsupported theme: {theme!r}.")

    settings = AppSettings(
        gateway=GatewaySettings(
            host=host,
            port=port,
            require_authentication=require_auth,
        ),
        logging=LoggingSettings(
            level=cast(LogLevel, level),
            max_entries=max_entries,
        ),
        start_minimized=start_minimized,
        auto_start_servers=auto_start_servers,
        theme=cast(ThemeMode, theme),
    )
    validate_settings(settings)

    raw_servers = data.get("servers", [])
    if not isinstance(raw_servers, list):
        raise ValueError("Configuration 'servers' must be a JSON array.")

    servers: list[ServerConfig] = []
    seen_ids: set[str] = set()
    seen_names: set[str] = set()
    for index, item in enumerate(raw_servers):
        if not isinstance(item, dict):
            raise ValueError(f"Server entry at index {index} must be a JSON object.")

        server_id = item.get("server_id")
        name = item.get("name")
        executable = item.get("executable")
        arguments = item.get("arguments", [])
        working_directory = item.get("working_directory")
        env_vars = item.get("env_vars", {})
        transport = item.get("transport", "stdio")
        enabled = item.get("enabled", True)

        if not isinstance(server_id, str) or not server_id.strip():
            raise ValueError(f"Server entry at index {index} has invalid server_id.")
        if not isinstance(name, str) or not isinstance(executable, str):
            raise ValueError(f"Server entry at index {index} requires string name and executable.")
        if not isinstance(arguments, list) or not all(isinstance(arg, str) for arg in arguments):
            raise ValueError(f"Server entry '{name}' arguments must be a list of strings.")
        if working_directory is not None and not isinstance(working_directory, str):
            raise ValueError(f"Server entry '{name}' working_directory must be a string or null.")
        if not isinstance(env_vars, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in env_vars.items()
        ):
            raise ValueError(
                f"Server entry '{name}' env_vars must map string keys to string values."
            )
        if transport != "stdio":
            raise ValueError(f"Server entry '{name}' has unsupported transport: {transport!r}.")
        if not isinstance(enabled, bool):
            raise ValueError(f"Server entry '{name}' enabled flag must be a boolean.")

        config = ServerConfig(
            server_id=server_id.strip(),
            name=name.strip(),
            executable=executable.strip(),
            arguments=tuple(arguments),
            working_directory=working_directory.strip() if working_directory else None,
            env_vars=dict(env_vars),
            transport="stdio",
            enabled=enabled,
        )
        validate_server_config(config)

        if config.server_id in seen_ids:
            raise ValueError(f"Duplicate server_id in configuration: {config.server_id!r}.")
        if config.name.casefold() in seen_names:
            raise ValueError(f"Duplicate server name in configuration: {config.name!r}.")
        seen_ids.add(config.server_id)
        seen_names.add(config.name.casefold())
        servers.append(config)

    return ConfigSnapshot(settings=settings, servers=tuple(servers))


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write JSON atomically using a temporary file in the target directory + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, indent=2, sort_keys=False) + "\n"

    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise


class ConfigStorage:
    """Persistent atomic JSON storage for non-secret OpenTunnel configuration."""

    def __init__(self, config_path: Path | None = None) -> None:
        self._path = config_path or (default_config_dir() / DEFAULT_CONFIG_FILENAME)

    @property
    def path(self) -> Path:
        """Return the configuration file path."""
        return self._path

    def save(self, snapshot: ConfigSnapshot) -> None:
        """Validate and atomically write configuration to disk."""
        payload = serialize_snapshot(snapshot)
        atomic_write_json(self._path, payload)

    def load(self) -> LoadResult:
        """Load and validate configuration, recovering gracefully from corrupt files."""
        if not self._path.exists():
            return LoadResult(
                snapshot=ConfigSnapshot(settings=AppSettings(), servers=()),
                loaded_from_disk=False,
            )

        try:
            raw_text = self._path.read_text(encoding="utf-8")
            decoded = json.loads(raw_text)
            snapshot = deserialize_snapshot(decoded)
            return LoadResult(snapshot=snapshot, loaded_from_disk=True)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            backup_path = self._quarantine_corrupt_file()
            warning = (
                f"Configuration file '{self._path.name}' was invalid ({exc}). "
                "Loaded safe default settings."
            )
            if backup_path is not None:
                warning += f" Corrupted file preserved at '{backup_path}'."
            return LoadResult(
                snapshot=ConfigSnapshot(settings=AppSettings(), servers=()),
                loaded_from_disk=False,
                warning=warning,
                corrupt_backup_path=backup_path,
            )

    def export_backup(self, destination: Path, snapshot: ConfigSnapshot) -> None:
        """Export validated non-secret configuration backup to destination path."""
        payload = serialize_snapshot(snapshot)
        atomic_write_json(destination, payload)

    def import_backup(self, source: Path) -> ConfigSnapshot:
        """Read, validate, and return a non-secret configuration backup."""
        raw_text = source.read_text(encoding="utf-8")
        decoded = json.loads(raw_text)
        return deserialize_snapshot(decoded)

    def _quarantine_corrupt_file(self) -> Path | None:
        if not self._path.exists():
            return None
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
        backup_path = self._path.with_name(f"{self._path.name}.corrupt.{stamp}.bak")
        try:
            os.replace(self._path, backup_path)
            return backup_path
        except OSError:
            return None
