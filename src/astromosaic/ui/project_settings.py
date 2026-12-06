"""Dialogs for project geometry, render settings, and panel attachments."""

from dataclasses import replace
from pathlib import Path
from typing import cast

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.astrometry.hints import PanelOptics
from astromosaic.core import Region
from astromosaic.core.masks import ForegroundTag
from astromosaic.geometry import SkyProjection
from astromosaic.geometry.image import CompositionSpec, LayerPlacement
from astromosaic.photometry.background import BackgroundMode
from astromosaic.photometry.photo_settings import (
    BRIGHTNESS_LABELS,
    EXPOSURE_LABELS,
    PROFILE_LABELS,
    BrightnessMode,
    ExposureMode,
    PhotoProfile,
    PhotoSettings,
    ProfileMode,
)
from astromosaic.pipeline.framing import FrameLock, SkyPose
from astromosaic.pipeline.mosaic import DEFAULT_SKY_BAND, RenderSpec
from astromosaic.pipeline.refinement import RefinementSpec
from astromosaic.pipeline.sky_pose import ViewAngles, pose_from_angles, view_angles
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    default_composition,
    validate_composition,
)
from astromosaic.ui.decimal_input import axis_value, format_decimal, parse_decimal

PANEL_FILES = "Linear panels (*.fits *.fit *.fts *.tif *.tiff *.xisf);;All files (*)"
_OVERRIDES: tuple[ForegroundTag | None, ...] = (None, "mixed", "sky-only")


class _SettingsDialog(QDialog):
    def __init__(self, title: str, parent: QWidget, *, tab: str | None = None) -> None:
        super().__init__(parent)
        self.setLocale(parent.locale())
        self.setWindowTitle(title)
        self.tabs = None
        self.outer = None
        if tab is None:
            self.form = QFormLayout(self)
        else:
            self.tabs = QTabWidget(self)
            self.outer = QVBoxLayout(self)
            self.outer.addWidget(self.tabs)
            self.form = self.tab_form(tab)

    def tab_form(self, label: str) -> QFormLayout:
        assert self.tabs is not None
        page = QWidget(self.tabs)
        self.tabs.addTab(page, label)
        return QFormLayout(page)

    def field(self, label: str, value: object) -> QLineEdit:
        edit = QLineEdit(self.form.parentWidget())
        edit.setAccessibleName(label)
        edit.setText(format_decimal(value, edit.locale()) if isinstance(value, float) else str(value))
        self.form.addRow(label, edit)
        return edit

    @staticmethod
    def decimal(edit: QLineEdit) -> float:
        try:
            return parse_decimal(edit.text(), edit.locale())
        except ValueError as error:
            raise ValueError(f"{edit.accessibleName()}. {error}") from error

    def buttons(self) -> None:
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        if self.outer is None:
            self.form.addRow(buttons)
        else:
            self.outer.addWidget(buttons)


class _PhotoProfileFields:
    def __init__(
        self, form: QFormLayout, parent: QWidget, profile: PhotoProfile | None, *, inherit: bool
    ) -> None:
        self.previous = profile
        self.mode = QComboBox()
        if inherit:
            self.mode.addItem("Use project profile", "inherit")
        for choice, label in PROFILE_LABELS.items():
            self.mode.addItem(label, choice)
        self.mode.setCurrentIndex(self.mode.findData(profile.mode if profile else "inherit"))
        form.addRow("Input profile", self.mode)
        label = "ICC file"
        self.path = QLineEdit(str(profile.path) if profile is not None and profile.path else "")
        self.path.setReadOnly(True)
        self.path.setAccessibleName(label)
        browse = QPushButton("Browse…")
        browse.setAccessibleName(f"Browse for {label}")

        def choose() -> None:
            name, _ = QFileDialog.getOpenFileName(
                parent, "Assign an ICC profile", self.path.text(), "ICC profiles (*.icc *.icm)"
            )
            if name:
                self.path.setText(name)
                self.path.setModified(True)

        browse.clicked.connect(choose)
        file = QHBoxLayout()
        file.addWidget(self.path, 1)
        file.addWidget(browse)
        form.addRow(label, file)

        def toggle() -> None:
            enabled = self.mode.currentData() == "icc"
            self.path.setEnabled(enabled)
            browse.setEnabled(enabled)

        self.mode.currentIndexChanged.connect(toggle)
        toggle()

    def settings(self) -> PhotoProfile | None:
        mode = self.mode.currentData()
        if mode == "inherit":
            return None
        if mode != "icc":
            return PhotoProfile(cast(ProfileMode, mode))
        if not self.path.text():
            raise ValueError("Choose an ICC file.")
        path = Path(self.path.text())
        if self.previous is not None and self.previous.path == path and not self.path.isModified():
            return self.previous
        return PhotoProfile.capture(path)


