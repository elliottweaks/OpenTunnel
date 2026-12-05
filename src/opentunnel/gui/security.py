"""Security posture and credential management page for OpenTunnel."""

from __future__ import annotations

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
from opentunnel.gui.widgets.status_card import StatusIndicatorDot

_PHASE4_TOKEN_TOOLTIP = (
    "Cryptographic token generation and OS keyring storage will be enabled in Phase 4 (Gateway)."
)


class SecurityPage(QWidget):
    """Displays authentication status, gateway access controls, and security guidance."""

    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionPage")
        self._state = state

        self._auth_dot: StatusIndicatorDot
        self._auth_status_label: QLabel
        self._bind_value_label: QLabel

        self.generate_token_btn: QPushButton
        self.rotate_token_btn: QPushButton
        self.revoke_token_btn: QPushButton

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
            "Authentication credential lifecycle, localhost gateway policy, and security "
            "implications for each setting.",
            content,
        )
        subtitle.setObjectName("SectionSubtitle")
        subtitle.setWordWrap(True)

        header.addWidget(title)
        header.addWidget(subtitle)
        layout.addLayout(header)

        # Authentication credential card
        auth_card = QFrame(content)
        auth_card.setObjectName("SurfaceCard")
        auth_layout = QVBoxLayout(auth_card)
        auth_layout.setContentsMargins(22, 20, 22, 20)
        auth_layout.setSpacing(14)

        auth_top = QHBoxLayout()
        auth_title = QLabel("Gateway Authentication Token", auth_card)
        auth_title.setObjectName("CardTitle")

        phase_badge = QLabel("Phase 4 — OS Keyring", auth_card)
        phase_badge.setObjectName("PhaseBadge")

        auth_top.addWidget(auth_title)
        auth_top.addStretch()
        auth_top.addWidget(phase_badge)
        auth_layout.addLayout(auth_top)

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
            "Once enabled in Phase 4, newly generated tokens will be stored in the Windows "
            "Credential Manager via the OS keyring, revealed once at creation with an explicit "
            "copy action, and never displayed again or written to logs or JSON config files.",
            auth_card,
        )
        secret_policy.setObjectName("CardBody")
        secret_policy.setWordWrap(True)
        auth_layout.addWidget(secret_policy)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.generate_token_btn = QPushButton("Generate Token", auth_card)
        self.generate_token_btn.setObjectName("PrimaryButton")
        self.generate_token_btn.setEnabled(False)
        self.generate_token_btn.setToolTip(_PHASE4_TOKEN_TOOLTIP)

        self.rotate_token_btn = QPushButton("Rotate Token", auth_card)
        self.rotate_token_btn.setObjectName("SecondaryButton")
        self.rotate_token_btn.setEnabled(False)
        self.rotate_token_btn.setToolTip(_PHASE4_TOKEN_TOOLTIP)

        self.revoke_token_btn = QPushButton("Revoke Token", auth_card)
        self.revoke_token_btn.setObjectName("DangerButton")
        self.revoke_token_btn.setEnabled(False)
        self.revoke_token_btn.setToolTip(_PHASE4_TOKEN_TOOLTIP)

        btn_row.addWidget(self.generate_token_btn)
        btn_row.addWidget(self.rotate_token_btn)
        btn_row.addWidget(self.revoke_token_btn)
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
        self._bind_value_label = QLabel(self._state.settings.gateway.listening_address, access_card)
        self._bind_value_label.setObjectName("MetaValue")

        auth_req_key = QLabel("Authentication Requirement", access_card)
        auth_req_key.setObjectName("MetaKey")
        auth_req_val = QLabel(
            "Mandatory (unauthenticated gateway access is prohibited)", access_card
        )
        auth_req_val.setObjectName("MetaValue")
        auth_req_val.setWordWrap(True)

        public_key = QLabel("Public Network Exposure", access_card)
        public_key.setObjectName("MetaKey")
        public_val = QLabel("Disabled (binding to 0.0.0.0 is blocked in MVP)", access_card)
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
                "Untrusted MCP Server Subprocesses",
                "Each configured MCP server runs with the permissions of your OS user account. "
                "OpenTunnel validates configurations and executes commands without shell "
                "interpolation, passing only explicitly approved environment variables.",
            ),
            (
                "Secret-Safe Logging & Storage",
                "Authentication tokens and sensitive credentials are never written to plain "
                "JSON configuration files and are automatically redacted from activity logs.",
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

    def refresh(self) -> None:
        """Synchronize displayed security posture from AppState."""
        if self._state.auth_token_configured:
            self._auth_dot.set_tone("ok")
            self._auth_status_label.setText("Configured (stored securely in OS keyring)")
        else:
            self._auth_dot.set_tone("neutral")
            self._auth_status_label.setText(
                "Not configured (OS keyring integration planned for Phase 4)"
            )

        self._bind_value_label.setText(self._state.settings.gateway.listening_address)
