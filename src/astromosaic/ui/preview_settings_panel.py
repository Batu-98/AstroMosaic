"""Collapsible preview side panel for projection, light, and ground settings."""

from __future__ import annotations

from dataclasses import replace
from typing import cast

from PySide6.QtCore import QSettings, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.geometry import SkyProjection
from astromosaic.photometry.photo_settings import (
    BRIGHTNESS_LABELS,
    EXPOSURE_LABELS,
    BrightnessMode,
    ExposureMode,
)
from astromosaic.pipeline.mosaic import reprojected_grid
from astromosaic.storage.project import MosaicProject

_PROJECTIONS: tuple[tuple[str, SkyProjection], ...] = (
    ("TAN (Gnomonic)", "TAN"),
    ("ZEA (Zenithal equal area)", "ZEA"),
    ("STG (Stereographic)", "STG"),
    ("CAR (Equirectangular)", "CAR"),
    ("CEA (Cylindrical equal area)", "CEA"),
    ("MER (Mercator)", "MER"),
    ("Panini (no FITS WCS)", "PANINI"),
)

_PROJECTION_TOOLTIP = (
    "Rotation turns the image plane for TAN, ZEA and STG and turns the sky about "
    "the center for the cylindrical CAR, CEA and MER grids and for Panini. "
    "Panini exports carry no celestial WCS."
)

_SIDE_PANEL_SECTION_PREFIX = "preview/sidePanel"


class GroundOffsetFields:
    """Shared yaw, pitch, roll, and EV fields that preserve untouched finer values."""

    def __init__(self, parent: QWidget, form: QFormLayout) -> None:
        self.angles: dict[str, QDoubleSpinBox] = {}
        self._kept: dict[str, tuple[float, float]] = {}
        for name, tip in (
            ("Yaw", "Moves the ground right (positive) or left."),
            ("Pitch", "Moves the ground up (positive) or down."),
            ("Roll", "Turns the ground counterclockwise (positive) or clockwise."),
        ):
            box = self._box(parent, -180.0, 180.0, "°", tip)
            box.setWrapping(True)
            box.setAccessibleName(f"Ground {name.lower()}")
            form.addRow(f"Ground {name.lower()}", box)
            self.angles[name.lower()] = box
        self.ev = self._box(parent, -6.0, 6.0, " EV", "Brightens or darkens the ground layer.")
        self.ev.setAccessibleName("Ground exposure")
        form.addRow("Ground exposure", self.ev)
        self.reset_button = QPushButton("Reset to automatic")
        self.reset_button.setToolTip("Return the ground to its automatic placement and exposure.")
        form.addRow(self.reset_button)

    @staticmethod
    def _box(parent: QWidget, low: float, high: float, suffix: str, tip: str) -> QDoubleSpinBox:
        box = QDoubleSpinBox(parent)
        box.setLocale(parent.locale())
        box.setRange(low, high)
        box.setDecimals(2)
        box.setSingleStep(0.01)
        box.setSuffix(suffix)
        box.setToolTip(tip)
        return box

    def boxes(self) -> dict[str, QDoubleSpinBox]:
        return {**self.angles, "ev": self.ev}

    def set_offset(self, offset: GroundOffset) -> None:
        """Populate fields from a saved offset without emitting valueChanged."""
        self._kept = {}
        for name, box in self.boxes().items():
            raw = float(getattr(offset, name))
            with QSignalBlocker(box):
                box.setValue(raw)
            self._kept[name] = (raw, box.value())

    def reset(self) -> None:
        """Zero all ground fields and clear any kept finer values."""
        for box in self.boxes().values():
            with QSignalBlocker(box):
                box.setValue(0.0)
        self._kept = dict.fromkeys(self._kept, (0.0, 0.0))

    def offset(self, previous: GroundOffset) -> GroundOffset:
        """Return the typed GroundOffset, keeping saved values for untouched fields."""
        boxes = self.boxes()

        def value(name: str) -> float:
            saved, shown = self._kept.get(name, (0.0, 0.0))
            typed = boxes[name].value()
            return saved if typed == shown else typed

        typed = GroundOffset(value("yaw"), value("pitch"), value("roll"), value("ev"))
        return previous if typed == previous else typed.normalized()


