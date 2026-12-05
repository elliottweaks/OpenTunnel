"""Main application window coordinating sidebar, GUI pages, MCP upstreams, and HTTP gateway."""

from __future__ import annotations

from concurrent.futures import Future
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QHBoxLayout, QMainWindow, QStackedWidget, QWidget

from opentunnel import APP_NAME, __version__
from opentunnel.application.events import AppState
from opentunnel.application.lifecycle import AsyncRuntimeBridge
from opentunnel.core.connection_manager import ConnectionManager
from opentunnel.core.server_manager import ServerManager
from opentunnel.gateway.server import GatewayServer
from opentunnel.gateway.session_registry import SessionRegistry
from opentunnel.gui.about import AboutPage
from opentunnel.gui.connections import ConnectionsPage
from opentunnel.gui.dashboard import DashboardPage
from opentunnel.gui.icons import create_app_icon
from opentunnel.gui.logs import LogsPage
from opentunnel.gui.security import SecurityPage
from opentunnel.gui.servers import ServersPage
from opentunnel.gui.settings import SettingsPage
from opentunnel.gui.widgets.dialogs import TokenRevealDialog
from opentunnel.gui.widgets.sidebar import DEFAULT_SECTIONS, Sidebar
from opentunnel.logging.logger import LogEntry, redact_sensitive_text
from opentunnel.security.authentication import TokenAuthenticator
from opentunnel.security.credentials import (
    CredentialStorageError,
    CredentialStore,
    InMemoryCredentialStore,
)

if TYPE_CHECKING:
    from opentunnel.mcp.proxy import McpProxy


