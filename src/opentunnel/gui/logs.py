"""Activity Logs page with live search, severity filtering, and component filtering."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opentunnel.application.events import AppState
from opentunnel.gui.theme import DARK_THEME

LOG_COLUMNS: tuple[str, ...] = ("Timestamp", "Severity", "Component", "Event Description")

_SEVERITY_COLOURS: dict[str, str] = {
    "DEBUG": DARK_THEME.text_muted,
    "INFO": DARK_THEME.accent_text,
    "WARNING": DARK_THEME.status_warn,
    "ERROR": DARK_THEME.status_error,
}


class LogsPage(QWidget):
    """Structured, secret-safe application and server event viewer."""

    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionPage")
        self._state = state

        self.search_input: QLineEdit
        self.severity_combo: QComboBox
        self.component_combo: QComboBox
        self.clear_button: QPushButton
        self.logs_table: QTableWidget
        self._count_label: QLabel

        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(18)

        header = QVBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        title = QLabel("Activity Logs", self)
        title.setObjectName("SectionTitle")

        subtitle = QLabel(
            "Inspect timestamped application events. Access tokens, passwords, and sensitive "
            "credentials are automatically redacted.",
            self,
        )
        subtitle.setObjectName("SectionSubtitle")
        subtitle.setWordWrap(True)

        header.addWidget(title)
        header.addWidget(subtitle)
        layout.addLayout(header)

        # Filter toolbar
        toolbar_frame = QFrame(self)
        toolbar_frame.setObjectName("SurfaceCard")
        toolbar = QHBoxLayout(toolbar_frame)
        toolbar.setContentsMargins(14, 12, 14, 12)
        toolbar.setSpacing(10)

        self.search_input = QLineEdit(toolbar_frame)
        self.search_input.setPlaceholderText("Search logs by message, component, or severity...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.refresh)

        self.severity_combo = QComboBox(toolbar_frame)
        self.severity_combo.addItem("All Severities", "ALL")
        for level in ("DEBUG", "INFO", "WARNING", "ERROR"):
            self.severity_combo.addItem(level, level)
        self.severity_combo.currentIndexChanged.connect(self.refresh)

        self.component_combo = QComboBox(toolbar_frame)
        self.component_combo.addItem("All Components", "ALL")
        self.component_combo.currentIndexChanged.connect(self.refresh)

        self.clear_button = QPushButton("Clear Logs", toolbar_frame)
        self.clear_button.setObjectName("SecondaryButton")
        self.clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_button.clicked.connect(self._on_clear_clicked)

        toolbar.addWidget(self.search_input, stretch=2)
        toolbar.addWidget(self.severity_combo, stretch=1)
        toolbar.addWidget(self.component_combo, stretch=1)
        toolbar.addWidget(self.clear_button)
        layout.addWidget(toolbar_frame)

        # Logs table
        self.logs_table = QTableWidget(0, len(LOG_COLUMNS), self)
        self.logs_table.setObjectName("DataTable")
        self.logs_table.setHorizontalHeaderLabels(list(LOG_COLUMNS))
        self.logs_table.verticalHeader().setVisible(False)
        self.logs_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.logs_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.logs_table.setAlternatingRowColors(True)

        header_view = self.logs_table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.logs_table, stretch=1)

        # Footer summary
        footer = QHBoxLayout()
        self._count_label = QLabel("", self)
        self._count_label.setObjectName("CardMeta")

        redaction_note = QLabel("Secret redaction active", self)
        redaction_note.setObjectName("CardMeta")

        footer.addWidget(self._count_label)
        footer.addStretch()
        footer.addWidget(redaction_note)
        layout.addLayout(footer)

    def _sync_component_filter(self) -> None:
        current_value = str(self.component_combo.currentData() or "ALL")
        components = self._state.log_store.components()

        self.component_combo.blockSignals(True)
        self.component_combo.clear()
        self.component_combo.addItem("All Components", "ALL")
        for component in components:
            self.component_combo.addItem(component, component)

        idx = self.component_combo.findData(current_value)
        self.component_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.component_combo.blockSignals(False)

    def set_search_query(self, query: str) -> None:
        """Set the search filter input programmatically and refresh results."""
        self.search_input.setText(query)

    def refresh(self) -> None:
        """Reload filtered log entries from AppState's ActivityLogStore."""
        self._sync_component_filter()

        severity = str(self.severity_combo.currentData() or "ALL")
        component = str(self.component_combo.currentData() or "ALL")
        query = self.search_input.text()

        total_count = len(self._state.log_store.entries())
        filtered = self._state.log_store.filter_entries(
            severity=severity,
            component=component,
            query=query,
        )

        # Display newest entries at top
        ordered = tuple(reversed(filtered))
        self.logs_table.setRowCount(len(ordered))
        for row_idx, entry in enumerate(ordered):
            ts_item = QTableWidgetItem(entry.formatted_timestamp())
            sev_item = QTableWidgetItem(entry.severity)
            sev_item.setForeground(
                QColor(_SEVERITY_COLOURS.get(entry.severity, DARK_THEME.text_primary))
            )
            comp_item = QTableWidgetItem(entry.component)
            msg_item = QTableWidgetItem(entry.message)

            self.logs_table.setItem(row_idx, 0, ts_item)
            self.logs_table.setItem(row_idx, 1, sev_item)
            self.logs_table.setItem(row_idx, 2, comp_item)
            self.logs_table.setItem(row_idx, 3, msg_item)

        self._count_label.setText(f"Showing {len(ordered)} of {total_count} events")

    def _on_clear_clicked(self) -> None:
        self._state.log_store.clear()
        self.refresh()