class _CollapsibleSection(QWidget):
    """A titled section whose body collapses and persists its state in QSettings."""

    def __init__(
        self,
        title: str,
        key: str,
        preferences: QSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._key = f"{_SIDE_PANEL_SECTION_PREFIX}/{key}"
        self._preferences = preferences
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.toggle = QToolButton(self)
        self.toggle.setText(title)
        self.toggle.setCheckable(True)
        self.toggle.setAutoRaise(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle.setAccessibleName(f"{title} section")
        layout.addWidget(self.toggle)

        self.body = QWidget(self)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(12, 0, 0, 4)
        self.body_layout.setSpacing(4)
        layout.addWidget(self.body)

        expanded = (
            bool(preferences.value(self._key, True, type=bool)) if preferences is not None else True
        )
        self.toggle.setChecked(expanded)
        self._apply_expanded(expanded)
        self.toggle.toggled.connect(self._toggled)

    def _apply_expanded(self, expanded: bool) -> None:
        self.toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.body.setVisible(expanded)

    def _toggled(self, expanded: bool) -> None:
        self._apply_expanded(expanded)
        if self._preferences is not None:
            self._preferences.setValue(self._key, expanded)


class PreviewSettingsPanel(QWidget):
    """Right-hand Preview panel for projection, light, and ground layer settings."""

    changed = Signal(object)
    mosaic_settings_requested = Signal()
    export_requested = Signal()

    def __init__(
        self,
        preferences: QSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = MosaicProject()
        self._projection_keeps_grid = True
        self._panini_kept: tuple[float, float] = (1.0, 1.0)
        self.setMinimumWidth(240)
        self.setMaximumWidth(320)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 0, 0, 0)
        outer.setSpacing(6)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget(scroll)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 4, 0)
        content_layout.setSpacing(8)

        # Projection section
        self.projection_section = _CollapsibleSection("Projection", "projection", preferences, self)
        proj_form = QFormLayout()
        proj_form.setContentsMargins(0, 0, 0, 0)
        self.projection = QComboBox(self.projection_section.body)
        self.projection.setAccessibleName("Sky projection")
        self.projection.setToolTip(_PROJECTION_TOOLTIP)
        for label, code in _PROJECTIONS:
            self.projection.addItem(label, code)
        proj_form.addRow("Sky projection", self.projection)

        self.panini_distance = QDoubleSpinBox(self.projection_section.body)
        self.panini_distance.setLocale(self.locale())
        self.panini_distance.setRange(0.0, 4.0)
        self.panini_distance.setDecimals(2)
        self.panini_distance.setSingleStep(0.1)
        self.panini_distance.setAccessibleName("Panini distance")
        self.panini_distance.setToolTip(
            "0 is rectilinear and 1 the classic Panini; other values from 0 to 4 give the "
            "vedutismo family. Used by Panini grids only."
        )
        proj_form.addRow("Panini distance", self.panini_distance)
        self._projection_form = proj_form
        self.projection_section.body_layout.addLayout(proj_form)
        content_layout.addWidget(self.projection_section)

        # Light section
        self.light_section = _CollapsibleSection("Light", "light", preferences, self)
        light_form = QFormLayout()
        light_form.setContentsMargins(0, 0, 0, 0)
        self.photo_exposure = QComboBox(self.light_section.body)
        self.photo_exposure.setAccessibleName("Exposure")
        self.photo_exposure.setToolTip("Enter manual EV per panel in Panel Settings.")
        for choice, label in EXPOSURE_LABELS.items():
            self.photo_exposure.addItem(label, choice)
        light_form.addRow("Exposure", self.photo_exposure)

        self.photo_brightness = QComboBox(self.light_section.body)
        self.photo_brightness.setAccessibleName("Brightness matching")
        for brightness, label in BRIGHTNESS_LABELS.items():
            self.photo_brightness.addItem(label, brightness)
        light_form.addRow("Brightness", self.photo_brightness)

        self.photo_vignetting = QCheckBox("Vignetting", self.light_section.body)
        self.photo_vignetting.setToolTip("Fit the lens falloff toward the frame corners.")
        light_form.addRow(self.photo_vignetting)

        self.photo_gradient = QCheckBox("Sky gradient", self.light_section.body)
        self.photo_gradient.setToolTip("Fit a sky brightness slope across each panel.")
        light_form.addRow(self.photo_gradient)

        self.light_section.body_layout.addLayout(light_form)
        content_layout.addWidget(self.light_section)

        # Ground section
        self.ground_section = _CollapsibleSection("Ground", "ground", preferences, self)
        self.ground_controls = QWidget(self.ground_section.body)
        ground_form = QFormLayout(self.ground_controls)
        ground_form.setContentsMargins(0, 0, 0, 0)
        self.ground_fields = GroundOffsetFields(self.ground_controls, ground_form)
        self.ground_angles = self.ground_fields.angles
        self.ground_ev = self.ground_fields.ev
        self.reset_ground = self.ground_fields.reset_button
        self.ground_section.body_layout.addWidget(self.ground_controls)

        self.ground_note = QLabel(
            "Run Align in Sky + Ground mode to place the ground layer.",
            self.ground_section.body,
        )
        self.ground_note.setWordWrap(True)
        self.ground_section.body_layout.addWidget(self.ground_note)
        content_layout.addWidget(self.ground_section)

        content_layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        self.settings_button = QPushButton("Mosaic Settings…", self)
        self.settings_button.clicked.connect(self.mosaic_settings_requested)
        outer.addWidget(self.settings_button)

        self.export_button = QPushButton("Export Mosaic…", self)
        self.export_button.clicked.connect(self.export_requested)
        outer.addWidget(self.export_button)

        self.projection.currentIndexChanged.connect(self._projection_changed)
        self.panini_distance.valueChanged.connect(self._projection_changed)
        self.photo_exposure.currentIndexChanged.connect(self._light_changed)
        self.photo_brightness.currentIndexChanged.connect(self._brightness_changed)
        self.photo_vignetting.toggled.connect(self._light_changed)
        self.photo_gradient.toggled.connect(self._light_changed)
        for box in self.ground_fields.boxes().values():
            box.valueChanged.connect(self._ground_changed)
        self.reset_ground.clicked.connect(self._reset_ground_clicked)

        self.set_project(self._project)

    def set_projection_keeps_grid(self, keeps_grid: bool) -> None:
        self._projection_keeps_grid = keeps_grid

    def set_project(self, project: MosaicProject) -> None:
        """Update all panel fields from project without emitting changed."""
        self._project = project
        with QSignalBlocker(self.projection), QSignalBlocker(self.panini_distance):
            self.projection.setCurrentIndex(self.projection.findData(project.render.projection))
            self.panini_distance.setValue(project.render.panini_distance)
        self._panini_kept = (project.render.panini_distance, self.panini_distance.value())
        self._projection_form.setRowVisible(
            self.panini_distance, project.render.projection == "PANINI"
        )

        photo = project.photo_settings
        with (
            QSignalBlocker(self.photo_exposure),
            QSignalBlocker(self.photo_brightness),
            QSignalBlocker(self.photo_vignetting),
            QSignalBlocker(self.photo_gradient),
        ):
            self.photo_exposure.setCurrentIndex(self.photo_exposure.findData(photo.exposure))
            self.photo_brightness.setCurrentIndex(self.photo_brightness.findData(photo.brightness))
            self.photo_vignetting.setChecked(photo.vignetting)
            self.photo_gradient.setChecked(photo.gradient)
        self._update_tonal_terms()

        sky_ground = project.workflow == "sky-ground"
        self.ground_section.setVisible(sky_ground)
        available = sky_ground and project.current_ground_solution() is not None
        self.ground_controls.setEnabled(available)
        self.ground_note.setVisible(not available)
        self.ground_fields.set_offset(project.ground_offset)

    def _update_tonal_terms(self) -> None:
        standard = self.photo_brightness.currentData() == "standard"
        self.photo_vignetting.setEnabled(standard)
        self.photo_gradient.setEnabled(standard)

    def _projection_changed(self) -> None:
        projection = cast(SkyProjection, self.projection.currentData())
        self._projection_form.setRowVisible(self.panini_distance, projection == "PANINI")
        saved_panini, shown_panini = self._panini_kept
        typed_panini = self.panini_distance.value()
        panini = saved_panini if typed_panini == shown_panini else typed_panini

        previous = self._project
        if previous.auto_frame_preview:
            render = replace(previous.render, projection=projection, panini_distance=panini)
            updated = replace(previous, render=render)
        elif self._projection_keeps_grid:
            render = reprojected_grid(previous.render, projection, panini)
            updated = replace(previous, render=render)
        else:
            render = replace(previous.render, projection=projection, panini_distance=panini)
            updated = replace(previous, render=render, auto_frame_preview=True)

        if updated != previous:
            self._project = updated
            self.changed.emit(updated)

    def _brightness_changed(self) -> None:
        self._update_tonal_terms()
        self._light_changed()

    def _light_changed(self) -> None:
        previous = self._project
        photo = replace(
            previous.photo_settings,
            exposure=cast(ExposureMode, self.photo_exposure.currentData()),
            brightness=cast(BrightnessMode, self.photo_brightness.currentData()),
            vignetting=self.photo_vignetting.isChecked(),
            gradient=self.photo_gradient.isChecked(),
        )
        if photo != previous.photo_settings:
            updated = replace(previous, photo_settings=photo)
            self._project = updated
            self.changed.emit(updated)

    def _ground_changed(self) -> None:
        previous = self._project
        offset = self.ground_fields.offset(previous.ground_offset)
        if offset != previous.ground_offset:
            updated = replace(previous, ground_offset=offset)
            self._project = updated
            self.changed.emit(updated)

    def _reset_ground_clicked(self) -> None:
        self.ground_fields.reset()
        previous = self._project
        if not previous.ground_offset.is_zero:
            updated = replace(previous, ground_offset=GroundOffset())
            self._project = updated
            self.changed.emit(updated)
