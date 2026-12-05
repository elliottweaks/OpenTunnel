"""Modal dialogs for configuring, inspecting, and removing MCP servers."""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opentunnel.configuration.settings import ServerConfig, validate_server_config
from opentunnel.core.process_manager import ServerRuntimeInfo


class ServerConfigDialog(QDialog):
    """Modal dialog for adding or editing a validated MCP server configuration."""

    def __init__(
        self,
        existing: ServerConfig | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._existing = existing
        self._result: ServerConfig | None = None

        self.setWindowTitle("Edit MCP Server" if existing else "Add MCP Server")
        self.setMinimumWidth(560)
        self.setModal(True)

        self._build_ui()
        if existing is not None:
            self._populate(existing)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        heading = QLabel("Edit MCP Server" if self._existing else "Add MCP Server", self)
        heading.setObjectName("CardTitle")
        layout.addWidget(heading)

        subtitle = QLabel(
            "Commands are executed directly without shell interpolation. "
            "Provide one argument per line.",
            self,
        )
        subtitle.setObjectName("SectionSubtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        self.error_label = QLabel("", self)
        self.error_label.setObjectName("ErrorBanner")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)

        self.name_input = QLineEdit(self)
        self.name_input.setPlaceholderText("e.g. Local Filesystem MCP")
        form.addRow("Server Name", self.name_input)

        self.transport_combo = QComboBox(self)
        self.transport_combo.addItem("stdio (Local Subprocess)", "stdio")
        form.addRow("Transport", self.transport_combo)

        exec_row = QHBoxLayout()
        exec_row.setContentsMargins(0, 0, 0, 0)
        exec_row.setSpacing(8)
        self.executable_input = QLineEdit(self)
        self.executable_input.setPlaceholderText("e.g. python or C:\\path\\to\\server.exe")
        browse_exec = QPushButton("Browse...", self)
        browse_exec.setObjectName("SecondaryButton")
        browse_exec.clicked.connect(self._browse_executable)
        exec_row.addWidget(self.executable_input, stretch=1)
        exec_row.addWidget(browse_exec)
        form.addRow("Executable", exec_row)

        self.args_input = QPlainTextEdit(self)
        self.args_input.setPlaceholderText(
            "One command-line argument per line\ne.g.\n-m\nmy_mcp_server"
        )
        self.args_input.setFixedHeight(84)
        form.addRow("Arguments", self.args_input)

        workdir_row = QHBoxLayout()
        workdir_row.setContentsMargins(0, 0, 0, 0)
        workdir_row.setSpacing(8)
        self.workdir_input = QLineEdit(self)
        self.workdir_input.setPlaceholderText("Optional working directory")
        browse_dir = QPushButton("Browse...", self)
        browse_dir.setObjectName("SecondaryButton")
        browse_dir.clicked.connect(self._browse_workdir)
        workdir_row.addWidget(self.workdir_input, stretch=1)
        workdir_row.addWidget(browse_dir)
        form.addRow("Working Directory", workdir_row)

        self.enabled_checkbox = QCheckBox("Enabled", self)
        self.enabled_checkbox.setChecked(True)
        form.addRow("Status", self.enabled_checkbox)

        layout.addLayout(form)

        # Approved environment variables section
        env_header = QHBoxLayout()
        env_header.setContentsMargins(0, 4, 0, 0)
        env_title = QLabel("Approved Environment Variables", self)
        env_title.setObjectName("MetaValue")
        add_env_btn = QPushButton("Add Variable", self)
        add_env_btn.setObjectName("SecondaryButton")
        add_env_btn.clicked.connect(self._add_env_row)
        remove_env_btn = QPushButton("Remove Selected", self)
        remove_env_btn.setObjectName("SecondaryButton")
        remove_env_btn.clicked.connect(self._remove_selected_env_row)
        env_header.addWidget(env_title)
        env_header.addStretch()
        env_header.addWidget(add_env_btn)
        env_header.addWidget(remove_env_btn)
        layout.addLayout(env_header)

        env_note = QLabel(
            "Only explicitly approved variables are passed to the server process. "
            "Do not store gateway credentials or unrelated secrets here.",
            self,
        )
        env_note.setObjectName("CardMeta")
        env_note.setWordWrap(True)
        layout.addWidget(env_note)

        self.env_table = QTableWidget(0, 2, self)
        self.env_table.setHorizontalHeaderLabels(["Variable Name", "Value"])
        self.env_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.env_table.verticalHeader().setVisible(False)
        self.env_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.env_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.env_table.setFixedHeight(110)
        layout.addWidget(self.env_table)

        # Dialog buttons
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 8, 0, 0)
        buttons.setSpacing(10)
        buttons.addStretch()

        self.cancel_button = QPushButton("Cancel", self)
        self.cancel_button.setObjectName("SecondaryButton")
        self.cancel_button.clicked.connect(self.reject)

        self.save_button = QPushButton("Save Server", self)
        self.save_button.setObjectName("PrimaryButton")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._on_save_clicked)

        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)

    def _populate(self, config: ServerConfig) -> None:
        self.name_input.setText(config.name)
        self.executable_input.setText(config.executable)
        self.args_input.setPlainText("\n".join(config.arguments))
        self.workdir_input.setText(config.working_directory or "")
        self.enabled_checkbox.setChecked(config.enabled)
        for key, value in config.env_vars.items():
            row = self.env_table.rowCount()
            self.env_table.insertRow(row)
            self.env_table.setItem(row, 0, QTableWidgetItem(key))
            self.env_table.setItem(row, 1, QTableWidgetItem(value))

    def _browse_executable(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(self, "Select MCP Server Executable")
        if selected:
            self.executable_input.setText(selected)

    def _browse_workdir(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "Select Working Directory")
        if selected:
            self.workdir_input.setText(selected)

    def _add_env_row(self) -> None:
        row = self.env_table.rowCount()
        self.env_table.insertRow(row)
        self.env_table.setItem(row, 0, QTableWidgetItem(""))
        self.env_table.setItem(row, 1, QTableWidgetItem(""))

    def _remove_selected_env_row(self) -> None:
        row = self.env_table.currentRow()
        if row >= 0:
            self.env_table.removeRow(row)

    def _collect_env_vars(self) -> dict[str, str]:
        env_vars: dict[str, str] = {}
        for row in range(self.env_table.rowCount()):
            key_item = self.env_table.item(row, 0)
            val_item = self.env_table.item(row, 1)
            key = key_item.text().strip() if key_item is not None else ""
            val = val_item.text() if val_item is not None else ""
            if key or val:
                env_vars[key] = val
        return env_vars

    def _on_save_clicked(self) -> None:
        raw_lines = self.args_input.toPlainText().splitlines()
        arguments = tuple(line for line in raw_lines if line != "")
        working_dir = self.workdir_input.text().strip() or None

        candidate = ServerConfig(
            name=self.name_input.text().strip(),
            executable=self.executable_input.text().strip(),
            arguments=arguments,
            working_directory=working_dir,
            env_vars=self._collect_env_vars(),
            transport="stdio",
            enabled=self.enabled_checkbox.isChecked(),
            server_id=self._existing.server_id
            if self._existing
            else ServerConfig("x", "x").server_id,
        )

        try:
            validate_server_config(candidate)
        except ValueError as exc:
            self.error_label.setText(str(exc))
            self.error_label.show()
            return

        self.error_label.hide()
        self._result = candidate
        self.accept()

    def result_config(self) -> ServerConfig | None:
        """Return the validated ServerConfig if accepted, else None."""
        return self._result


class ServerDetailsDialog(QDialog):
    """Read-only modal displaying server configuration and discovered MCP tools."""

    def __init__(
        self,
        config: ServerConfig,
        *,
        runtime: ServerRuntimeInfo | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Server Details — {config.name}")
        self.setMinimumSize(580, 440)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(16)

        title = QLabel(config.name, self)
        title.setObjectName("CardTitle")
        layout.addWidget(title)

        scroll = QScrollArea(self)
        scroll.setObjectName("PageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        body = QWidget(scroll)
        body.setObjectName("SectionPage")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(14)

        card = QFrame(body)
        card.setObjectName("SurfaceCard")
        grid = QGridLayout(card)
        grid.setContentsMargins(18, 16, 18, 16)
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(10)

        env_keys = ", ".join(sorted(config.env_vars)) if config.env_vars else "None"
        args_display = "\n".join(config.arguments) if config.arguments else "(none)"
        state_display = runtime.state if runtime is not None else "stopped"

        rows: list[tuple[str, str]] = [
            ("Server ID", config.server_id),
            ("Runtime State", state_display),
            ("Transport", config.transport),
            ("Enabled", "Yes" if config.enabled else "No"),
            ("Executable", config.executable),
            ("Arguments", args_display),
            ("Working Directory", config.working_directory or "Default"),
            ("Approved Env Keys", f"{env_keys} (values hidden)"),
        ]

        if runtime is not None and runtime.discovery is not None:
            disc = runtime.discovery
            rows.append(("Protocol Version", disc.protocol_version))
            rows.append(("MCP Server Info", f"{disc.server_name} {disc.server_version}".strip()))

        for idx, (label_text, value_text) in enumerate(rows):
            key_label = QLabel(label_text, card)
            key_label.setObjectName("MetaKey")
            val_label = QLabel(value_text, card)
            val_label.setObjectName("MetaValue")
            val_label.setWordWrap(True)
            val_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(key_label, idx, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(val_label, idx, 1, Qt.AlignmentFlag.AlignTop)

        grid.setColumnStretch(1, 1)
        body_layout.addWidget(card)

        if runtime is not None and runtime.discovery is not None:
            tools_card = QFrame(body)
            tools_card.setObjectName("SurfaceCard")
            tools_layout = QVBoxLayout(tools_card)
            tools_layout.setContentsMargins(18, 16, 18, 16)
            tools_layout.setSpacing(10)

            tools_title = QLabel(
                f"Discovered Tools ({len(runtime.discovery.tools)})",
                tools_card,
            )
            tools_title.setObjectName("CardTitle")
            tools_layout.addWidget(tools_title)

            if not runtime.discovery.tools:
                no_tools = QLabel("No tools advertised by this MCP server.", tools_card)
                no_tools.setObjectName("CardBody")
                tools_layout.addWidget(no_tools)
            else:
                for tool in runtime.discovery.tools:
                    tool_frame = QFrame(tools_card)
                    tool_frame.setObjectName("EventRow")
                    tool_box = QVBoxLayout(tool_frame)
                    tool_box.setContentsMargins(12, 10, 12, 10)
                    tool_box.setSpacing(4)

                    name_lbl = QLabel(tool.name, tool_frame)
                    name_lbl.setObjectName("MetaValue")
                    tool_box.addWidget(name_lbl)

                    if tool.description:
                        desc_lbl = QLabel(tool.description, tool_frame)
                        desc_lbl.setObjectName("CardBody")
                        desc_lbl.setWordWrap(True)
                        tool_box.addWidget(desc_lbl)

                    schema_lbl = QLabel(
                        json.dumps(tool.input_schema, indent=2, sort_keys=True),
                        tool_frame,
                    )
                    schema_lbl.setObjectName("MonospaceMuted")
                    schema_lbl.setWordWrap(True)
                    schema_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    tool_box.addWidget(schema_lbl)

                    if tool.schema_warnings:
                        warn_lbl = QLabel(
                            "Schema notes: " + " | ".join(tool.schema_warnings),
                            tool_frame,
                        )
                        warn_lbl.setObjectName("CardMeta")
                        warn_lbl.setWordWrap(True)
                        tool_box.addWidget(warn_lbl)

                    tools_layout.addWidget(tool_frame)

            body_layout.addWidget(tools_card)

        body_layout.addStretch()
        scroll.setWidget(body)
        layout.addWidget(scroll, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        close_btn = QPushButton("Close", self)
        close_btn.setObjectName("PrimaryButton")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)


class ConfirmRemoveDialog(QDialog):
    """Confirmation dialog before deleting a configured MCP server."""

    def __init__(self, server_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Remove MCP Server")
        self.setMinimumWidth(420)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        title = QLabel(f"Remove '{server_name}'?", self)
        title.setObjectName("CardTitle")

        body = QLabel(
            "This removes the server definition from OpenTunnel. "
            "No external executable files on disk will be deleted.",
            self,
        )
        body.setObjectName("CardBody")
        body.setWordWrap(True)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.clicked.connect(self.reject)

        confirm_btn = QPushButton("Remove Server", self)
        confirm_btn.setObjectName("DangerButton")
        confirm_btn.clicked.connect(self.accept)

        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(confirm_btn)

        layout.addWidget(title)
        layout.addWidget(body)
        layout.addLayout(btn_row)


class TokenRevealDialog(QDialog):
    """One-time modal revealing a newly generated or rotated bearer token.

    Clears all in-memory widget copies of the plaintext token as soon as the dialog closes
    so the secret is never retained or re-displayed in the UI.
    """

    def __init__(
        self,
        title: str,
        plaintext_token: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(520)
        self.setModal(True)

        self._token: str = plaintext_token

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        heading = QLabel(title, self)
        heading.setObjectName("CardTitle")

        warning = QLabel(
            "Copy this bearer token now. OpenTunnel stores only a salted SHA-256 digest in "
            "Windows Credential Manager — once you close this dialog, the plaintext token "
            "cannot be recovered or displayed again.",
            self,
        )
        warning.setObjectName("ErrorBanner")
        warning.setWordWrap(True)

        self.token_field = QLineEdit(plaintext_token, self)
        self.token_field.setReadOnly(True)
        self.token_field.setObjectName("MonospaceMuted")

        self.copy_status_label = QLabel("", self)
        self.copy_status_label.setObjectName("InfoBanner")
        self.copy_status_label.hide()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.copy_button = QPushButton("Copy Token", self)
        self.copy_button.setObjectName("PrimaryButton")
        self.copy_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_button.clicked.connect(self.copy_token)

        self.close_button = QPushButton("Done", self)
        self.close_button.setObjectName("SecondaryButton")
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.clicked.connect(self.accept)

        btn_row.addWidget(self.copy_button)
        btn_row.addStretch()
        btn_row.addWidget(self.close_button)

        layout.addWidget(heading)
        layout.addWidget(warning)
        layout.addWidget(self.token_field)
        layout.addWidget(self.copy_status_label)
        layout.addLayout(btn_row)

    def copy_token(self) -> None:
        """Copy the newly created token to the system clipboard."""
        clipboard = QApplication.clipboard()
        if clipboard is not None and self._token:
            clipboard.setText(self._token)
            self.copy_status_label.setText("Bearer token copied to clipboard.")
            self.copy_status_label.show()

    def _clear_secret(self) -> None:
        self._token = ""
        self.token_field.clear()

    def done(self, result: int) -> None:
        """Scrub plaintext token before closing the dialog."""
        self._clear_secret()
        super().done(result)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        """Scrub plaintext token if dismissed via window close button."""
        self._clear_secret()
        super().closeEvent(event)


class ConfirmRevokeDialog(QDialog):
    """Confirmation dialog before revoking the active gateway bearer token."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Revoke Gateway Token")
        self.setMinimumWidth(440)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        title = QLabel("Revoke gateway authentication token?", self)
        title.setObjectName("CardTitle")

        body = QLabel(
            "Revoking the token will immediately stop the local HTTP gateway, terminate all "
            "active MCP sessions and SSE streams, and remove the stored digest from Windows "
            "Credential Manager.",
            self,
        )
        body.setObjectName("CardBody")
        body.setWordWrap(True)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.clicked.connect(self.reject)

        confirm_btn = QPushButton("Revoke Token", self)
        confirm_btn.setObjectName("DangerButton")
        confirm_btn.clicked.connect(self.accept)

        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(confirm_btn)

        layout.addWidget(title)
        layout.addWidget(body)
        layout.addLayout(btn_row)
