"""Main application window for OpenTunnel."""

from __future__ import annotations

import platform
import sys

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import Qt, qVersion
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from opentunnel import APP_NAME, __version__
from opentunnel.gui.icons import create_app_icon
from opentunnel.gui.widgets.sidebar import DEFAULT_SECTIONS, NavigationSection, Sidebar


class _FoundationSectionPage(QWidget):
    """Initial section view showing honest development status without simulated data."""

    def __init__(self, section: NavigationSection, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionPage")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(20)

        header = QVBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        title = QLabel(section.label, self)
        title.setObjectName("SectionTitle")

        subtitle = QLabel(section.subtitle, self)
        subtitle.setObjectName("SectionSubtitle")
        subtitle.setWordWrap(True)

        header.addWidget(title)
        header.addWidget(subtitle)
        layout.addLayout(header)

        card = QFrame(self)
        card.setObjectName("SurfaceCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(24, 22, 24, 22)
        card_layout.setSpacing(12)

        badge_row = QHBoxLayout()
        badge_row.setContentsMargins(0, 0, 0, 0)
        badge = QLabel(section.planned_phase or "Available", card)
        badge.setObjectName("PhaseBadge")
        badge_row.addWidget(badge)
        badge_row.addStretch()

        card_title = QLabel(f"{section.label} module not yet active", card)
        card_title.setObjectName("CardTitle")

        card_body = QLabel(
            "OpenTunnel is currently at Phase 1 (Project Foundation). "
            "No placeholder statistics, simulated server states, or mock gateway "
            "responses are shown here. Real controls and live state for this section "
            "will appear once its underlying implementation phase is completed.",
            card,
        )
        card_body.setObjectName("CardBody")
        card_body.setWordWrap(True)

        card_layout.addLayout(badge_row)
        card_layout.addWidget(card_title)
        card_layout.addWidget(card_body)

        layout.addWidget(card)
        layout.addStretch()


class _AboutPage(QWidget):
    """About OpenTunnel page displaying real runtime environment details."""

    def __init__(self, section: NavigationSection, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionPage")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(20)

        header = QVBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        title = QLabel(section.label, self)
        title.setObjectName("SectionTitle")

        subtitle = QLabel(section.subtitle, self)
        subtitle.setObjectName("SectionSubtitle")
        subtitle.setWordWrap(True)

        header.addWidget(title)
        header.addWidget(subtitle)
        layout.addLayout(header)

        # Overview card
        overview_card = QFrame(self)
        overview_card.setObjectName("SurfaceCard")
        overview_layout = QVBoxLayout(overview_card)
        overview_layout.setContentsMargins(24, 22, 24, 22)
        overview_layout.setSpacing(10)

        overview_title = QLabel(f"{APP_NAME} v{__version__}", overview_card)
        overview_title.setObjectName("CardTitle")

        overview_body = QLabel(
            "OpenTunnel is an open-source desktop application designed to manage, "
            "connect, and securely expose Model Context Protocol (MCP) servers.",
            overview_card,
        )
        overview_body.setObjectName("CardBody")
        overview_body.setWordWrap(True)

        overview_layout.addWidget(overview_title)
        overview_layout.addWidget(overview_body)
        layout.addWidget(overview_card)

        # Runtime environment details card (real system values)
        runtime_card = QFrame(self)
        runtime_card.setObjectName("SurfaceCard")
        runtime_layout = QVBoxLayout(runtime_card)
        runtime_layout.setContentsMargins(24, 22, 24, 22)
        runtime_layout.setSpacing(14)

        runtime_title = QLabel("Runtime Environment", runtime_card)
        runtime_title.setObjectName("CardTitle")
        runtime_layout.addWidget(runtime_title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(10)

        metadata_rows: tuple[tuple[str, str], ...] = (
            ("Application Version", __version__),
            ("Python Version", platform.python_version()),
            ("PySide6 Version", pyside_version),
            ("Qt Runtime", qVersion()),
            ("Operating System", f"{platform.system()} {platform.release()}"),
            ("Architecture", platform.machine()),
            ("Executable", sys.executable),
            ("Licence", "MIT License"),
        )

        for row_idx, (key, value) in enumerate(metadata_rows):
            key_label = QLabel(key, runtime_card)
            key_label.setObjectName("MetaKey")

            value_label = QLabel(value, runtime_card)
            value_label.setObjectName("MetaValue")
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            value_label.setWordWrap(True)

            grid.addWidget(key_label, row_idx, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(value_label, row_idx, 1, Qt.AlignmentFlag.AlignTop)

        grid.setColumnStretch(1, 1)
        runtime_layout.addLayout(grid)
        layout.addWidget(runtime_card)
        layout.addStretch()


class MainWindow(QMainWindow):
    """Top-level desktop window hosting the persistent sidebar and content stack."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(create_app_icon(32))
        self.setMinimumSize(960, 620)
        self.resize(1160, 720)

        self._pages: dict[str, QWidget] = {}
        self.sidebar = Sidebar(DEFAULT_SECTIONS, self)
        self._stack = QStackedWidget(self)
        self._stack.setObjectName("ContentArea")

        self._build_layout()
        self._connect_signals()
        self.navigate_to(DEFAULT_SECTIONS[0].key)

    def _build_layout(self) -> None:
        container = QWidget(self)
        container.setObjectName("MainContainer")

        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        for section in DEFAULT_SECTIONS:
            page: QWidget
            if section.key == "about":
                page = _AboutPage(section, self._stack)
            else:
                page = _FoundationSectionPage(section, self._stack)
            self._pages[section.key] = page
            self._stack.addWidget(page)

        layout.addWidget(self.sidebar)
        layout.addWidget(self._stack, stretch=1)
        self.setCentralWidget(container)

    def _connect_signals(self) -> None:
        self.sidebar.section_selected.connect(self._on_section_selected)

    def _on_section_selected(self, section_key: str) -> None:
        page = self._pages.get(section_key)
        if page is not None:
            self._stack.setCurrentWidget(page)

    def navigate_to(self, section_key: str) -> None:
        """Navigate to a sidebar section by key."""
        if section_key not in self._pages:
            raise KeyError(f"Unknown section key: {section_key!r}")
        self.sidebar.select_section(section_key, emit_signal=False)
        self._stack.setCurrentWidget(self._pages[section_key])

    def current_section(self) -> str:
        """Return the key of the active section."""
        return self.sidebar.current_section()

    def current_page(self) -> QWidget:
        """Return the currently visible page widget."""
        widget = self._stack.currentWidget()
        if widget is None:
            raise RuntimeError("Main window content stack has no active page.")
        return widget

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        """Handle clean window shutdown."""
        event.accept()
