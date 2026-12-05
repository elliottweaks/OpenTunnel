"""Unit tests for MCP transport validation and schema inspection."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

from opentunnel.configuration.settings import ServerConfig
from opentunnel.mcp.discovery import inspect_input_schema_warnings
from opentunnel.mcp.transports import build_stdio_server_parameters, validate_launch_configuration


def test_validate_launch_configuration_accepts_existing_executable(tmp_path: Path) -> None:
    """Valid executable path and working directory produce StdioServerParameters."""
    config = ServerConfig(
        name="Valid Python",
        executable=sys.executable,
        arguments=("-V",),
        working_directory=str(tmp_path),
        env_vars={"OPENTUNNEL_DEMO_TAG": "abc"},
    )
    params = build_stdio_server_parameters(config)
    assert params.command == sys.executable
    assert params.args == ["-V"]
    assert params.cwd == str(tmp_path)
    assert params.env == {"OPENTUNNEL_DEMO_TAG": "abc"}


def test_validate_launch_configuration_rejects_missing_paths(tmp_path: Path) -> None:
    """Non-existent executable paths and working directories fail before spawn."""
    missing_exec = ServerConfig(name="Missing", executable=str(tmp_path / "does_not_exist.exe"))
    with pytest.raises(ValueError, match="not found"):
        validate_launch_configuration(missing_exec)

    missing_dir = ServerConfig(
        name="Bad Dir",
        executable=sys.executable,
        working_directory=str(tmp_path / "no_such_dir"),
    )
    with pytest.raises(ValueError, match="Working directory does not exist"):
        validate_launch_configuration(missing_dir)

    missing_cmd = ServerConfig(name="Bad Cmd", executable="nonexistent_binary_opentunnel_xyz_999")
    with pytest.raises(ValueError, match="not found on PATH"):
        validate_launch_configuration(missing_cmd)


def test_inspect_input_schema_warnings_preserves_schema_verbatim() -> None:
    """Unsupported JSON Schema features are reported explicitly without modifying schema."""
    schema = {
        "type": "array",
        "properties": {
            "external": {"$ref": "https://example.com/schema.json"},
            "dynamic": {"$dynamicRef": "#meta"},
            "mapped": {"type": "object", "patternProperties": {"^x-": {"type": "string"}}},
        },
    }
    original = copy.deepcopy(schema)
    warnings = inspect_input_schema_warnings(schema)

    assert schema == original
    assert any("Root input schema type" in w for w in warnings)
    assert any("External $ref" in w for w in warnings)
    assert any("$dynamicRef" in w for w in warnings)
    assert any("patternProperties" in w for w in warnings)
