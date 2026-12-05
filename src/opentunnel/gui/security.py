"""Security posture and OS keyring credential management page for OpenTunnel."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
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
from opentunnel.gui.widgets.dialogs import ConfirmRevokeDialog
from opentunnel.gui.widgets.status_card import StatusIndicatorDot
from opentunnel.logging.logger import redact_sensitive_text
from opentunnel.security.authentication import TokenAuthenticator


class SecurityPage(QWidget):
    """Manages gateway bearer-token lifecycle, credential health, and security guidance."""

    generate_token_requested = Signal()
    rotate_token_requested = Signal()
    revoke_token_requested = Signal()
    recover_storage_requested = Signal()

    def __init__(
        self,
        state: AppState,
        authenticator: TokenAuthenticator,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("SectionPage")
        self._state = state
        self._authenticator = authenticator
        self._runtime_error: str | None = None

        self._auth_dot: StatusIndicatorDot
        self._auth_status_label: QLabel
        self._storage_dot: StatusIndicatorDot
        self._storage_status_label: QLabel
        self._bind_value_label: QLabel
        self.error_banner: QLabel

        self.generate_token_btn: QPushButton
        self.rotate_token_btn: QPushButton
        self.revoke_token_btn: QPushButton
        self.recover_storage_btn: QPushButton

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

        title = QLabel("Security", content)
        title.setObjectName("SectionTitle")

        subtitle = QLabel(
            "Authentication credential lifecycle, Windows Credential Manager status, "
            "localhost gateway policy, and security implications.",
            content,
        )
        subtitle.setObjectName("SectionSubtitle")
        subtitle.setWordWrap(True)

        header.addWidget(title)
        header.addWidget(subtitle)
        layout.addLayout(header)

        # Error banner for keyring or transition failures
        self.error_banner = QLabel("", content)
        self.error_banner.setObjectName("ErrorBanner")
        self.error_banner.setWordWrap(True)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # Authentication credential card
        auth_card = QFrame(content)
        auth_card.setObjectName("SurfaceCard")
        auth_layout = QVBoxLayout(auth_card)
        auth_layout.setContentsMargins(22, 20, 22, 20)
        auth_layout.setSpacing(14)

        auth_top = QHBoxLayout()
        auth_title = QLabel("Gateway Authentication Token", auth_card)
        auth_title.setObjectName("CardTitle")

        storage_badge = QLabel("OS Keyring", auth_card)
        storage_badge.setObjectName("PhaseBadge")

        auth_top.addWidget(auth_title)
        auth_top.addStretch()
        auth_top.addWidget(storage_badge)
        auth_layout.addLayout(auth_top)

        # Credential storage status row
        storage_row = QHBoxLayout()
        storage_row.setSpacing(10)
        self._storage_dot = StatusIndicatorDot("neutral", auth_card)
        self._storage_status_label = QLabel("", auth_card)
        self._storage_status_label.setObjectName("MetaKey")
        storage_row.addWidget(self._storage_dot)
        storage_row.addWidget(self._storage_status_label)
        storage_row.addStretch()
        auth_layout.addLayout(storage_row)

        # Authentication status row
        status_row = QHBoxLayout()
        status_row.setSpacing(10)
        self._auth_dot = StatusIndicatorDot("neutral", auth_card)
        self._auth_status_label = QLabel("", auth_card)
        self._auth_status_label.setObjectName("MetaValue")
        status_row.addWidget(self._auth_dot)
        status_row.addWidget(self._auth_status_label)
        status_row.addStretch()
        auth_layout.addLayout(status_row)

        secret_policy = QLabel(
            "Tokens use 256-bit cryptographic randomness and are stored solely as salted "
            "SHA-256 digests in Windows Credential Manager. Newly created tokens are revealed "
            "once with a copy action and are never written to config.json, backups, or logs.",
            auth_card,
        )
        secret_policy.setObjectName("CardBody")
        secret_policy.setWordWrap(True)
        auth_layout.addWidget(secret_policy)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.generate_token_btn = QPushButton("Generate Token", auth_card)
        self.generate_token_btn.setObjectName("PrimaryButton")
        self.generate_token_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.generate_token_btn.clicked.connect(self.generate_token_requested.emit)

        self.rotate_token_btn = QPushButton("Rotate Token", auth_card)
        self.rotate_token_btn.setObjectName("SecondaryButton")
        self.rotate_token_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rotate_token_btn.clicked.connect(self.rotate_token_requested.emit)

        self.revoke_token_btn = QPushButton("Revoke Token", auth_card)
        self.revoke_token_btn.setObjectName("DangerButton")
        self.revoke_token_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.revoke_token_btn.clicked.connect(self._confirm_revoke)

        self.recover_storage_btn = QPushButton("Retry Keyring Check", auth_card)
        self.recover_storage_btn.setObjectName("SecondaryButton")
        self.recover_storage_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.recover_storage_btn.clicked.connect(self.recover_storage_requested.emit)
        self.recover_storage_btn.hide()

        btn_row.addWidget(self.generate_token_btn)
        btn_row.addWidget(self.rotate_token_btn)
        btn_row.addWidget(self.revoke_token_btn)
        btn_row.addWidget(self.recover_storage_btn)
        btn_row.addStretch()
        auth_layout.addLayout(btn_row)
        layout.addWidget(auth_card)

        # Gateway access policy card
        access_card = QFrame(content)
        access_card.setObjectName("SurfaceCard")
        access_layout = QVBoxLayout(access_card)
        access_layout.setContentsMargins(22, 20, 22, 20)
        access_layout.setSpacing(12)

        access_title = QLabel("Gateway Access Policy", access_card)
        access_title.setObjectName("CardTitle")
        access_layout.addWidget(access_title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(10)

        bind_key = QLabel("Bind Address", access_card)
        bind_key.setObjectName("MetaKey")
        self._bind_value_label = QLabel(self._state.gateway_listening_address, access_card)
        self._bind_value_label.setObjectName("MetaValue")

        auth_req_key = QLabel("Authentication Requirement", access_card)
        auth_req_key.setObjectName("MetaKey")
        auth_req_val = QLabel(
            "Mandatory bearer token on every endpoint including /health", access_card
        )
        auth_req_val.setObjectName("MetaValue")
        auth_req_val.setWordWrap(True)

        public_key = QLabel("Public Network Exposure", access_card)
        public_key.setObjectName("MetaKey")
        public_val = QLabel(
            "Disabled (binding to 0.0.0.0 or LAN interfaces is blocked)", access_card
        )
        public_val.setObjectName("MetaValue")
        public_val.setWordWrap(True)

        grid.addWidget(bind_key, 0, 0)
        grid.addWidget(self._bind_value_label, 0, 1)
        grid.addWidget(auth_req_key, 1, 0)
        grid.addWidget(auth_req_val, 1, 1)
        grid.addWidget(public_key, 2, 0)
        grid.addWidget(public_val, 2, 1)
        grid.setColumnStretch(1, 1)
        access_layout.addLayout(grid)
        layout.addWidget(access_card)

        # Security implications guide
        guide_card = QFrame(content)
        guide_card.setObjectName("SurfaceCard")
        guide_layout = QVBoxLayout(guide_card)
        guide_layout.setContentsMargins(22, 20, 22, 20)
        guide_layout.setSpacing(12)

        guide_title = QLabel("Security Implications", guide_card)
        guide_title.setObjectName("CardTitle")
        guide_layout.addWidget(guide_title)

        implications: tuple[tuple[str, str], ...] = (
            (
                "Localhost-Only Binding (127.0.0.1)",
                "Restricts gateway traffic to this machine only. Localhost binding reduces "
                "network attack surface but does not replace authentication, because other "
                "local processes or browser DNS rebinding attempts can still target loopback.",
            ),
            (
                "Token Rotation & Revocation",
                "Rotating or revoking a token immediately terminates all active MCP sessions "
                "and SSE streams so old credentials can never continue accessing upstream tools.",
            ),
            (
                "Untrusted MCP Server Subprocesses",
                "Each configured MCP server runs with the permissions of your OS user account. "
                "OpenTunnel validates configurations and executes commands without shell "
                "interpolation, passing only explicitly approved environment variables.",
            ),
        )

        for heading_text, detail_text in implications:
            item_heading = QLabel(heading_text, guide_card)
            item_heading.setObjectName("MetaValue")
            item_detail = QLabel(detail_text, guide_card)
            item_detail.setObjectName("CardBody")
            item_detail.setWordWrap(True)
            guide_layout.addWidget(item_heading)
            guide_layout.addWidget(item_detail)

        layout.addWidget(guide_card)
        layout.addStretch()

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def _confirm_revoke(self) -> None:
        dialog = ConfirmRevokeDialog(parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.revoke_token_requested.emit()

    def show_error(self, message: str) -> None:
        """Display a redacted, non-secret security/keyring error banner."""
        self._runtime_error = redact_sensitive_text(message)
        self.refresh()

    def clear_error(self) -> None:
        """Clear any displayed security error banner."""
        self._runtime_error = None
        self.refresh()

    def refresh(self) -> None:
        """Synchronize displayed credential and authentication state from TokenAuthenticator."""
        status = self._authenticator.status

        if status.storage_available and not status.recovery_required:
            self._storage_dot.set_tone("ok")
            self._storage_status_label.setText("Credential Storage: Available (OS keyring)")
            self.recover_storage_btn.hide()
        else:
            self._storage_dot.set_tone("error")
            self._storage_status_label.setText(
                "Credential Storage: Unavailable / Recovery Required"
            )
            self.recover_storage_btn.show()

        if status.transitioning:
            self._auth_dot.set_tone("warn")
            self._auth_status_label.setText("Transitioning credentials...")
        elif status.is_configured:
            self._auth_dot.set_tone("ok")
            self._auth_status_label.setText(
                f"Configured (salted SHA-256 digest stored • generation {status.token_generation})"
            )
        elif status.recovery_required:
            self._auth_dot.set_tone("error")
            self._auth_status_label.setText("Authentication locked (fail-closed recovery required)")
        else:
            self._auth_dot.set_tone("neutral")
            self._auth_status_label.setText(
                "Not configured — generate a token to enable the gateway"
            )

        can_act = not status.transitioning
        self.generate_token_btn.setEnabled(
            can_act and status.storage_available and not status.is_configured
        )
        self.rotate_token_btn.setEnabled(can_act and status.is_configured)
        self.revoke_token_btn.setEnabled(can_act and status.is_configured)

        error_text = self._runtime_error or status.storage_error
        if error_text:
            self.error_banner.setText(redact_sensitive_text(error_text))
            self.error_banner.show()
        else:
            self.error_banner.hide()

        self._bind_value_label.setText(self._state.gateway_listening_address)
