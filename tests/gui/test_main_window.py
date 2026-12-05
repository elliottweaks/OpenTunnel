"""GUI tests for the Phase 1 OpenTunnel main window and navigation sidebar."""

from __future__ import annotations

import platform
from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from opentunnel import APP_NAME, __version__
from opentunnel.gui.main_window import MainWindow
from opentunnel.gui.widgets.sidebar import DEFAULT_SECTIONS

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot


def test_main_window_initial_state(qtbot: QtBot) -> None:
    """Main window opens with expected title, minimum size, and default section."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    assert window.windowTitle() == APP_NAME
    assert window.minimumWidth() >= 960
    assert window.minimumHeight() >= 620
    assert window.current_section() == "dashboard"
    assert window.sidebar.button_for("dashboard").isChecked()


def test_sidebar_contains_all_required_sections(qtbot: QtBot) -> None:
    """Sidebar lists all seven required OpenTunnel sections in exact order."""
    window = MainWindow()
    qtbot.addWidget(window)

    labels = [section.label for section in window.sidebar.sections()]
    assert labels == [
        "Dashboard",
        "Servers",
        "Connections",
        "Security",
        "Activity Logs",
        "Settings",
        "About OpenTunnel",
    ]


def test_sidebar_navigation_switches_content_pages(qtbot: QtBot) -> None:
    """Clicking each sidebar button emits section_selected and updates the visible page."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    for section in DEFAULT_SECTIONS:
        button = window.sidebar.button_for(section.key)
        with qtbot.waitSignal(window.sidebar.section_selected, timeout=1000) as blocker:
            qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

        assert blocker.args == [section.key]
        assert window.current_section() == section.key
        assert button.isChecked()

        page_titles = [
            label.text()
            for label in window.current_page().findChildren(QLabel)
            if label.objectName() == "SectionTitle"
        ]
        assert page_titles == [section.label]


def test_about_page_displays_real_runtime_information(qtbot: QtBot) -> None:
    """About page renders genuine application and Python runtime metadata."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.navigate_to("about")

    values = [
        label.text()
        for label in window.current_page().findChildren(QLabel)
        if label.objectName() == "MetaValue"
    ]
    assert __version__ in values
    assert platform.python_version() in values
    assert "MIT License" in values

    all_text = "\n".join(label.text() for label in window.current_page().findChildren(QLabel))
    assert "developer preview" in all_text.lower()
    assert "Phase 4" not in all_text


def test_unknown_section_raises_key_error(qtbot: QtBot) -> None:
    """Navigating to a non-existent section fails explicitly."""
    window = MainWindow()
    qtbot.addWidget(window)

    with pytest.raises(KeyError, match="Unknown section key"):
        window.navigate_to("nonexistent")


def test_main_window_closes_cleanly(qtbot: QtBot) -> None:
    """Closing the main window accepts the close event and hides the window."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    assert window.isVisible()

    assert window.close() is True
    assert not window.isVisible()