class MainWindow(QMainWindow):
    """Top-level desktop window hosting the sidebar, section views, MCP runtime, and gateway."""

    _state_refresh_signal = Signal()
    _log_refresh_signal = Signal()
    _connections_refresh_signal = Signal()
    _token_revealed_signal = Signal(str, str)
    _security_error_signal = Signal(str)

    def __init__(
        self,
        state: AppState | None = None,
        server_manager: ServerManager | None = None,
        credential_store: CredentialStore | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(create_app_icon(32))
        self.setMinimumSize(960, 620)
        self.resize(1180, 740)

        self.state = state or AppState()
        self.server_manager = server_manager or ServerManager(self.state)
        self.credential_store: CredentialStore = credential_store or InMemoryCredentialStore()
        self.authenticator = TokenAuthenticator(self.credential_store)
        self.session_registry = SessionRegistry()
        self.connection_manager = ConnectionManager()
        self.gateway_server = GatewayServer(
            state=self.state,
            server_manager=self.server_manager,
            authenticator=self.authenticator,
            session_registry=self.session_registry,
            connection_manager=self.connection_manager,
        )
        self.runtime_bridge = AsyncRuntimeBridge(self.server_manager, self.gateway_server)

        self.state.set_auth_token_configured(self.authenticator.is_configured)

        self.sidebar = Sidebar(DEFAULT_SECTIONS, self)
        self._stack = QStackedWidget(self)
        self._stack.setObjectName("ContentArea")

        self.dashboard_page = DashboardPage(self.state, self.connection_manager, self._stack)
        self.servers_page = ServersPage(self.state, self._stack)
        self.connections_page = ConnectionsPage(self.state, self.connection_manager, self._stack)
        self.security_page = SecurityPage(self.state, self.authenticator, self._stack)
        self.logs_page = LogsPage(self.state, self._stack)
        self.settings_page = SettingsPage(self.state, self._stack)
        self.about_page = AboutPage(self._stack)

        self._pages: dict[str, QWidget] = {
            "dashboard": self.dashboard_page,
            "servers": self.servers_page,
            "connections": self.connections_page,
            "security": self.security_page,
            "logs": self.logs_page,
            "settings": self.settings_page,
            "about": self.about_page,
        }

        self._build_layout()
        self._connect_signals()
        self._subscribe_state()
        self._sync_sidebar_status()

        self.state.log("INFO", "Application", f"Started {APP_NAME} v{__version__}.")
        if not self.authenticator.status.storage_available:
            self.state.log(
                "ERROR",
                "Security",
                self.authenticator.status.storage_error or "OS credential storage is unavailable.",
            )
        self.navigate_to(DEFAULT_SECTIONS[0].key)

        if self.state.settings.auto_start_servers:
            for server in self.state.servers():
                if server.enabled:
                    self.start_server_async(server.server_id)

    @property
    def mcp_proxy(self) -> McpProxy:
        """Expose the lazily constructed MCP proxy managed by GatewayServer."""
        return self.gateway_server.proxy

    def _build_layout(self) -> None:
        container = QWidget(self)
        container.setObjectName("MainContainer")

        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        for section in DEFAULT_SECTIONS:
            self._stack.addWidget(self._pages[section.key])

        layout.addWidget(self.sidebar)
        layout.addWidget(self._stack, stretch=1)
        self.setCentralWidget(container)

    def _connect_signals(self) -> None:
        self._state_refresh_signal.connect(self._on_state_updated)
        self._log_refresh_signal.connect(self._on_log_updated)
        self._connections_refresh_signal.connect(self._on_connections_updated)
        self._token_revealed_signal.connect(self._show_token_reveal_dialog)
        self._security_error_signal.connect(self._on_security_error)

        self.sidebar.section_selected.connect(self._on_section_selected)
        self.dashboard_page.navigate_requested.connect(self.navigate_to)
        self.dashboard_page.add_server_requested.connect(self._on_quick_add_server)
        self.dashboard_page.start_gateway_requested.connect(self.start_gateway_async)
        self.dashboard_page.stop_gateway_requested.connect(self.stop_gateway_async)

        self.servers_page.start_server_requested.connect(self.start_server_async)
        self.servers_page.stop_server_requested.connect(self.stop_server_async)
        self.servers_page.restart_server_requested.connect(self.restart_server_async)
        self.servers_page.remove_server_requested.connect(self.remove_server_async)
        self.servers_page.view_server_logs_requested.connect(self._on_view_server_logs)

        self.security_page.generate_token_requested.connect(self.generate_token_async)
        self.security_page.rotate_token_requested.connect(self.rotate_token_async)
        self.security_page.revoke_token_requested.connect(self.revoke_token_async)
        self.security_page.recover_storage_requested.connect(self.recover_credential_storage_async)

    def _subscribe_state(self) -> None:
        self.state.on_servers_changed(self._emit_state_refresh)
        self.state.on_settings_changed(self._emit_state_refresh)
        self.state.on_runtime_changed(self._emit_state_refresh)
        self.state.on_gateway_changed(self._emit_state_refresh)
        self.state.log_store.add_listener(self._emit_log_refresh)
        self.connection_manager.on_changed(self._emit_connections_refresh)

    def _emit_state_refresh(self) -> None:
        self._state_refresh_signal.emit()

    def _emit_log_refresh(self, entry: LogEntry) -> None:
        del entry
        self._log_refresh_signal.emit()

    def _emit_connections_refresh(self) -> None:
        self._connections_refresh_signal.emit()

    def _on_state_updated(self) -> None:
        self.dashboard_page.refresh()
        self.servers_page.refresh()
        self.connections_page.refresh()
        self.security_page.refresh()
        self.settings_page.refresh()
        self._sync_sidebar_status()

    def _on_log_updated(self) -> None:
        self.dashboard_page.refresh()
        self.logs_page.refresh()

    def _on_connections_updated(self) -> None:
        self.state.set_active_connections(self.connection_manager.active_session_count)
        self.dashboard_page.refresh()
        self.connections_page.refresh()

    def _sync_sidebar_status(self) -> None:
        gw_state = self.state.gateway_state
        if gw_state == "running":
            self.sidebar.set_gateway_status(self.state.gateway_listening_address, tone="ok")
        elif gw_state == "starting":
            self.sidebar.set_gateway_status("Starting...", tone="accent")
        elif gw_state == "stopping":
            self.sidebar.set_gateway_status("Stopping...", tone="warn")
        elif gw_state == "error":
            self.sidebar.set_gateway_status("Error", tone="error")
        else:
            self.sidebar.set_gateway_status("Stopped", tone="neutral")

    def _show_token_reveal_dialog(self, title: str, plaintext_token: str) -> None:
        self.security_page.clear_error()
        dialog = TokenRevealDialog(title, plaintext_token, parent=self)
        dialog.exec()
        self._on_state_updated()

    def _on_security_error(self, message: str) -> None:
        self.security_page.show_error(message)
        self._on_state_updated()

    def start_gateway_async(self) -> Future[Any]:
        """Start the local authenticated MCP Streamable HTTP gateway asynchronously."""
        future = self.runtime_bridge.submit(self.gateway_server.start())
        future.add_done_callback(self._consume_future_exception)
        return future

    def stop_gateway_async(self) -> Future[Any]:
        """Stop the local MCP Streamable HTTP gateway asynchronously."""
        future = self.runtime_bridge.submit(self.gateway_server.stop())
        future.add_done_callback(self._consume_future_exception)
        return future

    def generate_token_async(self) -> Future[Any]:
        """Generate and store a new gateway token digest on the background runtime."""

        async def _run() -> None:
            try:
                token = self.authenticator.generate_token()
            except CredentialStorageError as exc:
                safe_msg = redact_sensitive_text(str(exc))
                self.state.set_auth_token_configured(False)
                self.state.log("ERROR", "Security", safe_msg)
                self._security_error_signal.emit(safe_msg)
                return

            self.state.set_auth_token_configured(True)
            self.state.log("INFO", "Security", "Generated new gateway authentication token.")
            self._token_revealed_signal.emit("Gateway Token Generated", token)

        future = self.runtime_bridge.submit(_run())
        future.add_done_callback(self._consume_future_exception)
        return future

    def rotate_token_async(self) -> Future[Any]:
        """Rotate gateway token safely (terminating active sessions/SSE streams)."""

        async def _run() -> None:
            try:
                token = await self.gateway_server.rotate_token_safely()
            except CredentialStorageError as exc:
                safe_msg = redact_sensitive_text(str(exc))
                self._security_error_signal.emit(safe_msg)
                return
            except Exception as exc:
                safe_msg = redact_sensitive_text(str(exc))
                self.state.log("ERROR", "Security", safe_msg)
                self._security_error_signal.emit(safe_msg)
                return

            self._token_revealed_signal.emit("Gateway Token Rotated", token)

        future = self.runtime_bridge.submit(_run())
        future.add_done_callback(self._consume_future_exception)
        return future

    def revoke_token_async(self) -> Future[Any]:
        """Revoke gateway token safely (stopping gateway and terminating all sessions)."""

        async def _run() -> None:
            try:
                await self.gateway_server.revoke_token_safely()
            except CredentialStorageError as exc:
                safe_msg = redact_sensitive_text(str(exc))
                self._security_error_signal.emit(safe_msg)
                return
            except Exception as exc:
                safe_msg = redact_sensitive_text(str(exc))
                self.state.log("ERROR", "Security", safe_msg)
                self._security_error_signal.emit(safe_msg)
                return

            self._emit_state_refresh()

        future = self.runtime_bridge.submit(_run())
        future.add_done_callback(self._consume_future_exception)
        return future

    def recover_credential_storage_async(self) -> Future[Any]:
        """Re-probe Windows Credential Manager / OS keyring after a storage outage."""

        async def _run() -> None:
            status = self.authenticator.reload_from_storage()
            self.state.set_auth_token_configured(status.is_configured)
            if status.storage_available and not status.recovery_required:
                self.state.log("INFO", "Security", "OS credential storage check succeeded.")
                self._emit_state_refresh()
            else:
                safe_msg = redact_sensitive_text(
                    status.storage_error or "OS credential storage remains unavailable."
                )
                self.state.log("ERROR", "Security", safe_msg)
                self._security_error_signal.emit(safe_msg)

        future = self.runtime_bridge.submit(_run())
        future.add_done_callback(self._consume_future_exception)
        return future

    def start_server_async(self, server_id: str) -> Future[Any]:
        """Start a configured MCP server on the background asyncio runtime."""
        future = self.runtime_bridge.submit(self.server_manager.start_server(server_id))
        future.add_done_callback(self._consume_future_exception)
        return future

    def stop_server_async(self, server_id: str) -> Future[Any]:
        """Stop a running MCP server on the background asyncio runtime."""
        future = self.runtime_bridge.submit(self.server_manager.stop_server(server_id))
        future.add_done_callback(self._consume_future_exception)
        return future

    def restart_server_async(self, server_id: str) -> Future[Any]:
        """Restart a configured MCP server on the background asyncio runtime."""
        future = self.runtime_bridge.submit(self.server_manager.restart_server(server_id))
        future.add_done_callback(self._consume_future_exception)
        return future

    def remove_server_async(self, server_id: str) -> None:
        """Stop the server if running and remove its configuration cleanly."""
        if self.state.runtime_info(server_id).state in ("running", "starting"):

            async def _stop_and_remove() -> None:
                await self.server_manager.stop_server(server_id)
                self.state.remove_server(server_id)

            future = self.runtime_bridge.submit(_stop_and_remove())
            future.add_done_callback(self._consume_future_exception)
        else:
            self.state.remove_server(server_id)

    @staticmethod
    def _consume_future_exception(future: Future[Any]) -> None:
        # Errors are already captured into AppState / ActivityLogStore / UI error banners.
        if not future.cancelled():
            future.exception()

    def _on_section_selected(self, section_key: str) -> None:
        page = self._pages.get(section_key)
        if page is not None:
            self._stack.setCurrentWidget(page)

    def _on_quick_add_server(self) -> None:
        self.navigate_to("servers")
        self.servers_page.open_add_dialog()

    def _on_view_server_logs(self, server_name: str) -> None:
        self.logs_page.set_search_query(server_name)
        self.navigate_to("logs")

    def navigate_to(self, section_key: str) -> None:
        """Navigate to a sidebar section by key."""
        if section_key not in self._pages:
            raise KeyError(f"Unknown section key: {section_key!r}")
        self.sidebar.select_section(section_key, emit_signal=False)
        self._stack.setCurrentWidget(self._pages[section_key])

    def current_section(self) -> str:
        """Return the key of the active section."""
        return self.sidebar.current_section()

    def current_page(self) -> QWidget:
        """Return the currently visible page widget."""
        widget = self._stack.currentWidget()
        if widget is None:
            raise RuntimeError("Main window content stack has no active page.")
        return widget

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        """Ordered shutdown: detach UI listeners, stop gateway, stop upstreams, exit runtime."""
        self.state.remove_listeners(self._emit_state_refresh)
        self.state.log_store.remove_listener(self._emit_log_refresh)
        self.connection_manager.remove_listener(self._emit_connections_refresh)
        self.runtime_bridge.shutdown()
        self.state.log("INFO", "Application", f"Closing {APP_NAME}.")
        event.accept()
