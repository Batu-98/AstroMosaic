"""Shared reusable studio UI primitives: toggles, collapsible cards, stepper, histogram, and pickers."""

from __future__ import annotations

from dataclasses import dataclass
from math import cos, pi, sin
from pathlib import Path
from typing import Literal

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRectF, QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QHideEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from astromosaic.display import DisplayFrame, luma_histogram_bins
from astromosaic.geometry import SkyProjection
from astromosaic.ui.appearance import theme_tokens

StepState = Literal["pending", "active", "done"]


def repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def add_path_row(
    parent: QWidget,
    form: QFormLayout,
    label: str,
    path: Path | None,
    file_filter: str | None = None,
) -> QLineEdit:
    field = QLineEdit(str(path or ""))
    field.setAccessibleName(label)
    browse = QPushButton("Browse…")
    browse.setAccessibleName(f"Browse for {label.lower()}")

    def choose() -> None:
        if file_filter is None:
            selected = QFileDialog.getExistingDirectory(parent, label, field.text())
        else:
            selected, _ = QFileDialog.getOpenFileName(
                parent, label, field.text(), f"{file_filter};;All files (*)"
            )
        if selected:
            field.setText(selected)

    browse.clicked.connect(choose)
    row = QHBoxLayout()
    row.addWidget(field, 1)
    row.addWidget(browse)
    form.addRow(label, row)
    return field


NEUTRAL_SHADOWS_TOOLTIP = (
    "Fade the color of areas far darker than the sky to gray, where it is mostly noise. "
    "Photo exports use this setting; scientific exports do not."
)


