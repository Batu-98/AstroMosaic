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

from astromosaic.astrometry.hints import PanelOptics
from astromosaic.core import Region
from astromosaic.core.masks import ForegroundTag
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.geometry import SkyProjection
from astromosaic.io import RAW_SUFFIXES
from astromosaic.photometry.background import BackgroundMode
from astromosaic.photometry.photo_settings import (
    PROFILE_LABELS,
    PhotoProfile,
    ProfileMode,
)
from astromosaic.pipeline.framing import (
    MAX_STRETCH_LIMIT,
    MIN_STRETCH_LIMIT,
    FrameLock,
    SkyPose,
)
from astromosaic.pipeline.mosaic import DEFAULT_SKY_BAND, MAX_SHIFT_PX, RenderSpec
from astromosaic.pipeline.refinement import RefinementSpec
from astromosaic.pipeline.sky_pose import ViewAngles, pose_from_angles, view_angles
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel
from astromosaic.ui.decimal_input import axis_value, format_decimal, parse_decimal
from astromosaic.ui.widgets import CollapsibleSection

RAW_SUFFIX_ORDER: tuple[str, ...] = (
    ".nef", ".arw", ".cr2", ".cr3", ".dng", ".raf", ".orf", ".rw2", ".pef"
)
_PANEL_SUFFIX_ORDER: tuple[str, ...] = (
    ".fits", ".fit", ".fts", ".tif", ".tiff", ".xisf", *RAW_SUFFIX_ORDER
)
PANEL_FILES = (
    f"Image panels ({' '.join(f'*{suffix}' for suffix in _PANEL_SUFFIX_ORDER)});;All files (*)"
)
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
            self.form.setContentsMargins(14, 14, 14, 14)
            self.form.setVerticalSpacing(8)
            self.form.setHorizontalSpacing(12)
        else:
            self.tabs = QTabWidget(self)
            self.outer = QVBoxLayout(self)
            self.outer.setContentsMargins(14, 14, 14, 14)
            self.outer.setSpacing(10)
            self.outer.addWidget(self.tabs)
            self.form = self.tab_form(tab)

    def tab_form(self, label: str) -> QFormLayout:
        assert self.tabs is not None
        page = QWidget(self.tabs)
        self.tabs.addTab(page, label)
        form = QFormLayout(page)
        form.setContentsMargins(12, 12, 12, 12)
        form.setVerticalSpacing(8)
        form.setHorizontalSpacing(12)
        return form

    def field(self, label: str, value: object, *, form: QFormLayout | None = None) -> QLineEdit:
        target = form if form is not None else self.form
        edit = QLineEdit(target.parentWidget())
        edit.setAccessibleName(label)
        edit.setText(format_decimal(value, edit.locale()) if isinstance(value, float) else str(value))
        target.addRow(label, edit)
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
        ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_button is not None:
            ok_button.setProperty("primary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        if self.outer is None:
            self.form.addRow(buttons)
        else:
            self.outer.addWidget(buttons)


class _PhotoProfileFields:
    def __init__(
        self,
        form: QFormLayout,
        parent: QWidget,
        profile: PhotoProfile | None,
        *,
        inherit: bool,
        fixed_label: str | None = None,
    ) -> None:
        self.previous = profile
        self._fixed = fixed_label is not None
        self.mode = QComboBox()
        if fixed_label is not None:
            self.mode.addItem(fixed_label, "fixed")
            self.mode.setEnabled(False)
        else:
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
            enabled = not self._fixed and self.mode.currentData() == "icc"
            self.path.setEnabled(enabled)
            browse.setEnabled(enabled)

        self.mode.currentIndexChanged.connect(toggle)
        toggle()

    def settings(self) -> PhotoProfile | None:
        if self._fixed:
            return self.previous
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
        projection_keeps_grid: bool = True,
    ) -> None:
        super().__init__("Mosaic settings", parent, tab="Sky Grid")
        self.project = project
        self.visible_grid = spec = preview_grid or project.render
        self.auto_frame = QCheckBox("Auto Frame")
        self.auto_frame.setToolTip(
            "Automatically fit center, size, and scale to the solved sky panels."
        )
        self.auto_frame.setChecked(project.auto_frame_preview)
        self.form.addRow(self.auto_frame)

        self.stretch_limit = QDoubleSpinBox(self)
        self.stretch_limit.setLocale(self.locale())
        self.stretch_limit.setRange(MIN_STRETCH_LIMIT, MAX_STRETCH_LIMIT)
        self.stretch_limit.setDecimals(1)
        self.stretch_limit.setSingleStep(0.5)
        self.stretch_limit.setSuffix("×")
        self.stretch_limit.setAccessibleName("Largest stretch")
        self.stretch_limit.setToolTip(
            "Auto Frame crops Mercator and Panini where the sky is drawn larger than this many "
            "times the scale at the center. The Crop tool can bring the rest back."
        )
        self.stretch_limit.setValue(project.render.stretch_limit)
        self._stretch_limit_kept = (project.render.stretch_limit, self.stretch_limit.value())
        self.form.addRow("Largest stretch", self.stretch_limit)

        self.ra = self.field("Right ascension (°)", spec.center[0])
        self.ra.setToolTip("Celestial right ascension of the output mosaic center in degrees.")
        self.dec = self.field("Declination (°)", spec.center[1])
        self.dec.setToolTip("Celestial declination of the output mosaic center in degrees.")
        self.output_width = self.field("Width (px)", spec.size[0])
        self.output_width.setToolTip("Output mosaic canvas width in pixels.")
        self.output_height = self.field("Height (px)", spec.size[1])
        self.output_height.setToolTip("Output mosaic canvas height in pixels.")
        self.scale = self.field("Pixel scale (arcsec/px)", spec.scale_arcsec)
        self.scale.setToolTip("Angular resolution of each output pixel in arcseconds.")
        self.rotation = self.field("Rotation (°)", spec.rotation_deg)
        self.rotation.setToolTip("Orientation roll angle of the output sky grid in degrees.")
        if suggested_rotation is not None:
            angle = self.locale().toString(suggested_rotation, "f", 1)
            suggestion = QPushButton(f"Use suggested rotation ({angle}°)")
            suggestion.setProperty("subtle", True)
            suggestion.setToolTip("Use a rotation that reduces the fitted footprint's rectangle.")
            suggestion.clicked.connect(lambda: self.rotation.setText(
                format_decimal(suggested_rotation, self.rotation.locale())
            ))
            self.form.addRow(suggestion)
        self.level = level
        self.view_angles: dict[str, QDoubleSpinBox] = {}
        if level is not None:
            self._add_view_angles()
        self._add_shift(spec)
        crop = spec.crop
        self.crop = self.field(
            "Crop (x, y, width, height)",
            f"{crop.x}, {crop.y}, {crop.width}, {crop.height}" if crop else "",
        )
        self.crop.setPlaceholderText("Full grid (leave blank)")
        self.crop.setToolTip("Optional output crop rectangle in pixels: x, y, width, height.")

        # Progressive disclosure: tuck specialized framing locks & mono refinement inside Advanced
        has_advanced = bool(
            project.frame_locks
            or project.filter_name
            or project.assume_surface_brightness
            or project.refinement is not None
            or not projection_keeps_grid
        )
        self.advanced_section = CollapsibleSection(
            "Advanced Grid & Photometry",
            default_expanded=has_advanced,
            tooltip="Auto Frame locks, projection behavior, common filter, and mono background refinement.",
            parent=self,
        )
        adv_form = QFormLayout()
        adv_form.setContentsMargins(0, 0, 0, 0)
        adv_form.setVerticalSpacing(6)
        adv_form.setHorizontalSpacing(10)

        self.projection_keeps_grid = QCheckBox("Keep center and scale when the projection changes")
        self.projection_keeps_grid.setChecked(projection_keeps_grid)
        self.projection_keeps_grid.setToolTip(
            "When Auto Frame is off, changing the projection in the preview panel keeps the "
            "current center, scale and size; clear this to turn Auto Frame back on."
        )
        adv_form.addRow(self.projection_keeps_grid)

        locks = QHBoxLayout()
        locks.setSpacing(8)
        self.locks: dict[FrameLock, QCheckBox] = {}
        fields: tuple[FrameLock, ...] = ("center", "projection", "size", "scale", "crop")
        for field in fields:
            lock = QCheckBox(field.capitalize())
            lock.setAccessibleName(f"Lock {field} for Auto Frame")
            if field == "crop":
                lock.setToolTip("A fixed pixel crop also keeps its full grid size.")
            else:
                lock.setToolTip(f"Prevent Auto Frame from changing the saved {field}.")
            lock.setChecked(field in project.frame_locks)
            self.locks[field] = lock
            locks.addWidget(lock)
        adv_form.addRow("Auto Frame locks", locks)
        self.auto_frame.toggled.connect(self._update_locks)
        self._update_locks(project.auto_frame_preview)
        self.filter = self.field("Common filter", project.filter_name or "", form=adv_form)
        self.filter.setPlaceholderText(DEFAULT_SKY_BAND)
        self.filter.setToolTip("Assign a known label to panels without a filter or band override.")
        self.assume = QCheckBox("Declare a common surface-brightness scale")
        self.assume.setToolTip("Use this for already-linear panels that share a brightness scale.")
        self.assume.setChecked(project.assume_surface_brightness)
        if input_metadata:
            metadata = QLabel(input_metadata)
            metadata.setProperty("muted", True)
            metadata.setTextFormat(Qt.TextFormat.PlainText)
            metadata.setWordWrap(True)
            adv_form.addRow("Selected sky inputs", metadata)
        adv_form.addRow(self.assume)
        self.background = QComboBox()
        self.background.addItems(["Disabled", "Auto", "None", "Offset", "Plane"])
        self.background.setToolTip(
            "Auto selects a supported background model using independent overlap samples."
        )
        self.background.setCurrentText(
            project.refinement.background.title() if project.refinement else "Disabled"
        )
        adv_form.addRow("Mono refinement background", self.background)
        self.match = self.field(
            "Stellar match radius (px)",
            "Auto" if project.refinement is None or project.refinement.max_shift_px is None
            else project.refinement.max_shift_px,
            form=adv_form,
        )
        self.match.setToolTip("Auto uses qualified WCS errors with a 1–6 output pixel limit.")
        self.match.setEnabled(project.refinement is not None)
        self.background.currentTextChanged.connect(
            lambda value: self.match.setEnabled(value != "Disabled")
        )
        self.advanced_section.body_layout.addLayout(adv_form)
        self.form.addRow(self.advanced_section)
        photo = self.tab_form("Photo")
        self.photo_profile = _PhotoProfileFields(
            photo, self, project.photo_settings.profile, inherit=False
        )
        raw_panels = [
            (number, panel.source.path)
            for number, panel in enumerate(project.panels, 1)
            if panel.source.path.suffix.casefold() in RAW_SUFFIXES
        ]
        saved_balance = project.photo_settings.raw_white_balance
        self.raw_white_balance: QComboBox | None = None
        self._white_balance_index = 0
        if raw_panels or saved_balance is not None:
            combo = QComboBox()
            combo.setToolTip(
                "White balance of camera RAW panels. "
                "As-shot values apply to panels of the same camera model."
            )
            combo.addItem("Daylight", None)
            for number, path in raw_panels:
                combo.addItem(f"As shot, from panel {number} ({path.name})", path)
            if saved_balance is not None:
                # Its own entry: file names can repeat, so it is not matched to a panel.
                self._white_balance_index = combo.count()
                combo.addItem(f"As shot, from {saved_balance.panel} (current)", saved_balance)
            combo.setCurrentIndex(self._white_balance_index)
            self.raw_white_balance = combo
            photo.addRow("RAW white balance", combo)
        self.buttons()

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
        self._grid_edited()

    def _projection_code(self) -> SkyProjection:
        return self.visible_grid.projection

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

    def _add_shift(self, spec: RenderSpec) -> None:
        row = QHBoxLayout()
        tip = (
            "Moves the picture in the frame without tilting the view, so upright lines stay "
            "parallel. Auto Frame places the picture itself; turn it off to shift."
        )
        boxes: list[QDoubleSpinBox] = []
        for name, value in (("Right", spec.shift[0]), ("Down", spec.shift[1])):
            box = QDoubleSpinBox(self)
            box.setLocale(self.locale())
            box.setRange(-MAX_SHIFT_PX, MAX_SHIFT_PX)
            box.setDecimals(1)
            box.setSingleStep(10.0)
            box.setAccessibleName(f"Shift {name.lower()}")
            box.setToolTip(tip)
            box.setValue(value)
            label = QLabel(name)
            label.setBuddy(box)
            row.addWidget(label)
            row.addWidget(box)
            boxes.append(box)
        self.shift_x, self.shift_y = boxes
        self._shift_kept = (
            (spec.shift[0], self.shift_x.value()),
            (spec.shift[1], self.shift_y.value()),
        )
        self.form.addRow("Shift (px)", row)

    def _update_locks(self, auto_frame: bool) -> None:
        self.stretch_limit.setEnabled(auto_frame)
        for box in (self.shift_x, self.shift_y):
            box.setEnabled(not auto_frame)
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
        saved_limit, shown_limit = self._stretch_limit_kept
        typed_limit = self.stretch_limit.value()
        stretch_limit = saved_limit if typed_limit == shown_limit else typed_limit
        shift_values = [
            saved_shift if box.value() == shown_shift else box.value()
            for (saved_shift, shown_shift), box in zip(
                self._shift_kept, (self.shift_x, self.shift_y), strict=True
            )
        ]
        shift = (shift_values[0], shift_values[1])
        entered = replace(
            previous,
            center=(self.decimal(self.ra), self.decimal(self.dec)),
            size=(int(self.output_width.text()), int(self.output_height.text())),
            scale_arcsec=self.decimal(self.scale),
            rotation_deg=self.decimal(self.rotation),
            shift=shift,
            crop=crop,
            stretch_limit=stretch_limit,
        )
        auto_frame = self.auto_frame.isChecked()
        locks: set[FrameLock] = {field for field, box in self.locks.items() if box.isChecked()}
        editable_fields: tuple[FrameLock, ...] = ("center", "size", "scale", "crop")
        entered_fields = {
            field
            for field in editable_fields
            if getattr(entered, field if field != "scale" else "scale_arcsec")
            != getattr(self.visible_grid, field if field != "scale" else "scale_arcsec")
        }
        if auto_frame:
            locks.update(entered_fields)
        if self.level is not None and (
            entered.center != self.visible_grid.center
            or entered.rotation_deg != self.visible_grid.rotation_deg
        ):
            locks.add("center")
        # With Auto Frame off the entered center, size and scale come from the
        # visible grid, so they are saved with the visible grid's projection
        # (the preview can fall back from TAN to ZEA on wide mosaics).
        spec = replace(
            entered,
            projection=self.visible_grid.projection,
            panini_distance=self.visible_grid.panini_distance,
        )
        if auto_frame:
            spec = replace(
                previous,
                center=entered.center if "center" in locks else previous.center,
                projection=previous.projection,
                size=entered.size if "size" in locks or "crop" in locks else previous.size,
                scale_arcsec=entered.scale_arcsec if "scale" in locks else previous.scale_arcsec,
                crop=entered.crop if "crop" in locks else previous.crop,
                rotation_deg=entered.rotation_deg,
                shift=entered.shift,
                panini_distance=entered.panini_distance,
                stretch_limit=entered.stretch_limit,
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
        raw_white_balance = self.project.photo_settings.raw_white_balance
        if (
            self.raw_white_balance is not None
            and self.raw_white_balance.currentIndex() != self._white_balance_index
        ):
            selected = self.raw_white_balance.currentData()
            if selected is None or isinstance(selected, RawWhiteBalance):
                raw_white_balance = selected
            elif isinstance(selected, Path):
                from astromosaic.io.raw import as_shot_white_balance

                raw_white_balance = as_shot_white_balance(selected)
        project = replace(
            self.project,
            render=spec,
            auto_frame_preview=auto_frame,
            frame_locks=frozenset(locks),
            filter_name=self.filter.text().strip() or None,
            assume_surface_brightness=self.assume.isChecked(),
            refinement=refinement,
            photo_settings=replace(
                self.project.photo_settings,
                profile=profile,
                raw_white_balance=raw_white_balance,
            ),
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
        self.weight.setToolTip("Relative weight of this panel when blending overlapping areas.")
        self.band_override = self.field("Sky band override", panel.band_override or "")
        self.band_override.setToolTip("Assign a saved filter label for this panel's sky samples.")
        self.foreground_override = QComboBox()
        self.foreground_override.setToolTip(
            "Override automatic foreground detection for this panel."
        )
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
        self.camera_model.setProperty("muted", True)
        self.camera_model.setTextFormat(Qt.TextFormat.PlainText)
        self.form.addRow("Camera (metadata)", self.camera_model)
        pitch = axis_value(
            panel.optics.pixel_size_x_um, panel.optics.pixel_size_y_um, self.locale()
        )
        self.pixel_size = self._optical_field("Pixel size (µm)", pitch)
        self._legacy_pitch = pitch if isinstance(pitch, str) else None

        self.attachments_section = CollapsibleSection(
            "Manual Attachments (Advanced)",
            default_expanded=True,
            tooltip="Attach an external WCS sidecar JSON or FITS sky mask file.",
            parent=self,
        )
        attach_form = QFormLayout()
        attach_form.setContentsMargins(0, 0, 0, 0)
        attach_form.setVerticalSpacing(6)
        attach_form.setHorizontalSpacing(10)
        self.wcs = self._attachment(
            "WCS sidecar", panel.wcs_sidecar, "WCS sidecar (*.json)", form=attach_form
        )
        self.sky_mask = self._attachment(
            "FITS sky mask", panel.sky_mask, "FITS image (*.fits *.fit *.fts)", form=attach_form
        )
        self.attachments_section.body_layout.addLayout(attach_form)
        self.form.addRow(self.attachments_section)
        photo = self.tab_form("Photo")
        self.photo_source_info = QLabel("Checking source metadata…")
        self.photo_source_info.setTextFormat(Qt.TextFormat.PlainText)
        photo.addRow("Source color", self.photo_source_info)
        is_raw = panel.source.path.suffix.casefold() in RAW_SUFFIXES
        self.photo_profile = _PhotoProfileFields(
            photo,
            self,
            panel.photo_profile,
            inherit=True,
            fixed_label="Camera RAW (linear)" if is_raw else None,
        )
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

    def _attachment(
        self,
        label: str,
        reference: FileReference | None,
        names: str,
        *,
        form: QFormLayout | None = None,
    ) -> QLineEdit:
        path = QLineEdit(str(reference.path) if reference else "")
        path.setReadOnly(True)
        path.setAccessibleName(label)
        browse = QPushButton("Browse…")
        browse.setProperty("subtle", True)
        browse.setAccessibleName(f"Browse for {label}")
        clear = QPushButton("Clear")
        clear.setProperty("subtle", True)
        clear.setAccessibleName(f"Clear {label}")

        def choose() -> None:
            name, _ = QFileDialog.getOpenFileName(self, label, path.text(), names)
            if name:
                path.setText(name)
                path.setModified(True)

        browse.clicked.connect(choose)
        clear.clicked.connect(path.clear)
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(path, 1)
        row.addWidget(browse)
        row.addWidget(clear)
        (form if form is not None else self.form).addRow(label, row)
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
