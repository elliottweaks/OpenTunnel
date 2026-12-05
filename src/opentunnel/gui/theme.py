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
    bg_input: str = "#10131C"
    border_subtle: str = "#252B3D"
    border_strong: str = "#36405C"
    text_primary: str = "#F1F5F9"
    text_secondary: str = "#94A3B8"
    text_muted: str = "#64748B"
    accent: str = "#8B5CF6"
    accent_hover: str = "#7C3AED"
    accent_text: str = "#C4B5FD"
    accent_soft: str = "rgba(139, 92, 246, 0.16)"
    accent_border: str = "rgba(139, 92, 246, 0.42)"
    status_neutral: str = "#64748B"
    status_ok: str = "#22C55E"
    status_warn: str = "#F59E0B"
    status_error: str = "#EF4444"
    danger_soft: str = "rgba(239, 68, 68, 0.14)"
    danger_border: str = "rgba(239, 68, 68, 0.40)"
    danger_text: str = "#FCA5A5"
    warn_soft: str = "rgba(245, 158, 11, 0.14)"


DARK_THEME = ThemePalette()


def build_stylesheet(palette: ThemePalette = DARK_THEME) -> str:
    """Return the Qt stylesheet implementing OpenTunnel's dark purple-accent theme."""
    return f"""
    QMainWindow, QDialog, QWidget#MainContainer {{
        background-color: {palette.bg_app};
        color: {palette.text_primary};
        font-family: "Segoe UI", "Inter", sans-serif;
        font-size: 13px;
    }}

    QWidget {{
        color: {palette.text_primary};
        font-family: "Segoe UI", "Inter", sans-serif;
    }}

    QScrollArea#PageScroll {{
        background-color: {palette.bg_app};
        border: none;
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

    QStackedWidget#ContentArea, QWidget#SectionPage {{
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

    QFrame#SurfaceCard, QFrame#StatusCard, QFrame#ServerCard {{
        background-color: {palette.bg_surface};
        border: 1px solid {palette.border_subtle};
        border-radius: 12px;
    }}

    QFrame#EventRow {{
        background-color: {palette.bg_input};
        border: 1px solid {palette.border_subtle};
        border-radius: 8px;
    }}

    QLabel#StatusCardTitle {{
        color: {palette.text_secondary};
        font-size: 12px;
        font-weight: 500;
    }}

    QLabel#StatusCardValue {{
        color: {palette.text_primary};
        font-size: 20px;
        font-weight: 600;
    }}

    QLabel#StatusCardSubtitle {{
        color: {palette.text_muted};
        font-size: 11px;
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

    QLabel#CardMeta {{
        color: {palette.text_muted};
        font-size: 12px;
    }}

    QLabel#MonospaceMuted {{
        color: {palette.text_secondary};
        font-family: "Cascadia Mono", "Consolas", monospace;
        font-size: 12px;
    }}

    QLabel#PhaseBadge {{
        color: {palette.accent_text};
        background-color: {palette.accent_soft};
        border: 1px solid {palette.accent_border};
        border-radius: 9px;
        padding: 2px 9px;
        font-size: 11px;
        font-weight: 600;
    }}

    QLabel#NeutralBadge {{
        color: {palette.text_secondary};
        background-color: {palette.bg_surface_elevated};
        border: 1px solid {palette.border_subtle};
        border-radius: 9px;
        padding: 2px 9px;
        font-size: 11px;
        font-weight: 600;
    }}

    QLabel#SeverityBadge_DEBUG {{
        color: {palette.text_muted};
        background-color: {palette.bg_surface_elevated};
        border-radius: 6px;
        padding: 2px 6px;
        font-size: 10px;
        font-weight: 600;
    }}

    QLabel#SeverityBadge_INFO {{
        color: {palette.accent_text};
        background-color: {palette.accent_soft};
        border-radius: 6px;
        padding: 2px 6px;
        font-size: 10px;
        font-weight: 600;
    }}

    QLabel#SeverityBadge_WARNING {{
        color: {palette.status_warn};
        background-color: {palette.warn_soft};
        border-radius: 6px;
        padding: 2px 6px;
        font-size: 10px;
        font-weight: 600;
    }}

    QLabel#SeverityBadge_ERROR {{
        color: {palette.danger_text};
        background-color: {palette.danger_soft};
        border-radius: 6px;
        padding: 2px 6px;
        font-size: 10px;
        font-weight: 600;
    }}

    QLabel#StatusTextOk {{
        color: {palette.status_ok};
        font-size: 12px;
        font-weight: 600;
    }}

    QLabel#StatusTextMuted {{
        color: {palette.text_secondary};
        font-size: 12px;
        font-weight: 500;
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

    QLabel#ErrorBanner {{
        color: {palette.danger_text};
        background-color: {palette.danger_soft};
        border: 1px solid {palette.danger_border};
        border-radius: 8px;
        padding: 10px 14px;
        font-size: 12px;
        font-weight: 500;
    }}

    QLabel#InfoBanner {{
        color: {palette.accent_text};
        background-color: {palette.accent_soft};
        border: 1px solid {palette.accent_border};
        border-radius: 8px;
        padding: 10px 14px;
        font-size: 12px;
        font-weight: 500;
    }}

    /* Buttons */
    QPushButton#PrimaryButton {{
        background-color: {palette.accent};
        color: #FFFFFF;
        border: 1px solid {palette.accent};
        border-radius: 8px;
        padding: 7px 16px;
        font-size: 12px;
        font-weight: 600;
    }}

    QPushButton#PrimaryButton:hover {{
        background-color: {palette.accent_hover};
        border-color: {palette.accent_hover};
    }}

    QPushButton#PrimaryButton:disabled {{
        background-color: {palette.bg_surface_elevated};
        color: {palette.text_muted};
        border-color: {palette.border_subtle};
    }}

    QPushButton#SecondaryButton {{
        background-color: {palette.bg_surface_elevated};
        color: {palette.text_primary};
        border: 1px solid {palette.border_subtle};
        border-radius: 8px;
        padding: 7px 14px;
        font-size: 12px;
        font-weight: 500;
    }}

    QPushButton#SecondaryButton:hover {{
        border-color: {palette.border_strong};
        background-color: #242A3C;
    }}

    QPushButton#SecondaryButton:disabled {{
        background-color: {palette.bg_input};
        color: {palette.text_muted};
        border-color: {palette.border_subtle};
    }}

    QPushButton#DangerButton {{
        background-color: {palette.danger_soft};
        color: {palette.danger_text};
        border: 1px solid {palette.danger_border};
        border-radius: 8px;
        padding: 7px 14px;
        font-size: 12px;
        font-weight: 600;
    }}

    QPushButton#DangerButton:hover {{
        background-color: rgba(239, 68, 68, 0.24);
    }}

    QPushButton#DangerButton:disabled {{
        background-color: {palette.bg_input};
        color: {palette.text_muted};
        border-color: {palette.border_subtle};
    }}

    QPushButton#LinkButton {{
        background: transparent;
        color: {palette.accent_text};
        border: none;
        padding: 4px 6px;
        font-size: 12px;
        font-weight: 600;
    }}

    QPushButton#LinkButton:hover {{
        color: {palette.text_primary};
    }}

    /* Form Controls */
    QLineEdit, QPlainTextEdit, QSpinBox, QComboBox {{
        background-color: {palette.bg_input};
        color: {palette.text_primary};
        border: 1px solid {palette.border_subtle};
        border-radius: 8px;
        padding: 7px 10px;
        selection-background-color: {palette.accent};
    }}

    QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
        border-color: {palette.accent};
    }}

    QLineEdit:read-only {{
        color: {palette.text_secondary};
        background-color: {palette.bg_surface_elevated};
    }}

    QComboBox::drop-down {{
        border: none;
        width: 22px;
    }}

    QComboBox QAbstractItemView {{
        background-color: {palette.bg_surface};
        color: {palette.text_primary};
        border: 1px solid {palette.border_strong};
        selection-background-color: {palette.accent_soft};
        selection-color: {palette.text_primary};
    }}

    QCheckBox {{
        spacing: 8px;
        color: {palette.text_primary};
    }}

    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1px solid {palette.border_strong};
        background-color: {palette.bg_input};
    }}

    QCheckBox::indicator:checked {{
        background-color: {palette.accent};
        border-color: {palette.accent};
    }}

    /* Tables */
    QTableWidget {{
        background-color: {palette.bg_surface};
        alternate-background-color: {palette.bg_input};
        border: 1px solid {palette.border_subtle};
        border-radius: 10px;
        gridline-color: {palette.border_subtle};
        selection-background-color: {palette.accent_soft};
        selection-color: {palette.text_primary};
    }}

    QTableWidget::item {{
        padding: 6px 10px;
    }}

    QHeaderView::section {{
        background-color: {palette.bg_sidebar};
        color: {palette.text_secondary};
        border: none;
        border-bottom: 1px solid {palette.border_subtle};
        padding: 8px 10px;
        font-size: 12px;
        font-weight: 600;
        text-align: left;
    }}

    QToolTip {{
        background-color: {palette.bg_surface_elevated};
        color: {palette.text_primary};
        border: 1px solid {palette.border_strong};
        border-radius: 6px;
        padding: 6px 10px;
        font-size: 12px;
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
