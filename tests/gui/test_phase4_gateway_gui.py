"""GUI tests for Phase 4 gateway controls, one-time token reveal, and live monitoring."""

from __future__ import annotations

import asyncio
import socket
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import httpx2
import pytest
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client
from PySide6.QtWidgets import QApplication, QDialog

from opentunnel.application.events import AppState
from opentunnel.configuration.settings import AppSettings, GatewaySettings, ServerConfig
from opentunnel.gui.main_window import MainWindow
from opentunnel.gui.widgets.dialogs import ConfirmRevokeDialog, TokenRevealDialog
from opentunnel.security.credentials import CredentialStorageError, InMemoryCredentialStore

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_SERVER = REPO_ROOT / "examples" / "example_mcp_server.py"


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _SwitchableFaultyStore(InMemoryCredentialStore):
    def __init__(self, *, available: bool = True) -> None:
        super().__init__()
        self.available = available

    def verify_available(self) -> None:
        if not self.available:
            raise CredentialStorageError("Windows Credential Manager unavailable")


def test_token_reveal_dialog_copies_once_and_scrubs_on_close(qtbot: QtBot) -> None:
    """TokenRevealDialog reveals the token once and clears all widget copies on close."""
    secret = "ot_test_one_time_reveal_token_1234567890"
    dialog = TokenRevealDialog("Gateway Token Generated", secret)
    qtbot.addWidget(dialog)

    assert dialog.token_field.text() == secret
    dialog.copy_button.click()
    clipboard = QApplication.clipboard()
    assert clipboard is not None
    assert clipboard.text() == secret

    dialog.accept()
    assert dialog.token_field.text() == ""
    assert dialog._token == ""


