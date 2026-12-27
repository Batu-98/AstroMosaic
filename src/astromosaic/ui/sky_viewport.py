"""Share pan, zoom, and stretch controls across the two preview surfaces."""

from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil, floor, hypot
from pathlib import Path
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import (
    QEvent,
    QObject,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QOpenGLContext,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSlider,
    QStackedLayout,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from astromosaic.alignment.ground_offset import GroundOffset, ev_gain, offset_matrix
from astromosaic.core import Region
from astromosaic.display import (
    DEFAULT_MIDTONES,
    MAX_MIDTONES,
    MIN_MIDTONES,
    DisplayFrame,
    TonedPicture,
    halpha_frame,
    highlight_overlap,
    neutral_frame,
    overlap_layer,
    photo_needs_stretch,
)
from astromosaic.geometry.analytic_warp import ViewFrame
from astromosaic.geometry.outline import DetectorOutline
from astromosaic.photometry.halpha_settings import HalphaSettings
from astromosaic.photometry.photo import NEUTRAL_COLOR, PhotoColor, PhotoTone
from astromosaic.pipeline.composition import LayerView
from astromosaic.pipeline.framing import SkyPose
from astromosaic.pipeline.gpu_scene import GpuDetail, GpuScene, detail_request
from astromosaic.pipeline.ground_drag import GroundDrag
from astromosaic.pipeline.mosaic import MAX_OVERVIEW_EDGE, RenderSpec
from astromosaic.pipeline.rulers import (
    Guide,
    GuideAxis,
    angle_profile,
    degree_step,
    degree_ticks,
    grid_center,
    horizon_line,
)
from astromosaic.pipeline.sky_drag import DragMode, SkyDrag, pose_text
from astromosaic.ui.appearance import ResponsiveRow
from astromosaic.ui.detail_tiles import DetailTiles
from astromosaic.ui.gpu_mosaic import DEFAULT_VRAM_SHARE, GpuResources
from astromosaic.ui.icons import ui_icon
from astromosaic.ui.preview_crop import CropDrag, adjust_crop, output_point, screen_rect
from astromosaic.ui.preview_gl import BACKGROUND_RGB, OpenGLPreview
from astromosaic.ui.preview_rulers import RulerBar
from astromosaic.ui.widgets import NEUTRAL_SHADOWS_TOOLTIP, ToggleSwitch

_PREVIEW_KEYS = "Arrow keys pan. Plus or minus zoom. Home fits the view."
_SKY_DRAG_KEYS = (
    " Drag moves the panorama and right-drag rolls it; hold Shift to move along one axis."
    " Middle-drag or Space+drag pans the view. Esc cancels a drag."
)
_PAN_BUTTONS = (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton)
_GUIDE_GRAB = 5.0  # screen pixels from a guide that pick it up
_GUIDE_INK = QColor(94, 214, 255)
_GRID_SPACING = 90  # screen pixels between grid lines, at least
_CROP_KEYS = "Arrow keys move the crop. Shift+arrows resize it. Ctrl+arrows pan. Esc cancels."
_MIN_LINE_PX = 12.0
_VERTICAL_INK = QColor(255, 196, 92)
_HORIZONTAL_INK = QColor(110, 214, 255)
type LineEnds = tuple[tuple[float, float], tuple[float, float]]
type DragTarget = Literal["panorama", "ground"]
type HeldPicture = Literal["right", "old"]  # shows the wanted settings, or earlier ones
_ARROW_DIRECTIONS: dict[int, tuple[int, int]] = {
    Qt.Key.Key_Left: (-1, 0),
    Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}


def format_bytes(count: int) -> str:
    """Bytes as KiB below one MiB, MiB below one GiB and GiB with one decimal above."""
    if count < 1024**2:
        return f"{-(-count // 1024)} KiB"  # round up, so a small resident scene never shows 0
    if count < 1024**3:
        return f"{count / 1024**2:.0f} MiB"
    return f"{count / 1024**3:.1f} GiB"


def resources_text(resources: GpuResources) -> str:
    """Tooltip lines for the GPU mosaic's video memory."""
    lines = [
        resources.renderer or "OpenGL renderer",
        f"Textures: {format_bytes(resources.texture_bytes)} of a "
        f"{format_bytes(resources.budget)} budget",
        f"Base levels: {format_bytes(resources.base_bytes)} for {resources.panels} panels",
        f"Finer pages: {format_bytes(resources.page_bytes)} in {resources.pages} pages",
        f"Node grids: {format_bytes(resources.geometry_bytes)}",
    ]
    if resources.detail_bytes:
        lines.append(f"Detail grids: {format_bytes(resources.detail_bytes)}")
    return "\n".join(lines)


class _RasterPreview(QWidget):
    def __init__(self, view: "SkyViewport") -> None:
        super().__init__()
        self._view = view
        self._image = QImage()
        self._toned: tuple[DisplayFrame, TonedPicture] | None = None
        self.hint = QLabel("Choose Build Preview to see the mosaic.")
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setWordWrap(True)
        self.hint.setProperty("muted", True)
        self.hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.addWidget(self.hint)

    def set_display(
        self, frame: DisplayFrame | None, midtones: float, *, preserve_tone: bool = False,
        color: PhotoColor = NEUTRAL_COLOR,
    ) -> None:
        self._image = QImage()
        if frame is not None:
            if self._toned is None or self._toned[0] is not frame:
                self._toned = frame, TonedPicture(frame)
            pixels = self._toned[1].rgba(midtones, preserve_tone=preserve_tone, color=color)
            width, height = frame.size
            self._image = QImage(
                pixels.data, width, height, width * 4, QImage.Format.Format_RGBA8888
            ).copy()
        else:
            self._toned = None
        self.hint.setVisible(frame is None)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.fillRect(self.rect(), QColor(*BACKGROUND_RGB))
            if not self._image.isNull():
                rect = self._view.image_rect()
                painter.setRenderHint(
                    QPainter.RenderHint.SmoothPixmapTransform,
                    rect.width() * self.devicePixelRatioF() < self._image.width(),
                )
                painter.drawImage(rect, self._image)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
                self._view.paint_overlay(painter)
        finally:
            painter.end()


@dataclass(frozen=True)
class DisplayControls:
    """State of the viewport's display controls, for views that mirror them."""

    midtones: int
    midtones_enabled: bool
    tone_index: int
    tone_enabled: bool
    tone_available: bool  # photo frames only; independent of the display bar's visibility
    neutral_shadows: bool
    neutral_available: bool  # color photo frames only
    scale_index: int
    scale_enabled: bool


class SkyViewport(QWidget):
    view_changed = Signal()
    display_controls_changed = Signal()  # midtones, tone or preview scale changed state
    crop_changed = Signal(object)
    crop_cancelled = Signal()
    outline_selected = Signal(object)
    grid_dragged = Signal(object)  # the sky grid with a new center and roll
    ground_dragged = Signal(object)  # the ground offset at the end of a ground drag
    drag_ended = Signal(bool)  # after a sky or ground drag; True when it moved something
    layered_scene_lost = Signal()  # a GPU failure: the CPU frame is shown in its place
    guides_changed = Signal(object)  # the guides after an edit, as a tuple of Guide
    line_drawn = Signal(object, object)  # two (x, y) tuples in output pixels
    line_tool_cancelled = Signal()

    def __init__(self, *, use_gpu: bool = True) -> None:
        super().__init__()
        self._use_gpu = use_gpu and QApplication.platformName() not in {"minimal", "offscreen"}
        self._gl: OpenGLPreview | None = None
        self._vram_share = DEFAULT_VRAM_SHARE
        self._frame: DisplayFrame | None = None
        self._held: HeldPicture | None = None  # the picture stays while a new preview is built
        self._layer_view: LayerView = "composite"  # shown by a layered GPU scene
        self._picture: DisplayFrame | None = None  # the frame as it was given
        self._photo_color = NEUTRAL_COLOR
        self._neutral: tuple[DisplayFrame, DisplayFrame] | None = None  # a frame and its toned one
        self._halpha = HalphaSettings(), False  # the blend, and whether only its light is shown
        # A frame, the blend and the frame with both.
        self._blended: tuple[DisplayFrame, tuple[HalphaSettings, bool], DisplayFrame] | None = None
        self._picture_view: LayerView = "composite"  # the layer view its CPU picture shows
        self._highlight_common = False
        self._overlap_image = QImage()  # the highlight over a GPU picture, which has none
        self._zoom = 1.0
        self._pan = QPointF()
        self._drag: QPointF | None = None
        self._press: QPointF | None = None
        self._crop: Region | None = None
        self._editing_crop = False
        self._crop_drag: CropDrag | None = None
        self._line_tool = False
        self._lines: tuple[tuple[LineEnds | None, str], ...] = ()
        self._line_drag: tuple[QPointF, QPointF] | None = None
        self._detail = DetailTiles()
        self._outline_paths: dict[Path, QPainterPath] = {}
        self._selected_outline: Path | None = None
        self._outlines_visible = False
        self._outline_colors: dict[Path, QColor] = {}
        # The shown sky grid, a drag of its center or roll, and the dragged view frame.
        self._sky_grid: RenderSpec | None = None
        self._sky_drag: tuple[SkyDrag, Qt.MouseButton] | None = None
        self._sky_view: ViewFrame | None = None
        self._space_held = False  # Space turns a left drag into a view pan
        # What a plain drag moves on a layered scene, the saved ground offset and a drag of it.
        self._drag_target: DragTarget = "panorama"
        self._ground_offset = GroundOffset()
        self._ground_drag: tuple[GroundDrag, Qt.MouseButton] | None = None
        self._view_before_drag: ViewFrame | None = None  # shown again after a cancelled drag
        self._ground_analytic = False  # the ground adjust turned the analytic view on
        # Guides at full-grid output positions; a guide being placed or moved.
        self._guides: tuple[Guide, ...] = ()
        self._guide_drag: tuple[int | None, GuideAxis, float | None] | None = None
        self._level: SkyPose | None = None
        self._profiles: dict[str, tuple[NDArray[np.float64], NDArray[np.float64]]] = {}
        self._horizon: NDArray[np.float64] | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._surface = QFrame()
        self._surface.setFrameShape(QFrame.Shape.StyledPanel)
        self._surface.setObjectName("mosaicPreviewSurface")
        self._surface.setAccessibleName("Mosaic preview")
        self._surface.setAccessibleDescription(_PREVIEW_KEYS)
        self._surface.setMinimumHeight(104)
        self._surface.installEventFilter(self)
        self._pages = QStackedLayout(self._surface)
        self._raster = _RasterPreview(self)
        self._configure_canvas(self._raster)
        self.top_ruler = RulerBar(self, "x")
        self.left_ruler = RulerBar(self, "y")
        ruled = QGridLayout()
        ruled.setContentsMargins(0, 0, 0, 0)
        ruled.setSpacing(0)
        ruled.addWidget(self.top_ruler, 0, 1)
        ruled.addWidget(self.left_ruler, 1, 0)
        ruled.addWidget(self._surface, 1, 1)
        ruled.setRowStretch(1, 1)
        ruled.setColumnStretch(1, 1)
        layout.addLayout(ruled, 1)

        # Translucent floating pill toolbar overlaid on the bottom-center of the preview canvas
        self.floating_bar = QFrame(self)
        self.floating_bar.setObjectName("floatingCanvasBar")
        floating_layout = QHBoxLayout(self.floating_bar)
        floating_layout.setContentsMargins(10, 4, 10, 4)
        floating_layout.setSpacing(6)

        self.fit_button = QPushButton("Fit View", self.floating_bar)
        self.fit_button.setIcon(ui_icon("fit", size=14))
        self.fit_button.setProperty("subtle", True)
        self.fit_button.setToolTip("Zoom and center the mosaic to fit the viewport (Home).")
        self.fit_button.clicked.connect(self.fit)
        floating_layout.addWidget(self.fit_button)

        self.actual_size_button = QPushButton("1:1", self.floating_bar)
        self.actual_size_button.setProperty("subtle", True)
        self.actual_size_button.setAccessibleName("Actual size, one device pixel per output pixel")
        self.actual_size_button.setToolTip("Inspect the preview at 100% actual output pixels.")
        self.actual_size_button.clicked.connect(self.actual_size)
        floating_layout.addWidget(self.actual_size_button)

        self.resolution_box = QComboBox(self.floating_bar)
        self.resolution_box.setAccessibleName("Preview resolution scale")
        self.resolution_box.setToolTip(
            "Preview detail level relative to the viewport. Lower values render faster."
        )
        for percent in (25, 50, 75, 100):
            self.resolution_box.addItem(f"{percent}%", percent)
        self.resolution_box.setCurrentIndex(self.resolution_box.findData(50))
        self.resolution_box.currentIndexChanged.connect(
            lambda _index: self.display_controls_changed.emit()
        )
        floating_layout.addWidget(self.resolution_box)

        self._zoom_readout = QLabel(self.floating_bar)
        self._zoom_readout.setProperty("muted", True)
        self._zoom_readout.setAccessibleName("Actual preview zoom")
        floating_layout.addWidget(self._zoom_readout)

        self._pose_readout = QLabel(self.floating_bar)
        self._pose_readout.setProperty("muted", True)
        self._pose_readout.setAccessibleName("Panorama center and roll while dragging")
        self._pose_readout.hide()
        floating_layout.addWidget(self._pose_readout)

        self.overlays_button = QToolButton(self.floating_bar)
        self.overlays_button.setText("Overlays")
        self.overlays_button.setIcon(ui_icon("overlays", size=14))
        self.overlays_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.overlays_button.setAccessibleName("Preview overlays menu")
        self.overlays_button.setToolTip("Toggle rulers, degree grid, horizon line, and panel boundaries.")
        self.overlays_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.overlays_menu = QMenu(self.overlays_button)
        self.overlays_button.setMenu(self.overlays_menu)
        floating_layout.addWidget(self.overlays_button)

        self._backend = QLabel(self.floating_bar)
        self._backend.setProperty("badge", True)
        self._backend.setAccessibleName("Preview renderer")
        self._backend_reason = ""  # why the CPU preview replaced OpenGL, if it did
        floating_layout.addWidget(self._backend)
        self.floating_bar.raise_()

        # Keep hidden-by-default checkboxes synced with the Overlays popover for full API compat
        self.rulers_box = QCheckBox("Rulers", self)
        self.rulers_box.setChecked(True)
        self.rulers_box.setToolTip("Show pixel and degree rulers; drag from a ruler to add a guide.")
        self.grid_box = QCheckBox("Grid", self)
        self.grid_box.setToolTip("Overlay degree grid lines and a center crosshair.")
        self.horizon_box = QCheckBox("Horizon", self)
        self.horizon_box.setToolTip("Show the level horizon line of the panorama's pan axis.")
        self.frame_box = QCheckBox("Export Frame", self)
        self.frame_box.setChecked(True)
        self.frame_box.setToolTip("Show the edge of the exported picture and its size.")
        for box in (self.rulers_box, self.grid_box, self.horizon_box, self.frame_box):
            box.hide()
            box.toggled.connect(self._overlays_toggled)
            action = self.add_overlay_toggle(box.text(), box)
            if box is self.horizon_box:
                self._horizon_action = action
                action.setEnabled(False)

        # Compact display strip below the canvas (hidden automatically when inspector hosts controls)
        self._display_bar = QFrame(self)
        self._display_bar.setObjectName("previewBottomBar")
        bar_layout = QHBoxLayout(self._display_bar)
        bar_layout.setContentsMargins(8, 5, 8, 5)
        bar_layout.setSpacing(6)

        navigation = QWidget()
        navigation_row = QHBoxLayout(navigation)
        navigation_row.setContentsMargins(0, 0, 0, 0)
        navigation_row.setSpacing(6)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.midtones = QSlider(Qt.Orientation.Horizontal)
        self.midtones.setRange(MIN_MIDTONES, MAX_MIDTONES)
        self.midtones.setValue(DEFAULT_MIDTONES)
        self.midtones.setMaximumWidth(160)
        self.midtones.setMinimumWidth(84)
        self.midtones.setAccessibleName("Preview midtones")
        self.midtones.setToolTip(
            "Adjust display stretch to reveal faint nebulosity without changing exported pixel data."
        )
        self.midtones.valueChanged.connect(self._update_display)
        label = QLabel("Stretch")
        label.setProperty("fieldLabel", True)
        label.setBuddy(self.midtones)
        navigation_row.addWidget(label)
        navigation_row.addWidget(self.midtones)
        self.tone_box = QComboBox()
        self.tone_box.setAccessibleName("Photo mosaic tone")
        self.tone_box.setToolTip(
            "Preserve Tone keeps original exposure balance; Use Preview Tone applies the Stretch slider."
        )
        self.tone_box.addItem("Use Preview Tone")
        self.tone_box.addItem("Preserve Tone")
        self.tone_box.setCurrentIndex(1)
        self.tone_box.currentIndexChanged.connect(self._update_display)
        # Until the user picks a tone, each newly shown photo gets one from its brightness.
        self._tone_chosen = False
        self.tone_box.activated.connect(self._choose_tone)
        controls.addWidget(self.tone_box)
        self.neutral_box = ToggleSwitch("Neutral shadows")
        self.neutral_box.setAccessibleName("Neutral shadows")
        self.neutral_box.setToolTip(NEUTRAL_SHADOWS_TOOLTIP)
        self.neutral_box.setChecked(True)
        self.neutral_box.toggled.connect(self._neutral_toggled)
        controls.addWidget(self.neutral_box)
        controls.addStretch()
        bar_layout.addWidget(ResponsiveRow(navigation, controls))
        layout.addWidget(self._display_bar)

        QWidget.setTabOrder(self._surface, self.fit_button)
        QWidget.setTabOrder(self.fit_button, self.actual_size_button)
        QWidget.setTabOrder(self.actual_size_button, self.overlays_button)
        self.view_changed.connect(self._update_readout)
        self.view_changed.connect(self._update_rulers)
        self.view_changed.connect(self._position_floating_bar)
        self.set_frame(None)
        if self._use_gpu:
            self._create_opengl()

    def add_overlay_toggle(self, label: str, checkbox: QCheckBox) -> QAction:
        """Bind a checkbox into the unified Overlays popover menu."""
        action = self.overlays_menu.addAction(label)
        action.setCheckable(True)
        action.setChecked(checkbox.isChecked())
        action.setToolTip(checkbox.toolTip())
        action.toggled.connect(checkbox.setChecked)
        checkbox.toggled.connect(action.setChecked)
        return action

    def display_controls(self) -> DisplayControls:
        return DisplayControls(
            midtones=self.midtones.value(),
            midtones_enabled=self.midtones.isEnabled(),
            tone_index=self.tone_box.currentIndex(),
            tone_enabled=self.tone_box.isEnabled(),
            tone_available=not self.tone_box.isHidden(),
            neutral_shadows=self.neutral_box.isChecked(),
            neutral_available=not self.neutral_box.isHidden(),
            scale_index=self.resolution_box.currentIndex(),
            scale_enabled=self.resolution_box.isEnabled(),
        )

    def set_midtones(self, value: int) -> None:
        self.midtones.setValue(value)

    def set_tone_index(self, index: int) -> None:
        if index != self.tone_box.currentIndex():
            self._tone_chosen = True
        self.tone_box.setCurrentIndex(index)

    def set_neutral_shadows(self, enabled: bool) -> None:
        self.neutral_box.setChecked(enabled)

    @property
    def photo_color(self) -> PhotoColor:
        """The project's photo color, which other pictures than photos do not show."""
        photo = self._frame is not None and self._frame.photo_levels is not None
        return self._photo_color if photo else NEUTRAL_COLOR

    def set_photo_color(self, color: PhotoColor) -> None:
        """Show the photo with ``color`` at once; the preview stays valid."""
        if color == self._photo_color:
            return
        self._photo_color = color
        if self._highlight_common and self._picture is not None:
            self._neutral = None
            self._frame = highlight_overlap(self._picture, self.photo_color)
        self._update_display()

    def set_halpha(self, settings: HalphaSettings, *, only: bool = False) -> None:
        """Show another H-alpha strength or threshold at once; the preview stays valid.

        ``only`` shows the light alone, which no export does.
        """
        if (settings, only) == self._halpha:
            return
        self._halpha = settings, only
        if self._frame is not None and self._frame.halpha is not None:
            self._update_display()

    @Slot()
    def _neutral_toggled(self) -> None:
        self.clear_detail()  # its tiles hold the other color
        self._update_display()
        self.view_changed.emit()  # a close view asks for its tiles again

    def _toned(self, frame: DisplayFrame, *, only: bool = False) -> DisplayFrame:
        """``frame`` with the shadow switch and the H-alpha light, or ``only`` that light; the
        same frame and choices give the same object."""
        if not self.neutral_box.isChecked() or frame.shadow_level is None:
            self._neutral = None
            toned = frame
        else:
            if self._neutral is None or self._neutral[0] is not frame:
                toned = neutral_frame(frame)
                if self._highlight_common:
                    toned = highlight_overlap(toned, self.photo_color)
                self._neutral = frame, toned
            toned = self._neutral[1]
        if frame.halpha is None:
            self._blended = None
            return toned
        known, chosen = self._blended, (self._halpha[0], only)
        if known is None or known[0] is not toned or known[1] != chosen:
            shown = halpha_frame(toned, chosen[0], only=only)
            if self._highlight_common and shown is not toned:
                shown = highlight_overlap(shown, self.photo_color)
            known = self._blended = toned, chosen, shown
        return known[2]

    @property
    def toned_frame(self) -> DisplayFrame | None:
        """The displayed frame with the color that a photo export writes, so never the H-alpha
        light alone."""
        return self._toned(self._frame) if self._frame is not None else None

    def _choose_tone(self) -> None:
        self._tone_chosen = True

    def reset_tone_choice(self) -> None:
        """Let the next photo preview pick its tone again, as for a newly opened project."""
        self._tone_chosen = False

    def set_scale_index(self, index: int) -> None:
        self.resolution_box.setCurrentIndex(index)

    def set_display_bar_visible(self, visible: bool) -> None:
        """Hide the bottom stretch/tone strip when the right Inspector hosts those controls."""
        self._display_bar.setVisible(visible)
        self._position_floating_bar()

    def refresh_icons(self) -> None:
        self.fit_button.setIcon(ui_icon("fit", size=14))
        self.overlays_button.setIcon(ui_icon("overlays", size=14))

    def _position_floating_bar(self) -> None:
        if not isValid(self) or not isValid(self.floating_bar) or not isValid(self._surface):
            return
        self._pose_readout.setVisible(bool(self._pose_readout.text()))
        self.floating_bar.adjustSize()
        surface_rect = self._surface.geometry()
        bar_size = self.floating_bar.sizeHint()
        max_w = max(120, surface_rect.width() - 24)
        width = min(bar_size.width(), max_w)
        height = bar_size.height()
        x = surface_rect.x() + max(8, (surface_rect.width() - width) // 2)
        y = surface_rect.bottom() - height - 10
        self.floating_bar.setGeometry(x, max(surface_rect.y() + 8, y), width, height)
        self.floating_bar.raise_()

    @property
    def frame(self) -> DisplayFrame | None:
        return self._frame

    @property
    def canvas(self) -> QWidget:
        canvas = self._pages.currentWidget()
        assert canvas is not None
        return canvas

    @property
    def backend(self) -> str:
        return "OpenGL" if self.canvas is self._gl else "CPU"

    @property
    def gpu_scene_enabled(self) -> bool:
        """Whether previews should prepare panels for the GPU mosaic viewer."""
        return self._use_gpu and not (self._gl is not None and self._gl.scene_reason)

    @property
    def gpu_view(self) -> OpenGLPreview | None:
        return self._gl

    @property
    def layer_view(self) -> LayerView:
        return self._layer_view

    def set_layer_view(self, view: LayerView) -> None:
        """Pick the layer view a layered GPU scene draws; the CPU frame shows one view only."""
        self._layer_view = view
        if self._gl is not None:
            self._gl.set_layer_view(view)

    @property
    def drag_target(self) -> DragTarget:
        return self._drag_target

    def set_drag_target(self, target: DragTarget) -> None:
        """Let a plain drag move the panorama or, on a layered scene, the ground layer."""
        if target != self._drag_target:
            if self._ground_drag is not None:
                self.cancel_ground_drag()
            self._drag_target = target
            self._update_keyboard_help()

    @property
    def held(self) -> HeldPicture | None:
        """Whether the picture is only kept until a new preview is shown, and which one it is."""
        return self._held

    def hold_frame(self, kind: HeldPicture) -> None:
        """Keep the picture to look at while a new preview is built.

        Zoom, pan and stretch go on working. What belongs to a finished preview is removed. An
        old picture cannot be dragged: a drag would save a position of the old settings.
        """
        if self._frame is None:
            return
        self._held = kind
        self.clear_detail()
        self.set_outlines(())
        self.set_crop(None)
        if kind == "old":
            if self._sky_drag is not None:
                self.cancel_sky_drag()
            if self._ground_drag is not None:
                self.cancel_ground_drag()

    @property
    def dragging(self) -> bool:
        return self._sky_drag is not None or self._ground_drag is not None

    @property
    def can_drag_ground(self) -> bool:
        frame = self._frame
        scene = frame.gpu_scene if frame is not None else None
        return (
            self._drag_target == "ground"
            and self.can_drag_sky
            and scene is not None
            and 1 in scene.layers
            and scene.ground_level is not None
        )

    @property
    def ground_dragging(self) -> bool:
        return self._ground_drag is not None

    def set_ground_offset(self, offset: GroundOffset) -> None:
        """The project's ground offset; the scene shows it relative to the one it was built with."""
        self._ground_offset = offset
        if self._ground_drag is None:
            self._show_ground(offset)

    def _show_ground(self, offset: GroundOffset) -> None:
        """Draw the ground layer at ``offset``: a turn and gain relative to the shown scene."""
        gl, frame = self._gl, self._frame
        scene = frame.gpu_scene if frame is not None else None
        if gl is None or scene is None or scene.ground_level is None or 1 not in scene.layers:
            return
        base = scene.ground_offset
        turns = (offset.yaw, offset.pitch, offset.roll) != (base.yaw, base.pitch, base.roll)
        if offset == base:
            gl.set_ground_adjust(None)
        else:
            level = scene.ground_level
            turn = level @ offset_matrix(offset) @ offset_matrix(base).T @ level.T
            gl.set_ground_adjust(turn if turns else np.eye(3), ev_gain(offset.ev - base.ev))
        grid = self._grid_shown()
        if turns and grid is not None and self._sky_drag is None:
            gl.set_analytic_view(
                ViewFrame.from_geometry(grid.output_geometry(), grid.projection, grid.scale_arcsec)
            )
            self._ground_analytic = True
        elif self._ground_analytic and self._sky_drag is None:
            gl.set_analytic_view(self._sky_view)
            self._ground_analytic = False

    def cancel_ground_drag(self) -> None:
        """Drop a ground drag and show the saved offset again."""
        dropped, self._ground_drag = self._ground_drag, None
        self._press = None
        self._pose_readout.clear()
        self.canvas.unsetCursor()
        self._show_ground(self._ground_offset)
        self.canvas.update()
        if dropped is not None:
            self.drag_ended.emit(False)

    def _ground_drag_event(self, kind: QEvent.Type, event: QMouseEvent) -> bool:
        if self._ground_drag is None:
            return False
        drag, button = self._ground_drag
        lock = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if kind == QEvent.Type.MouseMove:
            self._show_dragged_ground(drag.update(self._output_pixel(event.position()), lock=lock))
            return True
        if kind == QEvent.Type.MouseButtonRelease and event.button() == button:
            press, self._press = self._press, None
            if press is not None and (
                (event.position() - press).manhattanLength() < QApplication.startDragDistance()
            ):
                self.cancel_ground_drag()  # a click: select an outline, keep the ground
                if button == Qt.MouseButton.LeftButton:
                    self._pick_outline(event.position())
                return True
            drag.update(self._output_pixel(event.position()), lock=lock)
            offset = drag.finish()
            if offset == drag.start:
                self.cancel_ground_drag()
                return True
            self._ground_drag = None
            self.canvas.unsetCursor()
            self._pose_readout.clear()
            self._ground_offset = offset  # shown until the project confirms or undoes it
            self._show_ground(offset)
            self.ground_dragged.emit(offset)
            self.drag_ended.emit(True)
            return True
        return True  # other buttons wait for the drag to end

    def _show_dragged_ground(self, offset: GroundOffset) -> None:
        self._pose_readout.setText(
            f"Ground yaw {offset.yaw:+.2f}°, pitch {offset.pitch:+.2f}°, roll {offset.roll:+.2f}°"
        )
        self._position_floating_bar()
        self._show_ground(offset)

    def shows_scene(self) -> bool:
        """Whether the GPU draws the displayed frame from its panels."""
        frame = self._frame
        return self.gpu_scene_enabled and frame is not None and frame.gpu_scene is not None

    def shows_layered_scene(self) -> bool:
        """Whether the displayed frame carries a GPU scene with a ground layer."""
        frame = self._frame
        return (
            self.shows_scene()
            and frame is not None
            and frame.gpu_scene is not None
            and 1 in frame.gpu_scene.layers
        )

    def photo_tone(self) -> PhotoTone | None:
        """The shown tone; the export adds the color of its project."""
        if self._frame is None or self._frame.photo_levels is None:
            raise ValueError("Build a covered sRGB sky preview before exporting a photo.")
        midtones = self.midtones.value() / 100 if self.tone_box.currentIndex() != 1 else None
        level = self._frame.shadow_level if self.neutral_box.isChecked() else None
        gains = self._frame.gains
        if midtones is None and level is None and gains is None:
            return None
        return PhotoTone(midtones, self._frame.photo_levels, level is not None, level, gains)

    @property
    def crop(self) -> Region | None:
        return self._crop

    @property
    def details(self) -> tuple[Region, ...]:
        """The native tiles in memory, in output pixels."""
        return self._detail.regions

    def set_crop(self, crop: Region | None, *, editing: bool = False) -> None:
        self._crop, self._editing_crop = crop, editing
        self._crop_drag = None
        self._update_keyboard_help()
        self.canvas.unsetCursor()
        self.canvas.update()

    @property
    def line_tool(self) -> bool:
        return self._line_tool

    def set_line_tool(self, active: bool) -> None:
        self._line_drag = None
        if active == self._line_tool:
            return
        self._line_tool = active
        if active:
            self.canvas.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.canvas.unsetCursor()
        self._update_keyboard_help()
        self.canvas.update()

    def set_lines(self, lines: Sequence[tuple[LineEnds | None, str]]) -> None:
        self._lines = tuple(lines)
        self.canvas.update()

    def set_outlines(self, outlines: tuple[DetectorOutline, ...]) -> None:
        self._outline_paths.clear()
        for outline in outlines:
            if outline.vertices is not None:
                path = QPainterPath()
                path.addPolygon(QPolygonF([QPointF(x, y) for x, y in outline.vertices]))
                path.closeSubpath()
                self._outline_paths[outline.source] = path
        self.canvas.update()

    def set_outline_colors(self, colors: dict[Path, str]) -> None:
        """Role colors of the unselected outlines, by panel source; empty for the default."""
        self._outline_colors = {source: QColor(color) for source, color in colors.items()}
        self.canvas.update()

    def outline_color(self, source: Path) -> QColor:
        return self._outline_colors.get(source, QColor(163, 237, 227))

    def show_outlines(self, visible: bool) -> None:
        self._outlines_visible = visible
        self.canvas.update()

    def select_outline(self, source: Path | None) -> None:
        self._selected_outline = source
        self.canvas.update()

    def _pick_outline(self, point: QPointF) -> None:
        frame = self._frame
        image = self.image_rect()
        if not self._outlines_visible or self._editing_crop or frame is None or not image.contains(point):
            return
        at = output_point(point, image, frame.output_size)
        hits = [source for source, path in self._outline_paths.items() if path.contains(at)]
        if hits:
            self.outline_selected.emit(self._selected_outline if self._selected_outline in hits else hits[0])

    def focus_crop(self) -> None:
        self._surface.setFocus(Qt.FocusReason.OtherFocusReason)

    def set_sky_grid(self, spec: RenderSpec | None, level: SkyPose | None = None) -> None:
        """The sky grid of the shown preview, which drags can move and roll, and the
        panorama's level pose for the horizon line."""
        if spec != self._sky_grid or level != self._level:
            self._profiles.clear()
            self._horizon = None
        self._sky_grid = spec
        self._level = level
        self.horizon_box.setEnabled(level is not None)
        self._horizon_action.setEnabled(level is not None)
        self._update_keyboard_help()
        self._update_rulers()
        if self._ground_drag is None:
            self._show_ground(self._ground_offset)

    @property
    def level(self) -> SkyPose | None:
        """The panorama's level pose, for the horizon line."""
        return self._level

    @property
    def guides(self) -> tuple[Guide, ...]:
        return self._guides

    def set_guides(self, guides: tuple[Guide, ...]) -> None:
        if guides != self._guides:
            self._guides = guides
            self.canvas.update()

    def _grid_shown(self) -> RenderSpec | None:
        """The sky grid when it describes the shown raster."""
        spec, frame = self._sky_grid, self._frame
        if spec is None or frame is None:
            return None
        region = spec.output_region()
        return spec if (region.width, region.height) == frame.output_size else None

    def _crop_origin(self) -> tuple[int, int]:
        spec = self._grid_shown()
        if spec is None:
            return 0, 0
        region = spec.output_region()
        return region.x, region.y

    def ruler_profile(
        self, axis: str
    ) -> tuple[NDArray[np.float64], NDArray[np.float64], float] | None:
        """Output coordinates and degrees from the grid center along the central row (x)
        or column (y), and the grid's degrees per output pixel."""
        spec = self._grid_shown()
        if spec is None:
            return None
        if axis not in self._profiles:
            try:
                self._profiles[axis] = angle_profile(spec, "x" if axis == "x" else "y")
            except ValueError:
                return None
        coords, angles = self._profiles[axis]
        return coords, angles, spec.scale_arcsec / 3600

    def _overlays_toggled(self) -> None:
        self._update_rulers()
        self.canvas.update()

    def _update_rulers(self) -> None:
        visible = self.rulers_box.isChecked() and self._frame is not None
        for ruler in (self.top_ruler, self.left_ruler):
            ruler.setVisible(visible)
            ruler.update()

    @property
    def can_drag_sky(self) -> bool:
        spec, frame, gl = self._sky_grid, self._frame, self._gl
        if spec is None or frame is None or gl is None or self.canvas is not gl:
            return False
        if self._held == "old":
            return False
        region = spec.output_region()
        return (
            not self._editing_crop
            and (region.width, region.height) == frame.output_size
            and gl.analytic_ready()
        )

    @property
    def sky_dragging(self) -> bool:
        return self._sky_drag is not None

    def _output_pixel(self, point: QPointF) -> tuple[float, float]:
        assert self._frame is not None
        mapped = output_point(point, self.image_rect(), self._frame.output_size)
        return mapped.x() - 0.5, mapped.y() - 0.5

    def _sky_drag_event(self, kind: QEvent.Type, event: QMouseEvent) -> bool:
        if self._ground_drag_event(kind, event):
            return True
        if self._sky_drag is not None:
            drag, button = self._sky_drag
            lock = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if kind == QEvent.Type.MouseMove:
                self._show_sky_view(drag.update(self._output_pixel(event.position()), lock=lock))
                return True
            if kind == QEvent.Type.MouseButtonRelease and event.button() == button:
                press, self._press = self._press, None
                if press is not None and (
                    (event.position() - press).manhattanLength() < QApplication.startDragDistance()
                ):
                    self.cancel_sky_drag()  # a click: select an outline, keep the grid
                    if button == Qt.MouseButton.LeftButton:
                        self._pick_outline(event.position())
                    return True
                view = drag.update(self._output_pixel(event.position()), lock=lock)
                spec = drag.finish(view)
                if spec == drag.spec:
                    self.cancel_sky_drag()
                    return True
                self._sky_drag = None
                self.canvas.unsetCursor()
                self._show_sky_view(view)
                self._pose_readout.clear()
                self.grid_dragged.emit(spec)
                self.drag_ended.emit(True)
                return True
            return True  # other buttons wait for the drag to end
        others = event.modifiers() & (
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        )
        button = event.button()
        if (
            kind == QEvent.Type.MouseButtonPress
            and not others
            and not self._space_held
            and button in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton)
            and self.can_drag_sky
        ):
            assert self._sky_grid is not None
            mode: DragMode = "move" if button == Qt.MouseButton.LeftButton else "roll"
            if self._drag_target == "ground":
                if not self.can_drag_ground:
                    return False
                scene = self._frame.gpu_scene if self._frame is not None else None
                level = scene.ground_level if scene is not None else None
                assert level is not None
                ground = GroundDrag.begin(
                    self._ground_offset, mode, self._output_pixel(event.position()),
                    self._sky_grid, level,
                )
                if ground is None:
                    return False
                self._ground_drag = ground, button
                self._press = event.position()
                self.clear_detail()
                self.canvas.setCursor(
                    Qt.CursorShape.SizeAllCursor if mode == "move" else Qt.CursorShape.CrossCursor
                )
                return True
            started = SkyDrag.begin(self._sky_grid, mode, self._output_pixel(event.position()))
            if started is None:
                return False
            self._sky_drag = started, button
            self._view_before_drag = self._sky_view
            self._press = event.position()
            self.clear_detail()
            self.canvas.setCursor(
                Qt.CursorShape.SizeAllCursor if mode == "move" else Qt.CursorShape.CrossCursor
            )
            return True
        return False

    def _screen_position(self, axis: GuideAxis, position: float) -> float:
        """The canvas coordinate of a full-grid guide position."""
        assert self._frame is not None
        image = self.image_rect()
        origin = self._crop_origin()
        if axis == "vertical":
            scale = image.width() / self._frame.output_size[0]
            return image.x() + (position - origin[0] + 0.5) * scale
        scale = image.height() / self._frame.output_size[1]
        return image.y() + (position - origin[1] + 0.5) * scale

    def _guide_position(self, axis: GuideAxis, point: QPointF) -> float:
        """The full-grid guide position under a canvas point."""
        x, y = self._output_pixel(point)
        origin = self._crop_origin()
        return round(x + origin[0], 1) if axis == "vertical" else round(y + origin[1], 1)

    def _guide_at(self, point: QPointF) -> int | None:
        best: tuple[float, int] | None = None
        for index, guide in enumerate(self._guides):
            screen = self._screen_position(guide.axis, guide.position)
            distance = abs((point.x() if guide.axis == "vertical" else point.y()) - screen)
            if distance <= _GUIDE_GRAB and (best is None or distance < best[0]):
                best = distance, index
        return None if best is None else best[1]

    def begin_ruler_guide(self, axis: GuideAxis) -> None:
        """Start placing a new guide from a ruler."""
        self._guide_drag = None, axis, None

    def move_guide_to(self, global_point: QPointF) -> None:
        if self._guide_drag is None or self._frame is None:
            return
        index, axis, _ = self._guide_drag
        point = QPointF(self.canvas.mapFromGlobal(global_point.toPoint()))
        inside = QRectF(self.canvas.rect()).contains(point)
        self._guide_drag = index, axis, self._guide_position(axis, point) if inside else None
        self.canvas.update()

    def finish_guide(self, global_point: QPointF) -> None:
        """Place, move or (when dropped outside the preview) remove the dragged guide."""
        if self._guide_drag is None:
            return
        self.move_guide_to(global_point)
        index, axis, position = self._guide_drag
        self._guide_drag = None
        guides = list(self._guides)
        if index is not None:
            del guides[index]
        if position is not None:
            guides.append(Guide(axis, position))
        if tuple(guides) != self._guides:
            self._guides = tuple(guides)
            self.guides_changed.emit(self._guides)
        self.canvas.unsetCursor()
        self.canvas.update()

    def _guide_event(self, kind: QEvent.Type, event: QMouseEvent) -> bool:
        if self._guide_drag is not None:
            if kind == QEvent.Type.MouseMove:
                self.move_guide_to(event.globalPosition())
            elif kind == QEvent.Type.MouseButtonRelease:
                self.finish_guide(event.globalPosition())
            return True
        if (
            kind == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and not self._space_held
            and (index := self._guide_at(event.position())) is not None
        ):
            axis = self._guides[index].axis
            self._guide_drag = index, axis, self._guides[index].position
            self.canvas.setCursor(
                Qt.CursorShape.SplitVCursor if axis == "horizontal" else Qt.CursorShape.SplitHCursor
            )
            return True
        if kind == QEvent.Type.MouseMove and not event.buttons() and self._guides:
            if self._guide_at(event.position()) is not None:
                self.canvas.setCursor(Qt.CursorShape.PointingHandCursor)
            elif self._sky_drag is None and self._drag is None:
                self.canvas.unsetCursor()
        return False

    def _show_sky_view(self, view: ViewFrame) -> None:
        self._sky_view = view
        self._pose_readout.setText(pose_text(view))
        if self._gl is not None:
            self._gl.set_analytic_view(view)

    def cancel_sky_drag(self) -> None:
        """Drop a drag and its view, returning to what was shown before it."""
        dropped, self._sky_drag = self._sky_drag, None
        self._sky_view, self._view_before_drag = self._view_before_drag, None
        self._press = None
        self._pose_readout.clear()
        self.canvas.unsetCursor()
        if self._gl is not None:
            self._gl.set_analytic_view(self._sky_view)
        if self._ground_analytic:
            self._show_ground(self._ground_offset)  # a turned ground has its own analytic view
        self.canvas.update()
        if dropped is not None:
            self.drag_ended.emit(False)

    def _paint_guides(self, painter: QPainter, image: QRectF) -> None:
        """Grid, horizon and guide lines; the grid and horizon follow the preview grid."""
        assert self._frame is not None
        canvas = QRectF(self.canvas.rect())
        spec = self._grid_shown()
        painter.save()
        try:
            if spec is not None and self._sky_view is None and self.grid_box.isChecked():
                self._paint_grid(painter, spec, image, canvas)
            if (
                spec is not None and self._level is not None and self._sky_view is None
                and self.horizon_box.isChecked()
            ):
                self._paint_horizon(painter, spec, image)
            lines = [(guide.axis, guide.position) for guide in self._guides]
            if self._guide_drag is not None:
                index, axis, position = self._guide_drag
                if index is not None:
                    del lines[index]
                if position is not None:
                    lines.append((axis, position))
            for axis, position in lines:
                at = self._screen_position(axis, position)
                if axis == "vertical":
                    start, end = QPointF(at, canvas.top()), QPointF(at, canvas.bottom())
                else:
                    start, end = QPointF(canvas.left(), at), QPointF(canvas.right(), at)
                painter.setPen(QPen(QColor(0, 0, 0, 170), 3))
                painter.drawLine(start, end)
                painter.setPen(QPen(_GUIDE_INK, 1))
                painter.drawLine(start, end)
        finally:
            painter.restore()

    def _paint_grid(
        self, painter: QPainter, spec: RenderSpec, image: QRectF, canvas: QRectF
    ) -> None:
        assert self._frame is not None
        width, height = self._frame.output_size
        sx, sy = image.width() / width, image.height() / height
        painter.setPen(QPen(QColor(255, 255, 255, 70), 1, Qt.PenStyle.DotLine))
        for axis in ("x", "y"):
            profile = self.ruler_profile(axis)
            if profile is None:
                continue
            coords, angles, degrees_per_pixel = profile
            scale = sx if axis == "x" else sy
            step = degree_step(_GRID_SPACING * degrees_per_pixel / scale)
            for coordinate, _ in degree_ticks(coords, angles, step):
                if axis == "x":
                    x = image.x() + (coordinate + 0.5) * sx
                    painter.drawLine(QPointF(x, canvas.top()), QPointF(x, canvas.bottom()))
                else:
                    y = image.y() + (coordinate + 0.5) * sy
                    painter.drawLine(QPointF(canvas.left(), y), QPointF(canvas.right(), y))
        cx, cy = grid_center(spec)
        center = QPointF(image.x() + (cx + 0.5) * sx, image.y() + (cy + 0.5) * sy)
        painter.setPen(QPen(QColor(255, 255, 255, 200), 1.5))
        painter.drawLine(center - QPointF(9, 0), center + QPointF(9, 0))
        painter.drawLine(center - QPointF(0, 9), center + QPointF(0, 9))

    def _paint_horizon(self, painter: QPainter, spec: RenderSpec, image: QRectF) -> None:
        assert self._frame is not None and self._level is not None
        if self._horizon is None:
            try:
                self._horizon = horizon_line(spec, self._level)
            except ValueError:
                return
        width, height = self._frame.output_size
        sx, sy = image.width() / width, image.height() / height
        path = QPainterPath()
        drawing = False
        for x, y in self._horizon:
            if not (x == x and y == y):  # NaN breaks the line
                drawing = False
                continue
            point = QPointF(image.x() + (x + 0.5) * sx, image.y() + (y + 0.5) * sy)
            if drawing:
                path.lineTo(point)
            else:
                path.moveTo(point)
                drawing = True
        painter.setPen(QPen(QColor(0, 0, 0, 160), 3))
        painter.drawPath(path)
        painter.setPen(QPen(QColor(255, 176, 92), 1.5, Qt.PenStyle.DashLine))
        painter.drawPath(path)

    def _update_keyboard_help(self) -> None:
        help_text = _CROP_KEYS if self._editing_crop else _PREVIEW_KEYS
        if not self._editing_crop and self._sky_grid is not None:
            help_text += _SKY_DRAG_KEYS
        self._surface.setAccessibleDescription(help_text)
        self._surface.setToolTip(help_text if self._frame is not None else "")

    def set_detail(self, region: Region, frame: DisplayFrame) -> None:
        if self.dragging or self._held is not None:
            # A detail job started before the drag shows the old view or ground; drawn over the
            # live GPU scene it would hide the drag. The drag's release rebuilds the preview.
            return
        self._detail.add(region, neutral_frame(frame) if self.neutral_box.isChecked() else frame)
        self._update_readout()
        self._update_display()

    def clear_detail(self) -> None:
        self._detail.clear()
        self._update_readout()
        self.canvas.update()

    def overview_edge(self) -> int:
        width, height = self.canvas.width(), self.canvas.height()
        fitted_edge = min(width, height)
        if self._frame is not None:
            x, y = self._frame.output_size
            fitted_edge = round(max(x, y) * min(width / x, height / y))
        physical = fitted_edge * self.canvas.devicePixelRatioF()
        return max(512, min(MAX_OVERVIEW_EDGE, ceil(physical * 1.25 / 128) * 128))

    def resolution_scale(self) -> int:
        return int(self.resolution_box.currentData())

    def is_close_view(self) -> bool:
        """Whether the view shows more than the overview frame holds."""
        frame = self._frame
        if (
            frame is None or frame.size == frame.output_size
            or frame.tone_levels is None or self._held is not None
        ):
            return False
        physical_zoom = (
            self.image_rect().width() * self.canvas.devicePixelRatioF() / frame.output_size[0]
        )
        return physical_zoom >= 0.55 and (self._zoom > 1.0 or physical_zoom >= 0.99999)

    def visible_detail(self) -> Region | None:
        """The next output window that a close view needs from the CPU, or None."""
        visible = self._detail_view()
        if visible is None or self._frame is None or self.dragging:
            return None
        return self._detail.next_window(visible, self._frame.output_size)

    def wants_detail(self, window: Region) -> bool:
        """Whether the view still lacks native pixels of ``window``."""
        visible = self._detail_view()
        return (
            visible is not None and self._frame is not None
            and self._detail.wants(window, visible, self._frame.output_size)
        )

    @property
    def draws_native_pixels(self) -> bool:
        """Whether the GPU scene draws close views itself, without tiles from the CPU."""
        gl = self._gl
        return gl is not None and self.canvas is gl and gl.native_ready

    def _detail_view(self) -> Region | None:
        """The visible output pixels when the CPU's native tiles show in them."""
        if not self.is_close_view() or self.draws_native_pixels:
            return None
        return self._visible_output()

    def _visible_output(self) -> Region | None:
        """Output pixels under the visible part of the canvas."""
        frame = self._frame
        if frame is None:
            return None
        image = self.image_rect()
        visible = image.intersected(QRectF(self.canvas.rect()))
        if visible.isEmpty():
            return None
        size = frame.output_size
        start = output_point(visible.topLeft(), image, size)
        end = output_point(visible.bottomRight(), image, size)
        left, top = max(0, floor(start.x())), max(0, floor(start.y()))
        right, bottom = min(size[0], ceil(end.x())), min(size[1], ceil(end.y()))
        if right <= left or bottom <= top:
            return None
        return Region(left, top, right - left, bottom - top)

    def scene_detail_request(self) -> tuple[GpuScene, Region, int] | None:
        """Scene, output window and step of the GPU detail grids this view still needs."""
        gl, frame = self._gl, self._frame
        if gl is None or self.canvas is not gl or frame is None or not gl.scene_active:
            return None
        if self._held is not None:
            return None
        scene = frame.gpu_scene
        visible = self._visible_output()
        image = self.image_rect()
        if scene is None or visible is None or image.isEmpty():
            return None
        output_per_pixel = frame.output_size[0] / (
            image.width() * self.canvas.devicePixelRatioF()
        )
        request = detail_request(scene, visible, output_per_pixel)
        if request is None:
            return None
        window, step = request
        current = gl.scene_detail
        if current is not None and current.covers(visible, step):
            return None
        return scene, window, step

    def set_scene_detail(self, detail: GpuDetail) -> None:
        if self._gl is not None:
            self._gl.set_scene_detail(detail)

    def _configure_canvas(self, canvas: QWidget) -> None:
        self._pages.addWidget(canvas)
        canvas.installEventFilter(self)

    def set_empty_hint(self, message: str) -> None:
        self._raster.hint.setText(message)

    def set_frame(self, frame: DisplayFrame | None, *, highlight_common: bool = False) -> None:
        previous = self._frame
        dropped = False
        self._held = None
        if frame is None or frame is not previous:
            self._line_drag = None
        self._neutral = self._blended = None
        if frame is not self._picture:
            self._picture, self._picture_view = frame, self._layer_view
        if frame is None or previous is None or frame.gpu_scene is not previous.gpu_scene:
            # A new scene shows its own grid; the preview window passes it again.
            dropped = self.dragging
            self._sky_drag = None
            self._sky_view = None
            self._view_before_drag = None
            self._ground_drag = None
            self._ground_analytic = False
        self._highlight_common = highlight_common
        self._frame = frame
        if frame is not None and highlight_common:
            self._frame = highlight_overlap(frame, self.photo_color)
        if (
            frame is None or previous is None or frame.output_size != previous.output_size
            or frame.tone_levels is not previous.tone_levels
        ):
            self.clear_detail()  # its tiles were normalized with the earlier picture's levels
        if frame is None or previous is None or frame.output_size != previous.output_size:
            self.fit()
        self._surface.setFocusPolicy(
            Qt.FocusPolicy.StrongFocus if frame is not None else Qt.FocusPolicy.NoFocus
        )
        self._update_keyboard_help()
        self.fit_button.setEnabled(frame is not None)
        self.actual_size_button.setEnabled(frame is not None)
        photo = frame is not None and frame.photo_levels is not None
        if photo and not self._tone_chosen and (previous is None or previous.photo_levels is None):
            assert frame is not None
            self.tone_box.setCurrentIndex(0 if photo_needs_stretch(frame) else 1)
        self.tone_box.setVisible(photo)
        self.neutral_box.setVisible(frame is not None and frame.shadow_level is not None)
        self.display_controls_changed.emit()
        self._select_canvas()
        self._update_rulers()
        if frame is not None and frame.gpu_scene is not None and self._ground_drag is None:
            self._show_ground(self._ground_offset)
        if dropped:
            self.drag_ended.emit(False)

    def set_vram_share(self, vram_share: float) -> None:
        """Set the share of video memory the GPU preview textures may hold."""
        self._vram_share = vram_share
        if self._gl is not None:
            self._gl.set_vram_share(vram_share)

    def set_gpu_enabled(self, enabled: bool) -> None:
        self._use_gpu = enabled and QApplication.platformName() not in {"minimal", "offscreen"}
        if not self._use_gpu:
            self.release_opengl()
        self._backend_reason = ""
        self._select_canvas()

    def _create_opengl(self) -> None:
        """Add the OpenGL page, or stay with the CPU preview when no context can be made.

        Qt recreates a shown window when its first OpenGL widget arrives, so the page is made
        before the window opens. Without a working context Qt could not paint that window.
        """
        if not QOpenGLContext().create():
            self._use_gpu = False
            self._backend_reason = "Qt could not create an OpenGL context."
            return
        gl = self._gl = OpenGLPreview(self.image_rect, self._paint_gl_overlay)
        gl.set_layer_view(self._layer_view)
        gl.set_vram_share(self._vram_share)
        gl.failed.connect(self._fallback, Qt.ConnectionType.QueuedConnection)
        gl.scene_lost.connect(self._scene_lost, Qt.ConnectionType.QueuedConnection)
        gl.resources_changed.connect(self._update_readout, Qt.ConnectionType.QueuedConnection)
        gl.native_lost.connect(self.view_changed, Qt.ConnectionType.QueuedConnection)
        self._configure_canvas(gl)

    def _select_canvas(self) -> None:
        frame = self._frame
        if frame is not None and self._use_gpu and self._gl is None:
            self._create_opengl()
        if frame is None:
            if self._gl is not None:
                self._gl.set_display(None, self.midtones.value() / 100)
            self._pages.setCurrentWidget(self._raster)
        elif self._gl is not None:
            self._pages.setCurrentWidget(self._gl)
        self._update_readout()
        self._update_display()

    @Slot()
    def _update_readout(self) -> None:
        frame = self._frame
        if frame is None:
            self._backend.clear()
            self._backend.hide()
            self._zoom_readout.clear()
            self._zoom_readout.hide()
            self._position_floating_bar()
            return
        self._backend.show()
        self._zoom_readout.show()
        zoom = 100 * self.image_rect().width() * self.canvas.devicePixelRatioF() / frame.output_size[0]
        self._zoom_readout.setText(f"{self.locale().toString(zoom, 'f', 1)}%")
        self._zoom_readout.setToolTip("Device pixels per output pixel, expressed as a percentage.")
        if frame.size == frame.output_size:
            source = "Native samples"
        elif (visible := self._detail_view()) is not None and self._detail.shows(visible):
            source = "Overview + native samples"
        else:
            source = "Overview"
        resources = None
        if self.canvas is self._gl and self._gl is not None and frame.gpu_scene is not None:
            if self._gl.scene_active and self._gl.native_drawn:
                source = "Overview + native samples"
            source = source.replace("Overview", "GPU mosaic")
            resources = self._gl.gpu_resources
        if resources is None:
            self._backend.setText(f"{self.backend} · {source}")
            scene_reason = self._gl.scene_reason if self._gl is not None else ""
            self._backend.setToolTip(self._backend_reason or scene_reason)
            return
        used, budget = format_bytes(resources.texture_bytes), format_bytes(resources.budget)
        self._backend.setText(f"{self.backend} · {source} · {used} / {budget}")
        self._backend.setToolTip(resources_text(resources))

    @Slot()
    def actual_size(self) -> None:
        frame = self._frame
        if frame is None:
            return
        width, height = frame.output_size
        canvas = self.canvas
        fit = min(canvas.width() / width, canvas.height() / height)
        if fit <= 0:
            return
        image = self.image_rect()
        center = QRectF(canvas.rect()).center()
        at = output_point(center, image, frame.output_size)
        scale = 1 / canvas.devicePixelRatioF()
        self._zoom = scale / fit
        self._pan = QPointF(
            (width / 2 - min(width, max(0, at.x()))) * scale,
            (height / 2 - min(height, max(0, at.y()))) * scale,
        )
        canvas.update()
        self.view_changed.emit()

    @Slot()
    def _check_context(self) -> None:
        if self._gl is not None and self._gl.isVisible() and not self._gl.isValid():
            self._gl.failed.emit("Qt could not create the OpenGL preview context.")

    def release_opengl(self) -> None:
        """Release the preview's resources on the UI thread before removing its widget."""
        if self._gl is None:
            return
        gl, self._gl = self._gl, None
        gl.release_resources()
        self._pages.setCurrentWidget(self._raster)
        self._pages.removeWidget(gl)
        gl.deleteLater()

    @Slot(str)
    def _fallback(self, reason: str) -> None:
        if self._gl is None or self.sender() is not self._gl:
            return
        self._hold_other_picture()
        self.set_gpu_enabled(False)
        self._backend_reason = reason
        self._update_readout()
        self.layered_scene_lost.emit()

    @Slot(str)
    def _scene_lost(self, _reason: str) -> None:
        self._hold_other_picture()
        self.layered_scene_lost.emit()

    def _hold_other_picture(self) -> None:
        """After a GPU failure the CPU picture is shown: hold it if the scene showed another one."""
        scene = self._frame.gpu_scene if self._frame is not None else None
        if self._held is not None or (
            scene is not None
            and (
                self._sky_view is not None
                or self._ground_analytic
                or (1 in scene.layers and self._ground_offset != scene.ground_offset)
                or self._layer_view != self._picture_view
            )
        ):
            self.hold_frame("old")

    @Slot()
    def _update_display(self) -> None:
        surface = self._gl if self.canvas is self._gl else self._raster
        assert surface is not None
        frame = self._frame
        preserve = frame is not None and frame.photo_levels is not None and (
            self.tone_box.currentIndex() == 1
        )
        self.midtones.setEnabled(frame is not None and not preserve)
        self.display_controls_changed.emit()
        midtones = self.midtones.value() / 100
        self._overlap_image = QImage()
        if (
            self._highlight_common
            and self.canvas is self._gl
            and frame is not None
            and frame.gpu_scene is not None
            and (overlap := overlap_layer(frame, midtones, preserve_tone=preserve)) is not None
        ):
            width, height = frame.size
            self._overlap_image = QImage(
                overlap.data, width, height, 4 * width, QImage.Format.Format_RGBA8888
            ).copy()
        shown = self._toned(frame, only=self._halpha[1]) if frame is not None else None
        surface.set_display(shown, midtones, preserve_tone=preserve, color=self.photo_color)

    @Slot()
    def fit(self) -> None:
        self._zoom = 1.0
        self._pan = QPointF()
        self._drag = None
        self._press = None
        self.canvas.unsetCursor()
        self.canvas.update()
        self.view_changed.emit()

    def image_rect(self) -> QRectF:
        if self._frame is None:
            return QRectF()
        width, height = self._frame.output_size
        view_width, view_height = self.canvas.width(), self.canvas.height()
        scale = self._zoom * min(view_width / width, view_height / height)
        width_on_screen, height_on_screen = width * scale, height * scale
        return QRectF(
            (view_width - width_on_screen) / 2 + self._pan.x(),
            (view_height - height_on_screen) / 2 + self._pan.y(),
            width_on_screen,
            height_on_screen,
        )

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if not isValid(self):
            return False
        pages = getattr(self, "_pages", None)
        if pages is not None and not isValid(pages):
            return False  # the surface outlives its page layout while the window is destroyed
        kind = event.type()
        if watched is self._surface and kind in (QEvent.Type.Resize, QEvent.Type.Show):
            self._position_floating_bar()
        if watched is self._gl and kind == QEvent.Type.Show:
            QTimer.singleShot(0, self._check_context)
        if self._frame is None:
            return super().eventFilter(watched, event)
        if (
            watched is self._surface and kind == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
        ):
            return self._key_event(event)
        if (
            watched is self._surface and kind == QEvent.Type.KeyRelease
            and isinstance(event, QKeyEvent) and event.key() == Qt.Key.Key_Space
        ):
            if not event.isAutoRepeat():
                self._space_held = False
                if self._drag is None:
                    if self._line_tool:
                        self.canvas.setCursor(Qt.CursorShape.CrossCursor)
                    else:
                        self.canvas.unsetCursor()
            return True
        if kind == QEvent.Type.FocusOut and watched is self._surface:
            self._space_held = False
        if watched is self._pages.currentWidget():
            if kind in (QEvent.Type.Resize, QEvent.Type.DevicePixelRatioChange):
                self.view_changed.emit()
            if isinstance(event, QWheelEvent):
                delta = event.angleDelta().y() or event.pixelDelta().y()
                self._zoom_at(min(12.0, max(-12.0, delta / 120)), event.position())
                return True
            if isinstance(event, QMouseEvent):
                if (
                    kind == QEvent.Type.MouseButtonPress
                    and event.button() == Qt.MouseButton.LeftButton
                ):
                    self._surface.setFocus(Qt.FocusReason.MouseFocusReason)
                return self._mouse_event(kind, event)
        return super().eventFilter(watched, event)

    def _key_event(self, event: QKeyEvent) -> bool:
        key = event.key()
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        direction = _ARROW_DIRECTIONS.get(key)
        if self._sky_drag is not None and key == Qt.Key.Key_Escape:
            self.cancel_sky_drag()
            return True
        if self._ground_drag is not None and key == Qt.Key.Key_Escape:
            self.cancel_ground_drag()
            return True
        if (
            self._line_tool
            and key == Qt.Key.Key_Escape
            and modifiers == Qt.KeyboardModifier.NoModifier
        ):
            if self._line_drag is not None:
                self._line_drag = None
                self.canvas.update()
            else:
                self.line_tool_cancelled.emit()
            return True
        if key == Qt.Key.Key_Space and not self._editing_crop:
            if not event.isAutoRepeat() and (self.can_drag_sky or self._line_tool):
                self._space_held = True
                if self._drag is None:
                    self.canvas.setCursor(Qt.CursorShape.OpenHandCursor)
            return True
        if self._editing_crop:
            if key == Qt.Key.Key_Escape and modifiers == Qt.KeyboardModifier.NoModifier:
                self.crop_cancelled.emit()
                return True
            if direction is not None and modifiers != Qt.KeyboardModifier.ControlModifier:
                if modifiers in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier):
                    self._nudge_crop(*direction, resize=modifiers == Qt.KeyboardModifier.ShiftModifier)
                    return True
                return False
        crop_pan = self._editing_crop and direction is not None and (
            modifiers == Qt.KeyboardModifier.ControlModifier
        )
        if not crop_pan and modifiers & (
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        ):
            return False
        if direction is not None:
            self._pan -= QPointF(*direction) * 32
            self.canvas.update()
            self.view_changed.emit()
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal, Qt.Key.Key_Minus):
            steps = -1 if key == Qt.Key.Key_Minus else 1
            self._zoom_at(steps, QRectF(self.canvas.rect()).center())
        elif key == Qt.Key.Key_Home:
            self.fit()
        else:
            return False
        return True

    def _nudge_crop(self, dx: int, dy: int, *, resize: bool) -> None:
        assert self._frame is not None and self._crop is not None
        edge = int(resize)
        self._crop_drag = None
        self._change_crop(adjust_crop(
            self._crop, dx, dy, self._frame.output_size, horizontal=edge, vertical=edge,
        ))

    def _change_crop(self, crop: Region) -> None:
        if crop != self._crop:
            self._crop = crop
            self.crop_changed.emit(crop)
            self.canvas.update()

    def _zoom_at(self, steps: float, anchor: QPointF) -> None:
        assert self._frame is not None
        canvas = self.canvas
        width, height = self._frame.output_size
        fit = min(canvas.width() / width, canvas.height() / height)
        physical = max(fit * canvas.devicePixelRatioF(), 1e-12)
        minimum = min(0.5, 0.5 / physical)
        limit = max(128.0, 4.0 / physical)
        zoom = min(limit, max(minimum, self._zoom * 1.2**steps))
        toward = anchor - QRectF(canvas.rect()).center()
        self._pan = toward + (self._pan - toward) * (zoom / self._zoom)
        self._zoom = zoom
        canvas.update()
        self.view_changed.emit()

    def _mouse_event(self, kind: QEvent.Type, event: QMouseEvent) -> bool:
        if self._editing_crop and self._crop is not None and self._edit_crop(kind, event):
            return True
        if self._line_tool and self._line_event(kind, event):
            return True
        if not self._editing_crop and self._sky_drag is None and self._guide_event(kind, event):
            return True
        if self._sky_drag_event(kind, event):
            return True
        if kind == QEvent.Type.MouseMove and self._drag is not None:
            self._pan += event.position() - self._drag
            self._drag = event.position()
            self.canvas.update()
            self.view_changed.emit()
            return True
        if event.button() in _PAN_BUTTONS:
            if kind == QEvent.Type.MouseButtonPress:
                self._drag = event.position()
                self._press = event.position()
                self.canvas.setCursor(Qt.CursorShape.ClosedHandCursor)
                return True
            if kind == QEvent.Type.MouseButtonRelease:
                if (
                    event.button() == Qt.MouseButton.LeftButton
                    and self._press is not None
                    and (event.position() - self._press).manhattanLength()
                    < QApplication.startDragDistance()
                ):
                    self._pick_outline(event.position())
                self._press = None
                self._drag = None
                if self._space_held:
                    self.canvas.setCursor(Qt.CursorShape.OpenHandCursor)
                elif self._line_tool:
                    self.canvas.setCursor(Qt.CursorShape.CrossCursor)
                else:
                    self.canvas.unsetCursor()
                return True
            if kind == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
                self.fit()
                return True
        return False

    def _line_event(self, kind: QEvent.Type, event: QMouseEvent) -> bool:
        if self._drag is not None:
            return False
        if self._line_drag is not None:
            if kind == QEvent.Type.MouseMove:
                self._line_drag = self._line_drag[0], event.position()
                self.canvas.update()
                return True
            if (
                kind == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
            ):
                start, _ = self._line_drag
                end = event.position()
                self._line_drag = None
                self.canvas.update()
                if hypot(end.x() - start.x(), end.y() - start.y()) >= _MIN_LINE_PX:
                    self.line_drawn.emit(self._output_pixel(start), self._output_pixel(end))
                return True
            return True
        if kind == QEvent.Type.MouseButtonDblClick or event.button() == Qt.MouseButton.RightButton:
            return True
        if (
            kind == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and not self._space_held
        ):
            self._line_drag = event.position(), event.position()
            self.canvas.update()
            return True
        if kind == QEvent.Type.MouseMove and not event.buttons():
            if not self._space_held:
                self.canvas.setCursor(Qt.CursorShape.CrossCursor)
            return True
        return False

    def _edit_crop(self, kind: QEvent.Type, event: QMouseEvent) -> bool:
        frame, crop = self._frame, self._crop
        assert frame is not None and crop is not None
        image = self.image_rect()
        point = event.position()
        if kind == QEvent.Type.MouseMove and self._crop_drag is not None:
            area = self._crop_drag.update(output_point(point, image, frame.output_size), frame.output_size)
            self._change_crop(area)
            return True
        if kind == QEvent.Type.MouseMove and self._drag is None:
            handle = CropDrag.begin(crop, point, image, frame.output_size)
            cursor = Qt.CursorShape.ArrowCursor
            if handle is not None:
                if handle.horizontal and handle.vertical:
                    cursor = (
                        Qt.CursorShape.SizeFDiagCursor if handle.horizontal == handle.vertical
                        else Qt.CursorShape.SizeBDiagCursor
                    )
                elif handle.horizontal:
                    cursor = Qt.CursorShape.SizeHorCursor
                elif handle.vertical:
                    cursor = Qt.CursorShape.SizeVerCursor
                else:
                    cursor = Qt.CursorShape.SizeAllCursor
            self.canvas.setCursor(cursor)
        if event.button() == Qt.MouseButton.LeftButton:
            if kind == QEvent.Type.MouseButtonPress:
                self._crop_drag = CropDrag.begin(crop, point, image, frame.output_size)
                return self._crop_drag is not None
            if kind == QEvent.Type.MouseButtonRelease and self._crop_drag is not None:
                self._crop_drag = None
                return True
        return False

    def _paint_gl_overlay(self) -> None:
        if (
            self._crop is not None
            or bool(self._detail.regions)
            or self._outlines_visible
            or self.grid_box.isChecked()
            or self.horizon_box.isChecked()
            or self.frame_box.isChecked()
            or self._guides
            or self._guide_drag is not None
            or self._line_tool
            or not self._overlap_image.isNull()
        ):
            painter = QPainter(self.canvas)
            try:
                self.paint_overlay(painter)
            finally:
                painter.end()

    def _paint_lines(self, painter: QPainter, image: QRectF) -> None:
        if not self._line_tool or self._sky_view is not None or self._frame is None:
            return
        if image.isEmpty():
            return
        width, height = self._frame.output_size
        sx, sy = image.width() / width, image.height() / height
        segments: list[tuple[QPointF, QPointF, str]] = []
        for ends, kind in self._lines:
            if ends is None:
                continue
            (x0, y0), (x1, y1) = ends
            segments.append((
                QPointF(image.x() + (x0 + 0.5) * sx, image.y() + (y0 + 0.5) * sy),
                QPointF(image.x() + (x1 + 0.5) * sx, image.y() + (y1 + 0.5) * sy),
                kind,
            ))
        if self._line_drag is not None:
            start, end = self._line_drag
            vertical = abs(end.y() - start.y()) >= abs(end.x() - start.x())
            segments.append((start, end, "vertical" if vertical else "horizontal"))
        if not segments:
            return
        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            for start, end, kind in segments:
                ink = _VERTICAL_INK if kind == "vertical" else _HORIZONTAL_INK
                painter.setPen(
                    QPen(QColor(0, 0, 0, 200), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                )
                painter.drawLine(start, end)
                painter.setPen(QPen(ink, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(start, end)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(0, 0, 0, 200))
                painter.drawEllipse(start, 4.0, 4.0)
                painter.drawEllipse(end, 4.0, 4.0)
                painter.setBrush(ink)
                painter.drawEllipse(start, 2.5, 2.5)
                painter.drawEllipse(end, 2.5, 2.5)
        finally:
            painter.restore()

    def _paint_export_frame(
        self, painter: QPainter, image: QRectF, size: tuple[int, int], *, line: bool
    ) -> None:
        """The edge of the exported picture, unless the crop editor draws it, and its size."""
        painter.save()
        try:
            if line and image.width() > 2 and image.height() > 2:
                edge = image.adjusted(1, 1, -1, -1)
                painter.setPen(QPen(QColor(0, 0, 0, 160), 3))
                painter.drawRect(edge)
                painter.setPen(QPen(QColor(231, 249, 255, 220), 1.3, Qt.PenStyle.DashLine))
                painter.drawRect(edge)
            if image.width() < 120:
                return
            visible = image.intersected(QRectF(self.canvas.rect()))
            if visible.isEmpty():
                return
            width, height = size
            megapixels = width * height / 1e6
            decimals = 0 if megapixels >= 10 else 1
            text = f"{self.locale().toString(megapixels, 'f', decimals)} MP"
            font = painter.font()
            if font.pointSizeF() > 0:
                font.setPointSizeF(max(8.0, font.pointSizeF() * 0.9))
                painter.setFont(font)
            metrics = painter.fontMetrics()
            pad_x, pad_y = 6.0, 2.0
            box = QRectF(
                visible.left() + 8.0,
                visible.top() + 8.0,
                metrics.horizontalAdvance(text) + 2 * pad_x,
                metrics.height() + 2 * pad_y,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 160))
            painter.drawRoundedRect(box, 3.0, 3.0)
            painter.setPen(QColor(231, 249, 255, 235))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        finally:
            painter.restore()

    def paint_overlay(self, painter: QPainter) -> None:
        if self._frame is None:
            return
        image = self.image_rect()
        size = self._frame.output_size
        # The overlap belongs to the computed picture, not to a dragged or switched view.
        if (
            not self._overlap_image.isNull()
            and self._sky_view is None
            and not self._ground_analytic
            and self._layer_view == self._picture_view
        ):
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(image, self._overlap_image)
            painter.restore()
        if (visible := self._detail_view()) is not None:
            preserve = self._frame.photo_levels is not None and self.tone_box.currentIndex() == 1
            for region, tile in self._detail.images(
                visible, self.midtones.value() / 100, preserve, self._highlight_common,
                self.photo_color, self._halpha,
            ):
                rect = screen_rect(region, image, size)
                painter.fillRect(rect, QColor(*BACKGROUND_RGB))
                painter.drawImage(rect, tile)
        self._paint_guides(painter, image)
        self._paint_lines(painter, image)
        # Detector outlines belong to the preview grid, not to a dragged view.
        if (
            self._outlines_visible and self._outline_paths and not image.isEmpty()
            and self._sky_view is None
        ):
            painter.save()
            painter.setClipRect(image)
            transform = QTransform().translate(image.x(), image.y()).scale(
                image.width() / size[0], image.height() / size[1]
            )
            for source, path in self._outline_paths.items():
                selected = source == self._selected_outline
                edge = transform.map(path)
                painter.setPen(QPen(QColor(0, 0, 0, 210), 4 if selected else 3))
                painter.drawPath(edge)
                painter.setPen(QPen(QColor(255, 225, 123) if selected else self.outline_color(source),
                                    2 if selected else 1.3,
                                    Qt.PenStyle.SolidLine if selected else Qt.PenStyle.DashLine))
                painter.drawPath(edge)
            painter.restore()
        if image.isEmpty():
            return
        if self._crop is None or self._crop == Region(0, 0, *size) and not self._editing_crop:
            if self.frame_box.isChecked() and self._sky_view is None:
                self._paint_export_frame(painter, image, size, line=True)
            return
        bounds = screen_rect(self._crop, image, size)
        ink = QColor(231, 249, 255, 255 if self._editing_crop else 175)
        if self._editing_crop:
            outside, inside = QPainterPath(), QPainterPath()
            outside.addRect(image)
            inside.addRect(bounds)
            painter.fillPath(outside.subtracted(inside), QColor(0, 0, 0, 96))
        if bounds.width() > 2 and bounds.height() > 2:
            stroke = bounds.adjusted(1, 1, -1, -1)
            painter.setPen(QPen(QColor(0, 0, 0, 200), 3))
            painter.drawRect(stroke)
            painter.setPen(QPen(ink, 1.5))
            painter.drawRect(stroke)
        if self._editing_crop:
            left, middle, right = bounds.left(), bounds.center().x(), bounds.right()
            top, center, bottom = bounds.top(), bounds.center().y(), bounds.bottom()
            for x, y in (
                (left, top), (middle, top), (right, top), (left, center), (right, center),
                (left, bottom), (middle, bottom), (right, bottom),
            ):
                painter.fillRect(QRectF(x - 3, y - 3, 6, 6), QColor(12, 20, 26))
                painter.fillRect(QRectF(x - 2, y - 2, 4, 4), ink)
            if self.frame_box.isChecked():
                cropped = (self._crop.width, self._crop.height)
                self._paint_export_frame(painter, bounds, cropped, line=False)
