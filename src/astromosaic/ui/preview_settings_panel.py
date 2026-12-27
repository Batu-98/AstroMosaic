"""Collapsible preview side inspector for display/histogram, visual projections, light, and ground."""

from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING, cast

from PySide6.QtCore import QSettings, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.display import DEFAULT_MIDTONES, MAX_MIDTONES, MIN_MIDTONES, DisplayFrame
from astromosaic.photometry.halpha_settings import HalphaSettings
from astromosaic.photometry.photo import MAX_COLOR, NEUTRAL_COLOR, PhotoColor
from astromosaic.photometry.photo_settings import (
    BRIGHTNESS_LABELS,
    EXPOSURE_LABELS,
    BrightnessMode,
    ExposureMode,
)
from astromosaic.pipeline.framing import (
    MAX_TAN_DISTANCE_DEG,
    GridRefit,
    SkyField,
    panini_width,
    recommend_projection,
)
from astromosaic.pipeline.mosaic import reprojected_grid
from astromosaic.storage.project import ONLY_HALPHA, MosaicProject
from astromosaic.ui.icons import ui_icon
from astromosaic.ui.preview_state import same_view
from astromosaic.ui.widgets import (
    NEUTRAL_SHADOWS_TOOLTIP,
    CollapsibleSection,
    ProjectionCardPicker,
    StretchHistogram,
    ToggleSwitch,
    projection_choice,
)

if TYPE_CHECKING:
    from astromosaic.ui.sky_viewport import SkyViewport

_THRESHOLD_STEP = 0.5  # of the H-alpha noise threshold
_EXPOSURE_TOOLTIP = (
    "Match panel exposures automatically from camera metadata, or enter manual EV per panel in Panel Inspector."
)
_BRIGHTNESS_TOOLTIP = (
    "Equalize brightness across overlapping panels (Standard fits gains and sky background; Off keeps raw levels)."
)

_AUTO_COLOR_TOOLTIP = (
    "Set the color of the whole panorama from its own stars, whose true colors the star "
    "catalog knows. Changes photos only."
)

_SIDE_PANEL_SECTION_PREFIX = "preview/sidePanel"


class PhotoColorFields:
    """Temperature and tint as sliders with a number beside them."""

    def __init__(self, parent: QWidget, form: QFormLayout) -> None:
        self.sliders: dict[str, QSlider] = {}
        self.boxes: dict[str, QSpinBox] = {}
        for name, tip in (
            ("Temperature", "Makes the photo more blue (negative) or more amber (positive)."),
            ("Tint", "Makes the photo more green (negative) or more magenta (positive)."),
        ):
            slider = QSlider(Qt.Orientation.Horizontal, parent)
            slider.setAccessibleName(f"Photo {name.lower()} slider")
            box = QSpinBox(parent)
            box.setAccessibleName(f"Photo {name.lower()}")
            box.setKeyboardTracking(False)  # a typed number counts once, when it is complete
            for field in (slider, box):
                field.setRange(-MAX_COLOR, MAX_COLOR)
                field.setToolTip(f"{tip} It follows at once and changes photos only.")
            row = QHBoxLayout()
            row.setSpacing(6)
            row.addWidget(slider, 1)
            row.addWidget(box)
            form.addRow(name, row)
            self.sliders[name.lower()], self.boxes[name.lower()] = slider, box

    @property
    def held(self) -> bool:
        return any(slider.isSliderDown() for slider in self.sliders.values())

    def color(self) -> PhotoColor:
        return PhotoColor(self.boxes["temperature"].value(), self.boxes["tint"].value())

    def set_color(self, color: PhotoColor) -> None:
        for name in self.sliders:
            self.show_value(name, getattr(color, name))

    def show_value(self, name: str, value: int) -> None:
        """Show ``value`` in both widgets without a signal."""
        for field in (self.sliders[name], self.boxes[name]):
            with QSignalBlocker(field):
                field.setValue(value)