def test_security_page_generate_rotate_revoke_and_keyring_error_handling(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Security page drives real token generation, rotation, revocation, and keyring recovery."""
    revealed_tokens: list[str] = []

    def _capture_reveal_exec(self: TokenRevealDialog) -> int:
        revealed_tokens.append(self.token_field.text())
        self.accept()
        assert self.token_field.text() == ""
        return int(QDialog.DialogCode.Accepted)

    monkeypatch.setattr(TokenRevealDialog, "exec", _capture_reveal_exec)
    monkeypatch.setattr(ConfirmRevokeDialog, "exec", lambda _self: int(QDialog.DialogCode.Accepted))

    store = _SwitchableFaultyStore(available=False)
    window = MainWindow(credential_store=store)
    qtbot.addWidget(window)
    window.navigate_to("security")

    sec = window.security_page
    assert not sec.error_banner.isHidden()
    assert not sec.recover_storage_btn.isHidden()
    assert not sec.generate_token_btn.isEnabled()

    # Clicking Start Gateway with unavailable keyring surfaces error without crashing
    window.dashboard_page.start_gateway_btn.click()
    qtbot.waitUntil(
        lambda: (
            window.state.gateway_state == "error"
            and not window.dashboard_page.gateway_error_banner.isHidden()
        ),
        timeout=5000,
    )

    # Recover keyring -> Generate becomes enabled
    store.available = True
    sec.recover_storage_btn.click()
    qtbot.waitUntil(lambda: sec.generate_token_btn.isEnabled(), timeout=5000)

    # Generate Token -> revealed once, Rotate/Revoke become enabled
    sec.generate_token_btn.click()
    qtbot.waitUntil(lambda: len(revealed_tokens) == 1, timeout=5000)
    token1 = revealed_tokens[0]
    assert token1.startswith("ot_")
    assert sec.rotate_token_btn.isEnabled()
    assert sec.revoke_token_btn.isEnabled()
    assert not sec.generate_token_btn.isEnabled()

    # Rotate Token -> distinct second token revealed once
    sec.rotate_token_btn.click()
    qtbot.waitUntil(lambda: len(revealed_tokens) == 2, timeout=5000)
    token2 = revealed_tokens[1]
    assert token2.startswith("ot_")
    assert token2 != token1

    # Revoke Token -> back to unconfigured state
    sec.revoke_token_btn.click()
    qtbot.waitUntil(lambda: not window.authenticator.is_configured, timeout=5000)
    qtbot.waitUntil(lambda: sec.generate_token_btn.isEnabled(), timeout=5000)
    assert not sec.rotate_token_btn.isEnabled()
    assert not sec.revoke_token_btn.isEnabled()

    # Verify neither token appears in logs or diagnostics
    all_logs = "\n".join(entry.message for entry in window.state.log_store.entries())
    diag = window.settings_page.build_diagnostics_text()
    for secret in (token1, token2):
        assert secret not in all_logs
        assert secret not in diag

    window.close()


def test_gui_gateway_start_live_http_client_monitoring_and_clean_close(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Start gateway and MCP server from GUI, verify live HTTP/SSE monitoring, and close cleanly."""
    revealed: list[str] = []

    def _capture_reveal(self: TokenRevealDialog) -> int:
        revealed.append(self.token_field.text())
        self.accept()
        return int(QDialog.DialogCode.Accepted)

    monkeypatch.setattr(TokenRevealDialog, "exec", _capture_reveal)

    port = _free_loopback_port()
    state = AppState(settings=AppSettings(gateway=GatewaySettings(host="127.0.0.1", port=port)))
    window = MainWindow(state=state, credential_store=InMemoryCredentialStore())
    qtbot.addWidget(window)
    window.show()

    # 1. Generate bearer token via Security page
    window.navigate_to("security")
    window.security_page.generate_token_btn.click()
    qtbot.waitUntil(lambda: len(revealed) == 1, timeout=5000)
    token = revealed[0]

    # 2. Start real stdio MCP server via Servers page
    state.add_server(
        ServerConfig(
            name="GUI Gateway MCP",
            executable=sys.executable,
            arguments=(str(EXAMPLE_SERVER),),
            working_directory=str(REPO_ROOT),
        )
    )
    window.navigate_to("servers")
    window.servers_page.server_cards()[0].start_button.click()
    qtbot.waitUntil(
        lambda: (
            len(window.servers_page.server_cards()) == 1
            and window.servers_page.server_cards()[0].runtime.state == "running"
        ),
        timeout=15000,
    )

    # 3. Start Gateway from Dashboard -> verify live Dashboard & Sidebar updates
    window.navigate_to("dashboard")
    window.dashboard_page.start_gateway_btn.click()
    qtbot.waitUntil(
        lambda: window.dashboard_page.gateway_card.value_text == "Running", timeout=10000
    )
    assert window.dashboard_page.listening_address_card.value_text == f"127.0.0.1:{port}"
    assert window.dashboard_page.stop_gateway_btn.isEnabled()
    assert not window.dashboard_page.start_gateway_btn.isEnabled()

    # 4. Connect real MCP Streamable HTTP client concurrently while Qt event loop stays live
    ready_event = threading.Event()
    release_event = threading.Event()
    client_result: dict[str, object] = {}

    def _run_live_http_client() -> None:
        async def _client_coro() -> None:
            base_url = f"http://127.0.0.1:{port}"
            async with (
                httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http_client,
                streamable_http_client(f"{base_url}/mcp", http_client=http_client) as streams,
                ClientSession(streams[0], streams[1]) as session,
            ):
                await session.initialize()
                res = await session.call_tool("gui_gateway_mcp__echo", {"message": "live-gui-ok"})
                assert isinstance(res, types.CallToolResult)
                assert res.is_error is False
                client_result["echo"] = str(res.content)
                ready_event.set()
                await asyncio.to_thread(release_event.wait, 10.0)

        try:
            asyncio.run(_client_coro())
        except Exception as exc:  # pragma: no cover - surfaced in main thread assertion
            client_result["error"] = exc
            ready_event.set()

    worker = threading.Thread(target=_run_live_http_client, daemon=True)
    worker.start()
    try:
        qtbot.waitUntil(ready_event.is_set, timeout=15000)
        assert "error" not in client_result, f"Client error: {client_result.get('error')}"
        assert "live-gui-ok" in str(client_result.get("echo", ""))

        # Live Dashboard & Connections monitoring while session + GET SSE stream stay open
        qtbot.waitUntil(
            lambda: (
                window.dashboard_page.connections_card.value_text == "1"
                and window.dashboard_page.sse_card.value_text == "1"
            ),
            timeout=5000,
        )

        window.navigate_to("connections")
        qtbot.waitUntil(
            lambda: (
                window.connections_page.connections_table.rowCount() == 1
                and "1 active session(s)" in window.connections_page.status_summary_text
                and "1 SSE stream(s)" in window.connections_page.status_summary_text
            ),
            timeout=5000,
        )
        state_item = window.connections_page.connections_table.item(0, 1)
        assert state_item is not None
        assert "SSE" in state_item.text()
    finally:
        release_event.set()
        worker.join(timeout=10.0)

    assert not worker.is_alive()

    # 5. After disconnect, active counts drop to 0 and session moves to Historical Sessions
    qtbot.waitUntil(
        lambda: (
            window.connection_manager.active_session_count == 0
            and window.connection_manager.active_sse_stream_count == 0
            and len(window.connection_manager.snapshot().historical_sessions) >= 1
            and window.connections_page.connections_table.rowCount() == 0
        ),
        timeout=5000,
    )
    assert window.dashboard_page.connections_card.value_text == "0"
    assert window.dashboard_page.sse_card.value_text == "0"
    assert "HTTP Requests:" in window.connections_page.metrics_text

    hist_idx = window.connections_page.view_filter_combo.findData("history")
    window.connections_page.view_filter_combo.setCurrentIndex(hist_idx)
    assert window.connections_page.connections_table.rowCount() >= 1

    # 6. Close MainWindow while gateway & upstream server are running -> ordered shutdown
    window.close()
    assert window.gateway_server.is_running is False
    assert state.running_server_count == 0

    # Listening socket must be released immediately after window close
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", port))
