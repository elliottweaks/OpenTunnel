"""About OpenTunnel page displaying genuine runtime and licence metadata."""

from __future__ import annotations

import platform
import sys

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import Qt, qVersion
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from opentunnel import APP_NAME, __version__


class AboutPage(QWidget):
    """Displays real OpenTunnel version, runtime environment, and MIT licence details."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionPage")
        self._build_ui()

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

        header = QVBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        title = QLabel("About OpenTunnel", content)
        title.setObjectName("SectionTitle")

        subtitle = QLabel(
            "Runtime environment, version details, and open-source licence information.",
            content,
        )
        subtitle.setObjectName("SectionSubtitle")
        subtitle.setWordWrap(True)

        header.addWidget(title)
        header.addWidget(subtitle)
        layout.addLayout(header)

        # Overview card
        overview_card = QFrame(content)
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

        release_note = QLabel(
            "Early-stage open-source developer preview (localhost-only). Supports local stdio "
            "MCP servers, Windows Credential Manager bearer-token authentication, Streamable HTTP "
            "routing, and live connection monitoring. Not yet recommended for production use.",
            overview_card,
        )
        release_note.setObjectName("CardMeta")
        release_note.setWordWrap(True)

        overview_layout.addWidget(overview_title)
        overview_layout.addWidget(overview_body)
        overview_layout.addWidget(release_note)
        layout.addWidget(overview_card)

        # Runtime environment details card
        runtime_card = QFrame(content)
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

        scroll.setWidget(content)
        outer.addWidget(scroll)
