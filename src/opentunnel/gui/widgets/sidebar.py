"""Persistent navigation sidebar for the OpenTunnel main window."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from opentunnel import APP_NAME, __version__
from opentunnel.gui.icons import create_app_icon, create_nav_icon
from opentunnel.gui.theme import DARK_THEME


@dataclass(frozen=True, slots=True)
class NavigationSection:
    """Metadata describing a top-level navigation section in the sidebar."""

    key: str
    label: str
    subtitle: str
    planned_phase: str | None = None


DEFAULT_SECTIONS: tuple[NavigationSection, ...] = (
    NavigationSection(
        key="dashboard",
        label="Dashboard",
        subtitle="Overview of gateway status, configured MCP servers, and recent events.",
        planned_phase="Phase 2 — GUI Foundation",
    ),
    NavigationSection(
        key="servers",
        label="Servers",
        subtitle="Configure, launch, monitor, and inspect local MCP servers.",
        planned_phase="Phase 2 & Phase 3 — Server Management",
    ),
    NavigationSection(
        key="connections",
        label="Connections",
        subtitle="Inspect active MCP client sessions, durations, and connection errors.",
        planned_phase="Phase 4 — Gateway",
    ),
    NavigationSection(
        key="security",
        label="Security",
        subtitle="Manage authentication tokens, OS keyring credentials, and gateway access.",
        planned_phase="Phase 4 & Phase 5 — Security",
    ),
    NavigationSection(
        key="logs",
        label="Activity Logs",
        subtitle="Search and filter structured, secret-safe application and server events.",
        planned_phase="Phase 2 — GUI Foundation",
    ),
    NavigationSection(
        key="settings",
        label="Settings",
        subtitle="Configure gateway bindings, startup preferences, logging, and diagnostics.",
        planned_phase="Phase 2 — GUI Foundation",
    ),
    NavigationSection(
        key="about",
        label="About OpenTunnel",
        subtitle="Runtime environment, version details, and open-source licence information.",
        planned_phase=None,
    ),
)


class _StatusDot(QWidget):
    """Small circular status indicator dot."""

    def __init__(self, colour: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colour = QColor(colour)
        self.setFixedSize(10, 10)

    def paintEvent(self, event: object) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._colour)
        painter.drawEllipse(1, 1, 8, 8)
        painter.end()


class Sidebar(QFrame):
    """Persistent left-hand navigation sidebar with branding and section selection."""

    section_selected = Signal(str)

    def __init__(
        self,
        sections: tuple[NavigationSection, ...] = DEFAULT_SECTIONS,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(240)

        self._sections = sections
        self._buttons: dict[str, QPushButton] = {}
        self._current_key = sections[0].key
        self._button_group = QButtonGroup(self)
        self._button_group.setExclusive(True)

        self._build_ui()
        self.select_section(self._current_key, emit_signal=False)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 18, 14, 16)
        layout.setSpacing(6)

        # Brand header
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(4, 0, 4, 8)
        brand_row.setSpacing(10)

        logo_label = QLabel(self)
        logo_label.setPixmap(create_app_icon(28).pixmap(28, 28))
        logo_label.setFixedSize(28, 28)

        title_column = QVBoxLayout()
        title_column.setContentsMargins(0, 0, 0, 0)
        title_column.setSpacing(2)

        brand_title = QLabel(APP_NAME, self)
        brand_title.setObjectName("SidebarBrandTitle")

        version_badge = QLabel(f"v{__version__}", self)
        version_badge.setObjectName("SidebarVersionBadge")
        version_badge.setSizePolicy(
            version_badge.sizePolicy().horizontalPolicy(),
            version_badge.sizePolicy().verticalPolicy(),
        )

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(6)
        title_row.addWidget(brand_title)
        title_row.addStretch()

        badge_row = QHBoxLayout()
        badge_row.setContentsMargins(0, 0, 0, 0)
        badge_row.addWidget(version_badge)
        badge_row.addStretch()

        title_column.addLayout(title_row)
        title_column.addLayout(badge_row)

        brand_row.addWidget(logo_label)
        brand_row.addLayout(title_column)
        layout.addLayout(brand_row)

        divider = QFrame(self)
        divider.setObjectName("SidebarDivider")
        layout.addWidget(divider)
        layout.addSpacing(6)

        nav_heading = QLabel("NAVIGATION", self)
        nav_heading.setObjectName("SidebarSectionLabel")
        layout.addWidget(nav_heading)

        for section in self._sections:
            button = QPushButton(f"  {section.label}", self)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setIcon(create_nav_icon(section.key))
            button.setIconSize(QSize(16, 16))
            button.clicked.connect(
                lambda checked=False, key=section.key: self._on_button_clicked(key)
            )
            self._button_group.addButton(button)
            self._buttons[section.key] = button
            layout.addWidget(button)

        layout.addStretch()

        # Honest status footer reflecting actual Phase 1 runtime state
        footer = QFrame(self)
        footer.setObjectName("SidebarFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(12, 10, 12, 10)
        footer_layout.setSpacing(10)

        dot = _StatusDot(DARK_THEME.status_neutral, footer)
        footer_text = QVBoxLayout()
        footer_text.setContentsMargins(0, 0, 0, 0)
        footer_text.setSpacing(2)

        footer_title = QLabel("Gateway", footer)
        footer_title.setObjectName("SidebarFooterTitle")

        footer_subtitle = QLabel("Not started", footer)
        footer_subtitle.setObjectName("SidebarFooterSubtitle")

        footer_text.addWidget(footer_title)
        footer_text.addWidget(footer_subtitle)

        footer_layout.addWidget(dot, alignment=Qt.AlignmentFlag.AlignTop)
        footer_layout.addLayout(footer_text)
        layout.addWidget(footer)

    def _on_button_clicked(self, key: str) -> None:
        self.select_section(key, emit_signal=True)

    def select_section(self, key: str, *, emit_signal: bool = True) -> None:
        """Select a navigation section by its key."""
        if key not in self._buttons:
            raise KeyError(f"Unknown navigation section: {key!r}")

        self._current_key = key
        button = self._buttons[key]
        button.setChecked(True)
        if emit_signal:
            button.setFocus(Qt.FocusReason.OtherFocusReason)
            self.section_selected.emit(key)

    def current_section(self) -> str:
        """Return the currently selected section key."""
        return self._current_key

    def sections(self) -> tuple[NavigationSection, ...]:
        """Return all configured navigation sections in display order."""
        return self._sections

    def button_for(self, key: str) -> QPushButton:
        """Return the navigation QPushButton associated with a section key."""
        return self._buttons[key]
