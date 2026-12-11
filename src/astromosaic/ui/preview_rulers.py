"""Rulers beside the sky preview; dragging out of one creates a guide (R4c)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from astromosaic.pipeline.rulers import degree_step, degree_ticks, pixel_step, pixel_ticks
from astromosaic.ui.appearance import theme_tokens

if TYPE_CHECKING:
    from astromosaic.ui.sky_viewport import SkyViewport

RULER_SIZE = 34
_PIXEL_SPACING = 70  # screen pixels between labelled pixel ticks, at least
_DEGREE_SPACING = 60


class RulerBar(QWidget):
    """A ruler along the top (x) or left (y) edge of the preview canvas."""

    def __init__(self, view: SkyViewport, axis: Literal["x", "y"]) -> None:
        super().__init__()
        self._view = view
        self.axis = axis
        self.setAccessibleName(
            "Horizontal ruler; drag down to add a horizontal guide" if axis == "x"
            else "Vertical ruler; drag right to add a vertical guide"
        )
        self.setToolTip("Drag into the preview to add a guide. Drag a guide back here to remove it.")
        if axis == "x":
            self.setFixedHeight(RULER_SIZE)
        else:
            self.setFixedWidth(RULER_SIZE + 12)
        self.setCursor(
            Qt.CursorShape.SplitVCursor if axis == "x" else Qt.CursorShape.SplitHCursor
        )

    def _canvas_offset(self) -> QPoint:
        """The canvas origin in this widget's coordinates."""
        canvas = self._view.canvas
        return self.mapFromGlobal(canvas.mapToGlobal(QPoint(0, 0)))

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = theme_tokens()
        painter = QPainter(self)
        try:
            painter.fillRect(self.rect(), QColor(tokens.ruler_bg))
            self._paint_ticks(painter)
        finally:
            painter.end()

    def _paint_ticks(self, painter: QPainter) -> None:
        view = self._view
        frame = view.frame
        if frame is None:
            return
        image = view.image_rect()
        size = frame.output_size[0] if self.axis == "x" else frame.output_size[1]
        start = image.x() if self.axis == "x" else image.y()
        length = image.width() if self.axis == "x" else image.height()
        if size <= 0 or length <= 0:
            return
        scale = length / size  # screen pixels per output pixel
        offset = self._canvas_offset()
        shift = offset.x() if self.axis == "x" else offset.y()
        extent = self.width() if self.axis == "x" else self.height()

        def screen(coordinate: float) -> float:
            return shift + start + (coordinate + 0.5) * scale

        low = (-shift - start) / scale - 0.5
        high = (extent - shift - start) / scale - 0.5
        tokens = theme_tokens()
        small = QFont(self.font())
        small.setPointSizeF(max(6.5, small.pointSizeF() - 1.5))
        painter.setFont(small)
        painter.setPen(QPen(QColor(tokens.ruler_pixel), 1))
        step = pixel_step(_PIXEL_SPACING / scale)
        for tick in pixel_ticks(low, high, step / 5):
            position = screen(tick)
            major = abs(tick / step - round(tick / step)) < 1e-6
            self._line(painter, position, 7 if major else 3, from_end=True)
            if major:
                self._label(painter, position, f"{tick:g}", bottom=True)
        profile = view.ruler_profile(self.axis)
        if profile is None:
            return
        coords, angles, degrees_per_pixel = profile
        painter.setPen(QPen(QColor(tokens.ruler_degree), 1))
        bold = QFont(small)
        bold.setBold(True)
        painter.setFont(bold)
        for coordinate, value in degree_ticks(
            coords, angles, degree_step(_DEGREE_SPACING * degrees_per_pixel / scale)
        ):
            position = screen(coordinate)
            if 0 <= position <= extent:
                self._line(painter, position, 9, from_end=False)
                self._label(painter, position, f"{value:+g}°" if value else "0°", bottom=False)

    def _line(self, painter: QPainter, position: float, length: int, *, from_end: bool) -> None:
        if self.axis == "x":
            y0 = self.height() - length if from_end else 0
            painter.drawLine(QPointF(position, y0), QPointF(position, y0 + length))
        else:
            x0 = self.width() - length if from_end else 0
            painter.drawLine(QPointF(x0, position), QPointF(x0 + length, position))

    def _label(self, painter: QPainter, position: float, text: str, *, bottom: bool) -> None:
        """Pixel labels (bottom) sit in the lower half, degree labels in the upper half."""
        metrics = painter.fontMetrics()
        height = metrics.height()
        if self.axis == "x":
            top = self.height() - height - 1.0 if bottom else 0.0
            rect = QRectF(position + 2, top, metrics.horizontalAdvance(text) + 2, height)
            align = Qt.AlignmentFlag.AlignLeft
        else:
            # Degrees above their tick on the left, pixels below theirs on the right.
            top = position + 1 if bottom else position - height - 1
            rect = QRectF(1, top, self.width() - 3, height)
            align = Qt.AlignmentFlag.AlignRight if bottom else Qt.AlignmentFlag.AlignLeft
        painter.drawText(rect, align | Qt.AlignmentFlag.AlignVCenter, text)

    # Dragging out of the ruler creates a guide across the other axis.
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._view.frame is not None:
            self._view.begin_ruler_guide("horizontal" if self.axis == "x" else "vertical")
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._view.move_guide_to(event.globalPosition())
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._view.finish_guide(event.globalPosition())
            event.accept()
            return
        super().mouseReleaseEvent(event)
