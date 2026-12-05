"""Reusable card widget representing a configured MCP server and its live state."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from opentunnel.configuration.settings import ServerConfig
from opentunnel.core.process_manager import ServerRuntimeInfo
from opentunnel.gui.widgets.status_card import StatusIndicatorDot, StatusTone


class ServerCard(QFrame):
    """Displays a configured MCP server's summary, live runtime state, and actions."""

    start_requested = Signal(str)
    stop_requested = Signal(str)
    restart_requested = Signal(str)
    edit_requested = Signal(str)
    view_config_requested = Signal(str)
    logs_requested = Signal(str)
    remove_requested = Signal(str)

    def __init__(
        self,
        config: ServerConfig,
        *,
        runtime: ServerRuntimeInfo | None = None,
        process_controls_enabled: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ServerCard")
        self._config = config
        self._runtime = runtime or ServerRuntimeInfo(server_id=config.server_id)

        state = self._runtime.state
        is_running = state == "running"
        is_busy = state in ("starting", "stopping")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        # Header row: server name, transport pill, discovered tool count, live status
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(10)

        name_label = QLabel(config.name, self)
        name_label.setObjectName("CardTitle")

        transport_badge = QLabel(config.transport.upper(), self)
        transport_badge.setObjectName("PhaseBadge")

        top_row.addWidget(name_label)
        top_row.addWidget(transport_badge)

        if not config.enabled:
            disabled_badge = QLabel("DISABLED", self)
            disabled_badge.setObjectName("NeutralBadge")
            top_row.addWidget(disabled_badge)

        if is_running and self._runtime.discovery is not None:
            tool_count = self._runtime.tool_count
            tool_noun = "tool" if tool_count == 1 else "tools"
            tools_badge = QLabel(f"{tool_count} {tool_noun}", self)
            tools_badge.setObjectName("PhaseBadge")
            top_row.addWidget(tools_badge)

        tone, status_text, status_obj_name = self._status_presentation()
        status_dot = StatusIndicatorDot(tone, self)
        status_label = QLabel(status_text, self)
        status_label.setObjectName(status_obj_name)

        top_row.addStretch()
        top_row.addWidget(status_dot)
        top_row.addWidget(status_label)
        layout.addLayout(top_row)

        # Command summary row (displayed cleanly, never shell-interpolated)
        command_parts = [config.executable, *config.arguments]
        command_label = QLabel(" ".join(command_parts), self)
        command_label.setObjectName("MonospaceMuted")
        command_label.setWordWrap(True)
        command_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(command_label)

        # Metadata line: working directory + env var count (values never displayed)
        env_count = len(config.env_vars)
        env_text = f"{env_count} approved env var" + ("" if env_count == 1 else "s")
        workdir_text = config.working_directory or "Default working directory"
        meta_label = QLabel(f"{workdir_text}  •  {env_text}", self)
        meta_label.setObjectName("CardMeta")
        meta_label.setWordWrap(True)
        layout.addWidget(meta_label)

        if self._runtime.last_error:
            error_banner = QLabel(self._runtime.last_error, self)
            error_banner.setObjectName("ErrorBanner")
            error_banner.setWordWrap(True)
            layout.addWidget(error_banner)

        # Action row
        actions_row = QHBoxLayout()
        actions_row.setContentsMargins(0, 4, 0, 0)
        actions_row.setSpacing(8)

        self.start_button = QPushButton("Start", self)
        self.start_button.setObjectName("PrimaryButton" if not is_running else "SecondaryButton")
        self.start_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_button.setEnabled(process_controls_enabled and not is_running and not is_busy)
        self.start_button.clicked.connect(lambda: self.start_requested.emit(self._config.server_id))

        self.stop_button = QPushButton("Stop", self)
        self.stop_button.setObjectName("SecondaryButton")
        self.stop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_button.setEnabled(
            process_controls_enabled and (is_running or state == "starting")
        )
        self.stop_button.clicked.connect(lambda: self.stop_requested.emit(self._config.server_id))

        self.restart_button = QPushButton("Restart", self)
        self.restart_button.setObjectName("SecondaryButton")
        self.restart_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.restart_button.setEnabled(process_controls_enabled and is_running)
        self.restart_button.clicked.connect(
            lambda: self.restart_requested.emit(self._config.server_id)
        )

        self.view_button = QPushButton("Inspect", self)
        self.view_button.setObjectName("SecondaryButton")
        self.view_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.view_button.clicked.connect(
            lambda: self.view_config_requested.emit(self._config.server_id)
        )

        self.logs_button = QPushButton("Logs", self)
        self.logs_button.setObjectName("SecondaryButton")
        self.logs_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logs_button.clicked.connect(lambda: self.logs_requested.emit(self._config.server_id))

        self.edit_button = QPushButton("Edit", self)
        self.edit_button.setObjectName("SecondaryButton")
        self.edit_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_button.setEnabled(not is_busy)
        self.edit_button.clicked.connect(lambda: self.edit_requested.emit(self._config.server_id))

        self.remove_button = QPushButton("Remove", self)
        self.remove_button.setObjectName("DangerButton")
        self.remove_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_button.setEnabled(not is_busy)
        self.remove_button.clicked.connect(
            lambda: self.remove_requested.emit(self._config.server_id)
        )

        actions_row.addWidget(self.start_button)
        actions_row.addWidget(self.stop_button)
        actions_row.addWidget(self.restart_button)
        actions_row.addStretch()
        actions_row.addWidget(self.view_button)
        actions_row.addWidget(self.logs_button)
        actions_row.addWidget(self.edit_button)
        actions_row.addWidget(self.remove_button)
        layout.addLayout(actions_row)

    def _status_presentation(self) -> tuple[StatusTone, str, str]:
        state = self._runtime.state
        if state == "running":
            if self._runtime.healthy:
                return ("ok", "Running", "StatusTextOk")
            return ("warn", "Unhealthy", "StatusTextMuted")
        if state == "starting":
            return ("accent", "Starting...", "StatusTextMuted")
        if state == "stopping":
            return ("warn", "Stopping...", "StatusTextMuted")
        if state == "error":
            return ("error", "Error", "StatusTextMuted")
        return ("neutral", "Stopped", "StatusTextMuted")

    @property
    def server_id(self) -> str:
        """Return the ID of the server represented by this card."""
        return self._config.server_id

    @property
    def config(self) -> ServerConfig:
        """Return the server configuration represented by this card."""
        return self._config

    @property
    def runtime(self) -> ServerRuntimeInfo:
        """Return the live runtime state represented by this card."""
        return self._runtime
