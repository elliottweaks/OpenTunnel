"""Dashboard page displaying live OpenTunnel application, gateway, and server state."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from opentunnel.application.events import AppState
from opentunnel.core.connection_manager import ConnectionManager
from opentunnel.gui.widgets.status_card import StatusCard, StatusTone
from opentunnel.logging.logger import redact_sensitive_text


class DashboardPage(QWidget):
    """Main overview page backed exclusively by real AppState and ConnectionManager values."""

    navigate_requested = Signal(str)
    add_server_requested = Signal()
    start_gateway_requested = Signal()
    stop_gateway_requested = Signal()

    def __init__(
        self,
        state: AppState,
        connection_manager: ConnectionManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("SectionPage")
        self._state = state
        self._connection_manager = connection_manager

        self._gateway_card: StatusCard
        self._servers_card: StatusCard
        self._connections_card: StatusCard
        self._sse_card: StatusCard
        self._health_card: StatusCard
        self._address_card: StatusCard
        self._events_card: QFrame
        self._events_container: QVBoxLayout
        self.gateway_error_banner: QLabel

        self.start_gateway_btn: QPushButton
        self.stop_gateway_btn: QPushButton
        self.add_server_btn: QPushButton
        self.manage_servers_btn: QPushButton
        self.view_logs_btn: QPushButton
        self.open_settings_btn: QPushButton

        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setObjectName("PageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget(scroll)
        content.setObjectName("SectionPage")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(22)

        # Page header with Start / Stop Gateway controls
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)

        header = QVBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        title = QLabel("Dashboard", content)
        title.setObjectName("SectionTitle")

        subtitle = QLabel(
            "Live overview of gateway status, configured MCP servers, active sessions, "
            "SSE streams, and recent events.",
            content,
        )
        subtitle.setObjectName("SectionSubtitle")
        subtitle.setWordWrap(True)

        header.addWidget(title)
        header.addWidget(subtitle)

        gw_controls = QHBoxLayout()
        gw_controls.setSpacing(8)

        self.start_gateway_btn = QPushButton("Start Gateway", content)
        self.start_gateway_btn.setObjectName("PrimaryButton")
        self.start_gateway_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_gateway_btn.clicked.connect(self.start_gateway_requested.emit)

        self.stop_gateway_btn = QPushButton("Stop Gateway", content)
        self.stop_gateway_btn.setObjectName("DangerButton")
        self.stop_gateway_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_gateway_btn.clicked.connect(self.stop_gateway_requested.emit)

        gw_controls.addWidget(self.start_gateway_btn)
        gw_controls.addWidget(self.stop_gateway_btn)

        header_row.addLayout(header, stretch=1)
        header_row.addLayout(gw_controls)
        layout.addLayout(header_row)

        # Gateway error banner (shown only when a genuine error occurs)
        self.gateway_error_banner = QLabel("", content)
        self.gateway_error_banner.setObjectName("ErrorBanner")
        self.gateway_error_banner.setWordWrap(True)
        self.gateway_error_banner.hide()
        layout.addWidget(self.gateway_error_banner)

        # Status cards grid
        cards_grid = QGridLayout()
        cards_grid.setHorizontalSpacing(14)
        cards_grid.setVerticalSpacing(14)

        self._gateway_card = StatusCard("Gateway Status", "Stopped", "Inactive", parent=content)
        self._servers_card = StatusCard(
            "Configured Servers", "0", "No MCP servers added", parent=content
        )
        self._connections_card = StatusCard(
            "Active MCP Sessions", "0", "Gateway inactive", parent=content
        )
        self._sse_card = StatusCard("Active SSE Streams", "0", "0 open streams", parent=content)
        self._health_card = StatusCard(
            "Server Health", "Idle", "No servers configured", parent=content
        )
        self._address_card = StatusCard(
            "Listening Address",
            self._state.gateway_listening_address,
            "Localhost only — Inactive",
            parent=content,
        )

        cards_grid.addWidget(self._gateway_card, 0, 0)
        cards_grid.addWidget(self._servers_card, 0, 1)
        cards_grid.addWidget(self._connections_card, 0, 2)
        cards_grid.addWidget(self._sse_card, 1, 0)
        cards_grid.addWidget(self._health_card, 1, 1)
        cards_grid.addWidget(self._address_card, 1, 2)
        cards_grid.setColumnStretch(0, 1)
        cards_grid.setColumnStretch(1, 1)
        cards_grid.setColumnStretch(2, 1)
        layout.addLayout(cards_grid)

        # Quick actions card
        actions_card = QFrame(content)
        actions_card.setObjectName("SurfaceCard")
        actions_layout = QVBoxLayout(actions_card)
        actions_layout.setContentsMargins(22, 18, 22, 18)
        actions_layout.setSpacing(12)

        actions_title = QLabel("Quick Actions", actions_card)
        actions_title.setObjectName("CardTitle")
        actions_layout.addWidget(actions_title)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.add_server_btn = QPushButton("Add MCP Server", actions_card)
        self.add_server_btn.setObjectName("PrimaryButton")
        self.add_server_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_server_btn.clicked.connect(self.add_server_requested.emit)

        self.manage_servers_btn = QPushButton("Manage Servers", actions_card)
        self.manage_servers_btn.setObjectName("SecondaryButton")
        self.manage_servers_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.manage_servers_btn.clicked.connect(lambda: self.navigate_requested.emit("servers"))

        self.view_logs_btn = QPushButton("View Activity Logs", actions_card)
        self.view_logs_btn.setObjectName("SecondaryButton")
        self.view_logs_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.view_logs_btn.clicked.connect(lambda: self.navigate_requested.emit("logs"))

        self.open_settings_btn = QPushButton("Configure Settings", actions_card)
        self.open_settings_btn.setObjectName("SecondaryButton")
        self.open_settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_settings_btn.clicked.connect(lambda: self.navigate_requested.emit("settings"))

        btn_row.addWidget(self.add_server_btn)
        btn_row.addWidget(self.manage_servers_btn)
        btn_row.addWidget(self.view_logs_btn)
        btn_row.addWidget(self.open_settings_btn)
        btn_row.addStretch()
        actions_layout.addLayout(btn_row)
        layout.addWidget(actions_card)

        # Recent events card
        self._events_card = QFrame(content)
        self._events_card.setObjectName("SurfaceCard")
        events_outer = QVBoxLayout(self._events_card)
        events_outer.setContentsMargins(22, 18, 22, 18)
        events_outer.setSpacing(12)

        events_header = QHBoxLayout()
        events_title = QLabel("Recent Events", self._events_card)
        events_title.setObjectName("CardTitle")

        view_all_btn = QPushButton("Open Full Logs", self._events_card)
        view_all_btn.setObjectName("LinkButton")
        view_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        view_all_btn.clicked.connect(lambda: self.navigate_requested.emit("logs"))

        events_header.addWidget(events_title)
        events_header.addStretch()
        events_header.addWidget(view_all_btn)
        events_outer.addLayout(events_header)

        self._events_container = QVBoxLayout()
        self._events_container.setContentsMargins(0, 0, 0, 0)
        self._events_container.setSpacing(8)
        events_outer.addLayout(self._events_container)

        layout.addWidget(self._events_card)
        layout.addStretch()

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def refresh(self) -> None:
        """Synchronize all dashboard cards, gateway controls, and recent events."""
        servers = self._state.servers()
        total_servers = len(servers)
        enabled_servers = sum(1 for server in servers if server.enabled)
        running_servers = self._state.running_server_count
        gw_state = self._state.gateway_state
        mon = self._connection_manager.snapshot()

        if gw_state == "running":
            self._gateway_card.update_status("Running", "Streamable HTTP active", tone="ok")
        elif gw_state == "starting":
            self._gateway_card.update_status(
                "Starting...", "Binding localhost socket", tone="accent"
            )
        elif gw_state == "stopping":
            self._gateway_card.update_status("Stopping...", "Closing active sessions", tone="warn")
        elif gw_state == "error":
            self._gateway_card.update_status("Error", "See error banner above", tone="error")
        else:
            auth_note = (
                "Ready to start"
                if self._state.auth_token_configured
                else "Generate a token in Security first"
            )
            self._gateway_card.update_status("Stopped", auth_note, tone="neutral")

        is_busy = gw_state in ("starting", "stopping")
        self.start_gateway_btn.setEnabled(gw_state in ("stopped", "error") and not is_busy)
        self.stop_gateway_btn.setEnabled(gw_state == "running")

        if self._state.gateway_error:
            self.gateway_error_banner.setText(redact_sensitive_text(self._state.gateway_error))
            self.gateway_error_banner.show()
        else:
            self.gateway_error_banner.hide()

        if total_servers == 0:
            self._servers_card.update_status("0", "No MCP servers configured", tone="neutral")
            self._health_card.update_status(
                "No Servers", "Add an MCP server to monitor", tone="neutral"
            )
        else:
            noun = "server" if total_servers == 1 else "servers"
            self._servers_card.update_status(
                str(total_servers),
                f"{enabled_servers} enabled of {total_servers} {noun}",
                tone="accent",
            )
            healthy_servers = self._state.healthy_server_count
            if running_servers == 0:
                health_tone: StatusTone = "neutral"
                health_sub = "All configured servers stopped"
            elif healthy_servers == running_servers:
                health_tone = "ok"
                health_sub = f"{healthy_servers} healthy"
            else:
                health_tone = "warn"
                health_sub = f"{healthy_servers} of {running_servers} healthy"
            self._health_card.update_status(
                f"{running_servers} / {total_servers} running",
                health_sub,
                tone=health_tone,
            )

        active_sessions = len(mon.active_sessions)
        total_reqs = mon.http_metrics.total_requests
        self._connections_card.update_status(
            str(active_sessions),
            f"{total_reqs} HTTP request(s) handled"
            if self._state.gateway_running or total_reqs > 0
            else "Gateway inactive",
            tone="ok" if active_sessions > 0 else "neutral",
        )

        active_sse = mon.active_sse_streams
        self._sse_card.update_status(
            str(active_sse),
            "Live event stream(s) open" if active_sse > 0 else "No open SSE streams",
            tone="ok" if active_sse > 0 else "neutral",
        )

        addr_state = (
            "Listening (127.0.0.1)" if self._state.gateway_running else "Localhost only — Inactive"
        )
        self._address_card.update_status(
            self._state.gateway_listening_address,
            addr_state,
            tone="ok" if self._state.gateway_running else "neutral",
        )

        self._refresh_recent_events()

    def _refresh_recent_events(self) -> None:
        while self._events_container.count():
            item = self._events_container.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.hide()
                    widget.setParent(None)
                    widget.deleteLater()

        recent = self._state.log_store.recent(limit=6)
        if not recent:
            empty = QLabel("No activity recorded yet.", self._events_card)
            empty.setObjectName("CardBody")
            self._events_container.addWidget(empty)
            return

        for entry in recent:
            row_frame = QFrame(self._events_card)
            row_frame.setObjectName("EventRow")
            row_layout = QHBoxLayout(row_frame)
            row_layout.setContentsMargins(12, 8, 12, 8)
            row_layout.setSpacing(12)

            ts_label = QLabel(entry.formatted_timestamp(), row_frame)
            ts_label.setObjectName("MonospaceMuted")
            ts_label.setFixedWidth(136)

            sev_label = QLabel(entry.severity, row_frame)
            sev_label.setObjectName(f"SeverityBadge_{entry.severity}")
            sev_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sev_label.setFixedWidth(68)

            comp_label = QLabel(entry.component, row_frame)
            comp_label.setObjectName("MetaKey")
            comp_label.setFixedWidth(96)

            msg_label = QLabel(entry.message, row_frame)
            msg_label.setObjectName("MetaValue")
            msg_label.setWordWrap(True)

            row_layout.addWidget(ts_label)
            row_layout.addWidget(sev_label)
            row_layout.addWidget(comp_label)
            row_layout.addWidget(msg_label, stretch=1)
            self._events_container.addWidget(row_frame)

    @property
    def gateway_card(self) -> StatusCard:
        """Expose gateway status card for inspection and testing."""
        return self._gateway_card

    @property
    def servers_card(self) -> StatusCard:
        """Expose configured servers status card for inspection and testing."""
        return self._servers_card

    @property
    def connections_card(self) -> StatusCard:
        """Expose active MCP sessions status card for inspection and testing."""
        return self._connections_card

    @property
    def sse_card(self) -> StatusCard:
        """Expose active SSE streams status card for inspection and testing."""
        return self._sse_card

    @property
    def listening_address_card(self) -> StatusCard:
        """Expose listening address status card for inspection and testing."""
        return self._address_card
