"""GUI integration tests for Phase 3 MCP server controls and backup/restore."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QLabel

from opentunnel.application.events import AppState
from opentunnel.configuration.settings import ServerConfig
from opentunnel.configuration.storage import ConfigStorage
from opentunnel.gui.main_window import MainWindow
from opentunnel.gui.widgets.dialogs import ServerDetailsDialog

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_SERVER = REPO_ROOT / "examples" / "example_mcp_server.py"


def test_gui_starts_discovers_and_stops_real_mcp_server(qtbot: QtBot) -> None:
    """Starting and stopping a real stdio MCP server from the GUI updates UI state cleanly."""
    state = AppState()
    window = MainWindow(state=state)
    qtbot.addWidget(window)
    window.show()
    window.navigate_to("servers")

    server = state.add_server(
        ServerConfig(
            name="GUI Example MCP",
            executable=sys.executable,
            arguments=(str(EXAMPLE_SERVER),),
            working_directory=str(REPO_ROOT),
        )
    )

    cards = window.servers_page.server_cards()
    assert len(cards) == 1
    assert cards[0].start_button.isEnabled()

    # Click Start -> executes on background asyncio thread without blocking Qt;
    # wait until the queued Qt signal refreshes the ServerCard widget itself.
    cards[0].start_button.click()
    qtbot.waitUntil(
        lambda: (
            len(window.servers_page.server_cards()) == 1
            and window.servers_page.server_cards()[0].runtime.state == "running"
        ),
        timeout=15000,
    )

    # Verify live UI reflection on Servers card and Dashboard
    running_cards = window.servers_page.server_cards()
    assert len(running_cards) == 1
    assert running_cards[0].runtime.tool_count >= 4
    assert not running_cards[0].start_button.isEnabled()
    assert running_cards[0].stop_button.isEnabled()
    assert running_cards[0].restart_button.isEnabled()
    assert window.dashboard_page.servers_card.value_text == "1"

    # Inspect discovered tools in ServerDetailsDialog
    details = ServerDetailsDialog(server, runtime=state.runtime_info(server.server_id))
    qtbot.addWidget(details)
    labels_text = "\n".join(label.text() for label in details.findChildren(QLabel))
    assert "echo" in labels_text
    assert "add_numbers" in labels_text
    assert "Discovered Tools" in labels_text

    # Click Stop -> cleanly terminates subprocess and updates UI card to stopped
    running_cards[0].stop_button.click()
    qtbot.waitUntil(
        lambda: (
            len(window.servers_page.server_cards()) == 1
            and window.servers_page.server_cards()[0].runtime.state == "stopped"
        ),
        timeout=10000,
    )
    assert state.running_server_count == 0
    window.close()


def test_settings_backup_and_restore_from_gui(qtbot: QtBot, tmp_path: Path) -> None:
    """Settings page exports and restores non-secret configuration backups."""
    storage = ConfigStorage(tmp_path / "config.json")
    state = AppState(storage=storage)
    window = MainWindow(state=state)
    qtbot.addWidget(window)
    window.navigate_to("settings")

    state.add_server(
        ServerConfig(
            name="Backed Up Server",
            executable=sys.executable,
            env_vars={"GITHUB_TOKEN": "ghp_secret_gui_backup_value"},
        )
    )
    backup_path = tmp_path / "opentunnel-backup.json"
    window.settings_page.backup_config_to(backup_path)
    assert backup_path.exists()
    assert "ghp_secret_gui_backup_value" not in backup_path.read_text(encoding="utf-8")
    assert "Excluded" in window.settings_page.feedback_label.text()

    state.remove_server(state.servers()[0].server_id)
    assert state.servers() == ()

    window.settings_page.restore_config_from(backup_path)
    assert [s.name for s in state.servers()] == ["Backed Up Server"]
    assert state.servers()[0].env_vars == {}
    assert "NOT restored" in window.settings_page.feedback_label.text()
    assert "GITHUB_TOKEN" in window.settings_page.feedback_label.text()

    # Changing gateway port while gateway is running notifies user without silently restarting
    state.set_gateway_status(running=True, state="running", listening_address="127.0.0.1:8765")
    window.settings_page.port_spin.setValue(9456)
    window.settings_page.save_settings()
    assert "restart" in window.settings_page.feedback_label.text().lower()
    assert state.gateway_running is True
    window.close()