class HalphaFields:
    """The blend of the H-alpha light as sliders with a number beside them."""

    def __init__(self, parent: QWidget, form: QFormLayout) -> None:
        self.sliders: dict[str, QSlider] = {}
        self.boxes: dict[str, QSpinBox | QDoubleSpinBox] = {}
        box: QSpinBox | QDoubleSpinBox
        for name, label, (low, high), tip in (
            (
                "strength", "Strength", (0, 100),
                "How much of the H-alpha light goes into red. It follows at once.",
            ),
            (
                "threshold", "Noise threshold", (0, 10),
                "Light fainter than this many times the noise is left out. It follows at once.",
            ),
            (
                "star_light", "Star light", (-100, 100),
                "Raise it when stars keep red halos, lower it when they show dark rings. "
                "It starts a new preview.",
            ),
        ):  # fmt: skip
            slider = QSlider(Qt.Orientation.Horizontal, parent)
            slider.setAccessibleName(f"H-alpha {label.lower()} slider")
            slider.setRange(low, high)
            if name == "threshold":  # the slider counts the steps
                box = QDoubleSpinBox(parent)
                box.setRange(low * _THRESHOLD_STEP, high * _THRESHOLD_STEP)
                box.setSingleStep(_THRESHOLD_STEP)
                box.setDecimals(1)
            else:
                box = QSpinBox(parent)
                box.setRange(low, high)
                box.setSuffix(" %")
            box.setAccessibleName(f"H-alpha {label.lower()}")
            box.setKeyboardTracking(False)
            for field in (slider, box):
                field.setToolTip(tip)
            row = QHBoxLayout()
            row.setSpacing(6)
            row.addWidget(slider, 1)
            row.addWidget(box)
            form.addRow(label, row)
            self.sliders[name], self.boxes[name] = slider, box

    @property
    def held(self) -> bool:
        return any(slider.isSliderDown() for slider in self.sliders.values())

    def settings(self) -> HalphaSettings:
        """What the sliders show."""
        return HalphaSettings(
            self.sliders["strength"].value(),
            self.sliders["threshold"].value() * _THRESHOLD_STEP,
            self.sliders["star_light"].value(),
        )

    def set_settings(self, settings: HalphaSettings) -> None:
        self.show_value("strength", settings.strength)
        self.show_value("threshold", round(settings.threshold / _THRESHOLD_STEP))
        self.show_value("star_light", settings.star_light)

    def show_value(self, name: str, position: int) -> None:
        """Show a slider position in both widgets without a signal."""
        slider, box = self.sliders[name], self.boxes[name]
        with QSignalBlocker(slider), QSignalBlocker(box):
            slider.setValue(position)
            if isinstance(box, QDoubleSpinBox):
                box.setValue(position * _THRESHOLD_STEP)
            else:
                box.setValue(position)

    def position(self, name: str, value: float) -> int:
        """The slider position of a typed number."""
        return round(value / _THRESHOLD_STEP) if name == "threshold" else round(value)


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
        self.reset_button.setProperty("subtle", True)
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


