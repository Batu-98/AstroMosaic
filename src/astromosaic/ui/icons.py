"""Crisp, theme-tinted vector icons rendered with QPainter (no external asset files or QtSvg)."""

from __future__ import annotations

from math import cos, pi, sin

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from astromosaic.ui.appearance import theme_tokens


def _pen(color: QColor, width: float = 1.5) -> QPen:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _draw_icon(painter: QPainter, name: str, color: QColor) -> None:
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(_pen(color, 1.5))
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if name == "panels":
        painter.drawRoundedRect(QRectF(2.5, 2.5, 4.5, 4.5), 1, 1)
        painter.drawRoundedRect(QRectF(9.0, 2.5, 4.5, 4.5), 1, 1)
        painter.drawRoundedRect(QRectF(2.5, 9.0, 4.5, 4.5), 1, 1)
        painter.drawRoundedRect(QRectF(9.0, 9.0, 4.5, 4.5), 1, 1)
    elif name == "preview":
        painter.drawRoundedRect(QRectF(2.0, 3.0, 12.0, 10.0), 1.5, 1.5)
        path = QPainterPath()
        path.moveTo(3.5, 11.2)
        path.lineTo(6.5, 8.0)
        path.lineTo(9.0, 10.2)
        path.lineTo(11.0, 8.6)
        path.lineTo(13.0, 11.2)
        painter.drawPath(path)
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(10.8, 5.7), 1.1, 1.1)
    elif name == "add":
        painter.drawLine(QPointF(8.0, 3.0), QPointF(8.0, 13.0))
        painter.drawLine(QPointF(3.0, 8.0), QPointF(13.0, 8.0))
    elif name == "open":
        path = QPainterPath()
        path.moveTo(2.0, 4.5)
        path.lineTo(6.2, 4.5)
        path.lineTo(7.6, 6.0)
        path.lineTo(14.0, 6.0)
        path.lineTo(14.0, 12.5)
        path.lineTo(2.0, 12.5)
        path.closeSubpath()
        painter.drawPath(path)
    elif name == "align":
        # 4-point star + small companion star
        star = QPainterPath()
        cx, cy = 7.5, 8.0
        for index in range(8):
            angle = index * pi / 4
            radius = 4.6 if index % 2 == 0 else 1.5
            pt = QPointF(cx + radius * cos(angle), cy + radius * sin(angle))
            if index == 0:
                star.moveTo(pt)
            else:
                star.lineTo(pt)
        star.closeSubpath()
        painter.drawPath(star)
        painter.drawLine(QPointF(12.5, 2.5), QPointF(12.5, 5.5))
        painter.drawLine(QPointF(11.0, 4.0), QPointF(14.0, 4.0))
    elif name == "export":
        painter.drawLine(QPointF(8.0, 10.5), QPointF(8.0, 2.5))
        painter.drawLine(QPointF(5.0, 5.5), QPointF(8.0, 2.5))
        painter.drawLine(QPointF(11.0, 5.5), QPointF(8.0, 2.5))
        path = QPainterPath()
        path.moveTo(3.0, 9.5)
        path.lineTo(3.0, 13.0)
        path.lineTo(13.0, 13.0)
        path.lineTo(13.0, 9.5)
        painter.drawPath(path)
    elif name == "settings":
        painter.drawLine(QPointF(2.5, 4.5), QPointF(13.5, 4.5))
        painter.drawLine(QPointF(2.5, 8.0), QPointF(13.5, 8.0))
        painter.drawLine(QPointF(2.5, 11.5), QPointF(13.5, 11.5))
        painter.setBrush(color)
        painter.drawEllipse(QPointF(5.5, 4.5), 1.5, 1.5)
        painter.drawEllipse(QPointF(10.5, 8.0), 1.5, 1.5)
        painter.drawEllipse(QPointF(6.5, 11.5), 1.5, 1.5)
    elif name == "crop":
        painter.drawLine(QPointF(5.0, 2.5), QPointF(5.0, 11.0))
        painter.drawLine(QPointF(5.0, 11.0), QPointF(13.5, 11.0))
        painter.drawLine(QPointF(2.5, 5.0), QPointF(11.0, 5.0))
        painter.drawLine(QPointF(11.0, 5.0), QPointF(11.0, 13.5))
    elif name == "overlays":
        # Stacked layers diamond
        top = QPainterPath()
        top.moveTo(8.0, 2.5)
        top.lineTo(13.5, 5.5)
        top.lineTo(8.0, 8.5)
        top.lineTo(2.5, 5.5)
        top.closeSubpath()
        painter.drawPath(top)
        mid = QPainterPath()
        mid.moveTo(2.5, 8.2)
        mid.lineTo(8.0, 11.2)
        mid.lineTo(13.5, 8.2)
        painter.drawPath(mid)
        bot = QPainterPath()
        bot.moveTo(2.5, 10.8)
        bot.lineTo(8.0, 13.8)
        bot.lineTo(13.5, 10.8)
        painter.drawPath(bot)
    elif name == "fit":
        # Four corner expand brackets
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            x0, y0 = 8.0 + dx * 5.2, 8.0 + dy * 5.2
            painter.drawLine(QPointF(x0, y0), QPointF(x0 - dx * 2.6, y0))
            painter.drawLine(QPointF(x0, y0), QPointF(x0, y0 - dy * 2.6))
    elif name == "mask":
        # Horizon wave splitting sky/ground inside a circle
        painter.drawEllipse(QRectF(2.5, 2.5, 11.0, 11.0))
        wave = QPainterPath()
        wave.moveTo(3.2, 9.2)
        wave.cubicTo(5.8, 7.2, 10.2, 11.0, 12.8, 8.6)
        painter.drawPath(wave)
    elif name == "points":
        painter.drawEllipse(QPointF(5.0, 5.5), 2.2, 2.2)
        painter.drawEllipse(QPointF(11.0, 10.5), 2.2, 2.2)
        painter.drawLine(QPointF(6.7, 6.9), QPointF(9.3, 9.1))
    elif name == "inspector":
        painter.drawRoundedRect(QRectF(2.2, 2.8, 11.6, 10.4), 1.5, 1.5)
        painter.drawLine(QPointF(9.5, 2.8), QPointF(9.5, 13.2))
    elif name == "terminal":
        painter.drawRoundedRect(QRectF(2.0, 3.0, 12.0, 10.0), 1.5, 1.5)
        painter.drawLine(QPointF(4.6, 6.4), QPointF(7.0, 8.2))
        painter.drawLine(QPointF(7.0, 8.2), QPointF(4.6, 10.0))
        painter.drawLine(QPointF(8.6, 10.2), QPointF(11.4, 10.2))
    elif name == "reset":
        rect = QRectF(3.0, 3.0, 10.0, 10.0)
        painter.drawArc(rect, 45 * 16, 270 * 16)
        painter.drawLine(QPointF(11.6, 4.4), QPointF(12.2, 2.4))
        painter.drawLine(QPointF(11.6, 4.4), QPointF(9.5, 4.8))
    elif name == "back":
        painter.drawLine(QPointF(12.5, 8.0), QPointF(3.5, 8.0))
        painter.drawLine(QPointF(7.0, 4.5), QPointF(3.5, 8.0))
        painter.drawLine(QPointF(7.0, 11.5), QPointF(3.5, 8.0))
    elif name == "refresh":
        rect = QRectF(3.0, 3.0, 10.0, 10.0)
        painter.drawArc(rect, 30 * 16, 290 * 16)
        painter.drawLine(QPointF(12.3, 5.5), QPointF(12.8, 3.0))
        painter.drawLine(QPointF(12.3, 5.5), QPointF(10.0, 5.2))
    elif name == "brand":
        # Stylized star-grid emblem
        painter.setPen(_pen(QColor(theme_tokens().accent), 1.6))
        painter.drawRoundedRect(QRectF(2.2, 2.2, 11.6, 11.6), 3.0, 3.0)
        painter.drawLine(QPointF(8.0, 4.5), QPointF(8.0, 11.5))
        painter.drawLine(QPointF(4.5, 8.0), QPointF(11.5, 8.0))
        painter.setBrush(QColor(theme_tokens().accent))
        painter.drawEllipse(QPointF(8.0, 8.0), 1.5, 1.5)


def ui_icon(name: str, *, color: str | None = None, size: int = 16) -> QIcon:
    """Create a DPI-crisp vector QIcon for the current desktop theme."""
    tokens = theme_tokens()
    tint = QColor(color if color is not None else tokens.text)
    disabled_tint = QColor(tokens.text_disabled)
    icon = QIcon()
    for mode, shade in (
        (QIcon.Mode.Normal, tint),
        (QIcon.Mode.Active, tint),
        (QIcon.Mode.Disabled, disabled_tint),
    ):
        for scale in (1, 2):
            px = size * scale
            pixmap = QPixmap(px, px)
            pixmap.fill(Qt.GlobalColor.transparent)
            pixmap.setDevicePixelRatio(scale)
            painter = QPainter(pixmap)
            try:
                painter.scale(size / 16.0, size / 16.0)
                _draw_icon(painter, name, shade)
            finally:
                painter.end()
            icon.addPixmap(pixmap, mode)
    return icon
