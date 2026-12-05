"""GUI tests covering all Phase 2 OpenTunnel views, reusable widgets, and state sync."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QApplication, QLabel, QTableWidgetItem

from opentunnel.application.events import AppState
from opentunnel.configuration.settings import ServerConfig
from opentunnel.gui.connections import CONNECTION_COLUMNS
from opentunnel.gui.main_window import MainWindow
from opentunnel.gui.widgets.dialogs import ServerConfigDialog, ServerDetailsDialog

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot


def test_dashboard_reflects_real_state_and_updates_live(qtbot: QtBot) -> None:
    """Dashboard displays honest initial metrics and updates live when state changes."""
    state = AppState()
    window = MainWindow(state=state)
    qtbot.addWidget(window)
    window.show()

    dash = window.dashboard_page
    assert dash.gateway_card.value_text == "Stopped"
    assert dash.servers_card.value_text == "0"
    assert dash.connections_card.value_text == "0"
    assert dash.listening_address_card.value_text == "127.0.0.1:8765"

    state.add_server(ServerConfig(name="Demo MCP", executable="python", arguments=("-m", "demo")))
    assert dash.servers_card.value_text == "1"

    # Quick action buttons navigate cleanly
    dash.manage_servers_btn.click()
    assert window.current_section() == "servers"

    window.navigate_to("dashboard")
    dash.view_logs_btn.click()
    assert window.current_section() == "logs"

    window.navigate_to("dashboard")
    dash.open_settings_btn.click()
    assert window.current_section() == "settings"


def test_server_config_dialog_validation_and_creation(qtbot: QtBot) -> None:
    """ServerConfigDialog shows inline errors on invalid input and returns validated config."""
    dialog = ServerConfigDialog()
    qtbot.addWidget(dialog)

    # Empty submission should fail validation without closing dialog
    dialog.save_button.click()
    assert dialog.result_config() is None
    assert not dialog.error_label.isHidden()
    assert "Server name" in dialog.error_label.text()

    # Valid submission succeeds
    dialog.name_input.setText("Filesystem Server")
    dialog.executable_input.setText("python")
    dialog.args_input.setPlainText("-m\nmcp_filesystem\n--readonly")
    dialog.workdir_input.setText("C:\\Workspace")
    dialog._add_env_row()
    dialog.env_table.setItem(0, 0, QTableWidgetItem("WORKSPACE_MODE"))
    dialog.env_table.setItem(0, 1, QTableWidgetItem("strict"))

    dialog.save_button.click()
    config = dialog.result_config()
    assert config is not None
    assert config.name == "Filesystem Server"
    assert config.executable == "python"
    assert config.arguments == ("-m", "mcp_filesystem", "--readonly")
    assert config.working_directory == "C:\\Workspace"
    assert config.env_vars == {"WORKSPACE_MODE": "strict"}


def test_server_details_dialog_hides_env_values(qtbot: QtBot) -> None:
    """ServerDetailsDialog displays approved env keys without exposing their values."""
    config = ServerConfig(
        name="Secret Env Test",
        executable="python",
        env_vars={"MY_CUSTOM_VAR": "sensitive_value_xyz"},
    )
    dialog = ServerDetailsDialog(config)
    qtbot.addWidget(dialog)

    all_texts = [label.text() for label in dialog.findChildren(QLabel)]
    joined = "\n".join(all_texts)
    assert "MY_CUSTOM_VAR" in joined
    assert "sensitive_value_xyz" not in joined


def test_servers_page_renders_cards_and_links_to_logs(qtbot: QtBot) -> None:
    """Servers page renders ServerCard widgets with Phase 2 process controls disabled."""
    state = AppState()
    window = MainWindow(state=state)
    qtbot.addWidget(window)
    window.navigate_to("servers")

    assert len(window.servers_page.server_cards()) == 0

    added = state.add_server(
        ServerConfig(name="Alpha MCP", executable="python", arguments=("-m", "alpha"))
    )
    cards = window.servers_page.server_cards()
    assert len(cards) == 1
    card = cards[0]
    assert card.server_id == added.server_id
    assert not card.start_button.isEnabled()
    assert not card.stop_button.isEnabled()
    assert not card.restart_button.isEnabled()

    # Clicking Logs navigates to Activity Logs filtered to the server name
    card.logs_button.click()
    assert window.current_section() == "logs"
    assert window.logs_page.search_input.text() == "Alpha MCP"


def test_connections_and_security_pages_show_honest_phase2_state(qtbot: QtBot) -> None:
    """Connections and Security views expose real columns and Phase 4 disabled controls."""
    window = MainWindow()
    qtbot.addWidget(window)

    window.navigate_to("connections")
    table = window.connections_page.connections_table
    assert table.rowCount() == 0
    headers = [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())]
    assert tuple(headers) == CONNECTION_COLUMNS

    window.navigate_to("security")
    sec = window.security_page
    assert not sec.generate_token_btn.isEnabled()
    assert not sec.rotate_token_btn.isEnabled()
    assert not sec.revoke_token_btn.isEnabled()


def test_logs_page_filtering_and_clear(qtbot: QtBot) -> None:
    """Activity Logs page filters by search text, severity, component, and clears cleanly."""
    state = AppState()
    window = MainWindow(state=state)
    qtbot.addWidget(window)
    window.navigate_to("logs")

    state.log("WARNING", "Security", "Rejected unauthenticated request token=secret123")
    state.log("ERROR", "Servers", "Failed to parse arguments")

    logs = window.logs_page
    assert logs.logs_table.rowCount() >= 3

    # Verify redaction rendered in table
    logs.search_input.setText("unauthenticated")
    assert logs.logs_table.rowCount() == 1
    msg_item = logs.logs_table.item(0, 3)
    assert msg_item is not None
    assert "secret123" not in msg_item.text()
    assert "[REDACTED]" in msg_item.text()

    # Severity filter
    logs.search_input.clear()
    err_idx = logs.severity_combo.findData("ERROR")
    logs.severity_combo.setCurrentIndex(err_idx)
    assert logs.logs_table.rowCount() == 1

    # Clear logs
    logs.clear_button.click()
    assert logs.logs_table.rowCount() == 0


def test_settings_page_saves_propagates_resets_and_copies_diagnostics(qtbot: QtBot) -> None:
    """Settings changes propagate live to Dashboard and reset restores defaults."""
    state = AppState()
    window = MainWindow(state=state)
    qtbot.addWidget(window)
    window.navigate_to("settings")

    settings_page = window.settings_page
    assert settings_page.host_input.isReadOnly()
    assert settings_page.host_input.text() == "127.0.0.1"

    settings_page.port_spin.setValue(9444)
    settings_page.start_minimized_check.setChecked(True)
    settings_page.save_button.click()

    assert state.settings.gateway.port == 9444
    assert state.settings.start_minimized is True
    assert window.dashboard_page.listening_address_card.value_text == "127.0.0.1:9444"

    settings_page.copy_diag_button.click()
    clipboard = QApplication.clipboard()
    assert clipboard is not None
    assert "127.0.0.1:9444" in clipboard.text()

    settings_page.reset_button.click()
    assert state.settings.gateway.port == 8765
    assert window.dashboard_page.listening_address_card.value_text == "127.0.0.1:8765"
