"""Review the effective desktop export with live preview thumbnail, format cards, and validation."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QStandardPaths, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from astromosaic.core.job import JobContext
from astromosaic.display import DEFAULT_MIDTONES, DisplayFrame, stretch_rgba
from astromosaic.io.output_format import (
    ALPHA_FORMATS,
    DEFAULT_DEPTH,
    DEFAULT_PHOTO,
    DEFAULT_QUALITY,
    MIN_SIZE_PERCENT,
    PHOTO_DEPTHS,
    OutputFormatName,
    PhotoOptions,
    reduced_side,
)
from astromosaic.io.output_size import (
    check_photo_sides,
    minimum_output_bytes,
    photo_output_limit,
    raster_bytes,
)
from astromosaic.photometry.photo import NEUTRAL_COLOR, PhotoColor, PhotoTone
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.storage.project import Layer, MosaicProject, inspect_project_export
from astromosaic.ui.appearance import theme_tokens
from astromosaic.ui.icons import ui_icon
from astromosaic.ui.widgets import ToggleSwitch


def alpha_path(destination: Path) -> Path:
    """The ground blend weight TIFF written beside a composition export."""
    return destination.with_name(f"{destination.stem}-alpha.tif")


def _size_text(num_bytes: int) -> str:
    if num_bytes < 1024**2:
        return f"{max(1, num_bytes // 1024):,} KiB"
    if num_bytes < 1024**3:
        return f"{num_bytes / 1024**2:.1f} MiB"
    return f"{num_bytes / 1024**3:.2f} GiB"


def _limit_text(output: "OutputFormat", needed: int, limit: int, remedy: str) -> str:
    return (
        f"This {output.name} export needs at least {_size_text(needed)}; "
        f"the project's output limit is {_size_text(limit)}. Use {remedy} or a coarser scale."
    )


def _smallest(output: "OutputFormat") -> PhotoOptions:
    """The options whose file is the smallest that ``output`` can write."""
    return PhotoOptions(
        min(PHOTO_DEPTHS[output.name]), False if output.name in ALPHA_FORMATS else None
    )


def _photo_problem(
    output: "OutputFormat", options: PhotoOptions, width: int, height: int, limit: int,
    layers: bool, remedy: str,
) -> str | None:
    """Why a photo of ``width`` x ``height`` pixels does not fit ``output``, if so."""
    encoding = options.resolve(output.name)
    try:
        check_photo_sides(encoding, width, height)
    except ValueError as error:
        return str(error)
    needed = minimum_output_bytes(output.name, width, height, 3, layers=layers, photo=encoding)
    allowed = photo_output_limit(limit, encoding, layers=layers)
    return None if needed <= allowed else _limit_text(output, needed, allowed, remedy)


def _format_size(num_bytes: int) -> str:
    return f"~{_size_text(num_bytes)}"


@dataclass(frozen=True, slots=True)
class OutputFormat:
    name: OutputFormatName
    suffixes: tuple[str, ...]

    @property
    def file_filter(self) -> str:
        return f"{self.name} ({' '.join('*' + suffix for suffix in self.suffixes)})"

    def destination(self, path: Path) -> Path:
        if not path.suffix:
            return path.with_suffix(self.suffixes[0])
        if path.suffix.casefold() not in self.suffixes:
            raise ValueError(f"Choose a {self.name} filename ({', '.join(self.suffixes)}).")
        return path


@dataclass(frozen=True, slots=True)
class ExportChoices:
    format_name: str
    depths: Mapping[str, int]
    alpha: bool
    quality: int
    smooth: bool = False


TIFF = OutputFormat("TIFF", (".tiff", ".tif"))
PNG = OutputFormat("PNG", (".png",))
JPEG = OutputFormat("JPEG", (".jpg", ".jpeg"))
FITS = OutputFormat("FITS", (".fits", ".fit", ".fts"))
XISF = OutputFormat("XISF", (".xisf",))
_ALL_FORMAT_SUFFIXES = frozenset(
    suffix for fmt in (TIFF, PNG, JPEG, FITS, XISF) for suffix in fmt.suffixes
)
_DEPTH_LABELS: tuple[tuple[int, str], ...] = (
    (8, "8-bit"),
    (16, "16-bit"),
    (32, "32-bit float"),
)
_FITS_NOTE = (
    "Linear RGB, coverage, sky position and the picture with the current tone in one file."
)


def _tone_text(tone: PhotoTone | None) -> str:
    stretched = tone is not None and tone.midtones is not None
    text = "Use Preview Tone" if stretched else "Preserve Tone"
    return f"{text} · Neutral shadows" if tone is not None and tone.neutral_shadows else text


def _color_text(project: MosaicProject, tone: PhotoTone | None) -> str:
    parts = []
    if project.photo_settings.auto_color:
        measured = tone is not None and tone.gains is not None
        parts.append("Auto color" if measured else "Auto color not available")
    if not (color := project.photo_color).is_neutral:
        parts.append(f"Temperature {color.temperature:+d} · Tint {color.tint:+d}")
    return " · ".join(parts) or "Unchanged"


def _halpha_text(project: MosaicProject) -> str:
    count, strength = len(project.halpha_indices()), project.halpha.strength
    panels = "1 panel" if count == 1 else f"{count} panels"
    return f"{strength} % · {panels}"


@dataclass(frozen=True, slots=True)
class ExportRequest:
    project: MosaicProject
    layer: Layer
    band: str | None
    photo_grid: RenderSpec | None = None
    tone: PhotoTone | None = None

    def review(self, context: JobContext) -> "ExportDescription":
        layout = inspect_project_export(
            self.project, self.layer, self.band, self.photo_grid, context
        )
        grid = self.photo_grid or self.project.render
        photo = self.photo_grid is not None
        formats = (TIFF, PNG, JPEG, FITS) if photo else (TIFF, FITS, XISF)
        limit = grid.max_output_bytes
        oversized_items: list[tuple[OutputFormat, str]] = []
        for output in formats:
            if photo:
                # The format is out only when its smallest encoding does not fit.
                layers = self.layer == "composition" and output.name == "FITS"
                reason = _photo_problem(
                    output, _smallest(output), layout.width, layout.height, limit, layers,
                    "a smaller size, a crop",
                )
                if reason is not None:
                    oversized_items.append((output, reason))
                continue
            needed = minimum_output_bytes(
                output.name,
                layout.width,
                layout.height,
                layout.channels,
                layers=self.layer == "composition",
                photo=None,
            )
            if needed > limit:
                oversized_items.append((output, _limit_text(output, needed, limit, "a crop")))
        oversized = tuple(oversized_items)
        fields = [
            ("Intent", "sRGB photo" if photo else "Linear mosaic"),
            ("Layer", self.layer.capitalize()),
            ("Dimensions", f"{layout.width:,} × {layout.height:,} px"),
        ]
        if self.layer == "sky":
            ra, dec = grid.center
            fields.append(("Sky band", self.band or self.project.filter_name or "All sky panels"))
            effective = "Fitted preview grid" if photo else "Saved scientific grid"
            fields.append(
                (
                    "Grid",
                    f"{effective} · {grid.projection} · RA {ra:.7g}°, Dec {dec:.7g}°\n"
                    f"{grid.scale_arcsec:g} arcsec/px · Rotation {grid.rotation_deg:g}°",
                )
            )
            crop = grid.crop
            fields.append(
                (
                    "Crop",
                    "Full grid"
                    if crop is None
                    else f"{crop.x}, {crop.y} · {crop.width} × {crop.height} px",
                )
            )
        else:
            ra, dec = grid.center
            fields.append(
                (
                    "Grid",
                    f"Sky grid · {grid.projection} · RA {ra:.7g}°, Dec {dec:.7g}°\n"
                    f"{grid.scale_arcsec:g} arcsec/px · Rotation {grid.rotation_deg:g}°",
                )
            )
            fields.append(("Ground", "Placed on the sky grid by the saved ground solution"))
        if photo:
            fields.extend(
                (
                    ("ICC profile", "sRGB"),
                    ("Tone", _tone_text(self.tone)),
                    ("Color", _color_text(self.project, self.tone)),
                )
            )
            if self.project.halpha_indices() and self.layer != "ground" and self.band is None:
                fields.append(("H-alpha", _halpha_text(self.project)))
        alpha = self.layer == "composition" and self.project.workflow == "sky-ground"
        return ExportDescription(
            tuple(fields),
            formats,
            photo,
            self.layer == "composition",
            alpha=alpha,
            layer=self.layer,
            oversized=oversized,
            width=layout.width,
            height=layout.height,
            channels=layout.channels,
            limit=limit,
            scale_arcsec=grid.scale_arcsec,
        )


@dataclass(frozen=True, slots=True)
class ExportDescription:
    fields: tuple[tuple[str, str], ...]
    formats: tuple[OutputFormat, ...]
    photo: bool
    layers: bool
    alpha: bool = False  # the ground blend weight can be written beside the composition
    layer: Layer = "sky"
    oversized: tuple[tuple[OutputFormat, str], ...] = ()
    width: int = 0
    height: int = 0
    channels: int = 3
    limit: int | None = None  # the project's output limit
    scale_arcsec: float | None = None  # of the full grid

    def photo_size(self, percent: int) -> tuple[int, int]:
        """The sides of the file at ``percent`` of the grid."""
        return reduced_side(self.width, percent), reduced_side(self.height, percent)

    def problem(
        self, output: OutputFormat, options: PhotoOptions | None = None, *, percent: int = 100
    ) -> str | None:
        """Why ``output`` cannot be written with ``options``, or at all at ``percent``."""
        percent = percent if options is None else options.size_percent
        reason = next((reason for fmt, reason in self.oversized if fmt == output), None)
        if not self.photo or self.limit is None or (percent == 100 and reason is not None):
            return reason
        width, height = self.photo_size(percent)
        layers = self.layers and output.name == "FITS"
        reason = _photo_problem(
            output, _smallest(output), width, height, self.limit, layers, "a smaller size, a crop"
        )
        if reason is not None or options is None:
            return reason
        return _photo_problem(
            output, options, width, height, self.limit, layers,
            "a lower bit depth, no alpha channel, a smaller size, a crop",
        )

    def size_text(self, output: OutputFormat, options: PhotoOptions = DEFAULT_PHOTO) -> str:
        if self.width <= 0 or self.height <= 0:
            return ""
        if self.photo:
            encoding = options.resolve(output.name)
            has_layers = self.layers and output.name == "FITS"
            width, height = self.photo_size(options.size_percent)
            size = raster_bytes(
                output.name, width, height, 3, layers=has_layers, photo=encoding
            )
            if output.name in ("PNG", "JPEG"):
                return f"up to {_format_size(size)}"
            return f"{_format_size(size)} uncompressed"
        size = raster_bytes(
            output.name, self.width, self.height, self.channels, layers=self.layers, photo=None
        )
        return f"{_format_size(size)} uncompressed"

    def coverage(self, output: OutputFormat, options: PhotoOptions = DEFAULT_PHOTO) -> str:
        if self.photo:
            encoding = options.resolve(output.name)
            if output.name == "TIFF":
                return (
                    "Transparent alpha channel"
                    if encoding.alpha
                    else "Black canvas with a coverage SubIFD"
                )
            if output.name == "PNG":
                return (
                    "Transparent alpha channel"
                    if encoding.alpha
                    else "None; uncovered canvas is black"
                )
            if output.name == "JPEG":
                return "None; uncovered canvas is black"
            text = "COVERAGE extension"
            return f"{text} · LAYERS and GROUND_WEIGHT extensions" if self.layers else text
        descriptions = {
            TIFF: ("Coverage SubIFD", "Layer contributions SubIFD"),
            FITS: ("COVERAGE extension", "LAYERS extension"),
            XISF: ("Coverage attachment", "Layer contributions attachment"),
        }
        coverage, layers = descriptions[output]
        return f"{coverage} · {layers}" if self.layers else coverage


class ExportReview(QDialog):
    def __init__(
        self,
        description: ExportDescription,
        parent: QWidget | None = None,
        *,
        destination: Path | None = None,
        preview_frame: DisplayFrame | None = None,
        midtones: float = DEFAULT_MIDTONES / 100.0,
        preserve_tone: bool = True,
        color: PhotoColor = NEUTRAL_COLOR,
        remembered: ExportChoices | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Review Mosaic Export")
        self.setMinimumWidth(620 if preview_frame is not None else 540)
        self._description = description
        self._depths: dict[OutputFormatName, int] = (
            {fmt.name: DEFAULT_DEPTH[fmt.name] for fmt in description.formats}
            if description.photo
            else {}
        )
        self._alpha_default = True
        self._quality_default = DEFAULT_QUALITY
        self._smooth_default = False
        if description.photo and remembered is not None:
            for fmt in description.formats:
                saved_depth = remembered.depths.get(fmt.name)
                if saved_depth in PHOTO_DEPTHS[fmt.name]:
                    self._depths[fmt.name] = saved_depth
            if isinstance(remembered.alpha, bool):
                self._alpha_default = remembered.alpha
            if (
                isinstance(remembered.quality, int)
                and not isinstance(remembered.quality, bool)
                and 1 <= remembered.quality <= 100
            ):
                self._quality_default = remembered.quality
            self._smooth_default = remembered.smooth is True

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(12)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        title = QLabel("Photo Export (sRGB)" if description.photo else "Scientific Mosaic Export")
        title.setProperty("sectionTitle", True)
        header.addWidget(title)
        badge = QLabel(description.layer.capitalize())
        badge.setProperty("badgeState", "active")
        header.addWidget(badge)
        header.addStretch(1)
        outer.addLayout(header)

        intro = QLabel("Verify output parameters and choose where to save the rendered mosaic.")
        intro.setProperty("muted", True)
        intro.setWordWrap(True)
        outer.addWidget(intro)

        columns = QHBoxLayout()
        columns.setSpacing(12)

        if preview_frame is not None:
            thumb_card = QFrame(self)
            thumb_card.setProperty("cardSubtle", True)
            thumb_layout = QVBoxLayout(thumb_card)
            thumb_layout.setContentsMargins(10, 10, 10, 10)
            thumb_layout.setSpacing(6)
            pixels = stretch_rgba(
                preview_frame, midtones, preserve_tone=preserve_tone, color=color
            )
            w, h = preview_frame.size
            image = QImage(pixels.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
            pixmap = QPixmap.fromImage(image).scaled(
                240,
                190,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            thumb = QLabel(thumb_card)
            thumb.setPixmap(pixmap)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb_layout.addWidget(thumb, 1)
            caption = QLabel("Current preview", thumb_card)
            caption.setProperty("muted", True)
            caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb_layout.addWidget(caption)
            columns.addWidget(thumb_card)

        summary_card = QFrame(self)
        summary_card.setProperty("cardSubtle", True)
        summary_form = QFormLayout(summary_card)
        summary_form.setContentsMargins(12, 10, 12, 10)
        summary_form.setVerticalSpacing(6)
        summary_form.setHorizontalSpacing(14)
        self._summary_form = summary_form
        self._dimensions_label: QLabel | None = None
        self._grid_labels: list[tuple[str, str, QLabel]] = []  # name, text at full size, label
        self._size_label = QLabel()
        self._size_label.setTextFormat(Qt.TextFormat.PlainText)
        self._size_label.setWordWrap(True)
        has_dimensions = False
        for name, value in description.fields:
            label = QLabel(value)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            summary_form.addRow(name, label)
            if name in ("Grid", "Crop"):
                self._grid_labels.append((name, value, label))
            if name == "Dimensions":
                self._dimensions_label = label
                summary_form.addRow("Estimated size", self._size_label)
                has_dimensions = True
        if not has_dimensions:
            summary_form.addRow("Estimated size", self._size_label)
        self._coverage = QLabel()
        self._coverage.setProperty("muted", True)
        self._coverage.setWordWrap(True)
        summary_form.addRow("Coverage", self._coverage)
        columns.addWidget(summary_card, 1)
        outer.addLayout(columns)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(8)
        form.setHorizontalSpacing(12)
        self._form = form

        self.formats = QComboBox()
        self.formats.setAccessibleName("Export file format")
        self.formats.setToolTip("Select the output file format for the rendered mosaic.")
        for output in description.formats:
            self.formats.addItem(output.name)

        # Visual segmented format buttons synced with self.formats
        format_row = QHBoxLayout()
        format_row.setContentsMargins(0, 0, 0, 0)
        format_row.setSpacing(6)
        self._format_group = QButtonGroup(self)
        self._format_group.setExclusive(True)
        self._format_buttons: list[QToolButton] = []
        for idx, output in enumerate(description.formats):
            btn = QToolButton(self)
            btn.setText(output.name)
            btn.setCheckable(True)
            btn.setProperty("segmented", True)
            self._show_format_state(output, btn, 100)
            btn.clicked.connect(lambda _c=False, i=idx: self.formats.setCurrentIndex(i))
            self._format_group.addButton(btn)
            self._format_buttons.append(btn)
            format_row.addWidget(btn)
        format_row.addStretch(1)
        self.formats.hide()
        form.addRow("Format", format_row)

        self._depth_row: QWidget | None = None
        self._depth_group: QButtonGroup | None = None
        self._depth_buttons: dict[int, QToolButton] = {}
        self.transparency_box: QCheckBox | None = None
        self.quality_box: QSpinBox | None = None
        self._photo_note: QLabel | None = None
        self.size_box: QSpinBox | None = None
        self.smooth_box: QCheckBox | None = None
        self._smooth_note: QLabel | None = None
        if description.photo:
            depth_row = QWidget(self)
            depth_layout = QHBoxLayout(depth_row)
            depth_layout.setContentsMargins(0, 0, 0, 0)
            depth_layout.setSpacing(6)
            depth_group = QButtonGroup(self)
            depth_group.setExclusive(True)
            for bits, text in _DEPTH_LABELS:
                btn = QToolButton(depth_row)
                btn.setText(text)
                btn.setCheckable(True)
                btn.setProperty("segmented", True)
                btn.clicked.connect(lambda _c=False, b=bits: self._depth_changed(b))
                depth_group.addButton(btn)
                self._depth_buttons[bits] = btn
                depth_layout.addWidget(btn)
            depth_layout.addStretch(1)
            self._depth_group = depth_group
            self._depth_row = depth_row
            form.addRow("Bit depth", depth_row)

            self.transparency_box = ToggleSwitch("Include alpha channel")
            self.transparency_box.setChecked(self._alpha_default)
            self.transparency_box.toggled.connect(self._photo_option_changed)
            form.addRow("Alpha", self.transparency_box)

            self.quality_box = QSpinBox(self)
            self.quality_box.setRange(1, 100)
            self.quality_box.setMaximumWidth(90)
            self.quality_box.setAccessibleName("JPEG quality")
            self.quality_box.setValue(self._quality_default)
            self.quality_box.valueChanged.connect(self._photo_option_changed)
            form.addRow("Quality", self.quality_box)

            self.size_box = QSpinBox(self)
            self.size_box.setRange(MIN_SIZE_PERCENT, 100)
            self.size_box.setSingleStep(5)
            self.size_box.setSuffix(" %")
            self.size_box.setMaximumWidth(90)
            self.size_box.setAccessibleName("Photo size")
            self.size_box.setToolTip("Side length of the picture, in percent of the full grid.")
            self.size_box.setValue(100)
            self.size_box.valueChanged.connect(self._photo_size_changed)
            form.addRow("Size", self.size_box)

            self.smooth_box = ToggleSwitch("Smooth downsizing")
            self.smooth_box.setToolTip(
                "Average the source pixels under each output pixel, so small stars keep their "
                "brightness in a reduced picture. The CPU draws it, and it takes longer."
            )
            self.smooth_box.setChecked(self._smooth_default)
            self.smooth_box.toggled.connect(self._photo_option_changed)
            form.addRow("Downsizing", self.smooth_box)
            self._smooth_note = QLabel(
                "Without smooth downsizing, small stars can look brighter or fainter than in "
                "the preview.",
                self,
            )
            self._smooth_note.setProperty("muted", True)
            self._smooth_note.setWordWrap(True)
            form.addRow("", self._smooth_note)

            self._photo_note = QLabel(self)
            self._photo_note.setProperty("muted", True)
            self._photo_note.setWordWrap(True)
            form.addRow("", self._photo_note)

        self.alpha_box: QCheckBox | None = None
        if description.alpha:
            self.alpha_box = ToggleSwitch("Also write the ground blend weight")
            self.alpha_box.setToolTip(
                "A single-channel TIFF beside the export, named <file>-alpha.tif: 1 where the "
                "ground layer shows, 0 where the sky shows."
            )
            self.alpha_box.toggled.connect(lambda _checked: self._clear_error())
            form.addRow("Ground weight", self.alpha_box)

        self.destination_edit = QLineEdit()
        self.destination_edit.setAccessibleName("Export destination")
        self.destination_edit.setToolTip("Full file path for the exported mosaic.")
        browse = QPushButton("Browse…")
        browse.setIcon(ui_icon("open", size=14))
        browse.setProperty("subtle", True)
        browse.setAccessibleName("Browse for export destination")
        browse.clicked.connect(self._browse)
        destination_row = QHBoxLayout()
        destination_row.setContentsMargins(0, 0, 0, 0)
        destination_row.setSpacing(6)
        destination_row.addWidget(self.destination_edit, 1)
        destination_row.addWidget(browse)
        self.error_label = QLabel()
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setWordWrap(True)
        self.error_label.setProperty("errorText", True)
        self.error_label.hide()
        destination_box = QVBoxLayout()
        destination_box.setContentsMargins(0, 0, 0, 0)
        destination_box.setSpacing(6)
        destination_box.addLayout(destination_row)
        destination_box.addWidget(self.error_label)
        form.addRow("Save as", destination_box)
        outer.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._export_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._export_button.setText("Export")
        self._export_button.setIcon(ui_icon("export", color=theme_tokens().accent_text, size=14))
        self._export_button.setProperty("primary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self.formats.currentIndexChanged.connect(self._format_changed)
        self.destination_edit.textChanged.connect(self._destination_changed)
        remembered_index = (
            next(
                (
                    i
                    for i, output in enumerate(description.formats)
                    if output.name == remembered.format_name and description.problem(output) is None
                ),
                None,
            )
            if description.photo and remembered is not None
            else None
        )
        initial_index = (
            remembered_index
            if remembered_index is not None
            else next(
                (
                    i
                    for i, output in enumerate(description.formats)
                    if description.problem(output) is None
                ),
                0,
            )
        )
        self.formats.setCurrentIndex(initial_index)
        default_path = destination if destination is not None else self._default_destination(parent)
        self.destination_edit.setText(str(default_path))
        self._swap_known_suffix()
        self._sync_format_buttons()
        self._sync_photo_controls()
        self._update_coverage()
        self._update_size()
        self._update_export_state()

    def _sync_format_buttons(self) -> None:
        current = self.formats.currentIndex()
        for idx, btn in enumerate(self._format_buttons):
            with QSignalBlocker(btn):
                btn.setChecked(idx == current)

    def _sync_photo_controls(self) -> None:
        if not self._description.photo:
            return
        name = self.output.name
        depths = PHOTO_DEPTHS[name]
        if self._depth_row is not None:
            self._form.setRowVisible(self._depth_row, len(depths) > 1)
            for bits, btn in self._depth_buttons.items():
                btn.setVisible(bits in depths)
                with QSignalBlocker(btn):
                    btn.setChecked(bits == self._depths[name])
        if self.transparency_box is not None:
            self._form.setRowVisible(self.transparency_box, name in ALPHA_FORMATS)
        if self.quality_box is not None:
            self._form.setRowVisible(self.quality_box, name == "JPEG")
        if self._smooth_note is not None and self.smooth_box is not None:
            reduced = self.size_box is not None and self.size_box.value() < 100
            self._form.setRowVisible(
                self._smooth_note, reduced and not self.smooth_box.isChecked()
            )
        if self._photo_note is not None:
            if name == "FITS":
                text = (
                    f"{_FITS_NOTE} Values outside 0-1 are clipped."
                    if self._depths[name] == 16
                    else _FITS_NOTE
                )
            elif name == "JPEG":
                text = "8-bit, without transparency."
            else:
                text = ""
            self._photo_note.setText(text)
            self._form.setRowVisible(self._photo_note, bool(text))
        layout = self.layout()
        if self.isVisible() and layout is not None:
            # A new row must not take the height of the wrapped lines above it.
            layout.activate()
            self.resize(self.width(), max(self.height(), layout.totalHeightForWidth(self.width())))

    @property
    def output(self) -> OutputFormat:
        return self._description.formats[self.formats.currentIndex()]

    @property
    def photo_options(self) -> PhotoOptions:
        if not self._description.photo:
            return DEFAULT_PHOTO
        name = self.output.name
        alpha = (
            self.transparency_box.isChecked()
            if self.transparency_box is not None and name in ALPHA_FORMATS
            else None
        )
        quality = (
            self.quality_box.value()
            if self.quality_box is not None and name == "JPEG"
            else None
        )
        return PhotoOptions(
            bit_depth=self._depths[name],
            alpha=alpha,
            quality=quality,
            size_percent=self.size_box.value() if self.size_box is not None else 100,
            smooth=self.smooth_box is not None and self.smooth_box.isChecked(),
        )

    @property
    def choices(self) -> ExportChoices:
        return ExportChoices(
            format_name=self.output.name,
            depths={str(name): depth for name, depth in self._depths.items()},
            alpha=(
                self.transparency_box.isChecked()
                if self.transparency_box is not None
                else self._alpha_default
            ),
            quality=(
                self.quality_box.value()
                if self.quality_box is not None
                else self._quality_default
            ),
            smooth=(
                self.smooth_box.isChecked()
                if self.smooth_box is not None
                else self._smooth_default
            ),
        )

    @property
    def write_alpha(self) -> bool:
        return self.alpha_box is not None and self.alpha_box.isChecked()

    def destination(self) -> Path:
        text = self.destination_edit.text().strip()
        if not text:
            raise ValueError("Choose an export destination.")
        return self.output.destination(Path(text))

    def accept(self) -> None:
        problem = self._description.problem(self.output, self.photo_options)
        if problem is not None:
            self._show_error(problem)
            return
        try:
            path = self.destination()
        except ValueError as error:
            self._show_error(str(error))
            return
        if path.exists() or path.is_symlink():
            self._show_error(f"The output file already exists: {path}")
            return
        if self.write_alpha:
            alpha = alpha_path(path)
            if alpha.exists() or alpha.is_symlink():
                self._show_error(f"The alpha file already exists: {alpha}. Choose another name.")
                return
        self._clear_error()
        super().accept()

    def _default_destination(self, parent: QWidget | None) -> Path:
        project_path = getattr(parent, "project_path", None)
        if isinstance(project_path, Path):
            folder = project_path.parent
            stem = project_path.stem or "mosaic"
        else:
            pictures = QStandardPaths.writableLocation(
                QStandardPaths.StandardLocation.PicturesLocation
            )
            folder = Path(pictures) if pictures else Path.cwd()
            stem = "mosaic"
        return folder / f"{stem}-{self._description.layer}{self.output.suffixes[0]}"

    def _browse(self) -> None:
        title = "Export Photo Mosaic" if self._description.photo else "Export Mosaic"
        name, _ = QFileDialog.getSaveFileName(
            self,
            title,
            self.destination_edit.text().strip(),
            self.output.file_filter,
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if name:
            self.destination_edit.setText(name)

    def _swap_known_suffix(self) -> None:
        text = self.destination_edit.text().strip()
        if not text:
            return
        path = Path(text)
        suffix = path.suffix.casefold()
        if suffix and suffix not in self.output.suffixes and suffix in _ALL_FORMAT_SUFFIXES:
            self.destination_edit.setText(str(path.with_suffix(self.output.suffixes[0])))

    def _depth_changed(self, bits: int) -> None:
        self._depths[self.output.name] = bits
        self._sync_photo_controls()
        self._update_coverage()
        self._update_size()
        self._update_export_state()

    def _photo_size_changed(self, percent: int) -> None:
        for output, btn in zip(self._description.formats, self._format_buttons, strict=True):
            self._show_format_state(output, btn, percent)
        width, height = self._description.photo_size(percent)
        if self._dimensions_label is not None:
            self._dimensions_label.setText(f"{width:,} × {height:,} px")
        scale = self._description.scale_arcsec
        for name, text, label in self._grid_labels:
            if name == "Grid" and scale is not None:
                text = text.replace(
                    f"{scale:g} arcsec/px", f"{scale * 100 / percent:g} arcsec/px"
                )
            elif name == "Crop" and percent != 100 and text != "Full grid":
                text = f"{text} at full size"
            label.setText(text)
        self._photo_option_changed()

    def _show_format_state(self, output: OutputFormat, btn: QToolButton, percent: int) -> None:
        reason = self._description.problem(output, percent=percent)
        btn.setEnabled(reason is None)
        btn.setToolTip(reason or f"Export as {output.name} ({', '.join(output.suffixes)}).")

    def _photo_option_changed(self) -> None:
        self._sync_photo_controls()
        self._update_coverage()
        self._update_size()
        self._update_export_state()

    def _format_changed(self) -> None:
        self._sync_format_buttons()
        self._sync_photo_controls()
        self._update_coverage()
        self._update_size()
        self._swap_known_suffix()
        self._update_export_state()

    def _destination_changed(self) -> None:
        self._update_export_state()

    def _update_export_state(self) -> None:
        problem = self._description.problem(self.output, self.photo_options)
        has_path = bool(self.destination_edit.text().strip())
        self._export_button.setEnabled(has_path and problem is None)
        if problem is not None:
            self._show_error(problem)
        else:
            self._clear_error()

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()

    def _clear_error(self) -> None:
        problem = self._description.problem(self.output, self.photo_options)
        if problem is not None:
            self._show_error(problem)
            return
        if self.error_label.isVisible() or self.error_label.text():
            self.error_label.clear()
            self.error_label.hide()

    def _update_coverage(self) -> None:
        self._coverage.setText(self._description.coverage(self.output, self.photo_options))

    def _update_size(self) -> None:
        text = self._description.size_text(self.output, self.photo_options)
        self._size_label.setText(text)
        self._summary_form.setRowVisible(self._size_label, bool(text))
