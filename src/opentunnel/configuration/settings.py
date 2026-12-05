"""Typed configuration models and validation rules for OpenTunnel."""

from __future__ import annotations

import os
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

TransportType = Literal["stdio"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
ThemeMode = Literal["dark"]

ALLOWED_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost"})
MIN_GATEWAY_PORT = 1024
MAX_GATEWAY_PORT = 65535
MIN_LOG_ENTRIES = 50
MAX_LOG_ENTRIES = 10000

_ENV_KEY_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True, slots=True)
class ServerConfig:
    """Validated definition for a locally managed MCP server."""

    name: str
    executable: str
    arguments: tuple[str, ...] = ()
    working_directory: str | None = None
    env_vars: dict[str, str] = field(default_factory=dict)
    transport: TransportType = "stdio"
    enabled: bool = True
    server_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])


@dataclass(frozen=True, slots=True)
class GatewaySettings:
    """Local HTTP gateway binding and access settings."""

    host: str = "127.0.0.1"
    port: int = 8765
    require_authentication: bool = True

    @property
    def listening_address(self) -> str:
        """Return formatted host:port listening address."""
        return f"{self.host}:{self.port}"


@dataclass(frozen=True, slots=True)
class LoggingSettings:
    """In-application logging preferences."""

    level: LogLevel = "INFO"
    max_entries: int = 1000


@dataclass(frozen=True, slots=True)
class AppSettings:
    """Top-level OpenTunnel application settings."""

    gateway: GatewaySettings = field(default_factory=GatewaySettings)
    logging: LoggingSettings = field(default_factory=LoggingSettings)
    start_minimized: bool = False
    auto_start_servers: bool = False
    theme: ThemeMode = "dark"


def default_config_dir() -> Path:
    """Return the platform-appropriate non-secret configuration directory path."""
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "OpenTunnel"
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config:
        return Path(xdg_config) / "opentunnel"
    return Path.home() / ".config" / "opentunnel"


def validate_server_config(config: ServerConfig) -> None:
    """Validate an MCP server configuration and raise ValueError on invalid fields."""
    if not config.name.strip():
        raise ValueError("Server name is required.")
    if "\n" in config.name or "\r" in config.name or "\x00" in config.name:
        raise ValueError("Server name contains invalid control characters.")
    if len(config.name.strip()) > 80:
        raise ValueError("Server name must be 80 characters or fewer.")
    if (
        not config.server_id.strip()
        or "\n" in config.server_id
        or "\r" in config.server_id
        or "\x00" in config.server_id
    ):
        raise ValueError("Server ID is invalid.")
    if not config.executable.strip():
        raise ValueError("Server executable path or command is required.")
    if "\n" in config.executable or "\r" in config.executable or "\x00" in config.executable:
        raise ValueError("Server executable contains invalid control characters.")
    for arg in config.arguments:
        if "\x00" in arg:
            raise ValueError("Command arguments cannot contain null bytes.")
    if config.working_directory is not None and (
        "\n" in config.working_directory
        or "\r" in config.working_directory
        or "\x00" in config.working_directory
    ):
        raise ValueError("Working directory contains invalid control characters.")
    if config.transport != "stdio":
        raise ValueError(
            f"Unsupported transport type: {config.transport!r}. Only 'stdio' is supported."
        )
    for key, value in config.env_vars.items():
        if not _ENV_KEY_PATTERN.match(key):
            raise ValueError(
                f"Invalid environment variable name: {key!r}. "
                "Use letters, digits, and underscores starting with a letter or underscore."
            )
        if "\x00" in value:
            raise ValueError(f"Environment variable {key!r} contains an invalid null byte.")


def validate_settings(settings: AppSettings) -> None:
    """Validate application settings and enforce MVP security invariants."""
    if settings.gateway.host not in ALLOWED_LOOPBACK_HOSTS:
        raise ValueError(
            "Gateway host must be a local loopback address ('127.0.0.1' or 'localhost'). "
            "Public binding such as '0.0.0.0' is not permitted in the MVP release."
        )
    if not (MIN_GATEWAY_PORT <= settings.gateway.port <= MAX_GATEWAY_PORT):
        raise ValueError(f"Gateway port must be between {MIN_GATEWAY_PORT} and {MAX_GATEWAY_PORT}.")
    if not settings.gateway.require_authentication:
        raise ValueError("Gateway authentication cannot be disabled.")
    if settings.logging.level not in ("DEBUG", "INFO", "WARNING", "ERROR"):
        raise ValueError(f"Unsupported log level: {settings.logging.level!r}.")
    if not (MIN_LOG_ENTRIES <= settings.logging.max_entries <= MAX_LOG_ENTRIES):
        raise ValueError(
            f"Maximum log entries must be between {MIN_LOG_ENTRIES} and {MAX_LOG_ENTRIES}."
        )
