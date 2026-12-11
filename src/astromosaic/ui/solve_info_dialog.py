"""Dialog to collect missing optics and local solver paths for guided plate solving."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from astromosaic.astrometry.hints import PanelOptics, positive_number
from astromosaic.astrometry.solve import SolveOptions
from astromosaic.pipeline.workflow import WorkflowFacts, WorkflowState, solver_ready
from astromosaic.ui.decimal_input import format_decimal, parse_decimal


@dataclass(frozen=True)
class CameraRow:
    camera: str | None
    panels: tuple[int, ...]
    focal_mm: float | None
    pixel_um: float | None
    pixel_estimated: bool
    missing_focal: tuple[int, ...] = ()
    missing_pixel: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class _RowFields:
    row: CameraRow
    focal: QLineEdit
    pixel: QLineEdit
    initial_focal: str
    initial_pixel: str


def camera_rows(state: WorkflowState, facts: WorkflowFacts) -> tuple[CameraRow, ...]:
    """Group panels needing optics or solving by camera in first-panel order."""
    groups: dict[str | None, list[int]] = {}
    for index in state.missing_optics + state.to_solve:
        groups.setdefault(facts.panels[index].camera, []).append(index)
    rows: list[CameraRow] = []
    for camera, indices in groups.items():
        focal = next(
            (facts.panels[i].focal_mm for i in indices if facts.panels[i].focal_mm is not None),
            None,
        )
        pixel_panel = next(
            (facts.panels[i] for i in indices if facts.panels[i].pixel_um is not None),
            None,
        )
        rows.append(
            CameraRow(
                camera=camera,
                panels=tuple(indices),
                focal_mm=focal,
                pixel_um=pixel_panel.pixel_um if pixel_panel is not None else None,
                pixel_estimated=pixel_panel.pixel_estimated if pixel_panel is not None else False,
                missing_focal=tuple(i for i in indices if facts.panels[i].focal_mm is None),
                missing_pixel=tuple(i for i in indices if facts.panels[i].pixel_um is None),
            )
        )
    return tuple(rows)


def _path(value: object) -> Path | None:
    if isinstance(value, str) and (text := value.strip()):
        return Path(text).absolute()
    return None


def _parse_positive(edit: QLineEdit) -> float | None:
    text = edit.text().strip()
    if not text:
        return None
    try:
        value = parse_decimal(text, edit.locale())
    except ValueError:
        return None
    return positive_number(value)


class SolveInfoDialog(QDialog):
    """Collect missing camera optics and ASTAP setup before guided plate solving."""

    def __init__(
        self,
        rows: Sequence[CameraRow],
        options: SolveOptions,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        if parent is not None:
            self.setLocale(parent.locale())
        self.setWindowTitle("Complete Plate Solve Info")
        self._options = options
        self._needs_solver = not solver_ready(options)
        self._row_fields: list[_RowFields] = []
        self.focal_fields: list[QLineEdit] = []
        self.pixel_fields: list[QLineEdit] = []
        self.camera_labels: list[QLabel] = []
        self.estimate_labels: list[QLabel] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        self.setMinimumWidth(460)

        intro = QLabel(
            "Enter the lens focal length and sensor pixel size to plate solve sky panels "
            "automatically, or click Skip to align by star patterns alone."
        )
        intro.setProperty("muted", True)
        intro.setWordWrap(True)
        layout.addWidget(intro)

        for row in rows:
            card = QFrame(self)
            card.setProperty("cardSubtle", True)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(12, 10, 12, 10)
            card_layout.setSpacing(8)

            camera_name = row.camera or "Unknown camera"
            count = len(row.panels)
            label = QLabel(f"{camera_name} ({count} {'panel' if count == 1 else 'panels'})")
            label.setProperty("sectionTitle", True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            self.camera_labels.append(label)
            card_layout.addWidget(label)

            form = QFormLayout()
            form.setContentsMargins(0, 0, 0, 0)
            form.setVerticalSpacing(6)
            form.setHorizontalSpacing(10)
            focal_text = (
                format_decimal(row.focal_mm, self.locale()) if row.focal_mm is not None else ""
            )
            focal_edit = QLineEdit(focal_text)
            focal_edit.setAccessibleName(f"{camera_name} focal length (mm)")
            focal_edit.setToolTip("Effective lens or telescope focal length in millimeters.")
            focal_edit.textChanged.connect(self._update_solve_enabled)
            form.addRow("Focal length (mm)", focal_edit)

            pixel_text = (
                format_decimal(row.pixel_um, self.locale()) if row.pixel_um is not None else ""
            )
            pixel_edit = QLineEdit(pixel_text)
            pixel_edit.setAccessibleName(f"{camera_name} pixel size (µm)")
            pixel_edit.setToolTip("Camera sensor pixel pitch in micrometers.")
            pixel_edit.textChanged.connect(self._update_solve_enabled)
            if row.pixel_estimated and row.pixel_um is not None:
                pixel_row = QHBoxLayout()
                pixel_row.setSpacing(6)
                pixel_row.addWidget(pixel_edit, 1)
                estimate = QLabel("(camera catalog estimate)")
                estimate.setProperty("muted", True)
                estimate.setTextFormat(Qt.TextFormat.PlainText)
                self.estimate_labels.append(estimate)
                pixel_row.addWidget(estimate)
                form.addRow("Pixel size (µm)", pixel_row)
            else:
                form.addRow("Pixel size (µm)", pixel_edit)

            card_layout.addLayout(form)
            layout.addWidget(card)
            self._row_fields.append(
                _RowFields(row, focal_edit, pixel_edit, focal_text.strip(), pixel_text.strip())
            )
            self.focal_fields.append(focal_edit)
            self.pixel_fields.append(pixel_edit)

        self.astap: QLineEdit | None = None
        self.astap_catalog: QLineEdit | None = None
        if self._needs_solver:
            astap_box = QGroupBox("ASTAP")
            astap_form = QFormLayout(astap_box)
            astap_form.setVerticalSpacing(6)
            astap_form.setHorizontalSpacing(10)
            self.astap = self._path_row(
                astap_form, "CLI executable", options.astap, "Programs (*.exe)"
            )
            self.astap_catalog = self._path_row(astap_form, "Catalog folder", options.astap_catalog)
            self.astap.textChanged.connect(self._update_solve_enabled)
            self.astap_catalog.textChanged.connect(self._update_solve_enabled)
            layout.addWidget(astap_box)

        buttons = QDialogButtonBox()
        self.solve_button = buttons.addButton("Solve", QDialogButtonBox.ButtonRole.AcceptRole)
        self.solve_button.setProperty("primary", True)
        self.skip_button = buttons.addButton("Skip", QDialogButtonBox.ButtonRole.RejectRole)
        self.skip_button.setProperty("subtle", True)
        self.solve_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update_solve_enabled()

    def _path_row(
        self, form: QFormLayout, label: str, path: Path | None, file_filter: str | None = None
    ) -> QLineEdit:
        field = QLineEdit(str(path or ""))
        field.setAccessibleName(label)
        browse = QPushButton("Browse…")
        browse.setAccessibleName(f"Browse for {label.lower()}")

        def choose() -> None:
            if file_filter is None:
                selected = QFileDialog.getExistingDirectory(self, label, field.text())
            else:
                selected, _ = QFileDialog.getOpenFileName(
                    self, label, field.text(), f"{file_filter};;All files (*)"
                )
            if selected:
                field.setText(selected)

        browse.clicked.connect(choose)
        row = QHBoxLayout()
        row.addWidget(field, 1)
        row.addWidget(browse)
        form.addRow(label, row)
        return field

    def _is_complete(self) -> bool:
        for entry in self._row_fields:
            if _parse_positive(entry.focal) is None or _parse_positive(entry.pixel) is None:
                return False
        if self._needs_solver:
            assert self.astap is not None and self.astap_catalog is not None
            if not self.astap.text().strip() or not self.astap_catalog.text().strip():
                return False
        return True

    def _update_solve_enabled(self) -> None:
        self.solve_button.setEnabled(self._is_complete())

    def optics(self) -> dict[int, PanelOptics]:
        """Return PanelOptics per panel for changed fields or panels missing prefilled values."""
        result: dict[int, PanelOptics] = {}
        for entry in self._row_fields:
            focal = _parse_positive(entry.focal)
            pitch = _parse_positive(entry.pixel)
            focal_changed = entry.focal.text().strip() != entry.initial_focal
            pixel_changed = entry.pixel.text().strip() != entry.initial_pixel
            for index in entry.row.panels:
                panel_focal = focal if focal_changed or index in entry.row.missing_focal else None
                panel_pitch = pitch if pixel_changed or index in entry.row.missing_pixel else None
                if panel_focal is not None or panel_pitch is not None:
                    result[index] = PanelOptics(panel_focal, panel_pitch, panel_pitch)
        return result

    def solve_options(self) -> SolveOptions | None:
        """Return updated SolveOptions when solver fields were shown, else None."""
        if not self._needs_solver:
            return None
        assert self.astap is not None and self.astap_catalog is not None
        return replace(
            self._options,
            astap=_path(self.astap.text()),
            astap_catalog=_path(self.astap_catalog.text()),
        )
