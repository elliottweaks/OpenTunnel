"""Connections monitoring page displaying active MCP client sessions."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opentunnel.application.events import AppState
from opentunnel.gui.widgets.status_card import StatusIndicatorDot

CONNECTION_COLUMNS: tuple[str, ...] = (
    "Client",
    "State",
    "Duration",
    "Associated Server",
    "Last Activity",
    "Errors",
)


class ConnectionsPage(QWidget):
    """Displays real MCP client sessions without exposing sensitive connection details."""

    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionPage")
        self._state = state

        self._table: QTableWidget
        self._empty_card: QFrame
        self._status_dot: StatusIndicatorDot
        self._status_label: QLabel

        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(20)

        header = QVBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        title = QLabel("Connections", self)
        title.setObjectName("SectionTitle")

        subtitle = QLabel(
            "Monitor active MCP client sessions, durations, associated upstream servers, "
            "and connection errors.",
            self,
        )
        subtitle.setObjectName("SectionSubtitle")
        subtitle.setWordWrap(True)

        header.addWidget(title)
        header.addWidget(subtitle)
        layout.addLayout(header)

        # Live summary bar
        summary_bar = QFrame(self)
        summary_bar.setObjectName("SurfaceCard")
        bar_layout = QHBoxLayout(summary_bar)
        bar_layout.setContentsMargins(18, 12, 18, 12)
        bar_layout.setSpacing(10)

        self._status_dot = StatusIndicatorDot("neutral", summary_bar)
        self._status_label = QLabel("", summary_bar)
        self._status_label.setObjectName("MetaValue")

        privacy_note = QLabel(
            "Sensitive headers, bearer tokens, and raw credentials are never displayed.",
            summary_bar,
        )
        privacy_note.setObjectName("CardMeta")

        bar_layout.addWidget(self._status_dot)
        bar_layout.addWidget(self._status_label)
        bar_layout.addStretch()
        bar_layout.addWidget(privacy_note)
        layout.addWidget(summary_bar)

        # Connections table
        self._table = QTableWidget(0, len(CONNECTION_COLUMNS), self)
        self._table.setObjectName("DataTable")
        self._table.setHorizontalHeaderLabels(list(CONNECTION_COLUMNS))
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setAlternatingRowColors(True)
        layout.addWidget(self._table, stretch=1)

        # Honest empty state notice
        self._empty_card = QFrame(self)
        self._empty_card.setObjectName("SurfaceCard")
        empty_layout = QVBoxLayout(self._empty_card)
        empty_layout.setContentsMargins(22, 18, 22, 18)
        empty_layout.setSpacing(8)

        empty_title = QLabel("No active MCP client connections", self._empty_card)
        empty_title.setObjectName("CardTitle")

        empty_body = QLabel(
            "Active local MCP client sessions will appear here once the authenticated "
            "Streamable HTTP gateway is implemented and running in Phase 4.",
            self._empty_card,
        )
        empty_body.setObjectName("CardBody")
        empty_body.setWordWrap(True)

        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(empty_body)
        layout.addWidget(self._empty_card)

    def refresh(self) -> None:
        """Synchronize displayed connection status from AppState."""
        count = self._state.active_connections
        if self._state.gateway_running:
            self._status_dot.set_tone("ok")
            self._status_label.setText(
                f"Gateway running on {self._state.settings.gateway.listening_address} "
                f"— {count} active"
            )
        else:
            self._status_dot.set_tone("neutral")
            self._status_label.setText(
                f"Gateway stopped ({self._state.settings.gateway.listening_address}) "
                f"— {count} active connections"
            )
        self._empty_card.setVisible(self._table.rowCount() == 0)

    @property
    def connections_table(self) -> QTableWidget:
        """Return the connections QTableWidget for inspection and testing."""
        return self._table
