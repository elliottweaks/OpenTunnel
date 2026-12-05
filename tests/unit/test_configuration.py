"""Unit tests for OpenTunnel configuration models and validation rules."""

from __future__ import annotations

import pytest

from opentunnel.configuration.settings import (
    AppSettings,
    GatewaySettings,
    LoggingSettings,
    ServerConfig,
    default_config_dir,
    validate_server_config,
    validate_settings,
)


def test_default_settings_are_valid() -> None:
    """Default application settings satisfy all MVP validation constraints."""
    settings = AppSettings()
    validate_settings(settings)
    assert settings.gateway.host == "127.0.0.1"
    assert settings.gateway.port == 8765
    assert settings.gateway.listening_address == "127.0.0.1:8765"
    assert settings.gateway.require_authentication is True


def test_settings_reject_public_bind_address() -> None:
    """Binding to 0.0.0.0 or non-loopback addresses is rejected in MVP."""
    with pytest.raises(ValueError, match="loopback"):
        validate_settings(AppSettings(gateway=GatewaySettings(host="0.0.0.0")))

    with pytest.raises(ValueError, match="loopback"):
        validate_settings(AppSettings(gateway=GatewaySettings(host="192.168.1.10")))


@pytest.mark.parametrize("bad_port", [0, 80, 1023, 65536, 99999])
def test_settings_reject_out_of_range_ports(bad_port: int) -> None:
    """Gateway ports outside 1024..65535 are rejected."""
    with pytest.raises(ValueError, match="port"):
        validate_settings(AppSettings(gateway=GatewaySettings(port=bad_port)))


def test_settings_reject_disabled_authentication() -> None:
    """Disabling gateway authentication is explicitly rejected."""
    with pytest.raises(ValueError, match="authentication"):
        validate_settings(AppSettings(gateway=GatewaySettings(require_authentication=False)))


def test_settings_reject_invalid_log_retention() -> None:
    """Log retention limits outside 50..10000 are rejected."""
    with pytest.raises(ValueError, match="Maximum log entries"):
        validate_settings(AppSettings(logging=LoggingSettings(max_entries=10)))


def test_valid_server_config_passes() -> None:
    """A well-formed stdio MCP server definition passes validation."""
    config = ServerConfig(
        name="Example Server",
        executable="python",
        arguments=("-m", "example_mcp_server"),
        working_directory="C:\\Projects\\Example",
        env_vars={"LOG_LEVEL": "INFO"},
    )
    validate_server_config(config)


def test_server_config_rejects_empty_name_or_executable() -> None:
    """Server name and executable are mandatory."""
    with pytest.raises(ValueError, match="Server name"):
        validate_server_config(ServerConfig(name="   ", executable="python"))

    with pytest.raises(ValueError, match="executable"):
        validate_server_config(ServerConfig(name="Test", executable="  "))


def test_server_config_rejects_control_characters_and_bad_env_keys() -> None:
    """Control characters and malformed environment variable names are rejected."""
    with pytest.raises(ValueError, match="control characters"):
        validate_server_config(ServerConfig(name="Bad", executable="python\nwhoami"))

    with pytest.raises(ValueError, match="null bytes"):
        validate_server_config(
            ServerConfig(name="Bad", executable="python", arguments=("--a\x00b",))
        )

    with pytest.raises(ValueError, match="environment variable"):
        validate_server_config(
            ServerConfig(name="Bad", executable="python", env_vars={"123INVALID": "val"})
        )


def test_default_config_dir_returns_opentunnel_path() -> None:
    """Platform configuration directory ends with OpenTunnel."""
    config_dir = default_config_dir()
    assert config_dir.name.lower() == "opentunnel"