class ToggleSwitch(QCheckBox):
    """Modern pill toggle switch that preserves the full QCheckBox API and keyboard access."""

    _TRACK_W = 32
    _TRACK_H = 18

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        metrics = self.fontMetrics()
        label_w = metrics.horizontalAdvance(self.text()) + (8 if self.text() else 0)
        return QSize(self._TRACK_W + label_w + 4, max(self._TRACK_H + 4, metrics.height() + 4))

    def hitButton(self, pos: QPoint) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        tokens = theme_tokens()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            h = self.height()
            ty = (h - self._TRACK_H) / 2.0
            track = QRectF(1.0, ty, self._TRACK_W, self._TRACK_H)
            radius = self._TRACK_H / 2.0

            checked = self.isChecked()
            enabled = self.isEnabled()
            if not enabled:
                fill = QColor(tokens.bg)
                border = QColor(tokens.text_disabled)
                knob = QColor(tokens.text_disabled)
            elif checked:
                fill = QColor(tokens.accent)
                border = QColor(tokens.accent)
                knob = QColor(tokens.accent_text)
            else:
                fill = QColor(tokens.base)
                border = QColor(tokens.border_strong if self.underMouse() else tokens.border)
                knob = QColor(tokens.text_muted)

            pen = QPen(border, 1.2)
            if not enabled:
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(fill)
            painter.drawRoundedRect(track, radius, radius)

            if self.hasFocus():
                focus_pen = QPen(QColor(tokens.link), 1.5)
                painter.setPen(focus_pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(
                    track.adjusted(-1.0, -1.0, 1.0, 1.0), radius + 1, radius + 1
                )

            margin = 3.0
            diameter = self._TRACK_H - 2 * margin
            kx = track.right() - margin - diameter if checked else track.left() + margin
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(knob)
            painter.drawEllipse(QRectF(kx, track.top() + margin, diameter, diameter))

            if self.text():
                painter.setPen(QColor(tokens.text if enabled else tokens.text_disabled))
                text_rect = QRectF(
                    track.right() + 8.0, 0.0, max(0.0, self.width() - track.right() - 8.0), h
                )
                painter.drawText(
                    text_rect,
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    self.text(),
                )
        finally:
            painter.end()


class ThemeSwitch(QAbstractButton):
    """Compact Dark / Light theme pill switch with moon and sun glyphs for the top header bar."""

    _W = 50
    _H = 26

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("themeSwitch")
        self.setCheckable(True)
        self.setChecked(True)  # True = Dark, False = Light
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Dark theme")
        self._sync_tooltip()
        self.toggled.connect(lambda _checked: self._sync_tooltip())

    def _sync_tooltip(self) -> None:
        self.setToolTip("Switch to Light theme" if self.isChecked() else "Switch to Dark theme")

    def sizeHint(self) -> QSize:
        return QSize(self._W, self._H)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        tokens = theme_tokens()
        dark = self.isChecked()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            track = QRectF(1.0, 1.0, self._W - 2.0, self._H - 2.0)
            radius = track.height() / 2.0

            border = QColor(tokens.accent if self.underMouse() else tokens.border_strong)
            painter.setPen(QPen(border, 1.15))
            painter.setBrush(QColor(tokens.base))
            painter.drawRoundedRect(track, radius, radius)

            if self.hasFocus():
                painter.setPen(QPen(QColor(tokens.link), 1.5))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(
                    track.adjusted(-0.5, -0.5, 0.5, 0.5), radius + 0.5, radius + 0.5
                )

            # Sliding circular thumb under the active icon (left = Dark moon, right = Light sun)
            margin = 3.0
            diameter = track.height() - 2 * margin
            knob_x = track.left() + margin if dark else track.right() - margin - diameter
            knob_rect = QRectF(knob_x, track.top() + margin, diameter, diameter)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.accent))
            painter.drawEllipse(knob_rect)

            # Moon icon (left slot)
            moon_cx = track.left() + margin + diameter / 2.0
            moon_cy = track.center().y()
            moon_color = QColor(tokens.accent_text if dark else tokens.text_muted)
            moon_path = QPainterPath()
            moon_path.addEllipse(QPointF(moon_cx, moon_cy), 4.8, 4.8)
            cut = QPainterPath()
            cut.addEllipse(QPointF(moon_cx + 2.3, moon_cy - 1.4), 4.0, 4.0)
            painter.setBrush(moon_color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPath(moon_path.subtracted(cut))

            # Sun icon (right slot)
            sun_cx = track.right() - margin - diameter / 2.0
            sun_cy = track.center().y()
            sun_color = QColor(tokens.accent_text if not dark else tokens.text_muted)
            painter.setBrush(sun_color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(sun_cx, sun_cy), 2.7, 2.7)
            painter.setPen(QPen(sun_color, 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for idx in range(8):
                angle = idx * pi / 4.0
                painter.drawLine(
                    QPointF(sun_cx + cos(angle) * 4.1, sun_cy + sin(angle) * 4.1),
                    QPointF(sun_cx + cos(angle) * 5.6, sun_cy + sin(angle) * 5.6),
                )
        finally:
            painter.end()


class _ProjectionTile(QToolButton):
    """Single mini schematic projection card painted with characteristic grid curvature."""

    def __init__(self, choice: ProjectionChoice, parent: QWidget) -> None:
        super().__init__(parent)
        self.code = choice.code
        self._label = choice.label
        self._suggested = False
        self.setText(choice.name)
        self.setToolTip(f"{choice.label}\n{choice.description}")
        self.setAccessibleName(f"{choice.label} projection")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(50, 60)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_suggested(self, suggested: bool) -> None:
        self._suggested = suggested
        note = ", suggested" if suggested else ""
        self.setAccessibleName(f"{self._label} projection{note}")
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(56, 60)

    def minimumSizeHint(self) -> QSize:
        return QSize(50, 60)

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        tokens = theme_tokens()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
            checked = self.isChecked()
            hovered = self.underMouse()
            if checked:
                bg = QColor(tokens.highlight)
                border = QColor(tokens.accent)
                ink = QColor(tokens.accent)
                text_color = QColor(tokens.highlighted_text)
            elif hovered:
                bg = QColor(tokens.elevated_hover)
                border = QColor(tokens.border_strong)
                ink = QColor(tokens.text)
                text_color = QColor(tokens.text)
            else:
                bg = QColor(tokens.base)
                border = QColor(tokens.border)
                ink = QColor(tokens.text_muted)
                text_color = QColor(tokens.text_muted)

            painter.setPen(QPen(border, 1.3 if checked else 1.0))
            painter.setBrush(bg)
            painter.drawRoundedRect(rect, 5.0, 5.0)

            # Draw schematic wireframe in the upper 26 px
            gx = rect.center().x()
            gy = rect.top() + 15.0
            gw, gh = 26.0, 16.0
            box = QRectF(gx - gw / 2, gy - gh / 2, gw, gh)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ink, 1.15))

            if self.code == "TAN":
                painter.drawRect(box)
                painter.drawLine(
                    QPointF(box.center().x(), box.top()), QPointF(box.center().x(), box.bottom())
                )
                painter.drawLine(
                    QPointF(box.left(), box.center().y()), QPointF(box.right(), box.center().y())
                )
            elif self.code in ("ZEA", "STG"):
                painter.drawEllipse(box.adjusted(3.0, 0.0, -3.0, 0.0))
                inner = 5.5 if self.code == "ZEA" else 7.2
                painter.drawEllipse(QPointF(gx, gy), inner * 0.65, inner * 0.65)
                painter.drawLine(QPointF(gx - 8, gy), QPointF(gx + 8, gy))
                painter.drawLine(QPointF(gx, gy - 8), QPointF(gx, gy + 8))
            elif self.code == "CAR":
                painter.drawRect(box)
                for frac in (0.33, 0.67):
                    painter.drawLine(
                        QPointF(box.left() + gw * frac, box.top()),
                        QPointF(box.left() + gw * frac, box.bottom()),
                    )
                painter.drawLine(QPointF(box.left(), gy), QPointF(box.right(), gy))
            elif self.code in ("CEA", "MER"):
                painter.drawRect(box)
                painter.drawLine(QPointF(gx, box.top()), QPointF(gx, box.bottom()))
                offset = 2.6 if self.code == "CEA" else 5.2
                painter.drawLine(
                    QPointF(box.left(), gy - offset), QPointF(box.right(), gy - offset)
                )
                painter.drawLine(
                    QPointF(box.left(), gy + offset), QPointF(box.right(), gy + offset)
                )
            else:  # PANINI: straight verticals + curved horizontal bow
                painter.drawLine(
                    QPointF(box.left(), box.top() + 2), QPointF(box.left(), box.bottom() - 2)
                )
                painter.drawLine(
                    QPointF(box.right(), box.top() + 2), QPointF(box.right(), box.bottom() - 2)
                )
                painter.drawLine(QPointF(gx, box.top()), QPointF(gx, box.bottom()))
                top_arc = QPainterPath()
                top_arc.moveTo(box.left(), box.top() + 2)
                top_arc.quadTo(gx, box.top() - 2.5, box.right(), box.top() + 2)
                bot_arc = QPainterPath()
                bot_arc.moveTo(box.left(), box.bottom() - 2)
                bot_arc.quadTo(gx, box.bottom() + 2.5, box.right(), box.bottom() - 2)
                painter.drawPath(top_arc)
                painter.drawPath(bot_arc)

            # Short code caption at bottom
            small = painter.font()
            if small.pointSizeF() > 0:
                small.setPointSizeF(max(7.0, small.pointSizeF() * 0.85))
            small.setBold(checked)
            painter.setFont(small)
            painter.setPen(text_color)
            painter.drawText(
                QRectF(rect.left() + 1, rect.bottom() - 30, rect.width() - 2, 15),
                Qt.AlignmentFlag.AlignCenter,
                self.text(),
            )
            if self.text().upper() != self.code:
                small.setBold(False)
                painter.setFont(small)
                painter.setPen(QColor(tokens.text_muted) if not checked else text_color)
                painter.drawText(
                    QRectF(rect.left() + 1, rect.bottom() - 17, rect.width() - 2, 15),
                    Qt.AlignmentFlag.AlignCenter,
                    self.code,
                )
            if self._suggested:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(tokens.accent))
                painter.drawEllipse(QPointF(rect.right() - 6, rect.top() + 6), 2.6, 2.6)
        finally:
            painter.end()


