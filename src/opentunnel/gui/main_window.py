"""Main application window coordinating sidebar navigation and GUI pages."""

from __future__ import annotations

from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QHBoxLayout, QMainWindow, QStackedWidget, QWidget

from opentunnel import APP_NAME, __version__
from opentunnel.application.events import AppState
from opentunnel.gui.about import AboutPage
from opentunnel.gui.connections import ConnectionsPage
from opentunnel.gui.dashboard import DashboardPage
from opentunnel.gui.icons import create_app_icon
from opentunnel.gui.logs import LogsPage
from opentunnel.gui.security import SecurityPage
from opentunnel.gui.servers import ServersPage
from opentunnel.gui.settings import SettingsPage
from opentunnel.gui.widgets.sidebar import DEFAULT_SECTIONS, Sidebar
from opentunnel.logging.logger import LogEntry


class MainWindow(QMainWindow):
    """Top-level desktop window hosting the persistent sidebar and section views."""

    def __init__(
        self,
        state: AppState | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(create_app_icon(32))
        self.setMinimumSize(960, 620)
        self.resize(1180, 740)

        self.state = state or AppState()
        self.sidebar = Sidebar(DEFAULT_SECTIONS, self)
        self._stack = QStackedWidget(self)
        self._stack.setObjectName("ContentArea")

        self.dashboard_page = DashboardPage(self.state, self._stack)
        self.servers_page = ServersPage(self.state, self._stack)
        self.connections_page = ConnectionsPage(self.state, self._stack)
        self.security_page = SecurityPage(self.state, self._stack)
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
        self.navigate_to(DEFAULT_SECTIONS[0].key)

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
        self.sidebar.section_selected.connect(self._on_section_selected)
        self.dashboard_page.navigate_requested.connect(self.navigate_to)
        self.dashboard_page.add_server_requested.connect(self._on_quick_add_server)
        self.servers_page.view_server_logs_requested.connect(self._on_view_server_logs)

    def _subscribe_state(self) -> None:
        self.state.on_servers_changed(self._on_state_updated)
        self.state.on_settings_changed(self._on_state_updated)
        self.state.log_store.add_listener(self._on_log_entry_added)

    def _on_state_updated(self) -> None:
        self.dashboard_page.refresh()
        self.servers_page.refresh()
        self.connections_page.refresh()
        self.security_page.refresh()
        self.settings_page.refresh()
        self._sync_sidebar_status()

    def _on_log_entry_added(self, entry: LogEntry) -> None:
        del entry
        self.dashboard_page.refresh()
        self.logs_page.refresh()

    def _sync_sidebar_status(self) -> None:
        if self.state.gateway_running:
            self.sidebar.set_gateway_status(
                self.state.settings.gateway.listening_address,
                tone="ok",
            )
        else:
            self.sidebar.set_gateway_status("Stopped", tone="neutral")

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
        """Unregister UI listeners and handle clean window shutdown."""
        self.state.log_store.remove_listener(self._on_log_entry_added)
        self.state.log("INFO", "Application", f"Closing {APP_NAME}.")
        event.accept()
