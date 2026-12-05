"""Reusable status indicator dot and metric/status card widgets."""

from __future__ import annotations

from typing import Literal

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from opentunnel.gui.theme import DARK_THEME

StatusTone = Literal["neutral", "ok", "warn", "error", "accent"]

_TONE_COLOURS: dict[StatusTone, str] = {
    "neutral": DARK_THEME.status_neutral,
    "ok": DARK_THEME.status_ok,
    "warn": DARK_THEME.status_warn,
    "error": DARK_THEME.status_error,
    "accent": DARK_THEME.accent,
}


class StatusIndicatorDot(QWidget):
    """Small circular indicator dot coloured by semantic status tone."""

    def __init__(self, tone: StatusTone = "neutral", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tone: StatusTone = tone
        self._colour = QColor(_TONE_COLOURS[tone])
        self.setFixedSize(10, 10)

    @property
    def tone(self) -> StatusTone:
        """Return current semantic status tone."""
        return self._tone

    def set_tone(self, tone: StatusTone) -> None:
        """Update the dot's semantic colour and repaint."""
        self._tone = tone
        self._colour = QColor(_TONE_COLOURS[tone])
        self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._colour)
        painter.drawEllipse(1, 1, 8, 8)
        painter.end()


class StatusCard(QFrame):
    """Minimalist dark surface card presenting a live status or metric value."""

    def __init__(
        self,
        title: str,
        value: str,
        subtitle: str = "",
        *,
        tone: StatusTone = "neutral",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("StatusCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)

        self._dot = StatusIndicatorDot(tone, self)
        self._title_label = QLabel(title, self)
        self._title_label.setObjectName("StatusCardTitle")

        header.addWidget(self._dot)
        header.addWidget(self._title_label)
        header.addStretch()

        self._value_label = QLabel(value, self)
        self._value_label.setObjectName("StatusCardValue")
        self._value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self._subtitle_label = QLabel(subtitle, self)
        self._subtitle_label.setObjectName("StatusCardSubtitle")
        self._subtitle_label.setWordWrap(True)

        layout.addLayout(header)
        layout.addWidget(self._value_label)
        layout.addWidget(self._subtitle_label)

    @property
    def value_text(self) -> str:
        """Return currently displayed primary value."""
        return self._value_label.text()

    @property
    def subtitle_text(self) -> str:
        """Return currently displayed subtitle."""
        return self._subtitle_label.text()

    def update_status(
        self,
        value: str,
        subtitle: str | None = None,
        *,
        tone: StatusTone | None = None,
    ) -> None:
        """Update displayed status value, optional subtitle, and indicator tone."""
        self._value_label.setText(value)
        if subtitle is not None:
            self._subtitle_label.setText(subtitle)
        if tone is not None:
            self._dot.set_tone(tone)