class ProjectSettings(_SettingsDialog):
    def __init__(
        self, project: MosaicProject, parent: QWidget, *,
        preview_grid: RenderSpec | None = None,
        suggested_rotation: float | None = None,
        input_metadata: str = "",
        level: SkyPose | None = None,
    ) -> None:
        super().__init__("Mosaic settings", parent, tab="Sky Grid")
        self.project = project
        self.visible_grid = spec = preview_grid or project.render
        self.auto_frame = QCheckBox("Auto Frame")
        self.auto_frame.setChecked(project.auto_frame_preview)
        self.form.addRow(self.auto_frame)
        self.ra = self.field("Right ascension (°)", spec.center[0])
        self.dec = self.field("Declination (°)", spec.center[1])
        self.projection = QComboBox()
        for label, code in (
            ("TAN (Gnomonic)", "TAN"),
            ("ZEA (Zenithal equal area)", "ZEA"),
            ("STG (Stereographic)", "STG"),
            ("CAR (Equirectangular)", "CAR"),
            ("CEA (Cylindrical equal area)", "CEA"),
            ("MER (Mercator)", "MER"),
            ("Panini (no FITS WCS)", "PANINI"),
        ):
            self.projection.addItem(label, code)
        self.projection.setToolTip(
            "Rotation turns the image plane for TAN, ZEA and STG and turns the sky about "
            "the center for the cylindrical CAR, CEA and MER grids and for Panini. "
            "Panini exports carry no celestial WCS."
        )
        self.projection.setCurrentIndex(self.projection.findData(spec.projection))
        self.form.addRow("Sky projection", self.projection)
        self.panini_distance = self.field("Panini distance", spec.panini_distance)
        self.panini_distance.setToolTip(
            "0 is rectilinear and 1 the classic Panini; other values from 0 to 4 give the "
            "vedutismo family. Used by Panini grids only."
        )
        self.output_width = self.field("Width (px)", spec.size[0])
        self.output_height = self.field("Height (px)", spec.size[1])
        self.scale = self.field("Pixel scale (arcsec/px)", spec.scale_arcsec)
        self.rotation = self.field("Rotation (°)", spec.rotation_deg)
        if suggested_rotation is not None:
            angle = self.locale().toString(suggested_rotation, "f", 1)
            suggestion = QPushButton(f"Use suggested rotation ({angle}°)")
            suggestion.setToolTip("Use a rotation that reduces the fitted footprint's rectangle.")
            suggestion.clicked.connect(lambda: self.rotation.setText(
                format_decimal(suggested_rotation, self.rotation.locale())
            ))
            self.form.addRow(suggestion)
        self.level = level
        self.view_angles: dict[str, QDoubleSpinBox] = {}
        if level is not None:
            self._add_view_angles()
        crop = spec.crop
        self.crop = self.field(
            "Crop (x, y, width, height)",
            f"{crop.x}, {crop.y}, {crop.width}, {crop.height}" if crop else "",
        )
        locks = QHBoxLayout()
        self.locks: dict[FrameLock, QCheckBox] = {}
        fields: tuple[FrameLock, ...] = ("center", "projection", "size", "scale", "crop")
        for field in fields:
            lock = QCheckBox(field.capitalize())
            lock.setAccessibleName(f"Lock {field} for Auto Frame")
            if field == "crop":
                lock.setToolTip("A fixed pixel crop also keeps its full grid size.")
            lock.setChecked(field in project.frame_locks)
            self.locks[field] = lock
            locks.addWidget(lock)
        self.form.addRow("Auto Frame locks", locks)
        self.auto_frame.toggled.connect(self._update_locks)
        self._update_locks(project.auto_frame_preview)
        self.filter = self.field("Common filter", project.filter_name or "")
        self.filter.setPlaceholderText(DEFAULT_SKY_BAND)
        self.filter.setToolTip("Assign a known label to panels without a filter or band override.")
        self.assume = QCheckBox("Declare a common surface-brightness scale")
        self.assume.setToolTip("Use this for already-linear panels that share a brightness scale.")
        self.assume.setChecked(project.assume_surface_brightness)
        if input_metadata:
            metadata = QLabel(input_metadata)
            metadata.setTextFormat(Qt.TextFormat.PlainText)
            metadata.setWordWrap(True)
            self.form.addRow("Selected sky inputs", metadata)
        self.form.addRow(self.assume)
        self.background = QComboBox()
        self.background.addItems(["Disabled", "Auto", "None", "Offset", "Plane"])
        self.background.setToolTip(
            "Auto selects a supported background model using independent overlap samples."
        )
        self.background.setCurrentText(
            project.refinement.background.title() if project.refinement else "Disabled"
        )
        self.form.addRow("Mono refinement background", self.background)
        self.match = self.field(
            "Stellar match radius (px)",
            "Auto" if project.refinement is None or project.refinement.max_shift_px is None
            else project.refinement.max_shift_px,
        )
        self.match.setToolTip("Auto uses qualified WCS errors with a 1–6 output pixel limit.")
        self.match.setEnabled(project.refinement is not None)
        self.background.currentTextChanged.connect(
            lambda value: self.match.setEnabled(value != "Disabled")
        )
        photo = self.tab_form("Photo")
        self.photo_profile = _PhotoProfileFields(
            photo, self, project.photo_settings.profile, inherit=False
        )
        self.photo_exposure = QComboBox()
        for choice, label in EXPOSURE_LABELS.items():
            self.photo_exposure.addItem(label, choice)
        self.photo_exposure.setCurrentIndex(self.photo_exposure.findData(project.photo_settings.exposure))
        self.photo_exposure.setToolTip("Enter manual EV per panel in Panel Settings.")
        photo.addRow("Exposure", self.photo_exposure)
        self.photo_brightness = QComboBox()
        for brightness, label in BRIGHTNESS_LABELS.items():
            self.photo_brightness.addItem(label, brightness)
        self.photo_brightness.setCurrentIndex(
            self.photo_brightness.findData(project.photo_settings.brightness)
        )
        photo.addRow("Brightness matching", self.photo_brightness)
        self.photo_vignetting = QCheckBox("Vignetting")
        self.photo_vignetting.setChecked(project.photo_settings.vignetting)
        self.photo_vignetting.setToolTip("Fit the lens falloff toward the frame corners.")
        self.photo_gradient = QCheckBox("Sky gradient")
        self.photo_gradient.setChecked(project.photo_settings.gradient)
        self.photo_gradient.setToolTip("Fit a sky brightness slope across each panel.")
        terms = QHBoxLayout()
        terms.addWidget(self.photo_vignetting)
        terms.addWidget(self.photo_gradient)
        terms.addStretch(1)
        photo.addRow("Standard terms", terms)
        self.photo_brightness.currentIndexChanged.connect(self._update_tonal_terms)
        self._update_tonal_terms()
        self._add_ground_layer()
        self.buttons()

    def _add_ground_layer(self) -> None:
        """The Layers tab: the ground layer's offset from its automatic placement (S4)."""
        form = self.tab_form("Layers")
        page = form.parentWidget()
        assert page is not None
        self.ground_layer: QWidget = page
        offset = self.project.ground_offset
        self.ground_angles: dict[str, QDoubleSpinBox] = {}
        # Saved value and the rounded value its field shows: an untouched field keeps the
        # saved value, so a finer dragged angle or an EV beyond the field survives an OK.
        self._ground_kept: dict[str, tuple[float, float]] = {}
        for name, tip in (
            ("Yaw", "Moves the ground right (positive) or left."),
            ("Pitch", "Moves the ground up (positive) or down."),
            ("Roll", "Turns the ground counterclockwise (positive) or clockwise."),
        ):
            box = self._ground_box(-180.0, 180.0, "°", tip)
            box.setWrapping(True)
            box.setAccessibleName(f"Ground {name.lower()}")
            box.setValue(getattr(offset, name.lower()))
            form.addRow(f"Ground {name.lower()}", box)
            self.ground_angles[name.lower()] = box
            self._ground_kept[name.lower()] = (getattr(offset, name.lower()), box.value())
        self.ground_ev = self._ground_box(-6.0, 6.0, " EV", "Brightens or darkens the ground layer.")
        self.ground_ev.setAccessibleName("Ground exposure")
        self.ground_ev.setValue(offset.ev)
        self._ground_kept["ev"] = (offset.ev, self.ground_ev.value())
        form.addRow("Ground exposure", self.ground_ev)
        self.reset_ground = QPushButton("Reset to automatic")
        self.reset_ground.setToolTip("Return the ground to its automatic placement and exposure.")
        self.reset_ground.clicked.connect(self._reset_ground)
        form.addRow(self.reset_ground)
        available = (
            self.project.workflow == "sky-ground"
            and self.project.current_ground_solution() is not None
        )
        self.ground_layer.setEnabled(available)
        if not available:
            note = QLabel("Run Align in Sky + Ground mode to place the ground layer.")
            note.setWordWrap(True)
            form.addRow(note)

    def _ground_box(self, low: float, high: float, suffix: str, tip: str) -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setLocale(self.locale())
        box.setRange(low, high)
        box.setDecimals(2)
        box.setSingleStep(0.01)
        box.setSuffix(suffix)
        box.setToolTip(tip)
        return box

    def _reset_ground(self) -> None:
        for box in (*self.ground_angles.values(), self.ground_ev):
            box.setValue(0.0)
        self._ground_kept = dict.fromkeys(self._ground_kept, (0.0, 0.0))

    def ground_offset(self) -> GroundOffset:
        """The offset in the Layers fields; the saved one when the fields are unavailable."""
        if not self.ground_layer.isEnabled():
            return self.project.ground_offset
        boxes = {**self.ground_angles, "ev": self.ground_ev}

        def value(name: str) -> float:
            saved, shown = self._ground_kept[name]
            typed = boxes[name].value()
            return saved if typed == shown else typed

        typed = GroundOffset(value("yaw"), value("pitch"), value("roll"), value("ev"))
        return self.project.ground_offset if typed == self.project.ground_offset else typed.normalized()

    def _add_view_angles(self) -> None:
        """Yaw, pitch and roll from the panorama's level pose, kept in step with the grid."""
        row = QHBoxLayout()
        for name, limit, tip in (
            ("Yaw", 180.0, "Turns the view right (positive) or left about the horizon's vertical."),
            ("Pitch", 90.0, "Tilts the view up (positive) or down."),
            ("Roll", 180.0, "Turns the image about the view center, like Rotation."),
        ):
            box = QDoubleSpinBox()
            box.setLocale(self.locale())
            box.setRange(-limit, limit)
            box.setDecimals(2)
            box.setSingleStep(0.1)
            box.setSuffix("°")
            box.setWrapping(name != "Pitch")
            box.setAccessibleName(f"{name} from the level pose")
            box.setToolTip(tip)
            box.valueChanged.connect(self._angles_changed)
            label = QLabel(name)
            label.setBuddy(box)
            row.addWidget(label)
            row.addWidget(box)
            self.view_angles[name.lower()] = box
        reset = QPushButton("Level")
        reset.setToolTip(
            "Face the middle of the panorama on a level horizon (yaw, pitch and roll 0)."
        )
        reset.clicked.connect(lambda: self.set_view_angles(ViewAngles(0.0, 0.0, 0.0)))
        row.addWidget(reset)
        self.form.addRow("View (°)", row)
        self._syncing = False
        for edit in (self.ra, self.dec, self.rotation):
            edit.textChanged.connect(self._grid_edited)
        self.projection.currentIndexChanged.connect(self._grid_edited)
        self._grid_edited()

    def _projection_code(self) -> SkyProjection:
        return cast(SkyProjection, self.projection.currentData())

    def set_view_angles(self, angles: ViewAngles) -> None:
        self._syncing = True
        try:
            for name, value in (("yaw", angles.yaw), ("pitch", angles.pitch), ("roll", angles.roll)):
                self.view_angles[name].setValue(value)
        finally:
            self._syncing = False
        self._angles_changed()

    def _angles_changed(self) -> None:
        if self._syncing or self.level is None:
            return
        angles = ViewAngles(*(self.view_angles[name].value() for name in ("yaw", "pitch", "roll")))
        pose = pose_from_angles(self.level, angles, self._projection_code())
        self._syncing = True
        try:
            for edit, value in zip(
                (self.ra, self.dec, self.rotation), (*pose.center, pose.roll), strict=True
            ):
                edit.setText(format_decimal(round(value, 9), edit.locale()))
        finally:
            self._syncing = False

    def _grid_edited(self) -> None:
        if self._syncing or self.level is None:
            return
        try:
            pose = SkyPose(
                (self.decimal(self.ra), self.decimal(self.dec)), self.decimal(self.rotation)
            )
        except ValueError:
            return
        angles = view_angles(self.level, pose, self._projection_code())
        self._syncing = True
        try:
            for name, value in (("yaw", angles.yaw), ("pitch", angles.pitch), ("roll", angles.roll)):
                self.view_angles[name].setValue(round(value, 2))
        finally:
            self._syncing = False

    def _update_tonal_terms(self) -> None:
        # The terms belong to the joint tonal solve, which Standard brightness runs.
        standard = self.photo_brightness.currentData() == "standard"
        self.photo_vignetting.setEnabled(standard)
        self.photo_gradient.setEnabled(standard)

    def _update_locks(self, auto_frame: bool) -> None:
        for lock in self.locks.values():
            lock.setEnabled(auto_frame)

    def settings(self) -> MosaicProject:
        crop = None
        if self.crop.text().strip():
            fields = self.crop.text().split(",")
            if len(fields) != 4:
                raise ValueError("Enter four comma-separated crop coordinates.")
            crop = Region(*(int(field) for field in fields))
        previous = self.project.render
        projection = cast(SkyProjection, self.projection.currentData())
        entered = replace(
            previous,
            center=(self.decimal(self.ra), self.decimal(self.dec)),
            size=(int(self.output_width.text()), int(self.output_height.text())),
            scale_arcsec=self.decimal(self.scale),
            rotation_deg=self.decimal(self.rotation),
            crop=crop,
            projection=projection,
            panini_distance=self.decimal(self.panini_distance),
        )
        auto_frame = self.auto_frame.isChecked()
        locks: set[FrameLock] = {field for field, box in self.locks.items() if box.isChecked()}
        entered_fields = {
            field for field in self.locks
            if getattr(entered, field if field != "scale" else "scale_arcsec")
            != getattr(self.visible_grid, field if field != "scale" else "scale_arcsec")
        }
        if auto_frame:
            locks.update(entered_fields)
        spec = entered
        if auto_frame:
            spec = replace(
                previous,
                center=entered.center if "center" in locks else previous.center,
                projection=entered.projection if "projection" in locks else previous.projection,
                size=entered.size if "size" in locks or "crop" in locks else previous.size,
                scale_arcsec=entered.scale_arcsec if "scale" in locks else previous.scale_arcsec,
                crop=entered.crop if "crop" in locks else previous.crop,
                rotation_deg=entered.rotation_deg,
                panini_distance=entered.panini_distance,
            )
            if (
                "crop" not in locks and spec.crop is not None
                and not Region(0, 0, *spec.size).contains(spec.crop)
            ):
                spec = replace(spec, crop=None)
        background = self.background.currentText().lower()
        radius = self.match.text().strip()
        refinement = (
            None
            if background == "disabled"
            else RefinementSpec(
                None if radius.lower() in ("", "auto") else self.decimal(self.match),
                cast(BackgroundMode, background),
            )
        )
        profile = self.photo_profile.settings()
        assert profile is not None
        project = replace(
            self.project,
            render=spec,
            auto_frame_preview=auto_frame,
            frame_locks=frozenset(locks),
            filter_name=self.filter.text().strip() or None,
            assume_surface_brightness=self.assume.isChecked(),
            refinement=refinement,
            photo_settings=PhotoSettings(
                profile,
                cast(ExposureMode, self.photo_exposure.currentData()),
                cast(BrightnessMode, self.photo_brightness.currentData()),
                self.photo_vignetting.isChecked(),
                self.photo_gradient.isChecked(),
            ),
            composition=self.project.composition if spec == previous else None,
            ground_offset=self.ground_offset(),
        )
        project.validate()
        return project


