"""Review the effective desktop export with live preview thumbnail, format cards, and validation."""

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
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from astromosaic.core.job import JobContext
from astromosaic.display import DEFAULT_MIDTONES, DisplayFrame, stretch_rgba
from astromosaic.io.output_size import OutputFormatName, minimum_output_bytes
from astromosaic.photometry.photo import PhotoTone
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


TIFF = OutputFormat("TIFF", (".tiff", ".tif"))
FITS = OutputFormat("FITS", (".fits", ".fit", ".fts"))
XISF = OutputFormat("XISF", (".xisf",))
_ALL_FORMAT_SUFFIXES = frozenset(suffix for fmt in (TIFF, FITS, XISF) for suffix in fmt.suffixes)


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
        layers = self.layer == "composition" and not photo
        formats = (TIFF,) if photo else (TIFF, FITS, XISF) if layout.channels == 1 else (TIFF, XISF)
        minimums = [
            (
                output,
                minimum_output_bytes(
                    output.name,
                    layout.width,
                    layout.height,
                    layout.channels,
                    layers=layers,
                    photo=photo,
                ),
            )
            for output in formats
        ]
        limit = grid.max_output_bytes
        oversized = tuple(
            (
                output,
                f"This {output.name} export needs at least {_size_text(needed)}; "
                f"the project's output limit is {_size_text(limit)}. "
                "Use a crop or a coarser scale.",
            )
            for output, needed in minimums
            if needed > limit
        )
        estimated_bytes = minimums[0][1]
        fields = [
            ("Intent", "sRGB photo" if photo else "Linear mosaic"),
            ("Layer", self.layer.capitalize()),
            ("Dimensions", f"{layout.width:,} × {layout.height:,} px"),
            ("Estimated size", f"{_format_size(estimated_bytes)} uncompressed"),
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
                    ("Tone", "Preserve Tone" if self.tone is None else "Use Preview Tone"),
                )
            )
        alpha = self.layer == "composition" and self.project.workflow == "sky-ground"
        return ExportDescription(
            tuple(fields),
            formats,
            photo,
            self.layer == "composition",
            alpha=alpha,
            layer=self.layer,
            oversized=oversized,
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

    def problem(self, output: OutputFormat) -> str | None:
        return next((reason for fmt, reason in self.oversized if fmt == output), None)

    def coverage(self, output: OutputFormat) -> str:
        if self.photo:
            return "Transparent alpha channel"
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
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Review Mosaic Export")
        self.setMinimumWidth(620 if preview_frame is not None else 540)
        self._description = description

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
            pixels = stretch_rgba(preview_frame, midtones, preserve_tone=preserve_tone)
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
        for name, value in description.fields:
            label = QLabel(value)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            summary_form.addRow(name, label)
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
            reason = description.problem(output)
            if reason is not None:
                btn.setEnabled(False)
                btn.setToolTip(reason)
            else:
                btn.setToolTip(f"Export as {output.name} ({', '.join(output.suffixes)}).")
            btn.clicked.connect(lambda _c=False, i=idx: self.formats.setCurrentIndex(i))
            self._format_group.addButton(btn)
            self._format_buttons.append(btn)
            format_row.addWidget(btn)
        format_row.addStretch(1)
        self.formats.hide()
        form.addRow("Format", format_row)

        self.alpha_box: QCheckBox | None = None
        if description.alpha:
            self.alpha_box = ToggleSwitch("Also write the ground blend weight")
            self.alpha_box.setToolTip(
                "A single-channel TIFF beside the export, named <file>-alpha.tif: 1 where the "
                "ground layer shows, 0 where the sky shows."
            )
            self.alpha_box.toggled.connect(lambda _checked: self._clear_error())
            form.addRow("Alpha", self.alpha_box)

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
        initial_index = next(
            (
                i
                for i, output in enumerate(description.formats)
                if description.problem(output) is None
            ),
            0,
        )
        self.formats.setCurrentIndex(initial_index)
        default_path = destination if destination is not None else self._default_destination(parent)
        self.destination_edit.setText(str(default_path))
        self._swap_known_suffix()
        self._sync_format_buttons()
        self._update_coverage()
        self._update_export_state()

    def _sync_format_buttons(self) -> None:
        current = self.formats.currentIndex()
        for idx, btn in enumerate(self._format_buttons):
            with QSignalBlocker(btn):
                btn.setChecked(idx == current)

    @property
    def output(self) -> OutputFormat:
        return self._description.formats[self.formats.currentIndex()]

    @property
    def write_alpha(self) -> bool:
        return self.alpha_box is not None and self.alpha_box.isChecked()

    def destination(self) -> Path:
        text = self.destination_edit.text().strip()
        if not text:
            raise ValueError("Choose an export destination.")
        return self.output.destination(Path(text))

    def accept(self) -> None:
        problem = self._description.problem(self.output)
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

    def _format_changed(self) -> None:
        self._sync_format_buttons()
        self._update_coverage()
        self._swap_known_suffix()
        self._update_export_state()

    def _destination_changed(self) -> None:
        self._update_export_state()

    def _update_export_state(self) -> None:
        problem = self._description.problem(self.output)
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
        problem = self._description.problem(self.output)
        if problem is not None:
            self._show_error(problem)
            return
        if self.error_label.isVisible() or self.error_label.text():
            self.error_label.clear()
            self.error_label.hide()

    def _update_coverage(self) -> None:
        self._coverage.setText(self._description.coverage(self.output))
