"""Desktop editors for R6b: manual control points (inline studio or dialog) and lens groups."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QShortcut,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from astromosaic.alignment.control_points import MAX_POINTS, ControlLayer, ControlPoint
from astromosaic.display import DEFAULT_MIDTONES, DisplayFrame, stretch_rgba
from astromosaic.ui.appearance import theme_tokens
from astromosaic.ui.draft_history import add_draft_history_controls
from astromosaic.ui.edit_history import EditHistory
from astromosaic.ui.icons import ui_icon

_MAX_ZOOM = 8.0
_PENDING = QColor("#f6a143")
_PAIRED = QColor("#40b7e7")


class PointCanvas(QWidget):
    """A panel thumbnail that reports clicks in zero-based source pixels; wheel zooms."""

    picked = Signal(float, float)

    def __init__(self, frame: DisplayFrame, name: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setMinimumSize(360, 260)
        self.setAccessibleName(f"Control points in {name}")
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.source_size = frame.output_size
        height, width = frame.rgba.shape[:2]
        rgba = stretch_rgba(frame, DEFAULT_MIDTONES / 100)
        self._image = QImage(
            rgba.tobytes(), width, height, 4 * width, QImage.Format.Format_RGBA8888
        ).copy()
        self.zoom = 1.0
        self._center = QPointF(self.source_size[0] / 2, self.source_size[1] / 2)
        self.points: list[tuple[float, float]] = []
        self.pending: tuple[float, float] | None = None
        self._pan: QPointF | None = None

    def _scale(self) -> float:
        width, height = self.source_size
        return min(self.width() / width, self.height() / height) * self.zoom

    def to_widget(self, x: float, y: float) -> QPointF:
        scale = self._scale()
        return QPointF(
            self.width() / 2 + (x + 0.5 - self._center.x()) * scale,
            self.height() / 2 + (y + 0.5 - self._center.y()) * scale,
        )

    def to_source(self, position: QPointF) -> tuple[float, float]:
        scale = self._scale()
        return (
            self._center.x() + (position.x() - self.width() / 2) / scale - 0.5,
            self._center.y() + (position.y() - self.height() / 2) / scale - 0.5,
        )

    def image_rect(self) -> QRectF:
        top_left = self.to_widget(-0.5, -0.5)
        width, height = self.source_size
        scale = self._scale()
        return QRectF(top_left.x(), top_left.y(), width * scale, height * scale)

    def set_zoom(self, zoom: float, anchor: QPointF | None = None) -> None:
        zoom = max(1.0, min(_MAX_ZOOM, zoom))
        if anchor is not None:
            x, y = self.to_source(anchor)
        self.zoom = zoom
        if anchor is not None:
            # Keep the source point under the cursor in place.
            scale = self._scale()
            self._center = QPointF(
                x + 0.5 - (anchor.x() - self.width() / 2) / scale,
                y + 0.5 - (anchor.y() - self.height() / 2) / scale,
            )
        if zoom == 1.0:
            self._center = QPointF(self.source_size[0] / 2, self.source_size[1] / 2)
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        steps = event.angleDelta().y() / 120
        self.set_zoom(self.zoom * 1.25**steps, event.position())

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            self._pan = event.position()
            return
        if event.button() == Qt.MouseButton.LeftButton and self.image_rect().contains(
            event.position()
        ):
            x, y = self.to_source(event.position())
            self.picked.emit(x, y)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._pan is not None:
            delta = (event.position() - self._pan) / self._scale()
            self._center -= delta
            self._pan = event.position()
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._pan = None

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.fillRect(self.rect(), QColor(theme_tokens().canvas_bg))
            painter.drawImage(self.image_rect(), self._image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            marks = [(point, _PAIRED, str(n)) for n, point in enumerate(self.points, start=1)]
            if self.pending is not None:
                marks.append((self.pending, _PENDING, "?"))
            for (x, y), color, label in marks:
                center = self.to_widget(x, y)
                for pen_color, width in ((Qt.GlobalColor.black, 3), (color, 1.5)):
                    painter.setPen(QPen(pen_color, width))
                    painter.drawEllipse(center, 9, 9)
                painter.drawText(center + QPointF(11, -11), label)
        finally:
            painter.end()


class ControlPointsView(QWidget):
    """Inline full-canvas Control Points studio (also embeddable inside ControlPointsDialog)."""

    applied = Signal()
    cancelled = Signal()
    pair_change_requested = Signal(int, str)  # (other_panel_index, layer)

    def __init__(
        self,
        names: tuple[str, str],
        layer: ControlLayer,
        frames: tuple[DisplayFrame, DisplayFrame],
        points: Sequence[ControlPoint],
        *,
        inline: bool = True,
        all_names: Sequence[str] = (),
        first_index: int = 0,
        second_index: int = 1,
        ground_available: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.layer = layer
        self.first_index = first_index
        self.second_index = second_index
        self.history: EditHistory[tuple[ControlPoint, ...]] = EditHistory(tuple(points))
        self.points: tuple[ControlPoint, ...] = tuple(points)
        self.left = PointCanvas(frames[0], names[0], self)
        self.right = PointCanvas(frames[1], names[1], self)
        self.left.picked.connect(lambda x, y: self._pick(0, x, y))
        self.right.picked.connect(lambda x, y: self._pick(1, x, y))
        self._pending: tuple[int, float, float] | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0 if inline else 14, 0 if inline else 12, 0 if inline else 14, 0 if inline else 12)
        layout.setSpacing(8)

        self.other_box: QComboBox | None = None
        self.layer_box: QComboBox | None = None
        if inline:
            header = QFrame(self)
            header.setObjectName("inlineEditorHeader")
            h_row = QHBoxLayout(header)
            h_row.setContentsMargins(10, 6, 10, 6)
            h_row.setSpacing(8)
            back = QPushButton("Back", header)
            back.setIcon(ui_icon("back"))
            back.setProperty("subtle", True)
            back.setToolTip("Discard unsaved point edits and return to Panels (Esc).")
            back.clicked.connect(self.cancelled)
            h_row.addWidget(back)

            title = QLabel(f"Control Points · {names[0]}", header)
            title.setProperty("sectionTitle", True)
            h_row.addWidget(title)
            h_row.addStretch(1)

            if all_names:
                with_label = QLabel("Compare with", header)
                with_label.setProperty("fieldLabel", True)
                self.other_box = QComboBox(header)
                self.other_box.setAccessibleName("Second panel")
                self.other_box.setToolTip("Switch the comparison panel without leaving this editor.")
                with QSignalBlocker(self.other_box):
                    for idx, pname in enumerate(all_names):
                        if idx != first_index:
                            self.other_box.addItem(f"{idx + 1}: {pname}", idx)
                    pos = self.other_box.findData(second_index)
                    if pos >= 0:
                        self.other_box.setCurrentIndex(pos)
                self.other_box.currentIndexChanged.connect(self._pair_selector_changed)
                h_row.addWidget(with_label)
                h_row.addWidget(self.other_box)

                layer_label = QLabel("Layer", header)
                layer_label.setProperty("fieldLabel", True)
                self.layer_box = QComboBox(header)
                self.layer_box.setAccessibleName("Control point layer")
                self.layer_box.setToolTip("Choose whether to match stars (Sky) or terrain features (Ground).")
                with QSignalBlocker(self.layer_box):
                    self.layer_box.addItem("Sky (stars)", "sky")
                    if ground_available:
                        self.layer_box.addItem("Ground (features)", "ground")
                    lpos = self.layer_box.findData(layer)
                    if lpos >= 0:
                        self.layer_box.setCurrentIndex(lpos)
                self.layer_box.currentIndexChanged.connect(self._pair_selector_changed)
                h_row.addWidget(layer_label)
                h_row.addWidget(self.layer_box)

            layout.addWidget(header)

        target = "the same star" if layer == "sky" else "the same ground feature"
        needed = "two or three" if layer == "sky" else "three or more"
        self.hint = QLabel(
            f"Click {target} in the left and then the right panel. Add {needed} pairs spread "
            "across the overlap, then run Align. Wheel zooms; right-drag pans."
        )
        self.hint.setProperty("muted", True)
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        canvases = QHBoxLayout()
        canvases.setSpacing(10)
        for canvas, name in ((self.left, names[0]), (self.right, names[1])):
            column = QVBoxLayout()
            column.setSpacing(4)
            heading = QLabel(name)
            heading.setProperty("sectionTitle", True)
            column.addWidget(heading)
            column.addWidget(canvas, 1)
            canvases.addLayout(column, 1)
        layout.addLayout(canvases, 1)

        self.list = QListWidget()
        self.list.setAccessibleName("Control point pairs")
        self.list.setMaximumHeight(116)
        layout.addWidget(self.list)

        controls = QHBoxLayout()
        controls.setSpacing(6)
        self.remove_button = QPushButton("Remove Pair")
        self.remove_button.setProperty("subtle", True)
        self.remove_button.setAutoDefault(False)
        self.remove_button.clicked.connect(self._remove)
        controls.addWidget(self.remove_button)
        self.clear_button = QPushButton("Clear All")
        self.clear_button.setProperty("subtle", True)
        self.clear_button.setAutoDefault(False)
        self.clear_button.clicked.connect(self._clear)
        controls.addWidget(self.clear_button)
        self.undo_action, self.redo_action = add_draft_history_controls(
            controls, self, self._undo, self._redo
        )
        controls.addStretch()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert ok_button is not None
        self.apply_button = ok_button
        ok_button.setText("Save Points" if inline else "OK")
        ok_button.setProperty("primary", True)
        buttons.accepted.connect(self.applied)
        buttons.rejected.connect(self.cancelled)
        controls.addWidget(buttons)
        layout.addLayout(controls)

        if inline:
            esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
            esc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            esc.activated.connect(self.cancelled)

        self._show()

    def reset_pair_selectors(self) -> None:
        """Restore the header pair and layer selectors to the currently loaded pair."""
        if self.other_box is not None:
            with QSignalBlocker(self.other_box):
                pos = self.other_box.findData(self.second_index)
                if pos >= 0:
                    self.other_box.setCurrentIndex(pos)
        if self.layer_box is not None:
            with QSignalBlocker(self.layer_box):
                lpos = self.layer_box.findData(self.layer)
                if lpos >= 0:
                    self.layer_box.setCurrentIndex(lpos)

    def _pair_selector_changed(self) -> None:
        if self.other_box is None or self.layer_box is None:
            return
        other = int(self.other_box.currentData())
        layer = str(self.layer_box.currentData())
        if other != self.second_index or layer != self.layer:
            self.pair_change_requested.emit(other, layer)

    def _pick(self, side: int, x: float, y: float) -> None:
        if len(self.points) >= MAX_POINTS:
            self.hint.setText(f"A pair of panels keeps at most {MAX_POINTS} points.")
            self._pending = None
            self._show()
            return
        if self._pending is None or self._pending[0] == side:
            self._pending = (side, x, y)
        else:
            first = self._pending
            left = (first[1], first[2]) if first[0] == 0 else (x, y)
            right = (x, y) if first[0] == 0 else (first[1], first[2])
            self._pending = None
            self._commit((*self.points, (*left, *right)), "Add Point Pair")
            return
        self._show()

    def _commit(self, points: tuple[ControlPoint, ...], label: str) -> None:
        self.history.commit(points, label)
        self.points = self.history.value
        self._show()

    def _remove(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.points):
            self._commit(self.points[:row] + self.points[row + 1 :], "Remove Point Pair")

    def _clear(self) -> None:
        self._pending = None
        self._commit((), "Clear Point Pairs")

    def _undo(self) -> None:
        self._pending = None
        if self.history.undo() is not None:
            self.points = self.history.value
        self._show()

    def _redo(self) -> None:
        self._pending = None
        if self.history.redo() is not None:
            self.points = self.history.value
        self._show()

    def _show(self) -> None:
        self.left.points = [(p[0], p[1]) for p in self.points]
        self.right.points = [(p[2], p[3]) for p in self.points]
        pending = self._pending
        self.left.pending = (pending[1], pending[2]) if pending and pending[0] == 0 else None
        self.right.pending = (pending[1], pending[2]) if pending and pending[0] == 1 else None
        self.list.clear()
        for number, (lx, ly, rx, ry) in enumerate(self.points, start=1):
            self.list.addItem(f"{number}: ({lx:.0f}, {ly:.0f}) ↔ ({rx:.0f}, {ry:.0f})")
        self.remove_button.setEnabled(bool(self.points))
        self.clear_button.setEnabled(bool(self.points))
        self.undo_action.setEnabled(self.history.undo_label is not None)
        self.redo_action.setEnabled(self.history.redo_label is not None)
        self.left.update()
        self.right.update()


class ControlPointsDialog(QDialog):
    """Standalone modal wrapper around ControlPointsView."""

    def __init__(
        self,
        names: tuple[str, str],
        layer: ControlLayer,
        frames: tuple[DisplayFrame, DisplayFrame],
        points: Sequence[ControlPoint],
        parent: QWidget,
    ) -> None:
        super().__init__(parent)
        kind = "sky" if layer == "sky" else "ground"
        self.setWindowTitle(f"Control points ({kind}) — {names[0]} and {names[1]}")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        work = parent.screen().availableGeometry()
        self.resize(min(1600, round(work.width() * 0.9)), min(960, round(work.height() * 0.85)))
        self.view = ControlPointsView(names, layer, frames, points, inline=False, parent=self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)

        self.history = self.view.history
        self.left = self.view.left
        self.right = self.view.right
        self.hint = self.view.hint
        self.list = self.view.list
        self.remove_button = self.view.remove_button
        self.clear_button = self.view.clear_button
        self.undo_action = self.view.undo_action
        self.redo_action = self.view.redo_action
        self.view.applied.connect(self.accept)
        self.view.cancelled.connect(self.reject)

    @property
    def points(self) -> tuple[ControlPoint, ...]:
        return self.view.points

    @property
    def _pending(self) -> tuple[int, float, float] | None:
        return self.view._pending

    def _pick(self, side: int, x: float, y: float) -> None:
        self.view._pick(side, x, y)

    def _undo(self) -> None:
        self.view._undo()

    def _redo(self) -> None:
        self.view._redo()


class ControlPairChooser(QDialog):
    """Choose the second panel and the layer before the point editor opens."""

    def __init__(self, names: Sequence[str], current: int, ground: bool, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Control Points")
        layout = QFormLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setVerticalSpacing(8)
        layout.setHorizontalSpacing(10)
        header = QLabel(f"Panel {current + 1}: {names[current]}")
        header.setProperty("sectionTitle", True)
        layout.addRow(header)
        self.other = QComboBox()
        self.other.setAccessibleName("Second panel")
        for index, name in enumerate(names):
            if index != current:
                self.other.addItem(f"{index + 1}: {name}", index)
        neighbor = self.other.findData(current + 1 if current + 1 < len(names) else current - 1)
        self.other.setCurrentIndex(max(0, neighbor))
        layout.addRow("Second panel", self.other)
        self.layer = QComboBox()
        self.layer.setAccessibleName("Control point layer")
        self.layer.addItem("Sky (stars)", "sky")
        if ground:
            self.layer.addItem("Ground (features)", "ground")
        layout.addRow("Layer", self.layer)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_button is not None:
            ok_button.setProperty("primary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def choice(self) -> tuple[int, ControlLayer]:
        return int(self.other.currentData()), self.layer.currentData()


class LensGroupsDialog(QDialog):
    """Name the lens group of each panel; an empty name keeps automatic grouping."""

    def __init__(self, names: Sequence[str], groups: Sequence[str | None], parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Lens Groups")
        self.resize(560, 420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        hint = QLabel(
            "Panels with the same group name are linked as one lens. Leave the name empty to "
            "group the panel automatically by image size and focal length. Run Align afterwards."
        )
        hint.setProperty("muted", True)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.table = QTableWidget(len(names), 2)
        self.table.setAccessibleName("Lens groups")
        self.table.setHorizontalHeaderLabels(["Panel", "Lens group"])
        self.table.horizontalHeader().setStretchLastSection(True)
        for row, (name, group) in enumerate(zip(names, groups, strict=True)):
            item = QTableWidgetItem(f"{row + 1}: {name}")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 0, item)
            self.table.setItem(row, 1, QTableWidgetItem(group or ""))
        self.table.resizeColumnToContents(0)
        layout.addWidget(self.table, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_button is not None:
            ok_button.setProperty("primary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def groups(self) -> tuple[str | None, ...]:
        values = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 1)
            text = item.text().strip() if item is not None else ""
            values.append(text or None)
        return tuple(values)
