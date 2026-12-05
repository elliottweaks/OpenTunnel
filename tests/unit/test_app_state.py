"""Unit tests for the decoupled AppState container."""

from __future__ import annotations

import pytest

from opentunnel.application.events import AppState
from opentunnel.configuration.settings import AppSettings, GatewaySettings, ServerConfig


def test_app_state_server_crud_and_notifications() -> None:
    """Adding, updating, and removing servers notifies listeners and records real logs."""
    state = AppState()
    server_events = 0

    def on_change() -> None:
        nonlocal server_events
        server_events += 1

    state.on_servers_changed(on_change)

    added = state.add_server(
        ServerConfig(name="  Local Tools  ", executable="python", arguments=("-m", "demo"))
    )
    assert added.name == "Local Tools"
    assert len(state.servers()) == 1
    assert server_events == 1

    updated = state.update_server(
        ServerConfig(
            name="Local Tools Updated",
            executable="python",
            arguments=("-m", "demo_v2"),
            server_id=added.server_id,
        )
    )
    assert state.get_server(added.server_id).name == "Local Tools Updated"
    assert updated.arguments == ("-m", "demo_v2")
    assert server_events == 2

    removed = state.remove_server(added.server_id)
    assert removed.server_id == added.server_id
    assert state.servers() == ()
    assert server_events == 3
    assert len(state.log_store.entries()) == 3


def test_app_state_rejects_duplicate_server_names() -> None:
    """Server names must be unique case-insensitively."""
    state = AppState()
    state.add_server(ServerConfig(name="GitHub MCP", executable="python"))

    with pytest.raises(ValueError, match="already exists"):
        state.add_server(ServerConfig(name="github mcp", executable="python"))


def test_app_state_updates_settings_and_validates() -> None:
    """Updating settings notifies listeners and enforces loopback-only security."""
    state = AppState()
    settings_events = 0
    state.on_settings_changed(lambda: None)

    def count_update() -> None:
        nonlocal settings_events
        settings_events += 1

    state.on_settings_changed(count_update)

    updated = state.update_settings(AppSettings(gateway=GatewaySettings(port=9123)))
    assert updated.gateway.listening_address == "127.0.0.1:9123"
    assert settings_events == 1

    with pytest.raises(ValueError, match="loopback"):
        state.update_settings(AppSettings(gateway=GatewaySettings(host="0.0.0.0")))
