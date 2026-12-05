"""MCP server management page for configuring, launching, and inspecting local servers."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from opentunnel.application.events import AppState
from opentunnel.gui.widgets.dialogs import (
    ConfirmRemoveDialog,
    ServerConfigDialog,
    ServerDetailsDialog,
)
from opentunnel.gui.widgets.server_card import ServerCard


class ServersPage(QWidget):
    """Manage local MCP server definitions and live stdio subprocess lifecycles."""

    start_server_requested = Signal(str)
    stop_server_requested = Signal(str)
    restart_server_requested = Signal(str)
    remove_server_requested = Signal(str)
    view_server_logs_requested = Signal(str)

    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionPage")
        self._state = state
        self._cards: dict[str, ServerCard] = {}

        self._list_layout: QVBoxLayout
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
        layout.setSpacing(20)

        # Header with Add Server CTA
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)

        header_text = QVBoxLayout()
        header_text.setContentsMargins(0, 0, 0, 0)
        header_text.setSpacing(6)

        title = QLabel("Servers", content)
        title.setObjectName("SectionTitle")

        subtitle = QLabel(
            "Configure, start, stop, restart, and inspect local stdio-based MCP servers "
            "and their discovered tools.",
            content,
        )
        subtitle.setObjectName("SectionSubtitle")
        subtitle.setWordWrap(True)

        header_text.addWidget(title)
        header_text.addWidget(subtitle)

        self.add_button = QPushButton("Add Server", content)
        self.add_button.setObjectName("PrimaryButton")
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.clicked.connect(self.open_add_dialog)

        header_row.addLayout(header_text, stretch=1)
        header_row.addWidget(self.add_button, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header_row)

        self._list_layout = QVBoxLayout()
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(14)
        layout.addLayout(self._list_layout)
        layout.addStretch()

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def refresh(self) -> None:
        """Rebuild the server list from current AppState and live runtime status."""
        self._cards.clear()
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.hide()
                    widget.setParent(None)
                    widget.deleteLater()

        servers = self._state.servers()
        if not servers:
            self._list_layout.addWidget(self._build_empty_state())
            return

        for server in servers:
            runtime = self._state.runtime_info(server.server_id)
            card = ServerCard(
                server,
                runtime=runtime,
                process_controls_enabled=True,
                parent=self,
            )
            card.start_requested.connect(self.start_server_requested.emit)
            card.stop_requested.connect(self.stop_server_requested.emit)
            card.restart_requested.connect(self.restart_server_requested.emit)
            card.edit_requested.connect(self.open_edit_dialog)
            card.view_config_requested.connect(self.open_details_dialog)
            card.logs_requested.connect(self._on_logs_requested)
            card.remove_requested.connect(self.confirm_remove_server)
            self._cards[server.server_id] = card
            self._list_layout.addWidget(card)

    def _build_empty_state(self) -> QFrame:
        card = QFrame(self)
        card.setObjectName("SurfaceCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(28, 28, 28, 28)
        card_layout.setSpacing(12)

        title = QLabel("No MCP servers configured", card)
        title.setObjectName("CardTitle")

        body = QLabel(
            "Add your first local stdio MCP server to define its executable, command "
            "arguments, working directory, and approved environment variables. "
            "Commands are never executed through a shell.",
            card,
        )
        body.setObjectName("CardBody")
        body.setWordWrap(True)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("Add Your First Server", card)
        add_btn.setObjectName("PrimaryButton")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self.open_add_dialog)
        btn_row.addWidget(add_btn)
        btn_row.addStretch()

        card_layout.addWidget(title)
        card_layout.addWidget(body)
        card_layout.addLayout(btn_row)
        return card

    def open_add_dialog(self) -> None:
        """Open the modal dialog to add a new MCP server configuration."""
        dialog = ServerConfigDialog(parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            config = dialog.result_config()
            if config is not None:
                try:
                    self._state.add_server(config)
                except ValueError as exc:
                    QMessageBox.warning(self, "Invalid Server Configuration", str(exc))

    def open_edit_dialog(self, server_id: str) -> None:
        """Open the modal dialog to edit an existing MCP server configuration."""
        existing = self._state.get_server(server_id)
        dialog = ServerConfigDialog(existing=existing, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            config = dialog.result_config()
            if config is not None:
                try:
                    self._state.update_server(config)
                except ValueError as exc:
                    QMessageBox.warning(self, "Invalid Server Configuration", str(exc))

    def open_details_dialog(self, server_id: str) -> None:
        """Open the read-only configuration and discovered-tools modal for a server."""
        existing = self._state.get_server(server_id)
        runtime = self._state.runtime_info(server_id)
        dialog = ServerDetailsDialog(existing, runtime=runtime, parent=self)
        dialog.exec()

    def confirm_remove_server(self, server_id: str) -> None:
        """Confirm and request safe removal of an MCP server configuration."""
        existing = self._state.get_server(server_id)
        dialog = ConfirmRemoveDialog(existing.name, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.remove_server_requested.emit(server_id)

    def _on_logs_requested(self, server_id: str) -> None:
        server = self._state.get_server(server_id)
        self.view_server_logs_requested.emit(server.name)

    def server_cards(self) -> tuple[ServerCard, ...]:
        """Return currently rendered ServerCard widgets."""
        return tuple(self._cards.values())