@dataclass(frozen=True)
class ProjectionChoice:
    code: SkyProjection
    name: str  # in plain words, for the card
    description: str

    @property
    def label(self) -> str:
        """The name with the code that files and the command line use."""
        return self.name if self.name.upper() == self.code else f"{self.name} ({self.code})"


SKY_PROJECTION_CHOICES: tuple[ProjectionChoice, ...] = (
    ProjectionChoice(
        "TAN", "Natural",
        "Gnomonic, like a normal lens: straight lines stay straight. For narrow and medium "
        "fields; the edges of a wide one are stretched.",
    ),
    ProjectionChoice(
        "ZEA", "Dome",
        "Zenithal equal area: a round view of a wide sky, also overhead. Every part of the sky "
        "keeps its area.",
    ),
    ProjectionChoice(
        "STG", "Fisheye",
        "Stereographic: a round view that keeps the shapes of constellations and draws the "
        "edge larger.",
    ),
    ProjectionChoice(
        "CAR", "Flat map",
        "Equirectangular: a level map up to 360°, with the same height for every degree.",
    ),
    ProjectionChoice(
        "CEA", "Equal area",
        "Cylindrical equal area: a level map up to 360° that keeps areas and flattens the sky "
        "high above the horizon.",
    ),
    ProjectionChoice(
        "MER", "Panorama",
        "Mercator: a level horizon up to 360° with natural shapes. The sky high above the "
        "horizon is drawn larger.",
    ),
    ProjectionChoice(
        "PANINI", "Panini",
        "General Panini: a wide scene with upright verticals, not for 360°. Exports have no "
        "FITS sky coordinates.",
    ),
)


