"""Minimalist vector icons drawn with QPainter for consistent GUI iconography."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from opentunnel.gui.theme import DARK_THEME


def create_app_icon(size: int = 32) -> QIcon:
    """Create the geometric OpenTunnel emblem icon."""
    scale = 2
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # Rounded dark purple-accent badge background
    bg_rect = QRectF(1.5, 1.5, size - 3.0, size - 3.0)
    painter.setBrush(QColor(DARK_THEME.accent))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(bg_rect, 7.5, 7.5)

    # Concentric tunnel rings inside the badge
    pen = QPen(QColor("#FFFFFF"))
    pen.setWidthF(2.0)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    outer = QRectF(size * 0.24, size * 0.24, size * 0.52, size * 0.52)
    painter.drawEllipse(outer)

    inner_dot = QRectF(size * 0.42, size * 0.42, size * 0.16, size * 0.16)
    painter.setBrush(QColor("#FFFFFF"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(inner_dot)

    painter.end()
    return QIcon(pixmap)


def _render_nav_pixmap(section_key: str, colour: str, size: int = 16) -> QPixmap:
    """Render a crisp 16px geometric navigation icon in the specified colour."""
    scale = 2
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    pen = QPen(QColor(colour))
    pen.setWidthF(1.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if section_key == "dashboard":
        painter.drawRoundedRect(QRectF(2.0, 2.0, 5.0, 5.0), 1.2, 1.2)
        painter.drawRoundedRect(QRectF(9.0, 2.0, 5.0, 5.0), 1.2, 1.2)
        painter.drawRoundedRect(QRectF(2.0, 9.0, 5.0, 5.0), 1.2, 1.2)
        painter.drawRoundedRect(QRectF(9.0, 9.0, 5.0, 5.0), 1.2, 1.2)
    elif section_key == "servers":
        painter.drawRoundedRect(QRectF(2.0, 2.5, 12.0, 4.5), 1.2, 1.2)
        painter.drawRoundedRect(QRectF(2.0, 9.0, 12.0, 4.5), 1.2, 1.2)
        painter.drawPoint(QPointF(4.8, 4.75))
        painter.drawPoint(QPointF(4.8, 11.25))
    elif section_key == "connections":
        painter.drawEllipse(QRectF(2.0, 6.0, 3.5, 3.5))
        painter.drawEllipse(QRectF(10.5, 2.5, 3.5, 3.5))
        painter.drawEllipse(QRectF(10.5, 10.0, 3.5, 3.5))
        painter.drawLine(QPointF(5.5, 7.2), QPointF(10.5, 4.6))
        painter.drawLine(QPointF(5.5, 8.4), QPointF(10.5, 11.3))
    elif section_key == "security":
        path = QPainterPath()
        path.moveTo(8.0, 1.8)
        path.lineTo(13.2, 4.0)
        path.lineTo(13.2, 8.0)
        path.quadTo(13.2, 12.2, 8.0, 14.2)
        path.quadTo(2.8, 12.2, 2.8, 8.0)
        path.lineTo(2.8, 4.0)
        path.closeSubpath()
        painter.drawPath(path)
    elif section_key == "logs":
        painter.drawRoundedRect(QRectF(2.2, 2.0, 11.6, 12.0), 1.5, 1.5)
        painter.drawLine(QPointF(4.8, 5.5), QPointF(11.2, 5.5))
        painter.drawLine(QPointF(4.8, 8.2), QPointF(11.2, 8.2))
        painter.drawLine(QPointF(4.8, 10.9), QPointF(8.8, 10.9))
    elif section_key == "settings":
        painter.drawEllipse(QRectF(5.5, 5.5, 5.0, 5.0))
        painter.drawEllipse(QRectF(2.2, 2.2, 11.6, 11.6))
    else:  # about
        painter.drawEllipse(QRectF(2.0, 2.0, 12.0, 12.0))
        painter.drawLine(QPointF(8.0, 7.2), QPointF(8.0, 11.2))
        painter.drawPoint(QPointF(8.0, 4.8))

    painter.end()
    return pixmap


def create_nav_icon(section_key: str) -> QIcon:
    """Create a stateful QIcon for a sidebar navigation item."""
    icon = QIcon()
    icon.addPixmap(
        _render_nav_pixmap(section_key, DARK_THEME.text_secondary),
        QIcon.Mode.Normal,
        QIcon.State.Off,
    )
    icon.addPixmap(
        _render_nav_pixmap(section_key, DARK_THEME.accent_text),
        QIcon.Mode.Normal,
        QIcon.State.On,
    )
    icon.addPixmap(
        _render_nav_pixmap(section_key, DARK_THEME.text_primary),
        QIcon.Mode.Active,
        QIcon.State.Off,
    )
    return icon
