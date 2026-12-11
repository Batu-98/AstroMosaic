"""Edit a source-coordinate mask over a bounded panel preview (inline workspace or dialog)."""

from functools import partial
from typing import Literal

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from astromosaic.core.masks import FOREGROUND, SKY, SourceMask, paint_stroke, shift_boundary
from astromosaic.display import DEFAULT_MIDTONES, stretch_rgba
from astromosaic.ui.appearance import theme_tokens
from astromosaic.ui.draft_history import add_draft_history_controls
from astromosaic.ui.edit_history import EditHistory
from astromosaic.ui.icons import ui_icon
from astromosaic.ui.mosaic_job import MaskEditorFrame

_COLORS = np.array([(246, 161, 67, 78), (64, 183, 231, 110), (246, 161, 67, 78)], dtype=np.uint8)
_TOOLS = (None, SKY, FOREGROUND)


class _MaskCanvas(QWidget):
    edited = Signal()

    def __init__(self, frame: MaskEditorFrame, parent: QWidget) -> None:
        super().__init__(parent)
        self.setMinimumSize(360, 260)
        self.setAccessibleName("Panel sky mask overlay")
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.source_size = frame.image.output_size
        self.width_cells, self.height_cells = frame.image.size
        self._base = self._image(stretch_rgba(frame.image, DEFAULT_MIDTONES / 100).tobytes())
        self._uncovered = frame.image.rgba[..., 3] == 0
        self._initial_labels = (
            frame.saved.labels if frame.saved is not None
            else bytes(self.width_cells * self.height_cells)
        )
        self.history = EditHistory(self._initial_labels)
        self.grid = np.zeros((self.height_cells, self.width_cells), dtype=np.uint8)
        self.tool: int | None = None
        self.radius = 8
        self.show_overlay = True
        self._point: tuple[int, int] | None = None
        self._hover: QPointF | None = None
        self._restore_grid()

    def _image(self, rgba: bytes) -> QImage:
        return QImage(
            rgba,
            self.width_cells,
            self.height_cells,
            4 * self.width_cells,
            QImage.Format.Format_RGBA8888,
        ).copy()

    @property
    def painting(self) -> bool:
        return self._point is not None

    def reset_edits(self) -> None:
        if not self.painting and self.history.commit(self._initial_labels, "Reset Edits"):
            self._restore_grid()

    def use_proposal(self, mask: SourceMask) -> None:
        if not self.painting and self.history.commit(mask.labels, "Auto Sky Mask"):
            self._restore_grid()

    def grow(self, label: Literal["sky", "ground"]) -> None:
        """Move the sky/ground boundary one cell toward the other label."""
        if self.painting:
            return
        shifted = shift_boundary(SourceMask(self.source_size, self.grid.tobytes()), label)
        if self.history.commit(shifted.labels, "Grow Sky" if label == "sky" else "Grow Ground"):
            self._restore_grid()

    def undo(self) -> None:
        if not self.painting and self.history.undo() is not None:
            self._restore_grid()

    def redo(self) -> None:
        if not self.painting and self.history.redo() is not None:
            self._restore_grid()

    def _restore_grid(self) -> None:
        self.grid[:] = np.frombuffer(self.history.value, dtype=np.uint8).reshape(self.grid.shape)
        self._update_overlay()
        self.edited.emit()

    def _update_overlay(self) -> None:
        rgba = _COLORS[self.grid]
        rgba[self._uncovered, 3] = 0
        self._overlay = self._image(rgba.tobytes())
        self.update()

    def image_rect(self) -> QRectF:
        width, height = self.source_size
        scale = min(self.width() / width, self.height() / height)
        w, h = width * scale, height * scale
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.fillRect(self.rect(), QColor(theme_tokens().canvas_bg))
            rect = self.image_rect()
            painter.drawImage(rect, self._base)
            if self.show_overlay:
                painter.drawImage(rect, self._overlay)
            brush = self.brush_rect()
            if not brush.isEmpty():
                painter.setClipRect(rect)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                for color, width in ((Qt.GlobalColor.black, 3), (Qt.GlobalColor.white, 1)):
                    painter.setPen(QPen(color, width))
                    painter.drawEllipse(brush)
        finally:
            painter.end()

    def brush_rect(self) -> QRectF:
        rect = self.image_rect()
        if self.tool is None or self._hover is None or not rect.contains(self._hover):
            return QRectF()
        x, y = self._cell(self._hover)
        cell_width = rect.width() / self.width_cells
        cell_height = rect.height() / self.height_cells
        radius = self.radius + 0.5
        return QRectF(
            rect.x() + (x + 0.5 - radius) * cell_width,
            rect.y() + (y + 0.5 - radius) * cell_height,
            2 * radius * cell_width,
            2 * radius * cell_height,
        )

    def _cell(self, position: QPointF) -> tuple[int, int]:
        rect = self.image_rect()
        x = int((position.x() - rect.x()) * self.width_cells / rect.width())
        y = int((position.y() - rect.y()) * self.height_cells / rect.height())
        return (
            max(0, min(self.width_cells - 1, x)),
            max(0, min(self.height_cells - 1, y)),
        )

    def _paint_to(self, position: QPointF) -> None:
        end = self._cell(position)
        paint_stroke(self.grid, self._point or end, end, self.tool, self.radius)
        self._point = end
        self._update_overlay()

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.UngrabMouse and self.painting:
            self._point = None
            self._restore_grid()
        if event.type() in (QEvent.Type.Leave, QEvent.Type.Hide):
            self._hover = None
            self.update()
        return super().event(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._hover = event.position()
        if event.button() == Qt.MouseButton.LeftButton and self.image_rect().contains(
            event.position()
        ):
            self._paint_to(event.position())
            self.edited.emit()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._hover = event.position()
        if self._point is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._paint_to(event.position())
        else:
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._hover = event.position()
        if self._point is not None and event.button() == Qt.MouseButton.LeftButton:
            self._paint_to(event.position())
            self._point = None
            label = "Trace Horizon" if self.tool is None else "Paint Mask"
            self.history.commit(self.grid.tobytes(), label)
            self.edited.emit()


class MaskEditorView(QWidget):
    """Inline full-canvas Sky Mask studio view (can also be embedded in MaskEditor dialog)."""

    applied = Signal()
    cancelled = Signal()

    def __init__(
        self,
        name: str,
        frame: MaskEditorFrame,
        *,
        proposed: bool,
        attached: bool,
        inline: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.title_text = f"Sky mask — {name}"
        self._saved = frame.saved
        self._proposal = frame.proposed
        self.result_mask: SourceMask | None = None
        self.canvas = _MaskCanvas(frame, self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0 if inline else 14, 0 if inline else 12, 0 if inline else 14, 0 if inline else 12)
        layout.setSpacing(8)

        if inline:
            header = QFrame(self)
            header.setObjectName("inlineEditorHeader")
            h_row = QHBoxLayout(header)
            h_row.setContentsMargins(10, 6, 10, 6)
            h_row.setSpacing(8)
            back = QPushButton("Back", header)
            back.setIcon(ui_icon("back"))
            back.setProperty("subtle", True)
            back.setToolTip("Cancel mask editing and return to Panels (Esc).")
            back.clicked.connect(self.reject)
            h_row.addWidget(back)
            title = QLabel(self.title_text, header)
            title.setProperty("sectionTitle", True)
            h_row.addWidget(title, 1)
            layout.addWidget(header)

        if frame.attachment_error is not None or attached:
            message = (
                f"Attached FITS mask could not be displayed. {frame.attachment_error}"
                if frame.attachment_error is not None
                else "Applying edits replaces the FITS attachment in this project."
            )
            notice = QLabel(message, self)
            notice.setProperty("muted", True)
            notice.setTextFormat(Qt.TextFormat.PlainText)
            notice.setWordWrap(True)
            layout.addWidget(notice)

        toolbar = QFrame(self)
        toolbar.setObjectName("previewToolbar")
        controls = QHBoxLayout(toolbar)
        controls.setContentsMargins(10, 6, 10, 6)
        controls.setSpacing(8)
        self.auto_button = QPushButton("Auto Sky Mask")
        self.auto_button.setAutoDefault(False)
        self.auto_button.setToolTip("Apply the automatic sky/horizon mask proposal.")
        self.auto_button.clicked.connect(self._use_proposal)
        controls.addWidget(self.auto_button)
        tool_label = QLabel("Tool")
        tool_label.setProperty("fieldLabel", True)
        self.tool = QComboBox()
        self.tool.addItems(["Trace Horizon", "Paint Sky", "Erase Sky"])
        self.tool.setAccessibleName("Mask tool")
        self.tool.setToolTip(
            "Trace Horizon marks sky above your stroke; Paint Sky and Erase Sky brush regions directly."
        )
        tool_label.setBuddy(self.tool)
        self.tool.currentIndexChanged.connect(self._tool_changed)
        controls.addWidget(tool_label)
        controls.addWidget(self.tool)
        self.radius = QSpinBox()
        self.radius.setRange(1, 80)
        self.radius.setValue(self.canvas.radius)
        self.radius.setSuffix(" cells")
        self.radius.setAccessibleName("Brush radius")
        self.radius.setToolTip("Brush size in mask grid cells for Paint Sky and Erase Sky.")
        radius_label = QLabel("Radius")
        radius_label.setProperty("fieldLabel", True)
        radius_label.setBuddy(self.radius)
        controls.addWidget(radius_label)
        self.radius.valueChanged.connect(self._set_radius)
        controls.addWidget(self.radius)
        self.tool.setCurrentIndex(1 if frame.saved is not None or proposed else 0)
        self._tool_changed(self.tool.currentIndex())
        controls.addStretch()
        overlay = QCheckBox("Show mask")
        overlay.setToolTip("Toggle visibility of the colored sky/ground overlay.")
        overlay.setChecked(True)
        overlay.toggled.connect(self._show_overlay)
        controls.addWidget(overlay)
        self.undo_action, self.redo_action = add_draft_history_controls(
            controls, self, self.canvas.undo, self.canvas.redo
        )
        self.reset_button = QPushButton("Reset Edits")
        self.reset_button.setProperty("subtle", True)
        self.reset_button.setAutoDefault(False)
        self.reset_button.setToolTip("Discard unsaved brush strokes in this session.")
        self.reset_button.clicked.connect(self.canvas.reset_edits)
        controls.addWidget(self.reset_button)
        self.grow_sky_button = QPushButton("Grow Sky")
        self.grow_sky_button.setProperty("subtle", True)
        self.grow_sky_button.setToolTip("Move the horizon down by one mask cell.")
        self.grow_ground_button = QPushButton("Grow Ground")
        self.grow_ground_button.setProperty("subtle", True)
        self.grow_ground_button.setToolTip("Move the horizon up by one mask cell.")
        grow: tuple[tuple[QPushButton, Literal["sky", "ground"]], ...] = (
            (self.grow_sky_button, "sky"),
            (self.grow_ground_button, "ground"),
        )
        for button, label in grow:
            button.setAutoDefault(False)
            button.clicked.connect(partial(self.canvas.grow, label))
            controls.addWidget(button)
        layout.addWidget(toolbar)

        self.guidance = QLabel("Select the sky. The remaining valid area becomes foreground.")
        self.guidance.setProperty("muted", True)
        self.guidance.setWordWrap(True)
        layout.addWidget(self.guidance)
        layout.addWidget(self.canvas, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(8)
        width, height = frame.image.size
        legend = QLabel(
            '<span style="color: #40b7e7">■</span> Sky &nbsp; '
            '<span style="color: #f6a143">■</span> Outside sky'
            f" &nbsp;&nbsp; {width} × {height} mask cells"
        )
        footer.addWidget(legend, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        apply = buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert apply is not None
        self.apply_button = apply
        apply.setText("Apply Mask")
        apply.setProperty("primary", True)
        buttons.accepted.connect(self._apply)
        buttons.rejected.connect(self.reject)
        self.remove_button: QPushButton | None = None
        if frame.saved is not None or attached:
            remove = buttons.addButton("Remove Mask", QDialogButtonBox.ButtonRole.ResetRole)
            remove.clicked.connect(self._remove)
            self.remove_button = remove
        footer.addWidget(buttons)
        layout.addLayout(footer)

        if inline:
            esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
            esc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            esc.activated.connect(self.reject)

        self.canvas.edited.connect(self._update_actions)
        if proposed:
            self._use_proposal()
        self._update_actions()

    def windowTitle(self) -> str:  # noqa: N802 - mirrors QDialog API for uniform callers
        return self.title_text

    def reject(self) -> None:
        self.cancelled.emit()

    def _tool_changed(self, index: int) -> None:
        self.canvas.tool = _TOOLS[index]
        self.radius.setEnabled(self.canvas.tool is not None)
        self.canvas.update()

    def _set_radius(self, radius: int) -> None:
        self.canvas.radius = radius
        self.canvas.update()

    def _use_proposal(self) -> None:
        proposal = self._proposal
        if proposal is None:
            self.guidance.setText("No reliable horizon found. Trace the horizon or paint the sky.")
            return
        self.canvas.use_proposal(proposal)
        self.guidance.setText(
            "Review the proposed sky and fill any gaps. The remaining valid area becomes foreground."
        )

    def _show_overlay(self, visible: bool) -> None:
        self.canvas.show_overlay = visible
        self.canvas.update()

    def _update_actions(self) -> None:
        idle = not self.canvas.painting
        self.tool.setEnabled(idle)
        self.auto_button.setEnabled(idle)
        self.radius.setEnabled(idle and self.canvas.tool is not None)
        self.undo_action.setText("Undo (history limit reached)" if self.canvas.history.limit_reached else "Undo")
        self.undo_action.setEnabled(idle and self.canvas.history.undo_label is not None)
        self.redo_action.setEnabled(idle and self.canvas.history.redo_label is not None)
        self.reset_button.setEnabled(idle)
        self.grow_sky_button.setEnabled(idle)
        self.grow_ground_button.setEnabled(idle)
        has_labels = bool(self.canvas.grid.any())
        foreground_only = has_labels and not np.any(self.canvas.grid == SKY)
        self.apply_button.setText("Apply as Foreground Only" if foreground_only else "Apply Mask")
        self.apply_button.setEnabled(idle and has_labels)

    def _apply(self) -> None:
        if self._saved is not None and self._saved.labels == self.canvas.history.value:
            self.result_mask = self._saved
        else:
            labels = np.where(self.canvas.grid == SKY, SKY, FOREGROUND).astype(np.uint8)
            self.result_mask = SourceMask(self.canvas.source_size, labels.tobytes())
        self.applied.emit()

    def _remove(self) -> None:
        self.result_mask = None
        self.applied.emit()


class MaskEditor(QDialog):
    """Standalone modal wrapper around MaskEditorView."""

    def __init__(
        self, name: str, frame: MaskEditorFrame, *, proposed: bool, attached: bool, parent: QWidget
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Sky mask — {name}")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        work = parent.screen().availableGeometry()
        self.resize(min(1440, round(work.width() * 0.9)), min(960, round(work.height() * 0.88)))
        self.view = MaskEditorView(name, frame, proposed=proposed, attached=attached, inline=False, parent=self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)

        self.canvas = self.view.canvas
        self.auto_button = self.view.auto_button
        self.tool = self.view.tool
        self.radius = self.view.radius
        self.undo_action = self.view.undo_action
        self.redo_action = self.view.redo_action
        self.reset_button = self.view.reset_button
        self.grow_sky_button = self.view.grow_sky_button
        self.grow_ground_button = self.view.grow_ground_button
        self.guidance = self.view.guidance
        self.apply_button = self.view.apply_button
        self.view.applied.connect(self._on_applied)
        self.view.cancelled.connect(self.reject)

    @property
    def result_mask(self) -> SourceMask | None:
        return self.view.result_mask

    def _on_applied(self) -> None:
        self.accept()
