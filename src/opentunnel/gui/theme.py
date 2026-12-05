"""Visual design tokens and stylesheet for the OpenTunnel desktop GUI."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ThemePalette:
    """Colour palette for OpenTunnel's dark minimalist theme."""

    bg_app: str = "#0D0F14"
    bg_sidebar: str = "#12151E"
    bg_surface: str = "#171B26"
    bg_surface_elevated: str = "#1E2332"
    border_subtle: str = "#252B3D"
    border_strong: str = "#323A52"
    text_primary: str = "#F1F5F9"
    text_secondary: str = "#94A3B8"
    text_muted: str = "#64748B"
    accent: str = "#8B5CF6"
    accent_hover: str = "#7C3AED"
    accent_text: str = "#C4B5FD"
    accent_soft: str = "rgba(139, 92, 246, 0.16)"
    accent_border: str = "rgba(139, 92, 246, 0.40)"
    status_neutral: str = "#64748B"
    status_ok: str = "#22C55E"
    status_warn: str = "#F59E0B"
    status_error: str = "#EF4444"


DARK_THEME = ThemePalette()


def build_stylesheet(palette: ThemePalette = DARK_THEME) -> str:
    """Return the Qt stylesheet implementing OpenTunnel's dark purple-accent theme."""
    return f"""
    QMainWindow, QWidget#MainContainer {{
        background-color: {palette.bg_app};
        color: {palette.text_primary};
        font-family: "Segoe UI", "Inter", sans-serif;
        font-size: 13px;
    }}

    QWidget {{
        color: {palette.text_primary};
        font-family: "Segoe UI", "Inter", sans-serif;
    }}

    QFrame#Sidebar {{
        background-color: {palette.bg_sidebar};
        border-right: 1px solid {palette.border_subtle};
    }}

    QLabel#SidebarBrandTitle {{
        color: {palette.text_primary};
        font-size: 16px;
        font-weight: 600;
        letter-spacing: 0.2px;
    }}

    QLabel#SidebarVersionBadge {{
        color: {palette.accent_text};
        background-color: {palette.accent_soft};
        border: 1px solid {palette.accent_border};
        border-radius: 9px;
        padding: 1px 7px;
        font-size: 10px;
        font-weight: 600;
    }}

    QFrame#SidebarDivider {{
        background-color: {palette.border_subtle};
        max-height: 1px;
        min-height: 1px;
    }}

    QLabel#SidebarSectionLabel {{
        color: {palette.text_muted};
        font-size: 10px;
        font-weight: 600;
        letter-spacing: 0.8px;
        padding-left: 10px;
        padding-top: 4px;
        padding-bottom: 4px;
    }}

    QPushButton#NavButton {{
        background-color: transparent;
        color: {palette.text_secondary};
        border: 1px solid transparent;
        border-radius: 8px;
        text-align: left;
        padding: 9px 12px;
        font-size: 13px;
        font-weight: 500;
    }}

    QPushButton#NavButton:hover {{
        background-color: {palette.bg_surface_elevated};
        color: {palette.text_primary};
    }}

    QPushButton#NavButton:checked {{
        background-color: {palette.accent_soft};
        color: {palette.text_primary};
        border: 1px solid {palette.accent_border};
        font-weight: 600;
    }}

    QPushButton#NavButton:focus {{
        outline: none;
        border: 1px solid {palette.border_strong};
    }}

    QPushButton#NavButton:checked:focus {{
        outline: none;
        border: 1px solid {palette.accent};
    }}

    QFrame#SidebarFooter {{
        background-color: {palette.bg_surface};
        border: 1px solid {palette.border_subtle};
        border-radius: 10px;
    }}

    QLabel#SidebarFooterTitle {{
        color: {palette.text_primary};
        font-size: 12px;
        font-weight: 600;
    }}

    QLabel#SidebarFooterSubtitle {{
        color: {palette.text_secondary};
        font-size: 11px;
    }}

    QStackedWidget#ContentArea {{
        background-color: {palette.bg_app};
    }}

    QWidget#SectionPage {{
        background-color: {palette.bg_app};
    }}

    QLabel#SectionTitle {{
        color: {palette.text_primary};
        font-size: 22px;
        font-weight: 600;
    }}

    QLabel#SectionSubtitle {{
        color: {palette.text_secondary};
        font-size: 13px;
    }}

    QFrame#SurfaceCard {{
        background-color: {palette.bg_surface};
        border: 1px solid {palette.border_subtle};
        border-radius: 12px;
    }}

    QLabel#CardTitle {{
        color: {palette.text_primary};
        font-size: 15px;
        font-weight: 600;
    }}

    QLabel#CardBody {{
        color: {palette.text_secondary};
        font-size: 13px;
        line-height: 1.5;
    }}

    QLabel#PhaseBadge {{
        color: {palette.accent_text};
        background-color: {palette.accent_soft};
        border: 1px solid {palette.accent_border};
        border-radius: 10px;
        padding: 3px 10px;
        font-size: 11px;
        font-weight: 600;
    }}

    QLabel#MetaKey {{
        color: {palette.text_muted};
        font-size: 12px;
        font-weight: 500;
    }}

    QLabel#MetaValue {{
        color: {palette.text_primary};
        font-size: 12px;
        font-weight: 500;
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}

    QScrollBar::handle:vertical {{
        background: {palette.border_strong};
        border-radius: 4px;
        min-height: 24px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: {palette.text_muted};
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """
