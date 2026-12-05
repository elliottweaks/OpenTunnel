"""Unit tests for OpenTunnel package metadata and theme configuration."""

from __future__ import annotations

import tomllib
from pathlib import Path

from packaging.version import Version

import opentunnel
from opentunnel.gui.theme import DARK_THEME, build_stylesheet


def test_package_metadata() -> None:
    """Verify package exposes expected application name and synchronized PEP 440 version."""
    assert opentunnel.APP_NAME == "OpenTunnel"
    assert isinstance(opentunnel.__version__, str)
    assert opentunnel.__version__ != ""

    pyproject_path = Path(__file__).resolve().parents[2] / "pyproject.toml"
    pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    declared_version = pyproject["project"]["version"]

    assert opentunnel.__version__ == declared_version
    parsed = Version(opentunnel.__version__)
    assert str(parsed) == opentunnel.__version__
    assert "mcp>=2.3.0,<2.4.0" in pyproject["project"]["dependencies"]


def test_stylesheet_uses_dark_palette_and_purple_accent() -> None:
    """Verify generated stylesheet embeds configured dark theme tokens."""
    stylesheet = build_stylesheet(DARK_THEME)
    assert DARK_THEME.bg_app in stylesheet
    assert DARK_THEME.bg_sidebar in stylesheet
    assert DARK_THEME.accent in stylesheet
    assert "QFrame#Sidebar" in stylesheet
    assert "QPushButton#NavButton" in stylesheet