class PanelSettings(_SettingsDialog):
    def __init__(self, panel: ProjectPanel, parent: QWidget) -> None:
        super().__init__("Panel settings", parent, tab="Panel")
        self.panel = panel
        self._autofilled: dict[QLineEdit, str] = {}
        source = QLabel()
        source.setTextFormat(Qt.TextFormat.PlainText)
        source.setText(panel.source.path.name)
        self.form.addRow("Source", source)
        self.weight = self.field("Blend weight", panel.weight)
        self.band_override = self.field("Sky band override", panel.band_override or "")
        self.band_override.setToolTip("Assign a saved filter label for this panel's sky samples.")
        self.foreground_override = QComboBox()
        self.foreground_override.addItems(
            ["Use suggestion", "Mixed sky and foreground", "Sky only"]
        )
        self.foreground_override.setCurrentIndex(_OVERRIDES.index(panel.foreground_override))
        self.form.addRow("Foreground tag", self.foreground_override)
        self.include_sky = QCheckBox("Include in sky layer")
        self.include_sky.setToolTip(
            "Clear this to use the panel's foreground while its sky has no solution."
        )
        self.include_sky.setChecked(panel.include_sky)
        self.form.addRow(self.include_sky)
        self.focal_length = self._optical_field("Focal length (mm)", panel.optics.focal_length_mm)
        self.camera_model = QLabel("Not available")
        self.camera_model.setTextFormat(Qt.TextFormat.PlainText)
        self.form.addRow("Camera (metadata)", self.camera_model)
        pitch = axis_value(
            panel.optics.pixel_size_x_um, panel.optics.pixel_size_y_um, self.locale()
        )
        self.pixel_size = self._optical_field("Pixel size (µm)", pitch)
        self._legacy_pitch = pitch if isinstance(pitch, str) else None
        self.wcs = self._attachment("WCS sidecar", panel.wcs_sidecar, "WCS sidecar (*.json)")
        self.sky_mask = self._attachment(
            "FITS sky mask", panel.sky_mask, "FITS image (*.fits *.fit *.fts)"
        )
        photo = self.tab_form("Photo")
        self.photo_source_info = QLabel("Checking source metadata…")
        self.photo_source_info.setTextFormat(Qt.TextFormat.PlainText)
        photo.addRow("Source color", self.photo_source_info)
        self.photo_profile = _PhotoProfileFields(photo, self, panel.photo_profile, inherit=True)
        self.photo_ev = QDoubleSpinBox()
        self.photo_ev.setRange(-16, 16)
        self.photo_ev.setDecimals(6)
        self.photo_ev.setSingleStep(0.25)
        self.photo_ev.setValue(panel.photo_ev)
        self.photo_ev.setToolTip("Applies when Mosaic Settings uses Manual EV.")
        photo.addRow("Manual exposure (EV)", self.photo_ev)
        self.buttons()

    def _optical_field(self, label: str, value: float | str | None) -> QLineEdit:
        field = self.field(label, "" if value is None else value)
        if value is None:
            self._autofilled[field] = ""
        field.setToolTip("Enter an override for this panel. Clear it to use the source value.")
        return field

    def show_embedded_optics(
        self, optics: PanelOptics, camera_model: str | None = None, *, catalog_pitch: bool = False
    ) -> None:
        self.camera_model.setText(camera_model or "Not available")
        pitch = axis_value(optics.pixel_size_x_um, optics.pixel_size_y_um, self.pixel_size.locale())
        for field, value, origin in (
            (self.focal_length, optics.focal_length_mm, "embedded"),
            (self.pixel_size, pitch, "camera catalog estimate" if catalog_pitch else "embedded"),
        ):
            text = (
                value if isinstance(value, str)
                else "" if value is None else format_decimal(value, field.locale())
            )
            hint = f"{text} ({origin})" if text else "No usable source value"
            field.setPlaceholderText(hint)
            field.setToolTip(f"{hint}. Edit to override. Clear to use the file value.")
            if field.text() == self._autofilled.get(field) and not field.isModified():
                field.setText(text)
                self._autofilled[field] = text

    def _optical_override(self, field: QLineEdit) -> float | None:
        entered = field.text().strip()
        if not entered or (entered == self._autofilled.get(field) and not field.isModified()):
            return None
        return self.decimal(field)

    def _attachment(self, label: str, reference: FileReference | None, names: str) -> QLineEdit:
        path = QLineEdit(str(reference.path) if reference else "")
        path.setReadOnly(True)
        path.setAccessibleName(label)
        browse = QPushButton("Browse…")
        browse.setAccessibleName(f"Browse for {label}")
        clear = QPushButton("Clear")
        clear.setAccessibleName(f"Clear {label}")

        def choose() -> None:
            name, _ = QFileDialog.getOpenFileName(self, label, path.text(), names)
            if name:
                path.setText(name)
                path.setModified(True)

        browse.clicked.connect(choose)
        clear.clicked.connect(path.clear)
        row = QHBoxLayout()
        row.addWidget(path, 1)
        row.addWidget(browse)
        row.addWidget(clear)
        self.form.addRow(label, row)
        return path

    def settings(self) -> ProjectPanel:
        weight = self.decimal(self.weight)
        if weight <= 0:
            raise ValueError("Enter a positive finite blend weight.")

        def attachment(edit: QLineEdit, previous: FileReference | None) -> FileReference | None:
            if not edit.text():
                return None
            path = Path(edit.text())
            if previous and previous.path == path and not edit.isModified():
                return previous
            return FileReference.capture(path)

        sky_mask = attachment(self.sky_mask, self.panel.sky_mask)
        focal = self._optical_override(self.focal_length)
        if self._legacy_pitch is not None and self.pixel_size.text() == self._legacy_pitch:
            optics = replace(self.panel.optics, focal_length_mm=focal)
        else:
            pitch = self._optical_override(self.pixel_size)
            optics = PanelOptics(focal, pitch, pitch)
        return replace(
            self.panel,
            weight=weight,
            wcs_sidecar=attachment(self.wcs, self.panel.wcs_sidecar),
            sky_mask=sky_mask,
            source_mask=None if sky_mask is not None else self.panel.source_mask,
            foreground_override=_OVERRIDES[self.foreground_override.currentIndex()],
            include_sky=self.include_sky.isChecked(),
            optics=optics,
            band_override=self.band_override.text().strip() or None,
            photo_profile=self.photo_profile.settings(),
            photo_ev=self.panel.photo_ev if self.photo_ev.value() == round(self.panel.photo_ev, 6)
            else self.photo_ev.value(),
        )


