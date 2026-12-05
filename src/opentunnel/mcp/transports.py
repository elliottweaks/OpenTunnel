"""MCP transport parameter builders and pre-launch validation."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from opentunnel.configuration.settings import ServerConfig, validate_server_config

if TYPE_CHECKING:
    from mcp.client.stdio import StdioServerParameters


def validate_launch_configuration(config: ServerConfig) -> None:
    """Validate server configuration and verify executable/working directory before spawn."""
    validate_server_config(config)

    if config.working_directory is not None:
        workdir = Path(config.working_directory)
        if not workdir.exists():
            raise ValueError(f"Working directory does not exist: {workdir}")
        if not workdir.is_dir():
            raise ValueError(f"Working directory is not a directory: {workdir}")

    executable = config.executable.strip()
    exec_path = Path(executable)
    is_explicit_path = exec_path.is_absolute() or ("/" in executable) or ("\\" in executable)
    if is_explicit_path:
        if not exec_path.exists():
            raise ValueError(f"Server executable not found: {exec_path}")
        if exec_path.is_dir():
            raise ValueError(f"Server executable points to a directory: {exec_path}")
    else:
        if shutil.which(executable) is None:
            raise ValueError(f"Server executable '{executable}' was not found on PATH.")


def build_stdio_server_parameters(config: ServerConfig) -> StdioServerParameters:
    """Build official MCP SDK StdioServerParameters without shell interpolation."""
    from mcp.client.stdio import StdioServerParameters

    validate_launch_configuration(config)
    return StdioServerParameters(
        command=config.executable.strip(),
        args=list(config.arguments),
        env=dict(config.env_vars) if config.env_vars else None,
        cwd=config.working_directory,
    )