def projection_choice(code: SkyProjection) -> ProjectionChoice:
    return next(choice for choice in SKY_PROJECTION_CHOICES if choice.code == code)


class ProjectionCardPicker(QWidget):
    """Compact visual selector grid for sky projections."""

    projection_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        self._tiles: dict[SkyProjection, _ProjectionTile] = {}
        for index, choice in enumerate(SKY_PROJECTION_CHOICES):
            tile = _ProjectionTile(choice, self)
            tile.clicked.connect(lambda _checked=False, c=choice.code: self._picked(c))
            self._tiles[choice.code] = tile
            grid.addWidget(tile, index // 4, index % 4)
        self.set_projection("TAN")

    def _picked(self, code: SkyProjection) -> None:
        self.set_projection(code)
        self.projection_selected.emit(code)

    @property
    def projection(self) -> SkyProjection:
        return next(code for code, tile in self._tiles.items() if tile.isChecked())

    def focus_projection(self) -> None:
        self._tiles[self.projection].setFocus()

    def set_suggested(self, code: SkyProjection | None) -> None:
        """Mark the card of the projection that suits the panorama."""
        for key, tile in self._tiles.items():
            tile.set_suggested(key == code)

    def set_projection(self, code: SkyProjection) -> None:
        for key, tile in self._tiles.items():
            tile.setChecked(key == code)


class StretchHistogram(QWidget):
    """Live 64-bin luminance histogram for the active preview frame with a midtones marker."""

    midtones_dragged = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(56)
        self.setMaximumHeight(68)
        self.setAccessibleName("Preview luminance histogram")
        self.setToolTip(
            "Luminance distribution of the current preview. Drag horizontally to adjust stretch."
        )
        self._bins: np.ndarray = np.zeros(64, dtype=np.float32)
        self._has_data = False
        self._midtones = 25
        self._dragging = False
        self.setCursor(Qt.CursorShape.SizeHorCursor)

    def set_frame(self, frame: DisplayFrame | None) -> None:
        bins = None if frame is None else luma_histogram_bins(frame.rgba)
        if bins is None:
            self._bins = np.zeros(64, dtype=np.float32)
            self._has_data = False
        else:
            self._bins = bins
            self._has_data = True
        self.update()

    def set_midtones(self, value: int) -> None:
        self._midtones = max(1, min(99, int(value)))
        self.update()

    def _value_at(self, x: float) -> int:
        rect = self.rect().adjusted(4, 0, -4, 0)
        frac = (x - rect.left()) / max(1.0, float(rect.width()))
        return max(1, min(99, round(frac * 98) + 1))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._dragging = True
            self.midtones_dragged.emit(self._value_at(event.position().x()))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging and event.buttons() & Qt.MouseButton.LeftButton:
            self.midtones_dragged.emit(self._value_at(event.position().x()))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        del event
        self._dragging = False

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        tokens = theme_tokens()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            painter.setPen(QPen(QColor(tokens.border), 1.0))
            painter.setBrush(QColor(tokens.base))
            painter.drawRoundedRect(rect, 5.0, 5.0)

            inner = rect.adjusted(4.0, 5.0, -4.0, -4.0)
            if not self._has_data:
                painter.setPen(QColor(tokens.text_muted))
                painter.drawText(inner, Qt.AlignmentFlag.AlignCenter, "No preview data")
                return

            n = len(self._bins)
            path = QPainterPath()
            path.moveTo(inner.left(), inner.bottom())
            for i, height in enumerate(self._bins):
                x = inner.left() + inner.width() * (i / max(1, n - 1))
                y = inner.bottom() - inner.height() * float(height)
                path.lineTo(x, y)
            path.lineTo(inner.right(), inner.bottom())
            path.closeSubpath()

            accent = QColor(tokens.accent)
            grad = QLinearGradient(inner.topLeft(), inner.bottomLeft())
            top_c = QColor(accent)
            top_c.setAlpha(130)
            bot_c = QColor(accent)
            bot_c.setAlpha(20)
            grad.setColorAt(0.0, top_c)
            grad.setColorAt(1.0, bot_c)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawPath(path)

            # Crisp top stroke
            stroke = QPainterPath()
            for i, height in enumerate(self._bins):
                x = inner.left() + inner.width() * (i / max(1, n - 1))
                y = inner.bottom() - inner.height() * float(height)
                if i == 0:
                    stroke.moveTo(x, y)
                else:
                    stroke.lineTo(x, y)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(accent, 1.3))
            painter.drawPath(stroke)

            # Midtones marker line
            mx = inner.left() + inner.width() * ((self._midtones - 1) / 98.0)
            marker_color = QColor(tokens.warning if self.isEnabled() else tokens.text_disabled)
            painter.setPen(QPen(marker_color, 1.4, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(mx, inner.top()), QPointF(mx, inner.bottom()))
        finally:
            painter.end()


class CollapsibleSection(QFrame):
    """Card-styled collapsible section with optional QSettings persistence and summary badge."""

    def __init__(
        self,
        title: str,
        *,
        settings_key: str | None = None,
        preferences: QSettings | None = None,
        default_expanded: bool = True,
        tooltip: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("collapsibleCard")
        self._key = settings_key
        self._preferences = preferences

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 5, 6, 6)
        layout.setSpacing(4)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)
        self._header = header

        self.toggle = QToolButton(self)
        self.toggle.setObjectName("collapsibleToggle")
        self.toggle.setText(title.replace("&", "&&"))
        self.toggle.setCheckable(True)
        self.toggle.setAutoRaise(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.toggle.setAccessibleName(f"{title} section")
        if tooltip:
            self.toggle.setToolTip(tooltip)
        header.addWidget(self.toggle, 1)

        self.summary_badge = QLabel(self)
        self.summary_badge.setProperty("badge", True)
        self.summary_badge.setVisible(False)
        self.summary_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.summary_badge)

        layout.addLayout(header)

        self.body = QWidget(self)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(6, 4, 2, 2)
        self.body_layout.setSpacing(6)
        layout.addWidget(self.body)

        expanded = (
            bool(preferences.value(self._key, default_expanded, type=bool))
            if preferences is not None and self._key is not None
            else default_expanded
        )
        self.toggle.setChecked(expanded)
        self._apply_expanded(expanded)
        self.toggle.toggled.connect(self._toggled)

    def add_header_widget(self, widget: QWidget, *, leading: bool = False) -> None:
        """Insert a widget into the section header at the start or before the summary badge."""
        index = 0 if leading else self._header.indexOf(self.summary_badge)
        self._header.insertWidget(index, widget)

    def set_summary(self, text: str) -> None:
        """Show a short status summary in the section header (especially helpful when collapsed)."""
        self.summary_badge.setText(text)
        self.summary_badge.setVisible(bool(text))

    def set_expanded(self, expanded: bool) -> None:
        self.toggle.setChecked(expanded)

    def is_expanded(self) -> bool:
        return self.toggle.isChecked()

    def _apply_expanded(self, expanded: bool) -> None:
        self.toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.body.setVisible(expanded)

    def _toggled(self, expanded: bool) -> None:
        self._apply_expanded(expanded)
        if self._preferences is not None and self._key is not None:
            self._preferences.setValue(self._key, expanded)