class PreviewSettingsPanel(QFrame):
    """Right-hand Preview inspector for display/histogram, projection, light, and ground."""

    changed = Signal(object)
    color_moved = Signal(object)  # the photo color during a slider drag, not yet saved
    # The H-alpha blend to show, not yet saved, and whether its light is shown alone.
    halpha_moved = Signal(object, bool)
    mosaic_settings_requested = Signal()
    export_requested = Signal()

    def __init__(
        self,
        preferences: QSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("previewInspector")
        self._project = MosaicProject()
        self._projection_keeps_grid = True
        self._refit: GridRefit | None = None
        self._refit_project = self._project
        self._field: SkyField | None = None
        self._field_project = self._project
        self._panini_kept: tuple[float, float] = (1.0, 1.0)
        self._viewport: SkyViewport | None = None
        self._frame: DisplayFrame | None = None
        self.setMinimumWidth(276)
        self.setMaximumWidth(336)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        header.setSpacing(6)
        title = QLabel("Inspector", self)
        title.setProperty("sectionTitle", True)
        header.addWidget(title)
        header.addStretch(1)
        self.pending_badge = QLabel("Updating…", self)
        self.pending_badge.setProperty("badgeState", "active")
        self.pending_badge.setVisible(False)
        header.addWidget(self.pending_badge)
        outer.addLayout(header)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget(scroll)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 2, 0)
        content_layout.setSpacing(8)

        # Display & Histogram section (shown when bound to a SkyViewport)
        self.display_section = CollapsibleSection(
            "Display & Stretch",
            settings_key=f"{_SIDE_PANEL_SECTION_PREFIX}/display",
            preferences=preferences,
            default_expanded=True,
            tooltip="Live luminance histogram, non-destructive display stretch, tone, and preview scale.",
            parent=self,
        )
        self.histogram = StretchHistogram(self.display_section.body)
        self.display_section.body_layout.addWidget(self.histogram)

        stretch_row = QHBoxLayout()
        stretch_row.setContentsMargins(0, 0, 0, 0)
        stretch_row.setSpacing(6)
        stretch_lbl = QLabel("Stretch", self.display_section.body)
        stretch_lbl.setProperty("fieldLabel", True)
        self.stretch_slider = QSlider(Qt.Orientation.Horizontal, self.display_section.body)
        self.stretch_slider.setRange(MIN_MIDTONES, MAX_MIDTONES)
        self.stretch_slider.setValue(DEFAULT_MIDTONES)
        self.stretch_slider.setAccessibleName("Inspector preview stretch")
        self.stretch_slider.setToolTip(
            "Adjust preview midtones to inspect faint sky signal without changing exported pixels."
        )
        self.stretch_value = QLabel(f"{DEFAULT_MIDTONES}%", self.display_section.body)
        self.stretch_value.setProperty("muted", True)
        self.stretch_value.setMinimumWidth(34)
        self.stretch_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.reset_stretch_button = QToolButton(self.display_section.body)
        self.reset_stretch_button.setIcon(ui_icon("reset", size=14))
        self.reset_stretch_button.setAccessibleName("Reset preview stretch")
        self.reset_stretch_button.setToolTip(f"Reset preview stretch to default ({DEFAULT_MIDTONES}%).")
        self.reset_stretch_button.clicked.connect(
            lambda: self.stretch_slider.setValue(DEFAULT_MIDTONES)
        )
        stretch_row.addWidget(stretch_lbl)
        stretch_row.addWidget(self.stretch_slider, 1)
        stretch_row.addWidget(self.stretch_value)
        stretch_row.addWidget(self.reset_stretch_button)
        self.display_section.body_layout.addLayout(stretch_row)

        display_form = QFormLayout()
        display_form.setContentsMargins(0, 0, 0, 0)
        display_form.setVerticalSpacing(6)
        display_form.setHorizontalSpacing(8)
        self.display_tone = QComboBox(self.display_section.body)
        self.display_tone.setAccessibleName("Inspector photo tone")
        self.display_tone.setToolTip(
            "Preserve Tone keeps linear balance; Use Preview Tone applies the Stretch curve."
        )
        self.display_tone.addItems(["Use Preview Tone", "Preserve Tone"])
        self.display_tone.setCurrentIndex(1)
        display_form.addRow("Tone", self.display_tone)
        self.neutral_shadows = ToggleSwitch("Neutral shadows", self.display_section.body)
        self.neutral_shadows.setToolTip(NEUTRAL_SHADOWS_TOOLTIP)
        display_form.addRow(self.neutral_shadows)

        self.display_scale = QComboBox(self.display_section.body)
        self.display_scale.setAccessibleName("Inspector preview scale")
        self.display_scale.setToolTip("Preview detail relative to the viewport (lower renders faster).")
        for percent in (25, 50, 75, 100):
            self.display_scale.addItem(f"{percent}%", percent)
        self.display_scale.setCurrentIndex(1)
        display_form.addRow("Detail", self.display_scale)

        self.display_section.body_layout.addLayout(display_form)
        self.display_section.setVisible(False)
        content_layout.addWidget(self.display_section)

        # Projection section with visual schematic cards + combo box
        self.projection_section = CollapsibleSection(
            "Projection",
            settings_key=f"{_SIDE_PANEL_SECTION_PREFIX}/projection",
            preferences=preferences,
            default_expanded=True,
            tooltip="Choose the sky map projection and wide-angle distortion geometry.",
            parent=self,
        )
        self.projection_cards = ProjectionCardPicker(self.projection_section.body)
        self.projection_section.body_layout.addWidget(self.projection_cards)
        self.field_note = QLabel(self.projection_section.body)
        self.field_note.setProperty("muted", True)
        self.field_note.setWordWrap(True)
        self.projection_section.body_layout.addWidget(self.field_note)

        proj_form = QFormLayout()
        proj_form.setContentsMargins(0, 0, 0, 0)
        proj_form.setVerticalSpacing(6)
        proj_form.setHorizontalSpacing(8)
        self.panini_distance = QDoubleSpinBox(self.projection_section.body)
        self.panini_distance.setLocale(self.locale())
        self.panini_distance.setRange(0.0, 4.0)
        self.panini_distance.setDecimals(2)
        self.panini_distance.setSingleStep(0.1)
        self.panini_distance.setAccessibleName("Panini distance")
        self.panini_distance.setToolTip(
            "0 is rectilinear and 1 is classic Panini; values up to 4 widen perspective compression."
        )
        proj_form.addRow("Panini distance", self.panini_distance)
        self._projection_form = proj_form
        self.projection_section.body_layout.addLayout(proj_form)
        self.refit_note = QLabel(self.projection_section.body)
        self.refit_note.setWordWrap(True)
        self.refit_button = QPushButton("Fit Size", self.projection_section.body)
        self.refit_button.setProperty("subtle", True)
        self.refit_button.setToolTip(
            "Change the size and crop of the grid so that it shows the whole picture again. "
            "The center, rotation and pixel scale stay."
        )
        self.projection_section.body_layout.addWidget(self.refit_note)
        self.projection_section.body_layout.addWidget(self.refit_button)
        content_layout.addWidget(self.projection_section)

        # Light section with ToggleSwitches
        self.light_section = CollapsibleSection(
            "Light & Color",
            settings_key=f"{_SIDE_PANEL_SECTION_PREFIX}/light",
            preferences=preferences,
            default_expanded=True,
            tooltip="Control exposure matching, brightness equalization, vignetting, and sky gradients.",
            parent=self,
        )
        # H-alpha section, shown as soon as one panel is marked
        self.halpha_section = CollapsibleSection(
            "H-alpha",
            settings_key=f"{_SIDE_PANEL_SECTION_PREFIX}/halpha",
            preferences=preferences,
            default_expanded=True,
            tooltip="Blend the light of the H-alpha panels into the red of the photo.",
            parent=self,
        )
        halpha_form = QFormLayout()
        halpha_form.setContentsMargins(0, 0, 0, 0)
        halpha_form.setVerticalSpacing(6)
        halpha_form.setHorizontalSpacing(8)
        self.halpha_fields = HalphaFields(self.halpha_section.body, halpha_form)
        self.halpha_only = ToggleSwitch("Show H-alpha only", self.halpha_section.body)
        self.halpha_only.setToolTip(
            "Show the light that the blend adds, in gray. It is for viewing: it is not saved, "
            "and an export holds the full picture."
        )
        halpha_form.addRow(self.halpha_only)
        self.halpha_note = QLabel(self.halpha_section.body)
        self.halpha_note.setProperty("muted", True)
        self.halpha_note.setWordWrap(True)
        halpha_form.addRow(self.halpha_note)
        self.halpha_section.body_layout.addLayout(halpha_form)

        light_form = QFormLayout()
        light_form.setContentsMargins(0, 0, 0, 0)
        light_form.setVerticalSpacing(6)
        light_form.setHorizontalSpacing(8)
        # Photos only: a scientific preview keeps its measured color.
        self.color_controls = QWidget(self.light_section.body)
        color_form = QFormLayout(self.color_controls)
        color_form.setContentsMargins(0, 0, 0, 0)
        color_form.setVerticalSpacing(6)
        color_form.setHorizontalSpacing(8)
        self.auto_color = ToggleSwitch("Auto color", self.color_controls)
        self.auto_color.setToolTip(_AUTO_COLOR_TOOLTIP)
        color_form.addRow(self.auto_color)
        self.auto_color_note = QLabel(self.color_controls)
        self.auto_color_note.setProperty("muted", True)
        self.auto_color_note.setWordWrap(True)
        color_form.addRow(self.auto_color_note)
        self.color_fields = PhotoColorFields(self.color_controls, color_form)
        self.reset_color = QPushButton("Reset color", self.color_controls)
        self.reset_color.setProperty("subtle", True)
        self.reset_color.setToolTip("Set temperature and tint back to 0.")
        color_form.addRow(self.reset_color)
        self.light_section.body_layout.addWidget(self.color_controls)

        self.photo_exposure = QComboBox(self.light_section.body)
        self.photo_exposure.setAccessibleName("Exposure")
        self.photo_exposure.setToolTip(_EXPOSURE_TOOLTIP)
        for choice, label in EXPOSURE_LABELS.items():
            self.photo_exposure.addItem(label, choice)
        light_form.addRow("Exposure", self.photo_exposure)

        self.photo_brightness = QComboBox(self.light_section.body)
        self.photo_brightness.setAccessibleName("Brightness matching")
        self.photo_brightness.setToolTip(_BRIGHTNESS_TOOLTIP)
        for brightness, label in BRIGHTNESS_LABELS.items():
            self.photo_brightness.addItem(label, brightness)
        light_form.addRow("Brightness", self.photo_brightness)

        self.photo_vignetting = ToggleSwitch("Vignetting", self.light_section.body)
        self.photo_vignetting.setToolTip("Compensate lens light falloff toward the frame corners.")
        light_form.addRow(self.photo_vignetting)

        self.photo_gradient = ToggleSwitch("Sky gradient", self.light_section.body)
        self.photo_gradient.setToolTip("Fit and smooth sky brightness slopes across each panel.")
        light_form.addRow(self.photo_gradient)

        self.light_section.body_layout.addLayout(light_form)
        content_layout.addWidget(self.light_section)
        content_layout.addWidget(self.halpha_section)

        # Ground section (progressive disclosure)
        self.ground_section = CollapsibleSection(
            "Ground Layer",
            settings_key=f"{_SIDE_PANEL_SECTION_PREFIX}/ground",
            preferences=preferences,
            default_expanded=False,
            tooltip="Fine-tune ground placement (yaw, pitch, roll) and exposure relative to the sky.",
            parent=self,
        )
        self.ground_controls = QWidget(self.ground_section.body)
        ground_form = QFormLayout(self.ground_controls)
        ground_form.setContentsMargins(0, 0, 0, 0)
        ground_form.setVerticalSpacing(6)
        ground_form.setHorizontalSpacing(8)
        self.ground_fields = GroundOffsetFields(self.ground_controls, ground_form)
        self.ground_angles = self.ground_fields.angles
        self.ground_ev = self.ground_fields.ev
        self.reset_ground = self.ground_fields.reset_button
        self.ground_section.body_layout.addWidget(self.ground_controls)

        self.ground_note = QLabel(
            "Run Align in Sky + Ground mode to place the ground layer.",
            self.ground_section.body,
        )
        self.ground_note.setProperty("muted", True)
        self.ground_note.setWordWrap(True)
        self.ground_section.body_layout.addWidget(self.ground_note)
        content_layout.addWidget(self.ground_section)

        content_layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        self._footer = QWidget(self)
        footer_layout = QVBoxLayout(self._footer)
        footer_layout.setContentsMargins(0, 4, 0, 0)
        footer_layout.setSpacing(6)

        self.settings_button = QPushButton("Mosaic Settings…", self._footer)
        self.settings_button.setProperty("subtle", True)
        self.settings_button.setToolTip(
            "Configure sky grid coordinates, resolution, locks, and color profile."
        )
        self.settings_button.clicked.connect(self.mosaic_settings_requested)
        footer_layout.addWidget(self.settings_button)

        self.export_button = QPushButton("Export Mosaic…", self._footer)
        self.export_button.setToolTip("Review output details and export the full-resolution mosaic.")
        self.export_button.clicked.connect(self.export_requested)
        footer_layout.addWidget(self.export_button)
        outer.addWidget(self._footer)

        self.projection_cards.projection_selected.connect(self._projection_card_selected)
        self.panini_distance.valueChanged.connect(self._projection_changed)
        self.refit_button.clicked.connect(self._fit_size)
        self.photo_exposure.currentIndexChanged.connect(self._light_changed)
        self.photo_brightness.currentIndexChanged.connect(self._brightness_changed)
        self.photo_vignetting.toggled.connect(self._light_changed)
        self.photo_gradient.toggled.connect(self._light_changed)
        self.auto_color.toggled.connect(self._light_changed)
        for name, slider in self.color_fields.sliders.items():
            slider.valueChanged.connect(partial(self._color_slid, name))
            slider.sliderReleased.connect(self._save_color)
        for name, spin in self.color_fields.boxes.items():
            spin.valueChanged.connect(partial(self._color_typed, name))
        self.reset_color.clicked.connect(self._reset_color_clicked)
        for name, slider in self.halpha_fields.sliders.items():
            slider.valueChanged.connect(partial(self._halpha_slid, name))
            slider.sliderReleased.connect(self._save_halpha)
        for name, number in self.halpha_fields.boxes.items():
            number.valueChanged.connect(partial(self._halpha_typed, name))
        self.halpha_only.toggled.connect(self._show_halpha)
        for box in self.ground_fields.boxes().values():
            box.valueChanged.connect(self._ground_changed)
        self.reset_ground.clicked.connect(self._reset_ground_clicked)

        self.set_project(self._project)

    def bind_viewport(self, viewport: SkyViewport) -> None:
        """Mirror the viewport's display controls here and send edits back to it."""
        self._viewport = viewport
        self.display_section.setVisible(True)
        self.stretch_slider.valueChanged.connect(viewport.set_midtones)
        self.histogram.midtones_dragged.connect(viewport.set_midtones)
        self.display_tone.currentIndexChanged.connect(viewport.set_tone_index)
        self.neutral_shadows.toggled.connect(viewport.set_neutral_shadows)
        self.display_scale.currentIndexChanged.connect(viewport.set_scale_index)
        viewport.display_controls_changed.connect(self._sync_display_controls)
        viewport.view_changed.connect(self._sync_display_controls)
        self._sync_display_controls()

    def _sync_display_controls(self) -> None:
        if self._viewport is None:
            return
        state = self._viewport.display_controls()
        with QSignalBlocker(self.stretch_slider):
            self.stretch_slider.setValue(state.midtones)
        self.stretch_slider.setEnabled(state.midtones_enabled)
        self.reset_stretch_button.setEnabled(state.midtones_enabled)
        self.histogram.setEnabled(state.midtones_enabled)
        self.histogram.set_midtones(state.midtones)
        self.stretch_value.setText(f"{state.midtones}%")
        with QSignalBlocker(self.display_tone):
            self.display_tone.setCurrentIndex(state.tone_index)
        self.display_tone.setEnabled(state.tone_enabled)
        self.display_tone.setVisible(state.tone_available)
        with QSignalBlocker(self.neutral_shadows):
            self.neutral_shadows.setChecked(state.neutral_shadows)
        self.neutral_shadows.setVisible(state.neutral_available)
        with QSignalBlocker(self.display_scale):
            self.display_scale.setCurrentIndex(state.scale_index)
        self.display_scale.setEnabled(state.scale_enabled)
        preserve = state.tone_available and state.tone_index == 1
        self.display_section.set_summary("Preserve" if preserve else f"{state.midtones}%")

    def set_preview_frame(self, frame: DisplayFrame | None) -> None:
        """Update the live luminance histogram whenever a preview frame arrives or clears."""
        self.histogram.set_frame(frame)
        self._frame = frame
        self._update_auto_color_note()
        self._update_halpha_note()
        self.color_controls.setVisible(frame is None or frame.photo_levels is not None)
        self._sync_display_controls()

    def refresh_icons(self) -> None:
        self.reset_stretch_button.setIcon(ui_icon("reset", size=14))

    def set_footer_visible(self, visible: bool) -> None:
        """Hide duplicate footer buttons when the host toolbar already displays them."""
        self._footer.setVisible(visible)

    def set_pending_update(self, pending: bool) -> None:
        """Show instant visual feedback while a debounced preview refresh is queued."""
        self.pending_badge.setVisible(pending)

    def set_projection_keeps_grid(self, keeps_grid: bool) -> None:
        self._projection_keeps_grid = keeps_grid

    def set_project(self, project: MosaicProject) -> None:
        """Update all panel fields from project without emitting changed."""
        self._project = project
        with QSignalBlocker(self.panini_distance):
            self.panini_distance.setValue(project.render.panini_distance)
        self.projection_cards.set_projection(project.render.projection)
        self._panini_kept = (project.render.panini_distance, self.panini_distance.value())
        self._projection_form.setRowVisible(
            self.panini_distance, project.render.projection == "PANINI"
        )
        self.projection_section.set_summary(projection_choice(project.render.projection).name)
        self._update_refit()
        self._update_field_note()

        photo = project.photo_settings
        with (
            QSignalBlocker(self.photo_exposure),
            QSignalBlocker(self.photo_brightness),
            QSignalBlocker(self.photo_vignetting),
            QSignalBlocker(self.photo_gradient),
            QSignalBlocker(self.auto_color),
        ):
            self.photo_exposure.setCurrentIndex(self.photo_exposure.findData(photo.exposure))
            self.photo_brightness.setCurrentIndex(self.photo_brightness.findData(photo.brightness))
            self.photo_vignetting.setChecked(photo.vignetting)
            self.photo_gradient.setChecked(photo.gradient)
            self.auto_color.setChecked(photo.auto_color)
        if not self.color_fields.held:  # a refresh must not take the slider from the user
            self.color_fields.set_color(project.photo_color)
        self.reset_color.setEnabled(not project.photo_color.is_neutral)
        self._update_auto_color_note()
        self._update_tonal_terms()
        self.light_section.set_summary(BRIGHTNESS_LABELS.get(photo.brightness, ""))
        if not self.halpha_fields.held:
            self.halpha_fields.set_settings(project.halpha)
        marked = any(panel.halpha for panel in project.panels)
        self.halpha_section.setVisible(marked)
        if not marked:
            self.halpha_only.setChecked(False)
        self.halpha_section.set_summary(f"{project.halpha.strength} %")
        self._update_halpha_note()

        sky_ground = project.workflow == "sky-ground"
        self.ground_section.setVisible(sky_ground)
        available = sky_ground and project.current_ground_solution() is not None
        self.ground_controls.setEnabled(available)
        self.ground_note.setVisible(not available)
        self.ground_fields.set_offset(project.ground_offset)
        if not available:
            self.ground_section.set_summary("Pending")
        elif project.ground_offset.is_zero:
            self.ground_section.set_summary("Auto")
        else:
            self.ground_section.set_summary("Adjusted")

    def _update_tonal_terms(self) -> None:
        standard = self.photo_brightness.currentData() == "standard"
        self.photo_vignetting.setEnabled(standard)
        self.photo_gradient.setEnabled(standard)

    def set_refit(self, refit: GridRefit | None) -> None:
        """Offer ``refit`` while the project has the grid and view that it was made for."""
        self._refit, self._refit_project = refit, self._project
        self._update_refit()

    def _update_refit(self) -> None:
        refit, project = self._refit, self._project
        offered = (
            refit is not None
            and not project.auto_frame_preview
            and refit.grid == project.render
            and same_view(self._refit_project, project)
        )
        if refit is not None and offered:
            crop = refit.fitted.output_region()
            self.refit_note.setText(
                f"{max(1, round(100 * refit.left_out))}% of the picture is outside the grid. "
                f"A fitted grid has {crop.width:,} × {crop.height:,} px."
            )
        self.refit_note.setVisible(offered)
        self.refit_button.setVisible(offered)

    def _fit_size(self) -> None:
        refit = self._refit
        if refit is None or refit.grid != self._project.render:
            return
        self.projection_cards.focus_projection()  # hiding the button would move the focus down the panel
        self._project = replace(self._project, render=refit.fitted)
        self._update_refit()
        self.changed.emit(self._project)

    def set_field(self, field: SkyField | None) -> None:
        """Suggest a projection for the panorama of the present panels."""
        self._field, self._field_project = field, self._project
        self._update_field_note()

    def _update_field_note(self) -> None:
        field, render = self._field, self._project.render
        if field is None or not same_view(self._field_project, self._project):
            self.projection_cards.set_suggested(None)
            self.field_note.hide()
            return
        suggested = recommend_projection(field)
        self.projection_cards.set_suggested(suggested)
        text = f"The sky covers about {field.width_deg:.0f}° × {field.height_deg:.0f}°. "
        name = projection_choice(suggested).label
        if render.projection == suggested:
            text += f"{name} suits it."
        else:
            text += f"Suggested: {name}."
            if render.projection == "PANINI":
                shown = panini_width(render.panini_distance, render.stretch_limit)
                if field.width_deg > shown:
                    text += f" Panini stretches all beyond the middle {shown:.0f}° strongly."
            elif render.projection == "TAN" and field.radius_deg >= MAX_TAN_DISTANCE_DEG:
                text += " Natural cannot show a field this wide."
        self.field_note.setText(text)
        self.field_note.show()

    def _projection_card_selected(self, code: str) -> None:
        if code != self._project.render.projection:  # the same card again keeps the crop
            self._projection_changed()

    def _projection_changed(self) -> None:
        projection = self.projection_cards.projection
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
            self.projection_section.set_summary(projection_choice(projection).name)
            self._update_field_note()
            self.changed.emit(updated)

    def _brightness_changed(self) -> None:
        self._update_tonal_terms()
        self._light_changed()

    def _light_changed(self) -> None:
        previous = self._project
        brightness = cast(BrightnessMode, self.photo_brightness.currentData())
        photo = replace(
            previous.photo_settings,
            exposure=cast(ExposureMode, self.photo_exposure.currentData()),
            brightness=brightness,
            vignetting=self.photo_vignetting.isChecked(),
            gradient=self.photo_gradient.isChecked(),
            auto_color=self.auto_color.isChecked(),
        )
        if photo != previous.photo_settings:
            updated = replace(previous, photo_settings=photo)
            self._project = updated
            self.light_section.set_summary(BRIGHTNESS_LABELS.get(brightness, ""))
            self._update_auto_color_note()
            self.changed.emit(updated)

    def _update_auto_color_note(self) -> None:
        """What *Auto color* measured for the shown picture, or why it changes nothing."""
        result = self._frame.star_color if self._frame is not None else None
        if result is None:
            text = "Measured with the next preview."
        elif result.gains is not None:
            text = f"From {result.stars:,} stars."
        else:
            text = f"{result.reason}."
        self.auto_color_note.setText(text)
        self.auto_color_note.setVisible(self._project.photo_settings.auto_color)

    def _color_slid(self, name: str, value: int) -> None:
        self.color_fields.show_value(name, value)
        if self.color_fields.sliders[name].isSliderDown():
            self.color_moved.emit(self.color_fields.color())  # saved once, on release
        else:
            self._save_color()

    def _color_typed(self, name: str, value: int) -> None:
        self.color_fields.show_value(name, value)
        self._save_color()

    def _save_color(self) -> None:
        color = self.color_fields.color()
        if color != self._project.photo_color:
            self._project = replace(self._project, photo_color=color)
            self.reset_color.setEnabled(not color.is_neutral)
            self.changed.emit(self._project)

    def _reset_color_clicked(self) -> None:
        self.color_fields.set_color(NEUTRAL_COLOR)
        self._save_color()

    def _update_halpha_note(self) -> None:
        """Which panels the shown picture has its H-alpha light from, and why others lack."""
        report = self._frame.halpha_report if self._frame is not None else None
        if not self._project.color_indices():
            lines = [ONLY_HALPHA]
        elif report is None:
            lines = ["Measured with the next preview."]
        else:
            lines = []
            if report.panels:
                word = "panel" if len(report.panels) == 1 else "panels"
                lines.append(f"From {word} {', '.join(map(str, report.panels))}.")
            lines += [
                f"Panel {number} left out: {reason.rstrip('.')}."
                for number, reason in report.left_out
            ]
        self.halpha_note.setText("\n".join(lines))

    def _show_halpha(self) -> None:
        self.halpha_moved.emit(self.halpha_fields.settings(), self.halpha_only.isChecked())

    def _halpha_slid(self, name: str, position: int) -> None:
        self.halpha_fields.show_value(name, position)
        if self.halpha_fields.sliders[name].isSliderDown():  # saved once, on release
            if name != "star_light":  # which needs a new preview
                self._show_halpha()
        else:
            self._save_halpha()

    def _halpha_typed(self, name: str, value: float) -> None:
        self.halpha_fields.show_value(name, self.halpha_fields.position(name, value))
        self._save_halpha()

    def _save_halpha(self) -> None:
        settings = self.halpha_fields.settings()
        if settings != self._project.halpha:
            self._project = replace(self._project, halpha=settings)
            self.halpha_section.set_summary(f"{settings.strength} %")
            self.changed.emit(self._project)

    def _ground_changed(self) -> None:
        previous = self._project
        offset = self.ground_fields.offset(previous.ground_offset)
        if offset != previous.ground_offset:
            updated = replace(previous, ground_offset=offset)
            self._project = updated
            self.ground_section.set_summary("Auto" if offset.is_zero else "Adjusted")
            self.changed.emit(updated)

    def _reset_ground_clicked(self) -> None:
        self.ground_fields.reset()
        previous = self._project
        if not previous.ground_offset.is_zero:
            updated = replace(previous, ground_offset=GroundOffset())
            self._project = updated
            self.ground_section.set_summary("Auto")
            self.changed.emit(updated)
