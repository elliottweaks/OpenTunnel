"""Unit tests for OpenTunnel package metadata and theme configuration."""

from __future__ import annotations

import opentunnel
from opentunnel.gui.theme import DARK_THEME, build_stylesheet


def test_package_metadata() -> None:
    """Verify package exposes expected application name and version string."""
    assert opentunnel.APP_NAME == "OpenTunnel"
    assert isinstance(opentunnel.__version__, str)
    assert opentunnel.__version__ != ""


def test_stylesheet_uses_dark_palette_and_purple_accent() -> None:
    """Verify generated stylesheet embeds configured dark theme tokens."""
    stylesheet = build_stylesheet(DARK_THEME)
    assert DARK_THEME.bg_app in stylesheet
    assert DARK_THEME.bg_sidebar in stylesheet
    assert DARK_THEME.accent in stylesheet
    assert "QFrame#Sidebar" in stylesheet
    assert "QPushButton#NavButton" in stylesheet
