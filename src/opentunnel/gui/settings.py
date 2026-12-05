"""Application settings and diagnostics page for OpenTunnel."""

from __future__ import annotations

import json
import platform
from pathlib import Path
from typing import cast

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import Qt, qVersion
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from opentunnel import APP_NAME, __version__
from opentunnel.application.events import AppState
from opentunnel.configuration.settings import (
    MAX_GATEWAY_PORT,
    MAX_LOG_ENTRIES,
    MIN_GATEWAY_PORT,
    MIN_LOG_ENTRIES,
    AppSettings,
    GatewaySettings,
    LoggingSettings,
    LogLevel,
    default_config_dir,
)
from opentunnel.configuration.storage import ConfigStorage


class SettingsPage(QWidget):
    """Configure gateway port, startup preferences, logging, and inspect diagnostics."""

    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionPage")
        self._state = state

        self.host_input: QLineEdit
        self.port_spin: QSpinBox
        self.start_minimized_check: QCheckBox
        self.auto_start_check: QCheckBox
        self.log_level_combo: QComboBox
        self.max_logs_spin: QSpinBox
        self.feedback_label: QLabel
        self.save_button: QPushButton
        self.reset_button: QPushButton
        self.backup_button: QPushButton
        self.restore_button: QPushButton
        self.copy_diag_button: QPushButton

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

        # Header
        header = QVBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        title = QLabel("Settings", content)
        title.setObjectName("SectionTitle")

        subtitle = QLabel(
            "Configure local gateway binding, startup behaviour, logging retention, "
            "and view non-secret diagnostic information.",
            content,
        )
        subtitle.setObjectName("SectionSubtitle")
        subtitle.setWordWrap(True)

        header.addWidget(title)
        header.addWidget(subtitle)
        layout.addLayout(header)

        # Feedback banner
        self.feedback_label = QLabel("", content)
        self.feedback_label.setObjectName("InfoBanner")
        self.feedback_label.setWordWrap(True)
        self.feedback_label.hide()
        layout.addWidget(self.feedback_label)

        # Gateway Configuration Card
        gateway_card = QFrame(content)
        gateway_card.setObjectName("SurfaceCard")
        gw_layout = QVBoxLayout(gateway_card)
        gw_layout.setContentsMargins(22, 20, 22, 20)
        gw_layout.setSpacing(12)

        gw_title = QLabel("Gateway Configuration", gateway_card)
        gw_title.setObjectName("CardTitle")
        gw_layout.addWidget(gw_title)

        gw_form = QFormLayout()
        gw_form.setHorizontalSpacing(20)
        gw_form.setVerticalSpacing(10)

        self.host_input = QLineEdit(gateway_card)
        self.host_input.setReadOnly(True)
        self.host_input.setToolTip("MVP builds bind strictly to loopback (127.0.0.1).")
        gw_form.addRow("Bind Address", self.host_input)

        self.port_spin = QSpinBox(gateway_card)
        self.port_spin.setRange(MIN_GATEWAY_PORT, MAX_GATEWAY_PORT)
        gw_form.addRow("Local Port", self.port_spin)

        gw_layout.addLayout(gw_form)

        gw_note = QLabel(
            "The local Streamable HTTP gateway binds to 127.0.0.1 only and always requires "
            "bearer-token authentication on every endpoint. Changing the port while the gateway "
            "is running requires a manual gateway restart.",
            gateway_card,
        )
        gw_note.setObjectName("CardMeta")
        gw_note.setWordWrap(True)
        gw_layout.addWidget(gw_note)
        layout.addWidget(gateway_card)

        # Application Startup & Appearance Card
        app_card = QFrame(content)
        app_card.setObjectName("SurfaceCard")
        app_layout = QVBoxLayout(app_card)
        app_layout.setContentsMargins(22, 20, 22, 20)
        app_layout.setSpacing(12)

        app_title = QLabel("Application & Appearance", app_card)
        app_title.setObjectName("CardTitle")
        app_layout.addWidget(app_title)

        self.start_minimized_check = QCheckBox("Start window minimized", app_card)
        self.auto_start_check = QCheckBox(
            "Auto-start enabled MCP servers on launch",
            app_card,
        )

        theme_form = QFormLayout()
        theme_form.setHorizontalSpacing(20)
        theme_value = QLabel("Dark — Purple Accent", app_card)
        theme_value.setObjectName("MetaValue")
        theme_form.addRow("Interface Theme", theme_value)

        app_layout.addWidget(self.start_minimized_check)
        app_layout.addWidget(self.auto_start_check)
        app_layout.addLayout(theme_form)
        layout.addWidget(app_card)

        # Logging Settings Card
        log_card = QFrame(content)
        log_card.setObjectName("SurfaceCard")
        log_layout = QVBoxLayout(log_card)
        log_layout.setContentsMargins(22, 20, 22, 20)
        log_layout.setSpacing(12)

        log_title = QLabel("Logging Settings", log_card)
        log_title.setObjectName("CardTitle")
        log_layout.addWidget(log_title)

        log_form = QFormLayout()
        log_form.setHorizontalSpacing(20)
        log_form.setVerticalSpacing(10)

        self.log_level_combo = QComboBox(log_card)
        for level in ("DEBUG", "INFO", "WARNING", "ERROR"):
            self.log_level_combo.addItem(level, level)
        log_form.addRow("Minimum Severity", self.log_level_combo)

        self.max_logs_spin = QSpinBox(log_card)
        self.max_logs_spin.setRange(MIN_LOG_ENTRIES, MAX_LOG_ENTRIES)
        self.max_logs_spin.setSingleStep(50)
        log_form.addRow("In-Memory Retention", self.max_logs_spin)

        log_layout.addLayout(log_form)
        layout.addWidget(log_card)

        # Save / Reset actions
        action_row = QHBoxLayout()
        action_row.setSpacing(10)

        self.save_button = QPushButton("Save Settings", content)
        self.save_button.setObjectName("PrimaryButton")
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.clicked.connect(self.save_settings)

        self.reset_button = QPushButton("Reset to Defaults", content)
        self.reset_button.setObjectName("SecondaryButton")
        self.reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_button.clicked.connect(self.reset_defaults)

        action_row.addWidget(self.save_button)
        action_row.addWidget(self.reset_button)
        action_row.addStretch()
        layout.addLayout(action_row)

        # Configuration Location & Diagnostics Card
        diag_card = QFrame(content)
        diag_card.setObjectName("SurfaceCard")
        diag_layout = QVBoxLayout(diag_card)
        diag_layout.setContentsMargins(22, 20, 22, 20)
        diag_layout.setSpacing(12)

        diag_header = QHBoxLayout()
        diag_title = QLabel("Configuration & Diagnostics", diag_card)
        diag_title.setObjectName("CardTitle")

        self.backup_button = QPushButton("Backup Config...", diag_card)
        self.backup_button.setObjectName("SecondaryButton")
        self.backup_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.backup_button.clicked.connect(self.backup_config_interactive)

        self.restore_button = QPushButton("Restore Config...", diag_card)
        self.restore_button.setObjectName("SecondaryButton")
        self.restore_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.restore_button.clicked.connect(self.restore_config_interactive)

        self.copy_diag_button = QPushButton("Copy Diagnostics", diag_card)
        self.copy_diag_button.setObjectName("SecondaryButton")
        self.copy_diag_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_diag_button.clicked.connect(self.copy_diagnostics)

        diag_header.addWidget(diag_title)
        diag_header.addStretch()
        diag_header.addWidget(self.backup_button)
        diag_header.addWidget(self.restore_button)
        diag_header.addWidget(self.copy_diag_button)
        diag_layout.addLayout(diag_header)

        diag_grid = QGridLayout()
        diag_grid.setHorizontalSpacing(24)
        diag_grid.setVerticalSpacing(8)

        diag_rows = self._diagnostic_rows()
        for row_idx, (key, value) in enumerate(diag_rows):
            k_label = QLabel(key, diag_card)
            k_label.setObjectName("MetaKey")
            v_label = QLabel(value, diag_card)
            v_label.setObjectName("MetaValue")
            v_label.setWordWrap(True)
            v_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            diag_grid.addWidget(k_label, row_idx, 0, Qt.AlignmentFlag.AlignTop)
            diag_grid.addWidget(v_label, row_idx, 1, Qt.AlignmentFlag.AlignTop)

        diag_grid.setColumnStretch(1, 1)
        diag_layout.addLayout(diag_grid)
        layout.addWidget(diag_card)
        layout.addStretch()

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def _diagnostic_rows(self) -> tuple[tuple[str, str], ...]:
        return (
            ("Application Version", f"{APP_NAME} {__version__}"),
            ("Configuration Directory", str(default_config_dir())),
            ("Python Runtime", platform.python_version()),
            ("PySide6 / Qt", f"{pyside_version} / Qt {qVersion()}"),
            (
                "Operating System",
                f"{platform.system()} {platform.release()} ({platform.machine()})",
            ),
        )

    def build_diagnostics_text(self) -> str:
        """Build a non-secret plain-text diagnostics summary."""
        lines = [f"{key}: {value}" for key, value in self._diagnostic_rows()]
        lines.append(f"Gateway Bind: {self._state.settings.gateway.listening_address}")
        lines.append(f"Configured Servers: {len(self._state.servers())}")
        return "\n".join(lines)

    def refresh(self) -> None:
        """Populate controls from current AppState settings."""
        settings = self._state.settings
        self.host_input.setText(settings.gateway.host)
        self.port_spin.setValue(settings.gateway.port)
        self.start_minimized_check.setChecked(settings.start_minimized)
        self.auto_start_check.setChecked(settings.auto_start_servers)

        level_idx = self.log_level_combo.findData(settings.logging.level)
        if level_idx >= 0:
            self.log_level_combo.setCurrentIndex(level_idx)
        self.max_logs_spin.setValue(settings.logging.max_entries)

    def save_settings(self) -> None:
        """Validate and apply settings to AppState."""
        previous_port = self._state.settings.gateway.port
        level_data = cast(LogLevel, str(self.log_level_combo.currentData() or "INFO"))
        candidate = AppSettings(
            gateway=GatewaySettings(
                host=self.host_input.text().strip(),
                port=self.port_spin.value(),
                require_authentication=True,
            ),
            logging=LoggingSettings(
                level=level_data,
                max_entries=self.max_logs_spin.value(),
            ),
            start_minimized=self.start_minimized_check.isChecked(),
            auto_start_servers=self.auto_start_check.isChecked(),
            theme="dark",
        )
        try:
            self._state.update_settings(candidate)
        except ValueError as exc:
            self._show_feedback(str(exc), is_error=True)
            return

        if self._state.gateway_running and candidate.gateway.port != previous_port:
            self._show_feedback(
                f"Settings saved. Stop and restart the running gateway to listen on port "
                f"{candidate.gateway.port}.",
                is_error=False,
            )
            return

        self._show_feedback("Settings saved.", is_error=False)

    def backup_config_to(self, destination: Path) -> None:
        """Export configuration backup with server environment variable values excluded."""
        storage = self._state.storage or ConfigStorage()
        snapshot = self._state.snapshot()
        storage.export_backup(destination, snapshot)
        excluded_count = sum(len(srv.env_vars) for srv in snapshot.servers)
        self._state.log(
            "INFO",
            "Configuration",
            f"Exported configuration backup to '{destination}' "
            f"({excluded_count} environment variable value(s) excluded).",
        )
        if excluded_count > 0:
            self._show_feedback(
                f"Backup saved to '{destination.name}'. Excluded {excluded_count} server "
                "environment variable value(s) (names preserved; values will not be restored).",
                is_error=False,
            )
        else:
            self._show_feedback(
                f"Backup saved to '{destination.name}' (environment variable values are excluded "
                "from backups by default).",
                is_error=False,
            )

    def restore_config_from(self, source: Path) -> None:
        """Import and apply a validated configuration backup, warning if env values were omitted."""
        storage = self._state.storage or ConfigStorage()
        report = storage.import_backup_with_report(source)
        self._state.apply_snapshot(report.snapshot)
        self.refresh()

        if report.total_excluded_env_vars > 0:
            affected = ", ".join(
                f"{srv} ({', '.join(names)})" for srv, names in report.excluded_env_vars
            )
            msg = (
                f"Configuration restored from '{source.name}' "
                f"({len(report.snapshot.servers)} server(s)). "
                f"Excluded environment variable values were NOT restored and must be "
                f"re-entered manually: {affected}."
            )
            self._state.log("WARNING", "Configuration", msg)
            self._show_feedback(msg, is_error=False)
            return

        if report.env_var_values_excluded:
            self._show_feedback(
                f"Configuration restored from '{source.name}' "
                f"({len(report.snapshot.servers)} server(s)). "
                "Backup excluded environment variable values.",
                is_error=False,
            )
            return

        self._show_feedback(
            f"Configuration restored from '{source.name}' "
            f"({len(report.snapshot.servers)} server(s)).",
            is_error=False,
        )

    def backup_config_interactive(self) -> None:
        """Open a file dialog to save a non-secret configuration backup."""
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Non-Secret Configuration Backup",
            str(default_config_dir() / "opentunnel-backup.json"),
            "JSON Files (*.json)",
        )
        if not selected:
            return
        try:
            self.backup_config_to(Path(selected))
        except (OSError, ValueError) as exc:
            self._show_feedback(f"Failed to export backup: {exc}", is_error=True)

    def restore_config_interactive(self) -> None:
        """Open a file dialog to restore a non-secret configuration backup."""
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Restore Non-Secret Configuration Backup",
            str(default_config_dir()),
            "JSON Files (*.json)",
        )
        if not selected:
            return
        try:
            self.restore_config_from(Path(selected))
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            self._show_feedback(f"Failed to restore backup: {exc}", is_error=True)

    def reset_defaults(self) -> None:
        """Reset all settings back to safe defaults."""
        self._state.update_settings(AppSettings())
        self.refresh()
        self._show_feedback("Settings reset to defaults.", is_error=False)

    def copy_diagnostics(self) -> None:
        """Copy non-secret diagnostic details to the system clipboard."""
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.build_diagnostics_text())
        self._state.log("INFO", "Settings", "Copied non-secret diagnostic summary to clipboard.")
        self._show_feedback("Diagnostic summary copied to clipboard.", is_error=False)

    def _show_feedback(self, message: str, *, is_error: bool) -> None:
        self.feedback_label.setObjectName("ErrorBanner" if is_error else "InfoBanner")
        self.feedback_label.setText(message)
        self.feedback_label.style().unpolish(self.feedback_label)
        self.feedback_label.style().polish(self.feedback_label)
        self.feedback_label.show()