class WorkflowStepper(QWidget):
    """Compact 3-step wayfinding strip placed cleanly in the top workspace header bar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAccessibleName("Workflow steps")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._steps: list[QLabel] = []
        titles = (
            (
                "1. Add Panels",
                "Import linear FITS, TIFF or XISF panels, or camera RAW files, to build your mosaic.",
            ),
            ("2. Align", "Match stars (and ground in Sky + Ground mode) to register panels."),
            ("3. Preview & Export", "Inspect projection, tone, crop, and export the final mosaic."),
        )
        for index, (label, tip) in enumerate(titles):
            if index > 0:
                arrow = QLabel("›", self)
                arrow.setProperty("muted", True)
                arrow.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                layout.addWidget(arrow)
            pill = QLabel(label, self)
            pill.setProperty("stepState", "pending")
            pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            pill.setToolTip(tip)
            layout.addWidget(pill)
            self._steps.append(pill)

        self.next_hint = QLabel(self)
        self.next_hint.setProperty("muted", True)
        self.next_hint.setVisible(False)
        layout.addWidget(self.next_hint)

    def set_states(
        self,
        states: tuple[StepState, StepState, StepState],
        hint: str,
        *,
        panel_count: int = 0,
    ) -> None:
        labels = (
            f"1. Panels ({panel_count})" if panel_count else "1. Add Panels",
            "2. Align",
            "3. Preview & Export",
        )
        for pill, text, state in zip(self._steps, labels, states, strict=True):
            prefix = "✓ " if state == "done" else ""
            pill.setText(f"{prefix}{text}")
            if pill.property("stepState") != state:
                pill.setProperty("stepState", state)
                repolish(pill)
        self.next_hint.setText(hint)
        self.setToolTip(hint)


class EmptyProjectCard(QFrame):
    """Friendly onboarding card shown when a new project has no panels yet."""

    add_requested = Signal()
    open_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("card", True)
        self.setAccessibleName("Get started guide")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(6)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(3)

        title = QLabel("Build an Astronomical Mosaic", self)
        title.setProperty("heroTitle", True)
        text_col.addWidget(title)

        subtitle = QLabel(
            "Drag and drop FITS, TIFF, XISF or camera RAW panels anywhere into this window, "
            "or choose an option to begin.",
            self,
        )
        subtitle.setProperty("muted", True)
        subtitle.setWordWrap(True)
        text_col.addWidget(subtitle)
        header_row.addLayout(text_col, 1)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)

        self.add_cta = QPushButton("Add Panels…", self)
        self.add_cta.setProperty("primary", True)
        self.add_cta.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.add_cta.setToolTip(
            "Choose linear FITS, TIFF, XISF or camera RAW images to add to this project."
        )
        self.add_cta.clicked.connect(self.add_requested)
        actions.addWidget(self.add_cta)

        self.open_cta = QPushButton("Open Project…", self)
        self.open_cta.setProperty("subtle", True)
        self.open_cta.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.open_cta.setToolTip("Open an existing .astromosaic project file.")
        self.open_cta.clicked.connect(self.open_requested)
        actions.addWidget(self.open_cta)

        header_row.addLayout(actions)
        layout.addLayout(header_row)

        steps = QLabel(
            "Step 1: Add panels   ·   Step 2: Align stars & ground   ·   "
            "Step 3: Adjust projection & export",
            self,
        )
        steps.setProperty("muted", True)
        steps.setWordWrap(True)
        layout.addWidget(steps)


class SidebarSummary(QWidget):
    """Compact inline project status badge shown in the top workspace header bar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.mode_badge = QLabel("Simple", self)
        self.mode_badge.setProperty("badge", True)
        layout.addWidget(self.mode_badge)

        self.panels_label = QLabel("No panels", self)
        self.panels_label.setProperty("muted", True)
        layout.addWidget(self.panels_label)

        self.align_label = QLabel("", self)
        self.align_label.setProperty("badge", True)
        self.align_label.setVisible(False)
        layout.addWidget(self.align_label)

    def update_summary(
        self,
        *,
        mode: str,
        panel_count: int,
        align_status: str,
        align_state: Literal["neutral", "active", "done"] = "neutral",
    ) -> None:
        self.mode_badge.setText(mode)
        if panel_count == 0:
            self.panels_label.setText("No panels")
        elif panel_count == 1:
            self.panels_label.setText("1 panel")
        else:
            self.panels_label.setText(f"{panel_count} panels")
        self.align_label.setText(align_status)
        self.align_label.setVisible(bool(align_status))
        if align_state == "neutral":
            self.align_label.setProperty("badge", True)
            self.align_label.setProperty("badgeState", None)
        else:
            self.align_label.setProperty("badge", False)
            self.align_label.setProperty("badgeState", align_state)
        repolish(self.align_label)