class CompositionSettings(_SettingsDialog):
    def __init__(self, project: MosaicProject, parent: QWidget) -> None:
        super().__init__("Composition settings", parent)
        self.project = project
        self.initial = spec = default_composition(project)
        self.x_offset = self.field("Foreground X in sky grid (px)", spec.placement.offset[0])
        self.y_offset = self.field("Foreground Y in sky grid (px)", spec.placement.offset[1])
        self.rotation = self.field("Foreground rotation (°)", spec.placement.rotation_deg)
        self.scale = self.field("Foreground scale", spec.placement.scale)
        self.seam_y = self.field("Seam row in sky grid (px)", spec.seam_y)
        self.overlap = self.field("Overlap (% of shorter layer)", spec.overlap_percent)
        self.crop = self.field("Sky rows to crop from bottom", spec.sky_crop_bottom)
        self.buttons()

    def settings(self) -> CompositionSpec:
        placement = LayerPlacement(
            (self.decimal(self.x_offset), self.decimal(self.y_offset)),
            self.decimal(self.rotation),
            self.decimal(self.scale),
        )
        seam = self.decimal(self.seam_y)
        spec = replace(
            self.initial,
            placement=placement,
            seam_y=seam,
            overlap_percent=self.decimal(self.overlap),
            sky_crop_bottom=int(self.crop.text()),
        )
        if placement != self.initial.placement or seam != self.initial.seam_y:
            spec = replace(spec, reference_panel=None, placement_rms_px=None)
        validate_composition(self.project, spec)
        return spec
