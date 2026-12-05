"""Connections monitoring page displaying real sessions, SSE streams, requests, and history."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opentunnel.application.events import AppState
from opentunnel.core.connection_manager import ConnectionManager, ConnectionRecord
from opentunnel.gui.widgets.status_card import StatusIndicatorDot

CONNECTION_COLUMNS: tuple[str, ...] = (
    "Client / Session",
    "State",
    "Duration",
    "Associated Endpoint",
    "Requests",
    "Last Activity",
    "Errors",
)


def _format_duration(seconds: float) -> str:
    total = int(seconds)
    if total < 60:
        return f"{total}s"
    minutes, rem = divmod(total, 60)
    if minutes < 60:
        return f"{minutes}m {rem}s"
    hours, rem_min = divmod(minutes, 60)
    return f"{hours}h {rem_min}m"


class ConnectionsPage(QWidget):
    """Displays real MCP sessions, SSE streams, HTTP request counts, and session history."""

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

        self._table: QTableWidget
        self._empty_card: QFrame
        self._empty_title: QLabel
        self._empty_body: QLabel
        self._status_dot: StatusIndicatorDot
        self._status_label: QLabel
        self._metrics_label: QLabel
        self.view_filter_combo: QComboBox

        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(18)

        header = QVBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        title = QLabel("Connections", self)
        title.setObjectName("SectionTitle")

        subtitle = QLabel(
            "Live monitoring of authenticated MCP sessions, active SSE streams, discrete HTTP "
            "requests, and historical connections.",
            self,
        )
        subtitle.setObjectName("SectionSubtitle")
        subtitle.setWordWrap(True)

        header.addWidget(title)
        header.addWidget(subtitle)
        layout.addLayout(header)

        # Live distinct metrics summary bar + view mode selector
        summary_bar = QFrame(self)
        summary_bar.setObjectName("SurfaceCard")
        bar_outer = QVBoxLayout(summary_bar)
        bar_outer.setContentsMargins(18, 12, 18, 12)
        bar_outer.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        self._status_dot = StatusIndicatorDot("neutral", summary_bar)
        self._status_label = QLabel("", summary_bar)
        self._status_label.setObjectName("MetaValue")

        self.view_filter_combo = QComboBox(summary_bar)
        self.view_filter_combo.addItem("Active Sessions", "active")
        self.view_filter_combo.addItem("Historical Sessions", "history")
        self.view_filter_combo.addItem("All Sessions", "all")
        self.view_filter_combo.currentIndexChanged.connect(self.refresh)

        top_row.addWidget(self._status_dot)
        top_row.addWidget(self._status_label)
        top_row.addStretch()
        top_row.addWidget(self.view_filter_combo)
        bar_outer.addLayout(top_row)

        bottom_row = QHBoxLayout()
        self._metrics_label = QLabel("", summary_bar)
        self._metrics_label.setObjectName("CardMeta")
        privacy_note = QLabel(
            "Bearer tokens, credential hashes, and request payloads are never recorded.",
            summary_bar,
        )
        privacy_note.setObjectName("CardMeta")
        bottom_row.addWidget(self._metrics_label)
        bottom_row.addStretch()
        bottom_row.addWidget(privacy_note)
        bar_outer.addLayout(bottom_row)

        layout.addWidget(summary_bar)

        # Sessions table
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

        self._empty_title = QLabel("No active MCP client sessions", self._empty_card)
        self._empty_title.setObjectName("CardTitle")

        self._empty_body = QLabel("", self._empty_card)
        self._empty_body.setObjectName("CardBody")
        self._empty_body.setWordWrap(True)

        empty_layout.addWidget(self._empty_title)
        empty_layout.addWidget(self._empty_body)
        layout.addWidget(self._empty_card)

    def refresh(self) -> None:
        """Synchronize displayed sessions, SSE streams, HTTP counts, and history."""
        snap = self._connection_manager.snapshot()
        active_count = len(snap.active_sessions)
        history_count = len(snap.historical_sessions)
        metrics = snap.http_metrics

        if self._state.gateway_running:
            self._status_dot.set_tone("ok")
            self._status_label.setText(
                f"Gateway listening on {self._state.gateway_listening_address}  •  "
                f"{active_count} active session(s)  •  {snap.active_sse_streams} SSE stream(s)"
            )
        else:
            self._status_dot.set_tone("neutral")
            self._status_label.setText(
                f"Gateway stopped ({self._state.gateway_listening_address})  •  "
                f"{active_count} active session(s)"
            )

        self._metrics_label.setText(
            f"HTTP Requests: {metrics.total_requests} total "
            f"({metrics.completed_requests} ok, {metrics.rejected_requests} rejected, "
            f"{metrics.failed_requests} failed)  •  Historical Sessions: {history_count}"
        )

        mode = str(self.view_filter_combo.currentData() or "active")
        rows: tuple[ConnectionRecord, ...]
        if mode == "history":
            rows = snap.historical_sessions
        elif mode == "all":
            rows = (*snap.active_sessions, *snap.historical_sessions)
        else:
            rows = snap.active_sessions

        self._table.setRowCount(len(rows))
        for idx, rec in enumerate(rows):
            client_desc = f"{rec.opaque_id} ({rec.client_address} • {rec.user_agent})"
            state_desc = self._format_state(rec)
            duration_desc = _format_duration(rec.duration_seconds())
            activity_desc = rec.last_activity_at.astimezone().strftime("%H:%M:%S")
            error_desc = (
                f"{rec.error_count} ({rec.last_error})"
                if rec.error_count > 0 and rec.last_error
                else str(rec.error_count)
            )

            values = (
                client_desc,
                state_desc,
                duration_desc,
                rec.associated_target,
                str(rec.request_count),
                activity_desc,
                error_desc,
            )
            for col, text in enumerate(values):
                self._table.setItem(idx, col, QTableWidgetItem(text))

        is_empty = len(rows) == 0
        self._empty_card.setVisible(is_empty)
        if is_empty:
            if mode == "history":
                self._empty_title.setText("No historical MCP sessions recorded")
                self._empty_body.setText(
                    "Completed, disconnected, or revoked sessions appear here after closing."
                )
            elif self._state.gateway_running:
                self._empty_title.setText("No active MCP client sessions")
                self._empty_body.setText(
                    "The gateway is listening. Authenticated Streamable HTTP clients will appear "
                    "here as soon as they initialize an MCP session."
                )
            else:
                self._empty_title.setText("Gateway is stopped")
                self._empty_body.setText(
                    "Generate a bearer token in Security and start the gateway from the Dashboard "
                    "to accept local Streamable HTTP MCP clients."
                )

    @staticmethod
    def _format_state(record: ConnectionRecord) -> str:
        if record.state == "active_sse":
            return f"Active ({record.active_sse_streams} SSE)"
        if record.state == "active":
            return "Active"
        if record.close_reason:
            return f"{record.state.capitalize()} ({record.close_reason})"
        return record.state.capitalize()

    @property
    def connections_table(self) -> QTableWidget:
        """Return the connections QTableWidget for inspection and testing."""
        return self._table

    @property
    def metrics_text(self) -> str:
        """Return the formatted HTTP & history metrics summary text."""
        return self._metrics_label.text()

    @property
    def status_summary_text(self) -> str:
        """Return the gateway and active session/SSE summary text."""
        return self._status_label.text()