class OrbitIndicator(QWidget):
    """Compact orbiting-planet activity marker shown at the left of the status bar."""

    _SIZE = 26
    _TICK_MS = 33
    _PERIOD_MS = 1600.0
    _RX = 10.0
    _RY = 5.0
    _TILT_DEG = -20.0
    _STAR_RADIUS = 5.0
    _PLANET_RADIUS = 2.6
    _TRAIL_STEPS = 4

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(self._SIZE, self._SIZE)
        self.setAccessibleName("Job activity")
        self.setToolTip("Idle")
        self._active = False
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self._TICK_MS)
        self._timer.timeout.connect(self._advance)

    def is_active(self) -> bool:
        return self._active

    def set_active(self, active: bool) -> None:
        if active == self._active:
            return
        self._active = active
        self.setToolTip("Working…" if active else "Idle")
        if active and self.isVisible():
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def is_animating(self) -> bool:
        return self._timer.isActive()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._active and not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._timer.stop()

    def _advance(self) -> None:
        self._phase = (self._phase + self._TICK_MS / self._PERIOD_MS) % 1.0
        self.update()

    def _orbit_point(self, phase: float, cx: float, cy: float) -> tuple[QPointF, float]:
        angle = 2.0 * pi * phase
        ex = self._RX * cos(angle)
        ey = self._RY * sin(angle)
        tilt = self._TILT_DEG * pi / 180.0
        ct, st = cos(tilt), sin(tilt)
        return QPointF(cx + ex * ct - ey * st, cy + ex * st + ey * ct), sin(angle)

    def _draw_planet_layer(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        accent: QColor,
        *,
        near: bool,
    ) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        for step in range(self._TRAIL_STEPS, 0, -1):
            trail_phase = (self._phase - step * 0.045) % 1.0
            pos, depth_sin = self._orbit_point(trail_phase, cx, cy)
            if (depth_sin >= 0.0) != near:
                continue
            depth = (depth_sin + 1.0) * 0.5
            radius = self._PLANET_RADIUS * (0.72 + 0.28 * depth) * (1.0 - step * 0.14)
            color = QColor(accent)
            color.setAlphaF((0.45 + 0.55 * depth) * (1.0 - step / (self._TRAIL_STEPS + 1)) * 0.65)
            painter.setBrush(color)
            painter.drawEllipse(pos, radius, radius)

        pos, depth_sin = self._orbit_point(self._phase, cx, cy)
        if (depth_sin >= 0.0) == near:
            depth = (depth_sin + 1.0) * 0.5
            radius = self._PLANET_RADIUS * (0.72 + 0.28 * depth)
            color = QColor(accent)
            color.setAlphaF(0.45 + 0.55 * depth)
            painter.setBrush(color)
            painter.drawEllipse(pos, radius, radius)

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if not self._active:
                dot = QColor(255, 255, 255)
                dot.setAlphaF(0.55)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(dot)
                painter.drawEllipse(QPointF(cx, cy), 2.0, 2.0)
                return

            white = QColor(255, 255, 255)
            ring = QColor(255, 255, 255)
            ring.setAlphaF(0.35)

            painter.save()
            painter.translate(cx, cy)
            painter.rotate(self._TILT_DEG)
            painter.setPen(QPen(ring, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(-self._RX, -self._RY, 2.0 * self._RX, 2.0 * self._RY))
            painter.restore()

            self._draw_planet_layer(painter, cx, cy, white, near=False)

            pulse = 1.0 + 0.12 * sin(2.0 * pi * self._phase)
            outer = self._STAR_RADIUS * pulse
            inner = outer * 0.32
            star = QPainterPath()
            for idx in range(8):
                angle = idx * pi / 4.0
                radius = outer if idx % 2 == 0 else inner
                pt = QPointF(cx + cos(angle) * radius, cy + sin(angle) * radius)
                if idx == 0:
                    star.moveTo(pt)
                else:
                    star.lineTo(pt)
            star.closeSubpath()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(white)
            painter.drawPath(star)

            self._draw_planet_layer(painter, cx, cy, white, near=True)
        finally:
            painter.end()
