"""Project panel properties and edits for the desktop table."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QDateTime,
    QEvent,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    QRect,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QImage,
    QPainter,
    QPaintEvent,
    QPalette,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QLabel,
    QLineEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QWidget,
)

from astromosaic.astrometry.hints import PanelOptics
from astromosaic.pipeline.mask_preview import PREVIEW_SIZE
from astromosaic.pipeline.workflow import STATUS_TEXT
from astromosaic.storage.project import (
    FileReference,
    PanelInspection,
    PanelSolveOutcome,
    ProjectPanel,
)
from astromosaic.ui.appearance import theme_tokens
from astromosaic.ui.decimal_input import axis_value, format_decimal, parse_decimal
from astromosaic.ui.role_colors import MASK_LABELS, REVIEW_COLOR, ROLE_COLORS, ROLE_LABELS

_PIXEL_SIZE = "Pixel size (µm)"
_FOCAL_LENGTH = "Focal length (mm)"

_WIDTHS = {
    "Panel": 160,
    "Status": 130,
    "Role": 120,
    "Mask": 104,
    "Sky": 46,
    "WCS": 94,
    "Solve result": 130,
    "Alignment": 100,
    "Enhancement": 108,
    "Weight": 64,
    "Band": 65,
    "Ground": 104,
    _PIXEL_SIZE: 120,
    _FOCAL_LENGTH: 133,
    "Camera": 146,
    "Size (px)": 112,
    "Foreground": 125,
    "Sky mask": 110,
    "Link": 115,
    "Telescope": 150,
    "Optical scale (″/px)": 151,
    "Embedded scale (″/px)": 154,
    "File type": 80,
    "Channels": 83,
    "Unit": 90,
    "BITPIX": 70,
    "BSCALE": 75,
    "BZERO": 75,
    "BLANK": 75,
    "Embedded band": 120,
    "Embedded focal (mm)": 149,
    "Source pixel size (µm)": 158,
    "Suggested foreground": 148,
    "Mask sources": 160,
    "WCS source": 145,
    "Source path": 365,
    "WCS sidecar": 260,
    "Mask file": 260,
    "Bytes": 108,
    "Modified": 160,
}
COLUMNS = tuple(_WIDTHS)
VIEWS = {
    "Overview": (
        "Panel",
        "Status",
        "Role",
        "Mask",
        "Sky",
        "Sky mask",
        "WCS",
        "Solve result",
        "Alignment",
        "Enhancement",
        "Weight",
        "Band",
        "Ground",
        _PIXEL_SIZE,
        _FOCAL_LENGTH,
        "Camera",
        "Size (px)",
    ),
    "Essential": (
        "Panel",
        "Status",
        "Role",
        "Sky mask",
        "Alignment",
        "Enhancement",
        "Ground",
    ),
    "Optics": (
        "Panel",
        "Camera",
        "Telescope",
        _FOCAL_LENGTH,
        _PIXEL_SIZE,
        "Optical scale (″/px)",
        "Embedded scale (″/px)",
        "Embedded focal (mm)",
        "Source pixel size (µm)",
    ),
    "Files": (
        "Panel",
        "Link",
        "File type",
        "Size (px)",
        "Channels",
        "Unit",
        "Source path",
        "WCS sidecar",
        "Mask file",
        "Bytes",
        "Modified",
    ),
    "All properties": COLUMNS,
}
_EDITABLE = {"Weight", "Band", _FOCAL_LENGTH, _PIXEL_SIZE}
_STAGES = {
    "existing-wcs": "Existing WCS",
    "gaia-dr3": "Gaia DR3",
    "astap-hinted": "ASTAP hinted",
    "astap-blind": "ASTAP recovery",
    "camera-model": "Alignment camera model",
}
_HEADER_TOOLTIPS: dict[str, str] = {
    "Panel": "Source image filename. Double-click to open settings or edit mask.",
    "Status": "Current readiness step for plate solving and alignment.",
    "Role": "Whether this panel contributes sky, ground, or both layers.",
    "Mask": "Thumbnail preview of the panel's sky/ground mask.",
    "Sky": "Include this panel in the sky layer mosaic.",
    "Sky mask": "Automatic, edited, or attached sky/ground mask state.",
    "WCS": "Celestial coordinate solution state (Embedded, Sidecar, or Missing).",
    "Solve result": "Outcome of the most recent local plate solve.",
    "Alignment": "Sky bundle-adjustment placement status after running Align.",
    "Enhancement": "RC Astro enhancement cache status (Enhanced or Missing).",
    "Weight": "Relative blend weight of this panel in overlap regions.",
    "Band": "Filter or spectral band used to group sky panels.",
    "Ground": "Ground-layer stitching placement status in Sky + Ground mode.",
    _PIXEL_SIZE: "Camera sensor pixel pitch in micrometers (used for plate solving).",
    _FOCAL_LENGTH: "Lens or telescope focal length in millimeters (used for plate solving).",
    "Camera": "Camera model detected from FITS/EXIF metadata.",
    "Size (px)": "Image width and height in pixels.",
}
_Role = Qt.ItemDataRole
_Index = QModelIndex | QPersistentModelIndex
_ROOT = QModelIndex()


@dataclass
class PanelRow:
    panel: ProjectPanel
    values: dict[str, object]
    detail: str
    linked: bool
    source_linked: bool
    catalog_pixel_size: bool
    preview: tuple[bytes, int, int] | None = None


def panel_row(
    panel: ProjectPanel,
    info: PanelInspection | None,
    outcome: PanelSolveOutcome | None,
    project_band: str | None,
    alignment: str | None = None,
    preview: tuple[bytes, int, int] | None = None,
    ground: str | None = None,
    status: str | None = None,
    enhancement: str | None = None,
    file_statuses: Mapping[FileReference, str] | None = None,
    halpha_left_out: str | None = None,
) -> PanelRow:
    references = panel.references()
    statuses = {
        role: (
            file_statuses[ref]
            if file_statuses is not None and ref in file_statuses
            else ref.status()
        )
        for role, ref in references
    }
    attention = [f"{role} {value.lower()}" for role, value in statuses.items() if value != "Ready"]
    detail = [f"{role}: {ref.path}" for role, ref in references]
    wcs = info.wcs_status if info else "Checking…"
    if statuses["Source"] != "Ready":
        wcs = "Unavailable"
        info = None
    elif statuses.get("WCS sidecar", "Ready") != "Ready":
        wcs = "Invalid"
    if info:
        detail.append(info.detail)
    if enhancement == "Missing":
        detail.append(
            "Enhancement missing: preview shows the plain panel until Enhance Panels runs."
        )
    role = ROLE_LABELS[panel.role] + (" (manual)" if panel.role_manual else "")
    if panel.halpha:
        role = "H-alpha"
        if halpha_left_out is not None:
            role = "H-alpha (left out)"
            detail.append(f"Left out of H-alpha: {halpha_left_out.rstrip('.')}.")
    result = None
    if outcome:
        result = (
            _STAGES[outcome.stage]
            if outcome.sidecar and outcome.stage
            else outcome.status.replace("-", " ").capitalize()
        )
        if outcome.error:
            detail.append(outcome.error)
        for attempt in outcome.attempts:
            message = f"{_STAGES[attempt.stage]} {attempt.outcome}. {attempt.detail}"
            if attempt.catalog:
                message += f" Catalog {attempt.catalog}."
            if attempt.matched_stars is not None and attempt.rms_arcsec is not None:
                message += f" {attempt.matched_stars} matches, RMS {attempt.rms_arcsec:.2f}″."
            detail.append(message)

    embedded = info.embedded_optics if info else PanelOptics()
    optics = embedded.with_overrides(panel.optics)
    descriptor = info.descriptor if info else None
    band = info.filter_name if info else None
    tag = panel.foreground_tag
    foreground = tag.replace("-", " ").capitalize() if tag else "Unchecked"
    if panel.foreground_override:
        foreground += " (manual)"
    mask = "None"
    if panel.sky_mask is not None:
        mask_status = statuses["Sky mask"]
        mask = "FITS attached" if mask_status == "Ready" else f"FITS {mask_status.lower()}"
    elif panel.mask_status is not None:
        mask = MASK_LABELS[panel.mask_status]
    elif panel.source_mask is not None:
        mask = "Edited"
    source = panel.source
    values: dict[str, object] = {
        "Panel": source.path.name,
        "Status": status,
        "Role": role,
        "WCS": wcs,
        "Weight": panel.weight,
        "Band": panel.sky_band(band, project_band),
        "Camera": info.camera_model if info else None,
        "Telescope": info.telescope_model if info else None,
        "Foreground": foreground,
        "Suggested foreground": panel.foreground_suggestion,
        "Sky mask": mask,
        "Link": ", ".join(attention) or "Linked",
        "Solve result": result,
        "Alignment": alignment,
        "Enhancement": enhancement,
        "Ground": ground,
        _FOCAL_LENGTH: optics.focal_length_mm,
        _PIXEL_SIZE: (optics.pixel_size_x_um, optics.pixel_size_y_um),
        "Optical scale (″/px)": optics.scales_arcsec(),
        "Embedded scale (″/px)": info.embedded_scale_arcsec if info else None,
        "Embedded band": band,
        "Embedded focal (mm)": embedded.focal_length_mm,
        "Source pixel size (µm)": (embedded.pixel_size_x_um, embedded.pixel_size_y_um),
        "File type": source.path.suffix.lstrip(".").upper(),
        "Source path": str(source.path),
        "WCS sidecar": str(panel.wcs_sidecar.path) if panel.wcs_sidecar else None,
        "Mask file": str(panel.sky_mask.path) if panel.sky_mask else None,
        "Bytes": source.fingerprint.size_bytes,
        "Modified": QDateTime.fromMSecsSinceEpoch(
            source.fingerprint.modified_ns // 1_000_000
        ).toString("yyyy-MM-dd HH:mm:ss"),
    }
    if descriptor:
        values.update(
            {
                "Size (px)": f"{descriptor.width} × {descriptor.height}",
                "Channels": descriptor.channel_layout.upper(),
                "Unit": descriptor.unit,
                "BITPIX": descriptor.bitpix,
                "BSCALE": descriptor.bscale,
                "BZERO": descriptor.bzero,
                "BLANK": descriptor.blank,
                "WCS source": descriptor.wcs_provenance,
                "Mask sources": ", ".join(descriptor.mask_provenance) or None,
            }
        )
    return PanelRow(
        panel, values, "\n".join(detail), not attention, statuses["Source"] == "Ready",
        info.catalog_pixel_size if info else False, preview,
    )


class PanelTableModel(QAbstractTableModel):
    panelEdited = Signal(int, object)
    invalidEdit = Signal(str)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._view = parent
        self.rows: list[PanelRow] = []

    def refresh(self, rows: list[PanelRow]) -> None:
        if [r.panel.source for r in rows] != [r.panel.source for r in self.rows]:
            self.beginResetModel()
            self.rows = rows
            self.endResetModel()
        else:
            for i, row in enumerate(rows):
                if self.rows[i] != row:
                    self.rows[i] = row
                    self.dataChanged.emit(self.index(i, 0), self.index(i, len(COLUMNS) - 1))

    def set_preview(self, row: int, preview: tuple[bytes, int, int] | None) -> None:
        """Show one panel's picture without touching the other cells."""
        self.rows[row] = replace(self.rows[row], preview=preview)
        cell = self.index(row, COLUMNS.index("Mask"))
        self.dataChanged.emit(cell, cell)

    def rowCount(self, parent: _Index = _ROOT) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: _Index = _ROOT) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = _Role.DisplayRole
    ) -> Any:
        if orientation == Qt.Orientation.Horizontal:
            if role == _Role.DisplayRole:
                return COLUMNS[section]
            if role == _Role.ToolTipRole:
                return _HEADER_TOOLTIPS.get(COLUMNS[section])
        return super().headerData(section, orientation, role)

    def flags(self, index: _Index) -> Qt.ItemFlag:
        flags = super().flags(index)
        if index.isValid():
            name = COLUMNS[index.column()]
            if name in _EDITABLE:
                flags |= Qt.ItemFlag.ItemIsEditable
            elif name == "Sky":
                flags |= Qt.ItemFlag.ItemIsUserCheckable
        return flags

    def data(self, index: _Index, role: int = _Role.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row, key = self.rows[index.row()], COLUMNS[index.column()]
        value = row.values.get(key)
        if isinstance(value, tuple):
            value = axis_value(value[0], value[1], self._view.locale())
        if role == _Role.DecorationRole:
            if key == "Role":
                return QColor(ROLE_COLORS[row.panel.role])
            if key == "Mask" and row.preview is not None:
                pixels, width, height = row.preview
                return QImage(pixels, width, height, 4 * width, QImage.Format.Format_RGBA8888).copy()
            if key == "Sky mask" and row.panel.mask_status in ("review", "missing"):
                return QColor(REVIEW_COLOR)
            return None
        if role == _Role.CheckStateRole and key == "Sky":
            return Qt.CheckState.Checked if row.panel.include_sky else Qt.CheckState.Unchecked
        if role == _Role.EditRole:
            if isinstance(value, float):
                return format_decimal(value, self._view.locale())
            return "" if value is None else str(value)
        if role == _Role.DisplayRole:
            if key in ("Sky", "Mask"):
                return None
            if isinstance(value, float):
                return format_decimal(value, self._view.locale(), 9)
            return "—" if value is None else str(value)
        if role == _Role.ToolTipRole:
            if key in ("Panel", "WCS", "Link", "Solve result") or (
                (key == "Status" and value == "Solve failed")
                or (key == "Role" and value == "H-alpha (left out)")
            ):
                return row.detail
            if key in (_PIXEL_SIZE, _FOCAL_LENGTH, "Band"):
                optics = row.panel.optics
                override: str | float | None
                if key == _PIXEL_SIZE:
                    override = optics.pixel_size_x_um or optics.pixel_size_y_um
                    if override is None and row.catalog_pixel_size:
                        return (
                            "Estimated from the camera catalog. Edit to override, or clear to reset."
                        )
                else:
                    override = row.panel.band_override if key == "Band" else optics.focal_length_mm
                origin = "Panel override" if override is not None else "Inherited"
                return f"{origin}. Edit to override, or clear to inherit."
            if key == "Source pixel size (µm)" and row.catalog_pixel_size:
                return "Estimated from the camera catalog."
            if key == "Sky":
                return "Include this panel in the sky layer"
            if key == "Ground" and value == "Ground stale":
                return (
                    "A mask or role changed after the ground alignment. "
                    "Choose Align to stitch the ground again."
                )
            if key == "Enhancement" and value == "Missing":
                return (
                    "No enhanced cache entry is built yet. "
                    "The preview shows the plain panel until Enhance Panels runs."
                )
            return str(value) if value is not None else None
        if role == _Role.ForegroundRole and key == "Enhancement" and isinstance(value, str):
            tokens = theme_tokens()
            if value == "Enhanced":
                return QColor(tokens.success)
            if value == "Missing":
                return QColor(tokens.warning)
            return None
        if role == _Role.ForegroundRole and key == "Status" and isinstance(value, str):
            tokens = theme_tokens()
            if value in ("Solved", "WCS in file"):
                return QColor(tokens.success)
            if value in ("Solve failed",):
                return QColor(tokens.danger)
            if value in ("Needs focal length", "Needs pixel size", "Not solved", "Waiting to solve"):
                return QColor(tokens.warning)
            if value in ("Checking…", "Solving…"):
                return QColor(tokens.accent)
            return None
        if role == _Role.TextAlignmentRole and isinstance(value, int | float):
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return None

    def setData(self, index: _Index, value: Any, role: int = _Role.EditRole) -> bool:
        if not index.isValid():
            return False
        panel, key = self.rows[index.row()].panel, COLUMNS[index.column()]
        try:
            if key == "Sky" and role == _Role.CheckStateRole:
                updated = panel.with_sky(Qt.CheckState(value) == Qt.CheckState.Checked)
            elif key in _EDITABLE and role == _Role.EditRole:
                entered = str(value).strip()
                if entered == self.data(index, _Role.EditRole):
                    return True
                if key == "Band":
                    updated = replace(panel, band_override=entered or None)
                elif key == "Weight":
                    number = parse_decimal(entered, self._view.locale())
                    if number <= 0:
                        raise ValueError("Enter a positive finite blend weight.")
                    updated = replace(panel, weight=number)
                else:
                    optic = parse_decimal(entered, self._view.locale()) if entered else None
                    optics = (
                        replace(panel.optics, pixel_size_x_um=optic, pixel_size_y_um=optic)
                        if key == _PIXEL_SIZE else replace(panel.optics, focal_length_mm=optic)
                    )
                    updated = replace(panel, optics=optics)
            else:
                return False
        except ValueError as error:
            self.invalidEdit.emit(f"{key}: {error}")
            return False
        if updated != panel:
            self.panelEdited.emit(index.row(), updated)
        return True


class _PanelDelegate(QStyledItemDelegate):
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        super().paint(painter, option, index)
        if option.state & QStyle.StateFlag.State_Selected:
            cell = option.rect
            outline = option.palette.color(QPalette.ColorRole.Accent)
            painter.fillRect(cell.left(), cell.top(), cell.width(), 1, outline)
            painter.fillRect(cell.left(), cell.bottom(), cell.width(), 1, outline)

    def setEditorData(self, editor: QWidget, index: _Index) -> None:
        # Background inspection can finish while the user is typing.
        if not isinstance(editor, QLineEdit) or not editor.isModified():
            super().setEditorData(editor, index)


class _PinnedPanelCells(QWidget):
    """Paint the first column over the scrolled area of the same item view."""

    def __init__(self, table: "PanelTable") -> None:
        super().__init__(table.viewport())
        self.table = table
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event: QPaintEvent) -> None:
        table = self.table
        painter = QPainter(self)
        painter.fillRect(event.rect(), table.palette().color(QPalette.ColorRole.Base))
        y = event.rect().top()
        while y <= event.rect().bottom() and (row := table.rowAt(y)) >= 0:
            index = table.properties.index(row, 0)
            option = QStyleOptionViewItem()
            table.initViewItemOption(option)
            option.rect = QRect(0, table.rowViewportPosition(row), self.width() - 1, table.rowHeight(row) - 1)
            if row % 2:
                option.features |= QStyleOptionViewItem.ViewItemFeature.Alternate
            if table.selectionModel().isSelected(index):
                option.state |= QStyle.StateFlag.State_Selected
            table.itemDelegate().paint(painter, option, index)
            painter.fillRect(0, option.rect.bottom() + 1, self.width(), 1,
                             table.palette().color(QPalette.ColorRole.Mid))
            y = option.rect.bottom() + 2
        painter.fillRect(self.width() - 1, 0, 1, self.height(), table.palette().color(QPalette.ColorRole.Mid))
        painter.end()


class PanelTable(QTableView):
    panelMenuRequested = Signal(QPoint)

    def __init__(self) -> None:
        super().__init__()
        self.properties = PanelTableModel(self)
        self.setModel(self.properties)
        self.properties.modelReset.connect(self.updateGeometry)
        self.setItemDelegate(_PanelDelegate(self))
        self.setAccessibleName("Panel control table")
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setTabKeyNavigation(False)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.setShowGrid(True)
        self._column_font: QFont | None = None
        self.verticalHeader().hide()
        self.horizontalHeader().setHighlightSections(False)
        self.horizontalHeader().setStretchLastSection(True)
        self.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self._pinned_cells = _PinnedPanelCells(self)
        self._pinned_header = QLabel("Panel", self.horizontalHeader().viewport())
        self._pinned_header.setObjectName("pinnedPanelHeader")
        self._pinned_header.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._pinned_header.setIndent(6)
        self._pinned_cells.hide()
        self._pinned_header.hide()
        self.horizontalScrollBar().valueChanged.connect(self._update_pin)
        self.verticalScrollBar().valueChanged.connect(self._pinned_cells.update)
        self.horizontalHeader().sectionResized.connect(self._update_pin)
        self.selectionModel().selectionChanged.connect(lambda: self._pinned_cells.update())
        self.properties.dataChanged.connect(lambda: self._pinned_cells.update())
        self.properties.modelReset.connect(self._update_pin)
        self.properties.modelReset.connect(self._fit_rows)
        self.properties.dataChanged.connect(self._fit_rows)
        self._resize_for_font()
        self.show_view("Overview")

    def minimumSizeHint(self) -> QSize:
        size = super().minimumSizeHint()
        if self.properties.rowCount():
            row = self.verticalHeader().defaultSectionSize()
            header = self.horizontalHeader().sizeHint().height()
            scrollbar = self.horizontalScrollBar().sizeHint().height()
            size.setHeight(max(size.height(), row + header + scrollbar + 2 * self.frameWidth()))
        return size

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            QTimer.singleShot(0, self, self._resize_for_font)

    def _fit_rows(self) -> None:
        """Rows grow to hold the mask thumbnails once any panel has one."""
        height = max(26, self.fontMetrics().height() + 8)
        if any(row.preview is not None for row in self.properties.rows):
            height = max(height, PREVIEW_SIZE[1] + 4)
        if self.verticalHeader().defaultSectionSize() != height:
            self.verticalHeader().setDefaultSectionSize(height)
            # Qt keeps the old scroll range here, so rows below the view could not be reached.
            self.updateGeometries()
            self.updateGeometry()

    def _resize_for_font(self) -> None:
        font = self.font()
        if font == self._column_font:
            return
        self._column_font = font
        metrics = self.fontMetrics()
        self._fit_rows()
        header = self.horizontalHeader()
        status_labels = {
            "Status": tuple(STATUS_TEXT.values()),
            "WCS": ("Unavailable", "Checking…"),
            "Solve result": tuple(_STAGES.values()),
            "Alignment": ("Unanchored", "Unplaced", "Outdated"),
            "Enhancement": ("Enhanced", "Missing"),
            "Ground": ("Ground placed", "Ground unplaced", "Ground stale"),
            "Sky mask": ("FITS attached", "FITS changed", "FITS missing", "FITS unavailable"),
        }
        for column, (name, width) in enumerate(_WIDTHS.items()):
            header_width = header.sectionSizeFromContents(column).width()
            value_width = max(map(metrics.horizontalAdvance, status_labels.get(name, ())), default=0)
            self.setColumnWidth(column, max(width, header_width, value_width + 12))
        self.updateGeometry()

    def show_view(self, name: str) -> None:
        for column, key in enumerate(COLUMNS):
            self.setColumnHidden(column, key not in VIEWS[name])
        self.horizontalScrollBar().setValue(0)

    def cell(self, row: int, name: str) -> QModelIndex:
        return self.properties.index(row, COLUMNS.index(name))

    def _update_pin(self) -> None:
        width = min(self.columnWidth(0), self.viewport().width())
        self._pinned_cells.setGeometry(0, 0, width, self.viewport().height())
        self._pinned_header.setGeometry(0, 0, width, self.horizontalHeader().height())
        visible = self.horizontalScrollBar().value() > 0
        for widget in (self._pinned_cells, self._pinned_header):
            widget.setVisible(visible)
            if visible:
                widget.raise_()
                widget.update()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_pin()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self.properties.rowCount() == 0:
            painter = QPainter(self.viewport())
            try:
                tokens = theme_tokens()
                painter.setPen(QColor(tokens.text_muted))
                painter.drawText(
                    self.viewport().rect().adjusted(24, 16, -24, -16),
                    Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                    "No panels loaded yet.\n"
                    "Drop FITS, TIFF, XISF or camera RAW files here, or click Add Panels… above.",
                )
            finally:
                painter.end()

    def indexAt(self, point: QPoint) -> QModelIndex:
        if self.horizontalScrollBar().value() > 0 and 0 <= point.x() < self.columnWidth(0):
            return self.properties.index(self.rowAt(point.y()), 0)
        return super().indexAt(point)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        if event.reason() == QContextMenuEvent.Reason.Keyboard:
            index = self.currentIndex()
            position = self.viewport().mapToGlobal(self.visualRect(index).center())
        else:
            index = self.indexAt(event.pos())
            position = event.globalPos()
        if index.isValid():
            if index.row() != self.currentIndex().row():
                self.setCurrentIndex(index)
            self.panelMenuRequested.emit(position)
            event.accept()
        else:
            event.ignore()

    def visualRect(self, index: _Index) -> QRect:
        rect = super().visualRect(index)
        if index.column() == 0 and rect.isValid():
            rect.moveLeft(0)
        return rect

    def scrollTo(self, index: _Index, hint: QAbstractItemView.ScrollHint = QAbstractItemView.ScrollHint.EnsureVisible) -> None:
        super().scrollTo(index, hint)
        if index.column() > 0 and self.horizontalScrollBar().value() > 0:
            offset = self.columnWidth(0) - self.columnViewportPosition(index.column())
            if offset > 0:
                bar = self.horizontalScrollBar()
                bar.setValue(bar.value() - offset)
