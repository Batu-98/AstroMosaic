"""Desktop project and background render workflow."""

import json
import logging
import re
from argparse import Namespace
from contextlib import suppress
from dataclasses import asdict, replace
from functools import partial
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from time import monotonic
from typing import Literal, cast

import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import (
    QItemSelectionModel,
    QModelIndex,
    QPoint,
    QRect,
    QSettings,
    QSignalBlocker,
    QSize,
    QStandardPaths,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QCloseEvent,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QKeyEvent,
    QKeySequence,
    QScreen,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from astromosaic.alignment.control_points import (
    ControlLayer,
    ControlPoint,
    make_pair,
    pair_points,
    reindexed,
    with_pair,
    without_pairs,
)
from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.astrometry.hints import PanelOptics
from astromosaic.astrometry.solve import read_solution_diagnostics
from astromosaic.core import Region, SourceFingerprint
from astromosaic.core.masks import FOREGROUND, SKY, PanelRole, Workflow
from astromosaic.display import DisplayFrame
from astromosaic.io import RAW_SUFFIXES
from astromosaic.io.output_format import (
    DEFAULT_DEPTH,
    DEFAULT_PHOTO,
    DEFAULT_QUALITY,
    OutputFormatName,
    PhotoOptions,
    photo_format,
)
from astromosaic.photometry.halpha_settings import HalphaSettings
from astromosaic.photometry.photo_settings import NEW_PROJECT_PHOTO, raw_white_balance_note
from astromosaic.pipeline.alignment import AlignOptions
from astromosaic.pipeline.enhancement import EnhancementSettings, ProjectEnhancement
from astromosaic.pipeline.halpha import HalphaReport
from astromosaic.pipeline.mask_preview import mask_preview
from astromosaic.pipeline.mosaic import RenderSpec, SkyCalibrationRequirement
from astromosaic.pipeline.project_enhancement import PanelEnhancementState
from astromosaic.pipeline.rulers import Guide
from astromosaic.pipeline.sky_ground import detect_workflow, may_hide_ground, needs_estimate
from astromosaic.pipeline.straighten import (
    MAX_LINES,
    StraightenLine,
    line_from_output,
    line_tilts,
    output_lines,
    reindexed_lines,
)
from astromosaic.pipeline.workflow import (
    SolveState,
    WorkflowFacts,
    WorkflowState,
    catalog_ready,
    panel_facts,
    solver_ready,
    workflow_state,
)
from astromosaic.storage.placement import SkyFraming, sky_cameras, straighten_view
from astromosaic.storage.project import (
    GROUND_STALE,
    ONLY_HALPHA,
    FileReference,
    Layer,
    MosaicProject,
    PanelInspection,
    PanelSolveOutcome,
    ProjectPanel,
    load_project,
    save_project,
    with_panorama_grid,
)
from astromosaic.ui import gpu_export
from astromosaic.ui.appearance import ResponsiveRow, add_theme_menu, theme_tokens
from astromosaic.ui.command_panel import CommandPanel
from astromosaic.ui.control_points_dialog import (
    ControlPointsView,
    LensGroupsDialog,
)
from astromosaic.ui.edit_history import EditHistory
from astromosaic.ui.enhance_tab import EnhanceTab
from astromosaic.ui.export_review import (
    ExportChoices,
    ExportDescription,
    ExportRequest,
    ExportReview,
    OutputFormat,
    alpha_path,
)
from astromosaic.ui.gpu_mosaic import DEFAULT_VRAM_SHARE, VRAM_SHARE_RANGE
from astromosaic.ui.icons import ui_icon
from astromosaic.ui.layer_view import LayerViewBar
from astromosaic.ui.mask_editor import MaskEditorView
from astromosaic.ui.mosaic_job import (
    AlignJob,
    AutoMaskJob,
    ControlPointJob,
    EnhanceJob,
    EnhancementStatusJob,
    ExportReviewJob,
    ForegroundJob,
    MaskEditorJob,
    MaskThumbnailJob,
    MosaicJob,
    PanelInspectionJob,
    PanelIntakeJob,
    PanelLinksJob,
    PanelRelinkJob,
    PlateSolveJob,
    PreviewDetailJob,
    PreviewJob,
    ProjectOpenJob,
    RecentCheckJob,
    SceneDetailJob,
)
from astromosaic.ui.panel_inspector import PanelInspector
from astromosaic.ui.panel_links import PanelLinksDialog
from astromosaic.ui.panel_table import COLUMNS, VIEWS, PanelTable, panel_row
from astromosaic.ui.plate_solve_details import PlateSolveDetails
from astromosaic.ui.plate_solve_settings import (
    PlateSolveSettings,
    load_plate_solve_settings,
    load_star_catalog_folder,
    save_plate_solve_settings,
)
from astromosaic.ui.preview_client import PreviewClient
from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel
from astromosaic.ui.preview_state import PreviewSelection, PreviewState, RefitOffers
from astromosaic.ui.project_settings import PANEL_FILES, PanelSettings, ProjectSettings
from astromosaic.ui.rc_astro_settings import (
    RcAstroSettings,
    load_rc_astro_preferences,
    locate_rc_astro,
)
from astromosaic.ui.role_colors import ROLE_COLORS, ROLE_LABELS
from astromosaic.ui.sky_viewport import SkyViewport
from astromosaic.ui.solve_info_dialog import SolveInfoDialog, camera_rows
from astromosaic.ui.widgets import (
    EmptyProjectCard,
    OrbitIndicator,
    SidebarSummary,
    StepState,
    ThemeSwitch,
    ToggleSwitch,
    WorkflowStepper,
    repolish,
)
from astromosaic.ui.workspace_settings import (
    LAYOUT_KEY,
    RECENT_KEY,
    CommandDisplay,
    WindowPlacement,
    WorkspaceSettings,
    recent_projects,
)

_PROJECT_FILTER = "AstroMosaic project (*.astromosaic)"
_GPU_ACCELERATION_SETTING = "preview/gpuAcceleration"
_GPU_EXPORT_SETTING = "export/gpuAcceleration"
_SPLIT_EXPORT_SETTING = "export/splitCpu"
_PHOTO_FORMAT_SETTING = "export/photoFormat"
_PHOTO_DEPTH_TIFF_SETTING = "export/photoDepthTIFF"
_PHOTO_DEPTH_PNG_SETTING = "export/photoDepthPNG"
_PHOTO_DEPTH_FITS_SETTING = "export/photoDepthFITS"
_PHOTO_ALPHA_SETTING = "export/photoAlpha"
_PHOTO_QUALITY_SETTING = "export/photoQuality"
_PHOTO_SMOOTH_SETTING = "export/photoSmooth"
_PHOTO_DEPTH_SETTINGS: tuple[tuple[OutputFormatName, str], ...] = (
    ("TIFF", _PHOTO_DEPTH_TIFF_SETTING),
    ("PNG", _PHOTO_DEPTH_PNG_SETTING),
    ("FITS", _PHOTO_DEPTH_FITS_SETTING),
)
_VRAM_SHARE_SETTING = "preview/vramPercent"
_PROJECTION_KEEPS_GRID_SETTING = "preview/projectionKeepsGrid"
_PREVIEW_SETTINGS_PANEL_SETTING = "view/previewSettingsPanel"
_PANEL_INSPECTOR_SETTING = "view/panelInspector"
_PANELS, _PREVIEW, _MASK_STUDIO, _POINTS_STUDIO = range(4)
_PANEL_SUFFIXES = frozenset((".fits", ".fit", ".fts", ".tif", ".tiff", ".xisf")) | RAW_SUFFIXES
_Button = QMessageBox.StandardButton
_Job = (
    MosaicJob
    | PanelIntakeJob
    | ExportReviewJob
    | PreviewJob
    | ForegroundJob
    | AutoMaskJob
    | MaskEditorJob
    | ControlPointJob
    | PlateSolveJob
    | PanelLinksJob
    | AlignJob
    | EnhanceJob
    | ProjectOpenJob
    | RecentCheckJob
)
_SIMPLE_LAYERS: tuple[Layer, ...] = ("sky",)
_SKY_GROUND_LAYERS: tuple[Layer, ...] = ("sky", "composition", "ground")
_LAYER_LABELS: dict[Layer, str] = {
    "sky": "Sky",
    "composition": "Composition",
    "ground": "Ground",
}
_WORKFLOWS: tuple[Workflow, ...] = ("simple", "sky-ground")
_ROLES: tuple[PanelRole, ...] = ("sky", "sky-ground", "ground")
_CALIBRATION_GUIDANCE: dict[SkyCalibrationRequirement, str] = {
    "filter": "Select a Sky band when panels have different filter labels. "
    "Use Common filter in Mosaic Settings to assign unlabeled panels to a known band.",
    "brightness": "Use linear panels with compatible brightness units. For linear panels on a "
    "shared scale, select Declare a common surface-brightness scale in Mosaic Settings.",
}
_ALIGN_TOOLTIP = (
    "Link the sky panels by their stars, adjust them together and anchor them on the sky "
    "with ASTAP from Plate Solve Settings."
)
_ALIGN_NEXT_TOOLTIP = "Next step: align the sky panels."
_ALIGN_NEXT_STATUS = "Next: Align"


class _WorkspaceNavigation(QListWidget):
    """Compact horizontal tab switcher placed in the top workspace header bar."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("workspaceNavigation")
        self.setAccessibleName("Workspace views")
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(False)
        self.setAutoScroll(False)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setHorizontalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.addItems(["Panels", "Preview"])
        self.item(0).setIcon(ui_icon("panels", size=14))
        self.item(1).setIcon(ui_icon("preview", size=14))
        self.setIconSize(QSize(14, 14))
        self.setCurrentRow(_PANELS)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def refresh_icons(self) -> None:
        self.item(0).setIcon(ui_icon("panels", size=14))
        self.item(1).setIcon(ui_icon("preview", size=14))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Right):
            self.setCurrentRow(min(self.count() - 1, self.currentRow() + 1))
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Left):
            self.setCurrentRow(max(0, self.currentRow() - 1))
            event.accept()
            return
        super().keyPressEvent(event)

    def sizeHint(self) -> QSize:
        width = 0
        height = max(30, self.fontMetrics().height() + 14)
        for row in range(self.count()):
            hint = self.sizeHintForIndex(self.model().index(row, 0))
            width += max(hint.width(), self.fontMetrics().horizontalAdvance(self.item(row).text()) + 48)
            height = max(height, hint.height() + 6)
        margins = self.contentsMargins()
        frame = 2 * self.frameWidth() + margins.left() + margins.right() + 2
        return QSize(width + frame, height + 2 * self.frameWidth())

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()


class _CommandDock(QDockWidget):
    closed = Signal()

    def closeEvent(self, event: QCloseEvent) -> None:
        super().closeEvent(event)
        if event.isAccepted():
            self.closed.emit()


def _empty_project() -> MosaicProject:
    return MosaicProject(auto_frame_preview=True, photo_settings=NEW_PROJECT_PHOTO)


class ProjectWindow(QMainWindow):
    def __init__(self, *, use_gpu: bool = True, preferences: QSettings | None = None) -> None:
        super().__init__()
        app_version = version("astromosaic")
        beta_label = " (Beta)" if re.match(r"(?:\d+!)?[\d.]+b\d+", app_version) else ""
        self._app_title = f"AstroMosaic {app_version}{beta_label}"
        self._history = EditHistory(_empty_project())
        self._export_folder: Path | None = None
        self._last_export_path: Path | None = None
        self.active_mask_editor: MaskEditorView | None = None
        self.active_control_points: ControlPointsView | None = None
        self._mask_editor_context: tuple[int, int, object] | None = None
        self._revision = self._job_revision = self._inspection_revision = self._detail_revision = 0
        self._enhancement_revision = 0
        self._saved: MosaicProject | None = self.project
        self.project_path: Path | None = None
        self.job: _Job | None = None
        self._inspection_job: PanelInspectionJob | None = None
        self._enhancement_status_job: EnhancementStatusJob | None = None
        self._enhancement_status_again = False
        self._enhancement_project: MosaicProject | None = None
        self._enhancement_states: dict[int, str] = {}
        self._enhancement_details: dict[int, PanelEnhancementState] = {}
        self._thumbnail_job: MaskThumbnailJob | None = None
        self._thumbnails_tried: set[tuple[Path, SourceFingerprint]] = set()
        self._inspected_panels: tuple[ProjectPanel, ...] = ()
        self._inspections: tuple[PanelInspection, ...] = ()
        self._solved_panels: tuple[ProjectPanel, ...] = ()
        self._solve_outcomes: dict[int, PanelSolveOutcome] = {}
        # The project of the last preview, and what it found of the H-alpha panels.
        self._halpha_checked: tuple[MosaicProject, HalphaReport | None] | None = None
        self._auto_solve_paths: set[Path] = set()
        self._solve_info_offered = False
        self._skipped_solves: set[Path] = set()
        self._selected_panel: Path | None = None
        self._panel_dialog: tuple[int, PanelSettings] | None = None
        self._preview_state = PreviewState()
        self._refit_offers = RefitOffers()
        self._line_draft: tuple[StraightenLine, ...] | None = None
        self._preview_needs_panels = True
        self._selected_sky_band: str | None = None
        self._layer_chosen = False
        self._scene_view_only = False  # the layer view changed on the GPU scene alone
        # What the shown picture was made for, or where a drag moved it; None when unknown.
        self._picture_selection: PreviewSelection | None = None
        self._view_waiting = False  # a new picture waits for the end of a drag
        self._detail_job: PreviewDetailJob | None = None
        self._scene_detail_job: SceneDetailJob | None = None
        self._preview_client = PreviewClient()
        self._worker_loss_shown = False
        self._shown = False
        self._live_ready = False
        self._live_pending = False
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(350)
        self._preview_timer.timeout.connect(self._live_preview)
        self._detail_timer = QTimer(self)
        self._detail_timer.setSingleShot(True)
        self._detail_timer.setInterval(160)
        self._detail_timer.timeout.connect(self._request_detail)
        self._adaptive_timer = QTimer(self)
        self._adaptive_timer.setSingleShot(True)
        self._adaptive_timer.setInterval(350)
        self._adaptive_timer.timeout.connect(self._refresh_adaptive_preview)
        self._close_after_job = False
        self._pending_preview = False  # starts when the cancelled preview has ended
        self._settings_preview_timer = QTimer(self)
        self._settings_preview_timer.setSingleShot(True)
        self._settings_preview_timer.setInterval(400)
        self._settings_preview_timer.timeout.connect(self._trigger_settings_preview)
        self.resize(1140, 780)
        self.setMinimumWidth(630)
        self.setAcceptDrops(True)
        self._workspace_restored = False
        self._recent_projects: tuple[Path, ...] = ()
        self._dock_size: int | None = None

        file_menu = self.menuBar().addMenu("&File")
        self._file_actions = (
            file_menu.addAction("&New Project", "Ctrl+N", self._new),
            file_menu.addAction("&Open Project…", "Ctrl+O", self._open),
            file_menu.addAction("&Save Project", "Ctrl+S", self._save),
            file_menu.addAction("Save Project &As…", "Ctrl+Shift+S", self._save_as),
        )
        self.recent_menu = file_menu.addMenu("Recent Projects")
        self.recent_menu.setToolTipsVisible(True)
        file_menu.addSeparator()
        self.scientific_export = file_menu.addAction(
            "Export Scientific Mosaic…", self._start_scientific
        )
        edit_menu = self.menuBar().addMenu("&Edit")
        self.undo_action = edit_menu.addAction("&Undo", "Ctrl+Z", self._undo)
        self.redo_action = edit_menu.addAction("&Redo", self._redo)
        self.redo_action.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        view_menu = self.menuBar().addMenu("&View")
        self._preferences = (
            preferences if preferences is not None else QSettings("AstroMosaic", "AstroMosaic")
        )
        self._allow_gpu_preview = use_gpu
        self._use_gpu_preview = use_gpu and self._gpu_acceleration_preference()
        self.live_preview_action = view_menu.addAction("Live Sky Preview")
        self.live_preview_action.setCheckable(True)
        self.live_preview_action.setChecked(
            bool(self._preferences.value("view/liveSkyPreview", True, type=bool))
        )
        self.live_preview_action.toggled.connect(self._toggle_live_preview)
        self.live_preview_action.toggled.connect(
            lambda enabled: self._preferences.setValue("view/liveSkyPreview", enabled)
        )
        self._theme_actions = add_theme_menu(
            view_menu, self._preferences, on_changed=self._refresh_theme_icons
        )
        self.focus_mode_action = view_menu.addAction("Preview Focus Mode")
        self.focus_mode_action.setCheckable(True)
        self.focus_mode_action.setShortcut(QKeySequence("Ctrl+Shift+F"))
        self.focus_mode_action.setEnabled(False)
        self.focus_mode_action.toggled.connect(self._set_preview_focus_mode)
        self.preview_settings_action = view_menu.addAction("Preview Settings Panel")
        self.preview_settings_action.setCheckable(True)
        self.preview_settings_action.setChecked(
            bool(self._preferences.value(_PREVIEW_SETTINGS_PANEL_SETTING, True, type=bool))
        )
        self.preview_settings_action.toggled.connect(self._toggle_preview_settings_panel)
        view_menu.addAction("Reset Workspace", self._reset_workspace)
        panel_menu = self.menuBar().addMenu("&Panel")
        self.check_foreground = panel_menu.addAction("Check Foreground", self._check_foreground)
        self.propose_mask = panel_menu.addAction("Auto Sky Mask…", self._propose_mask)
        self.renew_masks_action = panel_menu.addAction(
            "Renew Automatic Masks", self._renew_auto_masks
        )
        settings_menu = self.menuBar().addMenu("&Settings")
        self.gpu_settings_action = settings_menu.addAction("GPU Acceleration…", self._gpu_settings)
        self.rc_astro_settings_action = settings_menu.addAction(
            "RC Astro…", self._rc_astro_settings
        )
        settings_menu.setToolTipsVisible(True)
        self.split_export_action = settings_menu.addAction("Partitioned CPU Export")
        self.split_export_action.setToolTip(
            "Render large CPU exports in four processes on the performance cores. The picture is "
            "the same. It needs at least 12 threads and uses more memory; otherwise one process "
            "renders the export."
        )
        self.split_export_action.setCheckable(True)
        self.split_export_action.setChecked(self._split_export_preference())
        self.split_export_action.toggled.connect(self._set_split_export)
        tools_menu = self.menuBar().addMenu("&Tools")
        self.plate_solve_settings_action = tools_menu.addAction(
            "Plate Solve Settings…", self._plate_solve_settings
        )
        self.align_sky_action = tools_menu.addAction("Align Sky Panels", self._align_sky)
        self.align_sky_action.setToolTip(
            "Link the sky panels by their stars, adjust them together and anchor them on the sky."
        )
        self.panel_links_action = tools_menu.addAction("Panel Links…", self._panel_links)
        self.panel_links_action.setToolTip(
            "Match stars between sky panels and show which panels overlap."
        )
        self.command_panel = CommandPanel(self, self._session_command)
        self.command_panel.running_changed.connect(self._command_running_changed)
        self.command_panel.feedback_changed.connect(self._command_feedback)
        self._command_display: CommandDisplay = "collapsed"
        self.command_dock = _CommandDock("Command Panel", self)
        self.command_dock.setWidget(self.command_panel)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.command_dock)
        self.command_dock.hide()
        self.command_dock.closed.connect(lambda: self._show_command_panel(False))
        self.command_panel_action = tools_menu.addAction("Command Panel")
        self.command_panel_action.setShortcut(QKeySequence("Ctrl+`"))
        self.command_panel_action.setCheckable(True)
        self.command_panel_action.setChecked(True)
        self.command_panel_action.toggled.connect(self._show_command_panel)
        self.revalidate_solve_action = panel_menu.addAction(
            "Revalidate Plate Solution", self._revalidate_plate_solve
        )
        self.solve_details_action = panel_menu.addAction(
            "Plate Solve Details…", self._plate_solve_details
        )

        body = QWidget(self)
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)

        # Full-width top workspace header dock so RightDockWidgetArea starts cleanly below it
        self.setCorner(Qt.Corner.TopLeftCorner, Qt.DockWidgetArea.TopDockWidgetArea)
        self.setCorner(Qt.Corner.TopRightCorner, Qt.DockWidgetArea.TopDockWidgetArea)
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)

        header_container = QWidget(self)
        header_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        header_outer = QVBoxLayout(header_container)
        header_outer.setContentsMargins(10, 6, 10, 0)
        header_outer.setSpacing(0)

        self._header_bar = QFrame(header_container)
        self._header_bar.setObjectName("workspaceHeader")
        header_row = QHBoxLayout(self._header_bar)
        header_row.setContentsMargins(10, 4, 10, 4)
        header_row.setSpacing(10)

        brand_icon = QLabel(self._header_bar)
        brand_icon.setPixmap(ui_icon("brand", size=18).pixmap(18, 18))
        header_row.addWidget(brand_icon)
        brand = QLabel("AstroMosaic", self._header_bar)
        brand.setProperty("brandTitle", True)
        header_row.addWidget(brand)

        self.navigation = _WorkspaceNavigation()
        header_row.addWidget(self.navigation)
        header_row.addStretch(1)

        self._stepper = WorkflowStepper(self._header_bar)
        header_row.addWidget(self._stepper)
        header_row.addStretch(1)

        self._sidebar_summary = SidebarSummary(self._header_bar)
        header_row.addWidget(self._sidebar_summary)

        self.theme_switch = ThemeSwitch(self._header_bar)
        with QSignalBlocker(self.theme_switch):
            self.theme_switch.setChecked(self._theme_actions["Dark"].isChecked())
        self.theme_switch.toggled.connect(self._on_theme_switch_toggled)
        header_row.addWidget(self.theme_switch)

        header_outer.addWidget(self._header_bar)
        self._header_dock = QDockWidget(self)
        self._header_dock.setObjectName("workspaceHeaderDock")
        self._header_dock.setTitleBarWidget(QWidget(self._header_dock))
        self._header_dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        self._header_dock.setAllowedAreas(Qt.DockWidgetArea.TopDockWidgetArea)
        self._header_dock.setWidget(header_container)
        self.addDockWidget(Qt.DockWidgetArea.TopDockWidgetArea, self._header_dock)

        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)

        self.viewport = SkyViewport(use_gpu=self._use_gpu_preview)
        self.viewport.set_vram_share(self._vram_percent_preference() / 100)
        self.viewport.resolution_box.currentIndexChanged.connect(self._resolution_changed)
        self.viewport.view_changed.connect(self._view_changed)
        self.viewport.crop_changed.connect(self._show_crop_bounds)
        self.viewport.crop_cancelled.connect(self._restore_crop_preview)
        self.viewport.outline_selected.connect(self._select_preview_panel)
        self.viewport.grid_dragged.connect(self._apply_dragged_grid)
        self.viewport.ground_dragged.connect(self._apply_dragged_ground)
        self.viewport.drag_ended.connect(self._drag_ended)
        self.viewport.layered_scene_lost.connect(self._layered_scene_lost)
        self.viewport.guides_changed.connect(self._apply_guides)
        self.viewport.line_drawn.connect(self._line_drawn)
        self.viewport.line_tool_cancelled.connect(self._close_line_tool)

        self._editor = QWidget(body)
        controls = QVBoxLayout(self._editor)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(6)

        panels_bar = QFrame(self._editor)
        panels_bar.setObjectName("panelsToolbar")
        panels_bar_layout = QVBoxLayout(panels_bar)
        panels_bar_layout.setContentsMargins(10, 6, 10, 6)
        panels_bar_layout.setSpacing(0)

        main_panel_controls = QWidget()
        main_panel_row = QHBoxLayout(main_panel_controls)
        main_panel_row.setContentsMargins(0, 0, 0, 0)
        main_panel_row.setSpacing(6)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.panel_heading = QLabel("Panels")
        self.panel_heading.setProperty("sectionTitle", True)
        main_panel_row.addWidget(self.panel_heading)
        self.open_button = QPushButton("Open Project…")
        self.open_button.setIcon(ui_icon("open", size=14))
        self.open_button.setProperty("subtle", True)
        self.open_button.setToolTip("Open an existing .astromosaic project file (Ctrl+O).")
        self.open_button.clicked.connect(self._open)
        main_panel_row.addWidget(self.open_button)
        self.add_button = QPushButton("Add Panels…")
        self.add_button.setIcon(ui_icon("add", size=14))
        self.add_button.setToolTip(
            "Add linear FITS, TIFF or XISF panels, or camera RAW files, to this mosaic."
        )
        self.add_button.clicked.connect(self._add)
        main_panel_row.addWidget(self.add_button)
        self.align_button = QPushButton("Align")
        self.align_button.setIcon(ui_icon("align", size=14))
        self.align_button.setToolTip(_ALIGN_TOOLTIP)
        self.align_button.clicked.connect(self._align_sky)
        main_panel_row.addWidget(self.align_button)
        main_panel_row.addStretch(1)

        buttons.addStretch()
        mode_label = QLabel("Mode")
        mode_label.setProperty("fieldLabel", True)
        self.mode_box = QComboBox()
        self.mode_box.addItems(["Simple", "Sky + Ground"])
        self.mode_box.setAccessibleName("Working mode")
        self.mode_box.setToolTip(
            "Simple aligns every panel by its stars. Sky + Ground masks ground panels "
            "and stitches sky and foreground separately."
        )
        mode_label.setBuddy(self.mode_box)
        self.mode_box.currentIndexChanged.connect(self._mode_changed)
        buttons.addWidget(mode_label)
        buttons.addWidget(self.mode_box)

        view_label = QLabel("Columns")
        view_label.setProperty("fieldLabel", True)
        self.table_view = QComboBox()
        self.table_view.addItems(list(VIEWS))
        self.table_view.setAccessibleName("Panel table columns")
        self.table_view.setToolTip("Choose which panel columns to display in the table.")
        view_label.setBuddy(self.table_view)
        buttons.addWidget(view_label)
        buttons.addWidget(self.table_view)

        self.panel_button = QPushButton("Panel Settings…")
        self.panel_button.setIcon(ui_icon("settings", size=14))
        self.panel_button.setToolTip(
            "Open full settings dialog for the selected panel (or edit inline in the Inspector)."
        )
        self.panel_button.clicked.connect(self._panel_settings)
        buttons.addWidget(self.panel_button)

        self.panel_inspector_toggle = QToolButton()
        self.panel_inspector_toggle.setText("Inspector")
        self.panel_inspector_toggle.setIcon(ui_icon("inspector", size=14))
        self.panel_inspector_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.panel_inspector_toggle.setCheckable(True)
        self.panel_inspector_toggle.setProperty("segmented", True)
        self.panel_inspector_toggle.setChecked(
            bool(self._preferences.value(_PANEL_INSPECTOR_SETTING, True, type=bool))
        )
        self.panel_inspector_toggle.setToolTip(
            "Show or hide the inline Panel Inspector beside the panel table."
        )
        self.panel_inspector_toggle.toggled.connect(self._toggle_panel_inspector)
        buttons.addWidget(self.panel_inspector_toggle)

        more = QToolButton()
        more.setText("More")
        more.setAccessibleName("More panel actions")
        more.setToolTip("Plate solving, sky mask editing, control points, lens groups, and panel links.")
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more_menu = QMenu(more)
        self.plate_solve_action = more_menu.addAction("Plate Solve", self._plate_solve)
        self.plate_solve_action.setToolTip("Solve sky panels that need a usable WCS.")
        self.solve_info_action = more_menu.addAction(
            "Complete Plate Solve Info…", self._complete_solve_info
        )
        self.relink_action = more_menu.addAction("Relink…", self._relink)
        self.mask_action = more_menu.addAction("Edit Sky Mask…", self._edit_mask)
        more_menu.addAction(self.propose_mask)
        panel_menu.insertAction(self.propose_mask, self.mask_action)
        self.control_points_action = more_menu.addAction(
            "Control Points…", self._edit_control_points
        )
        self.control_points_action.setToolTip(
            "Pick matching stars or ground points to link a panel that Align left unlinked."
        )
        self.lens_groups_action = more_menu.addAction("Lens Groups…", self._edit_lens_groups)
        more_menu.addSeparator()
        self.remove_action = more_menu.addAction("Remove Panel", self._remove)
        more.setMenu(more_menu)
        buttons.addWidget(more)
        panels_bar_layout.addWidget(ResponsiveRow(main_panel_controls, buttons))
        controls.addWidget(panels_bar)

        self.empty_card = EmptyProjectCard(self._editor)
        self.empty_card.add_requested.connect(self._add)
        self.empty_card.open_requested.connect(self._open)
        controls.addWidget(self.empty_card)

        filter_name = QWidget()
        filter_name_row = QHBoxLayout(filter_name)
        filter_name_row.setContentsMargins(0, 0, 0, 0)
        filter_name_row.setSpacing(6)
        filter_label = QLabel("Filter")
        filter_label.setProperty("fieldLabel", True)
        self.filename_filter = QLineEdit()
        self.filename_filter.setAccessibleName("Filter panels by filename")
        self.filename_filter.setPlaceholderText("Search filename…")
        self.filename_filter.setToolTip("Filter visible panels by filename substring.")
        self.filename_filter.setClearButtonEnabled(True)
        self.filename_filter.textChanged.connect(self._filter_panels)
        filter_label.setBuddy(self.filename_filter)
        filter_name_row.addWidget(filter_label)
        filter_name_row.addWidget(self.filename_filter, 1)
        filter_choices = QHBoxLayout()
        filter_choices.setSpacing(6)
        self.band_filter = QComboBox()
        self.band_filter.setAccessibleName("Filter panels by sky band")
        self.band_filter.setToolTip("Show only panels belonging to a specific spectral band.")
        self.band_filter.addItem("All bands", None)
        self.band_filter.currentIndexChanged.connect(self._filter_panels)
        filter_choices.addWidget(self.band_filter)
        self.wcs_filter = QComboBox()
        self.wcs_filter.setAccessibleName("Filter panels by WCS state")
        self.wcs_filter.setToolTip("Show only panels with a specific celestial WCS state.")
        self.wcs_filter.addItem("All WCS states", None)
        for state in ("Embedded", "Sidecar", "Missing", "Invalid", "Unavailable", "Checking…"):
            self.wcs_filter.addItem(state, state)
        self.wcs_filter.currentIndexChanged.connect(self._filter_panels)
        filter_choices.addWidget(self.wcs_filter)
        self.clear_filters_button = QPushButton("Clear Filters")
        self.clear_filters_button.setProperty("subtle", True)
        self.clear_filters_button.setToolTip("Reset filename, band, and WCS filters.")
        self.clear_filters_button.clicked.connect(self._clear_panel_filters)
        filter_choices.addWidget(self.clear_filters_button)
        self.panel_filters = ResponsiveRow(filter_name, filter_choices)
        controls.addWidget(self.panel_filters)

        solve_feedback = QHBoxLayout()
        solve_feedback.setSpacing(8)
        self.solve_summary = QLabel()
        self.solve_summary.setProperty("muted", True)
        self.solve_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.solve_summary.setWordWrap(True)
        self.solve_summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        solve_feedback.addWidget(self.solve_summary, 1)
        self.solve_summary_details = QPushButton("Plate Solve Details…")
        self.solve_summary_details.setProperty("subtle", True)
        self.solve_summary_details.clicked.connect(self._plate_solve_details)
        solve_feedback.addWidget(self.solve_summary_details)
        controls.addLayout(solve_feedback)
        self._set_solve_summary("")

        self.panels = PanelTable()
        self._panel_context_menu = QMenu(self.panels)
        self._panel_context_menu.addAction(self.mask_action)
        self._panel_context_menu.addAction(self.propose_mask)
        self._panel_context_menu.addAction(self.check_foreground)
        role_menu = self._panel_context_menu.addMenu("Role")
        self.role_actions = {
            role: role_menu.addAction(ROLE_LABELS[role], partial(self._set_role, role))
            for role in _ROLES
        }
        role_menu.addSeparator()
        self.automatic_role_action = role_menu.addAction("Automatic", self._set_automatic_role)
        self.automatic_role_action.setToolTip("Let ground detection choose the role.")
        self._panel_context_menu.addAction(self.control_points_action)
        self._panel_context_menu.addSeparator()
        self._context_panel_settings = self._panel_context_menu.addAction(
            self.panel_button.text(), self._panel_settings
        )
        self._panel_context_menu.addAction(self.relink_action)
        self._panel_context_menu.addAction(self.remove_action)
        self.panels.panelMenuRequested.connect(self._popup_panel_context)
        self.panels.doubleClicked.connect(self._panel_double_clicked)
        self.table_view.currentTextChanged.connect(self.panels.show_view)
        self.panels.properties.panelEdited.connect(self._update_panel)
        self.panels.selectionModel().currentRowChanged.connect(self._selection_changed)
        self.panels.selectionModel().selectionChanged.connect(
            lambda _selected, _deselected: self._sync_enhance_tab()
        )
        self.recent_list = QListWidget()
        self.recent_list.setAccessibleName("Recent projects")
        self.recent_list.itemActivated.connect(self._open_recent_item)
        self.mode_banner = QFrame()
        self.mode_banner.setObjectName("modeBanner")
        banner_row = QHBoxLayout(self.mode_banner)
        banner_row.setContentsMargins(12, 8, 12, 8)
        banner_row.setSpacing(8)
        self.mode_banner_text = QLabel()
        self.mode_banner_text.setWordWrap(True)
        banner_row.addWidget(self.mode_banner_text, 1)
        self.mode_banner_use = QPushButton("Use Sky + Ground")
        self.mode_banner_use.setProperty("primary", True)
        self.mode_banner_use.clicked.connect(lambda: self.mode_box.setCurrentIndex(1))
        banner_row.addWidget(self.mode_banner_use)
        self.mode_banner_dismiss = QPushButton("Dismiss")
        self.mode_banner_dismiss.setProperty("subtle", True)
        self.mode_banner_dismiss.clicked.connect(self._dismiss_mode_banner)
        banner_row.addWidget(self.mode_banner_dismiss)
        self.mode_banner.hide()
        self._mode_banner_dismissed = False
        self._pending_auto_masks: tuple[int, ...] | None = None
        # Display thumbnails the mask jobs already read, and the previews composed from them.
        self._mask_displays: dict[tuple[Path, SourceFingerprint], NDArray[np.uint8]] = {}
        self._mask_previews: dict[tuple[Path, SourceFingerprint, str], tuple[bytes, int, int]] = {}
        controls.addWidget(self.mode_banner)

        self.panel_content = QStackedWidget()
        self.panel_content.addWidget(self.panels)
        self.panel_content.addWidget(self.recent_list)
        controls.addWidget(self.panel_content, 1)
        self.pages.addWidget(self._editor)

        # Full-height resizable right dock for Panel Inspector and Enhance tabs
        inspector_container = QWidget(self)
        inspector_outer = QVBoxLayout(inspector_container)
        inspector_outer.setContentsMargins(0, 6, 10, 6)
        inspector_outer.setSpacing(0)
        self.inspector_tabs = QTabWidget(inspector_container)
        self.inspector_tabs.setDocumentMode(True)
        self.panel_inspector = PanelInspector(self._preferences, self.inspector_tabs)
        self.panel_inspector.panel_edited.connect(self._update_panel)
        self.panel_inspector.role_selected.connect(self._set_role)
        self.panel_inspector.edit_mask_requested.connect(self._edit_mask)
        self.panel_inspector.control_points_requested.connect(self._edit_control_points)
        self.panel_inspector.solve_info_requested.connect(self._complete_solve_info)
        self.panel_inspector.full_settings_requested.connect(self._panel_settings)
        self.enhance_tab = EnhanceTab(self._preferences, self.inspector_tabs)
        self.enhance_tab.settings_edited.connect(self._enhance_settings_edited)
        self.enhance_tab.panels_toggled.connect(self._enhance_panels_toggled)
        self.enhance_tab.run_requested.connect(self._run_enhance)
        self.enhance_tab.settings_requested.connect(lambda: self._rc_astro_settings())
        self.inspector_tabs.addTab(self.panel_inspector, "Panel")
        self.inspector_tabs.addTab(self.enhance_tab, "Enhance")
        inspector_outer.addWidget(self.inspector_tabs, 1)

        self.panel_inspector_dock = QDockWidget("Panel Inspector", self)
        self.panel_inspector_dock.setObjectName("panelInspectorDock")
        self.panel_inspector_dock.setTitleBarWidget(QWidget(self.panel_inspector_dock))
        self.panel_inspector_dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        self.panel_inspector_dock.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea)
        self.panel_inspector_dock.setWidget(inspector_container)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.panel_inspector_dock)
        self.panel_inspector_dock.hide()
        self.inspector_tabs.hide()
        self.pages.currentChanged.connect(lambda _index: self._sync_panel_inspector_visibility())

        # Preview page: ultra-clean top bar, edge-to-edge canvas with floating tools, right inspector
        preview = QWidget()
        preview_layout = QVBoxLayout(preview)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        preview_layout.setSpacing(6)

        preview_toolbar = QFrame(preview)
        preview_toolbar.setObjectName("previewToolbar")
        preview_toolbar_layout = QVBoxLayout(preview_toolbar)
        preview_toolbar_layout.setContentsMargins(10, 5, 10, 5)
        preview_toolbar_layout.setSpacing(0)

        preview_heading = QWidget()
        heading_layout = QHBoxLayout(preview_heading)
        heading_layout.setContentsMargins(0, 0, 0, 0)
        heading_layout.setSpacing(8)
        self.preview_title = QLabel("Preview")
        self.preview_title.setProperty("sectionTitle", True)
        heading_layout.addWidget(self.preview_title)

        layer_label = QLabel("Layer")
        layer_label.setProperty("fieldLabel", True)
        self.layer_box = QComboBox()
        self.layer_box.setAccessibleName("Mosaic layer")
        self.layer_box.setToolTip("Choose which mosaic layer to preview and export.")
        self.layer_box.currentIndexChanged.connect(self._user_chose_layer)
        self.layer_box.currentIndexChanged.connect(self._layer_changed)
        layer_label.setBuddy(self.layer_box)
        heading_layout.addWidget(layer_label)
        heading_layout.addWidget(self.layer_box)

        self.band_label = QLabel("Band")
        self.band_label.setProperty("fieldLabel", True)
        self.band_box = QComboBox()
        self.band_box.setAccessibleName("Sky band")
        self.band_box.setToolTip("Select the spectral filter band to render in the sky mosaic.")
        self.band_box.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.band_box.setMinimumContentsLength(10)
        self.band_label.setBuddy(self.band_box)
        self.band_box.currentIndexChanged.connect(self._band_changed)
        heading_layout.addWidget(self.band_label)
        heading_layout.addWidget(self.band_box)

        self.auto_frame_check = ToggleSwitch("Auto Frame")
        self.auto_frame_check.setToolTip(
            "Automatically fit output bounds and orientation to the aligned sky panels."
        )
        self.auto_frame_check.toggled.connect(self._set_auto_frame)
        heading_layout.addWidget(self.auto_frame_check)

        # Panel Outlines & Highlight Overlap live cleanly inside the unified Overlays popover
        self.panel_outlines = QCheckBox("Panel Outlines", preview)
        self.panel_outlines.setToolTip("Overlay each panel's projected detector boundary.")
        self.panel_outlines.toggled.connect(self._update_outlines)
        self.panel_outlines.hide()
        self._outlines_overlay_action = self.viewport.add_overlay_toggle(
            "Panel Outlines", self.panel_outlines
        )

        self.overlap_check = QCheckBox("Highlight Overlap", preview)
        self.overlap_check.setToolTip(
            "Highlight where sky and ground layers share common coverage."
        )
        self.overlap_check.toggled.connect(self._paint_display)
        self.overlap_check.hide()
        self._overlap_overlay_action = self.viewport.add_overlay_toggle(
            "Highlight Overlap", self.overlap_check
        )

        self.exit_focus_button = QPushButton("Exit Focus Mode")
        self.exit_focus_button.setProperty("subtle", True)
        self.exit_focus_button.setToolTip("Return to standard workspace layout (Ctrl+Shift+F).")
        self.exit_focus_button.clicked.connect(lambda: self.focus_mode_action.setChecked(False))
        self.exit_focus_button.hide()
        heading_layout.addWidget(self.exit_focus_button)

        preview_actions = QHBoxLayout()
        preview_actions.setSpacing(6)
        preview_actions.addStretch()
        self.use_preview_grid_button = QPushButton("Use Preview Grid")
        self.use_preview_grid_button.setProperty("subtle", True)
        self.use_preview_grid_button.setToolTip(
            "Save this automatic preview framing as the fixed sky grid for export."
        )
        self.use_preview_grid_button.clicked.connect(self._adopt_preview_grid)
        preview_actions.addWidget(self.use_preview_grid_button)

        self.edit_crop_button = QPushButton("Crop")
        self.edit_crop_button.setIcon(ui_icon("crop", size=14))
        self.edit_crop_button.setProperty("subtle", True)
        self.edit_crop_button.setToolTip("Interactively adjust the output crop rectangle.")
        self.edit_crop_button.clicked.connect(self._start_crop)
        preview_actions.addWidget(self.edit_crop_button)

        self.straighten_button = QPushButton("Straighten")
        self.straighten_button.setProperty("subtle", True)
        self.straighten_button.setToolTip(
            "Mark upright or level features, then turn the view so they are straight."
        )
        self.straighten_button.clicked.connect(self._start_line_tool)
        preview_actions.addWidget(self.straighten_button)

        self.settings_button = QPushButton("Mosaic Settings…")
        self.settings_button.setIcon(ui_icon("settings", size=14))
        self.settings_button.setProperty("subtle", True)
        self.settings_button.setToolTip(
            "Configure sky grid coordinates, resolution, locks, and color profile."
        )
        self.settings_button.clicked.connect(self._settings)
        preview_actions.addWidget(self.settings_button)

        self.preview_button = QPushButton("Build Preview")
        self.preview_button.setIcon(ui_icon("refresh", size=14))
        self.preview_button.setToolTip("Render or refresh the interactive mosaic preview.")
        self.preview_button.clicked.connect(self._preview)
        preview_actions.addWidget(self.preview_button)

        self.start_button = QPushButton("Export Mosaic…")
        self.start_button.setIcon(ui_icon("export", size=14))
        self.start_button.setToolTip("Review output parameters and export the full-resolution mosaic.")
        self.start_button.clicked.connect(self._start)
        preview_actions.addWidget(self.start_button)
        self._primary_action: QPushButton | None = None

        preview_toolbar_layout.addWidget(ResponsiveRow(preview_heading, preview_actions))
        preview_layout.addWidget(preview_toolbar)

        self.grid_summary = QLabel()
        self.grid_summary.setProperty("muted", True)
        self.grid_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.grid_summary.setWordWrap(True)
        grid_controls = QHBoxLayout()
        grid_controls.setContentsMargins(4, 0, 4, 0)
        grid_controls.setSpacing(8)
        grid_controls.addWidget(self.grid_summary, 1)
        self.show_panels_button = QPushButton("Show Panels")
        self.show_panels_button.setProperty("subtle", True)
        self.show_panels_button.setToolTip("Jump back to the Panels list.")
        self.show_panels_button.clicked.connect(self._show_preview_panel)
        grid_controls.addWidget(self.show_panels_button)
        preview_layout.addLayout(grid_controls)

        self.outline_status = QLabel()
        self.outline_status.setProperty("muted", True)
        self.outline_status.setTextFormat(Qt.TextFormat.PlainText)
        self.outline_status.setWordWrap(True)
        self.outline_status.hide()
        preview_layout.addWidget(self.outline_status)

        self.crop_controls = QFrame(preview)
        self.crop_controls.setProperty("cardSubtle", True)
        crop_row = QHBoxLayout(self.crop_controls)
        crop_row.setContentsMargins(10, 6, 10, 6)
        crop_row.setSpacing(8)
        self.crop_bounds = QLabel()
        self.crop_bounds.setWordWrap(True)
        crop_row.addWidget(self.crop_bounds, 1)
        self.auto_crop_button = QPushButton("Use Auto Crop")
        self.auto_crop_button.setProperty("subtle", True)
        self.auto_crop_button.clicked.connect(self._reset_crop)
        crop_row.addWidget(self.auto_crop_button)
        self.apply_crop_button = QPushButton("Apply Crop")
        self.apply_crop_button.setProperty("primary", True)
        self.apply_crop_button.clicked.connect(self._apply_crop)
        crop_row.addWidget(self.apply_crop_button)
        self.cancel_crop_button = QPushButton("Cancel")
        self.cancel_crop_button.setProperty("subtle", True)
        self.cancel_crop_button.clicked.connect(self._restore_crop_preview)
        crop_row.addWidget(self.cancel_crop_button)
        preview_layout.addWidget(self.crop_controls)

        self.straighten_controls = QFrame(preview)
        self.straighten_controls.setProperty("cardSubtle", True)
        straighten_row = QHBoxLayout(self.straighten_controls)
        straighten_row.setContentsMargins(10, 6, 10, 6)
        straighten_row.setSpacing(8)
        self.straighten_text = QLabel()
        self.straighten_text.setWordWrap(True)
        straighten_row.addWidget(self.straighten_text, 1)
        self.apply_straighten_button = QPushButton("Straighten")
        self.apply_straighten_button.setProperty("primary", True)
        self.apply_straighten_button.clicked.connect(self._apply_straighten)
        straighten_row.addWidget(self.apply_straighten_button)
        self.remove_last_line_button = QPushButton("Remove Last")
        self.remove_last_line_button.setProperty("subtle", True)
        self.remove_last_line_button.clicked.connect(self._remove_last_line)
        straighten_row.addWidget(self.remove_last_line_button)
        self.clear_lines_button = QPushButton("Clear")
        self.clear_lines_button.setProperty("subtle", True)
        self.clear_lines_button.clicked.connect(self._clear_lines)
        straighten_row.addWidget(self.clear_lines_button)
        self.close_straighten_button = QPushButton("Close")
        self.close_straighten_button.setProperty("subtle", True)
        self.close_straighten_button.clicked.connect(self._close_line_tool)
        straighten_row.addWidget(self.close_straighten_button)
        preview_layout.addWidget(self.straighten_controls)

        preview_body = QHBoxLayout()
        preview_body.setContentsMargins(0, 0, 0, 0)
        preview_body.setSpacing(8)

        viewport_column = QVBoxLayout()
        viewport_column.setContentsMargins(0, 0, 0, 0)
        viewport_column.setSpacing(6)
        viewport_column.addWidget(self.viewport, 1)
        self.layer_view_bar = LayerViewBar()
        self.layer_view_bar.hide()
        self.layer_view_bar.view_changed.connect(self._layer_view_changed)
        self.layer_view_bar.drag_target_changed.connect(self.viewport.set_drag_target)
        viewport_column.addWidget(self.layer_view_bar)
        preview_body.addLayout(viewport_column, 1)

        self.preview_settings = PreviewSettingsPanel(self._preferences, preview)
        self.preview_settings.set_footer_visible(False)
        self.preview_settings.bind_viewport(self.viewport)
        self.preview_settings.set_projection_keeps_grid(self._projection_keeps_grid_preference())
        self.preview_settings.changed.connect(self._preview_settings_changed)
        self.preview_settings.color_moved.connect(self.viewport.set_photo_color)
        self.preview_settings.halpha_moved.connect(self._show_halpha)
        self.preview_settings.mosaic_settings_requested.connect(self._settings)
        self.preview_settings.export_requested.connect(self._start)
        preview_body.addWidget(self.preview_settings)
        self._sync_preview_settings_visibility()
        preview_layout.addLayout(preview_body, 1)
        self.pages.addWidget(preview)

        # Inline studio pages for Mask Editor and Control Points (no modal popup chains!)
        self._mask_studio_page = QWidget(body)
        self._mask_studio_layout = QVBoxLayout(self._mask_studio_page)
        self._mask_studio_layout.setContentsMargins(0, 0, 0, 0)
        self.pages.addWidget(self._mask_studio_page)

        self._points_studio_page = QWidget(body)
        self._points_studio_layout = QVBoxLayout(self._points_studio_page)
        self._points_studio_layout.setContentsMargins(0, 0, 0, 0)
        self.pages.addWidget(self._points_studio_page)

        self.navigation.itemSelectionChanged.connect(self._switch_workspace)
        self._workspace_focus: dict[int, QWidget] = {}
        app = QApplication.instance()
        assert isinstance(app, QApplication)
        app.focusChanged.connect(self._remember_workspace_focus)

        self.cancel_button = QPushButton("Cancel Job")
        self.cancel_button.hide()
        self.cancel_button.clicked.connect(self._cancel)

        self.progress = QProgressBar()
        self.progress.setObjectName("workspaceProgress")
        self.progress.setAccessibleName("Job progress")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setMinimumHeight(24)
        self.progress.setMinimumWidth(110)
        self.progress.setMaximumWidth(240)
        self.progress_percent = QLabel("0%")
        self.progress_percent.setObjectName("jobPercentage")
        self.progress_percent.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.progress.valueChanged.connect(self._show_job_percentage)
        self.progress_elapsed = QLabel()
        self.progress_elapsed.setProperty("muted", True)
        self.progress_elapsed.setToolTip("Time since Plate Solve started.")
        self._solve_timer = QTimer(self)
        self._solve_timer.setInterval(1000)
        self._solve_timer.timeout.connect(self._update_solve_elapsed)

        status_frame = QFrame(body)
        status_frame.setObjectName("statusBarFrame")
        status_row = QHBoxLayout(status_frame)
        status_row.setContentsMargins(10, 4, 10, 4)
        status_row.setSpacing(8)
        self.activity_indicator = OrbitIndicator()
        status_row.addWidget(self.activity_indicator)
        self.status = QLabel("Add linear FITS, TIFF or XISF panels, or camera RAW files, to begin.")
        self.status.setAccessibleName("Workspace status")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        status_row.addWidget(self.status, 1)
        self.thumbnail_status = QLabel()
        self.thumbnail_status.setAccessibleName("Panel list previews")
        self.thumbnail_status.setProperty("muted", True)
        self.thumbnail_status.hide()
        status_row.addWidget(self.thumbnail_status)
        self.solve_info_link = QLabel('<a href="solve-info">Complete Plate Solve Info…</a>')
        self.solve_info_link.setAccessibleName("Complete Plate Solve Info")
        self.solve_info_link.setToolTip(
            "Enter missing camera optics and solve the remaining sky panels."
        )
        self.solve_info_link.setTextFormat(Qt.TextFormat.RichText)
        self.solve_info_link.setOpenExternalLinks(False)
        self.solve_info_link.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
        )
        self.solve_info_link.linkActivated.connect(lambda _href: self._complete_solve_info())
        self.solve_info_link.hide()
        status_row.addWidget(self.solve_info_link)
        status_row.addWidget(self.progress_elapsed)
        status_row.addWidget(self.progress)
        status_row.addWidget(self.progress_percent)
        status_row.addWidget(self.cancel_button)
        self.open_export_folder_button = QPushButton("Open Folder")
        self.open_export_folder_button.setIcon(ui_icon("open", size=14))
        self.open_export_folder_button.setProperty("subtle", True)
        self.open_export_folder_button.setToolTip(
            "Open the folder containing the last exported mosaic."
        )
        self.open_export_folder_button.clicked.connect(self._open_last_export_folder)
        self.open_export_folder_button.hide()
        status_row.addWidget(self.open_export_folder_button)
        self.command_toggle = QPushButton("Console")
        self.command_toggle.setIcon(ui_icon("terminal", size=14))
        self.command_toggle.setProperty("subtle", True)
        self.command_toggle.setToolTip("Show or hide the built-in CLI command console (Ctrl+`).")
        self.command_toggle.clicked.connect(self._toggle_command_panel)
        status_row.addWidget(self.command_toggle)
        self._show_job_progress(False)
        layout.addWidget(status_frame)

        # Preserve logical Tab chain: filter -> panel table -> console toggle -> panel inspector
        QWidget.setTabOrder(self.wcs_filter, self.panels)
        QWidget.setTabOrder(self.panels, self.command_toggle)
        QWidget.setTabOrder(self.command_toggle, self.panel_inspector.mask_button)

        self.panels.properties.invalidEdit.connect(self._invalid_panel_edit)
        self._refresh_recent()
        self._refresh()
        self._activity_timer = QTimer(self)
        self._activity_timer.setInterval(150)
        self._activity_timer.timeout.connect(self._update_activity_indicator)
        self._activity_timer.start()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._shown:
            self._shown = True
            QTimer.singleShot(0, self._preview_client.start)

    def show_workspace(self, screen: QScreen | None = None) -> None:
        self._workspace_restored = True
        self._recent_projects = recent_projects(self._preferences.value(RECENT_KEY))
        self._refresh_recent()
        layout = WorkspaceSettings.read(self._preferences.value(LAYOUT_KEY))
        if layout is None:
            self._default_workspace(screen)
            return
        target = screen or self._screen_named(layout.window.screen) or self.screen()
        self._place_window(layout.window, target)
        area = Qt.DockWidgetArea(layout.area)
        self.addDockWidget(area, self.command_dock)
        self._dock_size = layout.dock_size
        self._command_display = layout.display
        if layout.maximized:
            self.showMaximized()
        else:
            self.showNormal()
            self._place_window(layout.window, target)
        floating = layout.floating
        if (
            floating is not None
            and (dock_screen := self._screen_named(floating.screen)) is not None
        ):
            work = dock_screen.availableGeometry()
            if work.intersects(floating.rect.translated(work.topLeft())):
                self.command_dock.setFloating(True)
                self.command_dock.setScreen(dock_screen)
                self.command_dock.setGeometry(
                    floating.absolute(work, self.command_dock.minimumSizeHint())
                )
        self._sync_command_display()

    @staticmethod
    def _screen_named(name: str) -> QScreen | None:
        return next((screen for screen in QApplication.screens() if screen.name() == name), None)

    def _place_window(self, placement: WindowPlacement, target: QScreen) -> None:
        self.setScreen(target)
        handle = self.windowHandle()
        work = target.availableGeometry()
        minimum = self.minimumSizeHint().expandedTo(self.minimumSize())
        rect = (
            placement.absolute(work, minimum, handle.frameMargins())
            if handle
            else placement.absolute(work, minimum)
        )
        self.setGeometry(rect)

    def _default_workspace(self, target: QScreen | None = None) -> None:
        self._command_display = "collapsed"
        self.focus_mode_action.setChecked(False)
        self.navigation.setCurrentRow(_PANELS)
        self.command_dock.setFloating(False)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.command_dock)
        self._sync_command_display()
        self._dock_size = None
        target = target or self.screen()
        work = target.availableGeometry()
        size = QSize(1140, 780).boundedTo(work.size())
        bounds = QRect(0, 0, size.width(), size.height())
        bounds.moveCenter(work.center() - work.topLeft())
        self.setWindowState(Qt.WindowState.WindowNoState)
        self._place_window(WindowPlacement(target.name(), bounds), target)
        self.showMaximized()

    @Slot()
    def _reset_workspace(self) -> None:
        self._preferences.remove(LAYOUT_KEY)
        self._default_workspace()

    def _save_workspace(self) -> None:
        if not self._workspace_restored:
            return
        dock = self.command_dock
        area = self.dockWidgetArea(dock)
        floating = (
            WindowPlacement.capture(dock.geometry(), dock.screen()) if dock.isFloating() else None
        )
        size = (
            self._current_dock_size(area)
            if dock.isVisible() and floating is None
            else self._dock_size
        )
        rect = self.normalGeometry()
        placement = WindowPlacement.capture(
            rect, QApplication.screenAt(rect.center()) or self.screen()
        )
        layout = WorkspaceSettings(
            placement, self.isMaximized(), self._command_display, area.value, size, floating
        )
        self._preferences.setValue(LAYOUT_KEY, layout.settings())
        self._preferences.sync()

    @property
    def project(self) -> MosaicProject:
        return self._history.value

    def _commit_project(self, project: MosaicProject, label: str) -> bool:
        if not self._history.commit(project, label):
            return False
        self._revision += 1
        return True

    @Slot(object, bool)
    def _show_halpha(self, settings: HalphaSettings, only: bool) -> None:
        self.viewport.set_halpha(settings, only=only)

    def _viewer_shows_change(self, project: MosaicProject) -> bool:
        """Whether the viewer alone can show the change to or from ``project``.

        Such a change keeps the revision, so a preview that is being built stays welcome.
        """
        mine = self.project
        blend = replace(
            project.halpha, strength=mine.halpha.strength, threshold=mine.halpha.threshold
        )
        return project != mine and mine == replace(
            project, photo_color=mine.photo_color, halpha=blend
        )

    def _can_navigate_history(self) -> bool:
        return (
            not self._close_after_job
            and not self.command_panel.is_running
            and (self.job is None or isinstance(self.job, PreviewJob))
            and self._preview_state.crop is None
            and self.active_mask_editor is None
            and self.active_control_points is None
        )

    def _refresh_history_actions(self) -> None:
        available = self._can_navigate_history()
        for action, verb, label in (
            (self.undo_action, "Undo", self._history.undo_label),
            (self.redo_action, "Redo", self._history.redo_label),
        ):
            text = f"&{verb} {label}" if label is not None else f"&{verb}"
            if action is self.undo_action and self._history.limit_reached:
                text = "&Undo (history limit reached)"
            action.setText(text)
            action.setEnabled(available and label is not None)

    @Slot()
    def _undo(self) -> None:
        previous = self.project
        if self._can_navigate_history() and (label := self._history.undo()) is not None:
            self._refresh_restored_project(f"Undid {label}.", previous)

    @Slot()
    def _redo(self) -> None:
        previous = self.project
        if self._can_navigate_history() and (label := self._history.redo()) is not None:
            self._refresh_restored_project(f"Redid {label}.", previous)

    def _refresh_restored_project(self, summary: str, previous: MosaicProject) -> None:
        if self._viewer_shows_change(previous):
            self._refresh(self.panels.currentIndex().row())
            self._report_operation(summary)
            return
        self._close_line_tool()
        self._revision += 1
        self._set_solve_summary("")
        self._invalidate_panel_inspection()
        self._invalidate_enhancement_status()
        self._refresh(self.panels.currentIndex().row())
        self._report_operation(summary)

    def _alignment_labels(self) -> list[str | None]:
        """Each panel's placement from the saved alignment, or Outdated when the panels changed."""
        count = len(self.project.panels)
        if self.project.alignment is None:
            return [None] * count
        solution = self.project.current_alignment()
        if solution is None:
            return ["Outdated"] * count
        return [panel.status.capitalize() for panel in solution.panels]

    def _ground_labels(self) -> list[str | None]:
        """Ground stitch state of each ground-contributing panel; nothing before a ground run."""
        count = len(self.project.panels)
        if self.project.ground_solution is None:
            return [None] * count
        solution = self.project.current_ground_solution()
        labels: list[str | None] = []
        for index, panel in enumerate(self.project.panels):
            if panel.role == "sky":
                labels.append(None)
            elif solution is None:
                labels.append("Ground stale")
            else:
                labels.append(f"Ground {solution.panels[index].status}")
        return labels

    def _halpha_left_out(self) -> dict[int, str]:
        """The marked panels that the last preview lacks, with the reason; by panel number.

        Nothing after a change of the panels or of the alignment, until the next preview.
        """
        project, report = self._halpha_checked or (None, None)
        if (
            project is None or report is None
            or project.panels != self.project.panels
            or project.alignment is not self.project.alignment
        ):
            return {}
        return dict(report.left_out)

    def _append_halpha(self, report: HalphaReport | None) -> None:
        for number, reason in report.left_out if report is not None else ():
            self.command_panel.append_summary(
                f"Left out of H-alpha: panel {number} ({reason.rstrip('.')})."
            )

    def _refresh(
        self, selected: int = -1, statuses: dict[FileReference, str] | None = None
    ) -> None:
        self.viewport.set_guides(self.project.guides)
        self.viewport.set_ground_offset(self.project.ground_offset)
        self.viewport.set_photo_color(self.project.photo_color)
        self.preview_settings.set_project(self.project)
        if not self.preview_settings.halpha_fields.held:
            self.viewport.set_halpha(
                self.project.halpha, only=self.preview_settings.halpha_only.isChecked()
            )
        self._refresh_mode()
        self.viewport.set_outline_colors(
            {panel.source.path: ROLE_COLORS[panel.role] for panel in self.project.panels}
            if self.project.workflow == "sky-ground"
            else {}
        )
        if self._solved_panels is not self.project.panels:
            self._solved_panels = ()
            if self._solve_outcomes and not isinstance(self.job, PlateSolveJob):
                self._set_solve_summary("")
            self._solve_outcomes.clear()
        alignment = self._alignment_labels()
        ground = self._ground_labels()
        state = self._workflow_state()
        kept_current = self.panels.currentIndex().row()
        kept_rows = self._selected_panel_rows() if hasattr(self, "enhance_tab") else ()
        kept_paths = {
            self.panels.properties.rows[row].panel.source.path
            for row in kept_rows
            if 0 <= row < len(self.panels.properties.rows)
        }
        left_out = self._halpha_left_out()
        rows = [
            panel_row(
                panel,
                self._panel_inspection(index),
                self._solve_outcomes.get(index),
                self.project.filter_name,
                alignment[index],
                self._mask_preview(panel),
                ground[index],
                state.status_text(index),
                enhancement=(
                    self._enhancement_states.get(index)
                    if self.project.enhancement.enabled
                    else None
                ),
                file_statuses=statuses,
                halpha_left_out=left_out.get(index + 1),
            )
            for index, panel in enumerate(self.project.panels)
        ]
        with QSignalBlocker(self.panels.selectionModel()):
            self.panels.properties.refresh(rows)
            if 0 <= selected < len(rows):
                self._selected_panel = rows[selected].panel.source.path
            elif all(row.panel.source.path != self._selected_panel for row in rows):
                self._selected_panel = rows[0].panel.source.path if rows else None
            self._refresh_panel_filters()
        self._refresh_project_start()
        linked = all(row.linked for row in rows)
        self._refresh_bands()
        if self._preview_state.is_stale(self._preview_selection(), linked=linked):
            if not linked:
                self._picture_selection = None  # a changed file, with the same settings
            self._clear_preview()
            self._queue_live_preview()
        elif self.viewport.held is not None:
            if self.project.panels:
                self._hold_picture()  # the change may have made a kept picture old, or right
            else:
                self._clear_preview_view()
        if (
            self._line_draft is not None
            and self._preview_state.sky_overview(self._preview_selection()) is None
        ):
            self._close_line_tool()
        self._selection_changed()
        name = self.project_path.name if self.project_path else "Untitled"
        marker = "*" if self.project != self._saved else ""
        self.setWindowTitle(f"{name}{marker} — {self._app_title}")
        self.command_panel.set_project_path(self.project_path)
        self._refresh_history_actions()
        self._layer_controls()
        restored = tuple(
            index for index, row in enumerate(rows) if row.panel.source.path in kept_paths
        )
        if len(restored) > 1 and (selected < 0 or selected in restored):
            self._restore_panel_selection(
                restored,
                current=selected if selected >= 0 else kept_current,
            )
        self._sync_enhance_tab()
        self._start_panel_inspection()
        self._start_enhancement_status()
        self._start_mask_thumbnails()
        if self._live_pending and not self._is_running():
            self._preview_timer.start()

    def _refresh_panel_filters(self) -> None:
        last = self.band_filter.currentData()
        bands = {row.values["Band"] for row in self.panels.properties.rows}
        bands.add(last)
        with QSignalBlocker(self.band_filter):
            self.band_filter.clear()
            self.band_filter.addItem("All bands", None)
            for band in sorted(value for value in bands if isinstance(value, str)):
                self.band_filter.addItem(band, band)
            self.band_filter.setCurrentIndex(max(0, self.band_filter.findData(last)))
        self._filter_panels()

    @Slot()
    def _filter_panels(self) -> None:
        name = self.filename_filter.text().strip().casefold()
        band, wcs = self.band_filter.currentData(), self.wcs_filter.currentData()
        rows = self.panels.properties.rows
        self.panel_filters.setVisible(bool(rows))
        visible = 0
        model = self.panels.selectionModel()
        selected_rows = {index.row() for index in model.selectedRows()}
        visible_selected: list[int] = []
        current = -1
        with QSignalBlocker(model):
            for index, row in enumerate(rows):
                path = row.panel.source.path
                matches = (
                    name in path.name.casefold()
                    and (band is None or row.values["Band"] == band)
                    and (wcs is None or row.values["WCS"] == wcs)
                )
                self.panels.setRowHidden(index, not matches)
                visible += matches
                if matches:
                    if index in selected_rows:
                        visible_selected.append(index)
                    if path == self._selected_panel:
                        current = index
            if visible_selected:
                flags = (
                    QItemSelectionModel.SelectionFlag.Deselect
                    | QItemSelectionModel.SelectionFlag.Rows
                )
                for selected_row in selected_rows:
                    if selected_row not in visible_selected:
                        model.select(self.panels.model().index(selected_row, 0), flags)
            if current >= 0:
                if current not in visible_selected:
                    # Not selectRow(): it adds to the selection while Ctrl or Shift is held.
                    model.setCurrentIndex(
                        self.panels.model().index(current, 0),
                        QItemSelectionModel.SelectionFlag.ClearAndSelect
                        | QItemSelectionModel.SelectionFlag.Rows,
                    )
                elif model.currentIndex().row() != current:
                    model.setCurrentIndex(
                        self.panels.model().index(current, 0),
                        QItemSelectionModel.SelectionFlag.NoUpdate,
                    )
                self._selected_panel = rows[current].panel.source.path
            elif visible_selected:
                current = visible_selected[0]
                if model.currentIndex().row() != current:
                    model.setCurrentIndex(
                        self.panels.model().index(current, 0),
                        QItemSelectionModel.SelectionFlag.NoUpdate,
                    )
                self._selected_panel = rows[current].panel.source.path
            else:
                model.clear()
        active = bool(name) or band is not None or wcs is not None
        count = f"{visible}/{len(rows)}" if active else str(len(rows))
        self.panel_heading.setText(f"Panels ({count})" if rows else "Panels")
        self.clear_filters_button.setEnabled(active)
        self.panels.viewport().update()
        self._selection_changed()
        self._sync_enhance_tab()

    @Slot()
    def _clear_panel_filters(self) -> None:
        with (
            QSignalBlocker(self.filename_filter),
            QSignalBlocker(self.band_filter),
            QSignalBlocker(self.wcs_filter),
        ):
            self.filename_filter.clear()
            self.band_filter.setCurrentIndex(0)
            self.wcs_filter.setCurrentIndex(0)
        self._filter_panels()

    def _panel_inspection(self, index: int) -> PanelInspection | None:
        if self._inspected_panels is self.project.panels and 0 <= index < len(self._inspections):
            return self._inspections[index]
        return None

    def _invalidate_panel_inspection(self) -> None:
        if self._inspection_job is not None:
            self._inspection_job.cancel()
        self._inspected_panels, self._inspections = (), ()

    def _start_panel_inspection(self) -> None:
        if self._inspection_job is not None:
            if self._inspection_revision != self._revision:
                self._inspection_job.cancel()
            return
        if (
            not self._close_after_job
            and self.project.panels
            and self.project.panels is not self._inspected_panels
        ):
            job = PanelInspectionJob(self.project, self)
            self._inspection_job = job
            self._inspection_revision = self._revision
            job.finished.connect(self._finish_panel_inspection)
            job.start()

    def _invalidate_enhancement_status(self) -> None:
        if self._enhancement_status_job is not None:
            self._enhancement_status_job.cancel()
        self._enhancement_status_again = False
        self._enhancement_project = None
        self._enhancement_states.clear()
        self._enhancement_details.clear()

    def _start_enhancement_status(self, *, force: bool = False) -> None:
        if not self.project.enhancement.enabled or not self.project.panels:
            self._enhancement_project = None
            self._enhancement_states.clear()
            self._enhancement_details.clear()
            return
        if self._is_running() or self._close_after_job:
            return
        if self._enhancement_status_job is not None:
            if force:
                self._enhancement_status_again = True
                self._enhancement_status_job.cancel()
            elif self._enhancement_revision != self._revision:
                self._enhancement_status_job.cancel()
            return
        if (
            not force
            and self._enhancement_project is not None
            and self._enhancement_project.panels == self.project.panels
            and self._enhancement_project.enhancement == self.project.enhancement
            and self._enhancement_project.photo_settings.profile
            == self.project.photo_settings.profile
            and self._enhancement_project.photo_settings.raw_white_balance
            == self.project.photo_settings.raw_white_balance
        ):
            return
        self._enhancement_status_again = False
        job = EnhancementStatusJob(self.project, self)
        self._enhancement_status_job = job
        self._enhancement_revision = self._revision
        job.finished.connect(self._finish_enhancement_status)
        job.start()

    @Slot()
    def _finish_enhancement_status(self) -> None:
        job, self._enhancement_status_job = self._enhancement_status_job, None
        assert job is not None
        again = self._enhancement_status_again
        self._enhancement_status_again = False
        if self._enhancement_revision == self._revision and not job.cancellation_requested:
            # A failed check (an unreadable panel) is remembered too, so the refresh below
            # does not start the same failing check again.
            self._enhancement_project = job.project
            self._enhancement_states = (
                {
                    state.index: state.status.capitalize()
                    for state in job.result
                    if state.status != "off"
                }
                if job.result is not None
                else {}
            )
            self._enhancement_details = (
                {state.index: state for state in job.result} if job.result is not None else {}
            )
        job.deleteLater()
        if self._close_after_job:
            self._finish_close_if_ready()
            return
        if again or self._enhancement_revision != self._revision:
            self._start_enhancement_status(force=again)
            return
        self._refresh(self.panels.currentIndex().row())

    def _start_mask_thumbnails(self) -> None:
        """Read display images for panels that have no thumbnail yet."""
        if self._thumbnail_job is not None or self._close_after_job:
            return
        keys = [(p.source.path, p.source.fingerprint) for p in self.project.panels]
        indices = tuple(
            index
            for index, key in enumerate(keys)
            if key not in self._mask_displays and key not in self._thumbnails_tried
        )
        if not indices:
            return
        self._thumbnails_tried.update(keys[index] for index in indices)
        job = MaskThumbnailJob(self.project, indices, self)
        self._thumbnail_job = job
        job.read.connect(self._mask_thumbnail_read)
        job.progress.connect(self._show_thumbnail_progress)
        self._show_thumbnail_progress(0, len(indices))
        job.finished.connect(self._finish_mask_thumbnails)
        job.start()

    @Slot(object, object)
    def _show_thumbnail_progress(self, done: int, total: int) -> None:
        self.thumbnail_status.setText(f"Building panel list previews… {done} / {total}")
        self.thumbnail_status.show()

    @Slot(int, object)
    def _mask_thumbnail_read(self, index: int, display: NDArray[np.uint8]) -> None:
        job = self._thumbnail_job
        if job is None or job.cancellation_requested or self._close_after_job:
            return
        self._keep_mask_displays(job.project, {index: display})
        # Only the Mask cell changes: a full refresh would disturb edits made meanwhile.
        source = job.project.panels[index].source
        for row, item in enumerate(self.panels.properties.rows):
            if item.panel.source == source:
                self.panels.properties.set_preview(row, self._mask_preview(item.panel))

    @Slot()
    def _finish_mask_thumbnails(self) -> None:
        job, self._thumbnail_job = self._thumbnail_job, None
        assert job is not None
        self.thumbnail_status.hide()
        job.deleteLater()
        if self._close_after_job:
            self._finish_close_if_ready()
            return
        self._start_mask_thumbnails()  # the project may have changed meanwhile
        self._advance_workflow()

    @Slot()
    def _finish_panel_inspection(self) -> None:
        job, self._inspection_job = self._inspection_job, None
        assert job is not None
        accepted = self._inspection_revision == self._revision and not job.cancellation_requested
        if accepted:
            self._inspected_panels = job.project.panels
            self._inspections = job.result or (
                PanelInspection("Unavailable", job.error or "Panel metadata could not be read."),
            ) * len(job.project.panels)
            if self._panel_dialog is not None:
                index, dialog = self._panel_dialog
                info = self._inspections[index]
                dialog.show_embedded_optics(
                    info.embedded_optics, info.camera_model, catalog_pitch=info.catalog_pixel_size
                )
                dialog.band_override.setPlaceholderText(info.filter_name or "")
                dialog.photo_source_info.setText(info.photo_color_hint or "Source unavailable")
        job.deleteLater()
        if self._close_after_job:
            self._finish_close_if_ready()
            return
        self._refresh(self.panels.currentIndex().row(), statuses=job.statuses if accepted else None)
        self._advance_workflow()

    def _is_running(self) -> bool:
        return self.job is not None or self.command_panel.is_running

    def _available_layers(self) -> tuple[Layer, ...]:
        return _SKY_GROUND_LAYERS if self.project.workflow == "sky-ground" else _SIMPLE_LAYERS

    def _layer(self) -> Layer:
        layers = self._available_layers()
        index = self.layer_box.currentIndex()
        return layers[index] if 0 <= index < len(layers) else layers[0]

    def _sky_band(self) -> str | None:
        return self._selected_sky_band if self._layer() == "sky" else None

    def _preview_selection(self) -> PreviewSelection:
        return PreviewSelection(
            self.project, self._layer(), self._sky_band(), self.layer_view_bar.view
        )

    def _refresh_bands(self) -> None:
        bands: dict[str, None] = {}
        for index in self.project.color_indices():
            info = self._panel_inspection(index)
            if info is not None and info.wcs_status != "Unavailable":
                label = self.project.panels[index].sky_band(
                    info.filter_name, self.project.filter_name
                )
                bands[label] = None
        # A pending inspection temporarily removes metadata for every panel.
        if self._inspected_panels is self.project.panels and self._selected_sky_band not in bands:
            self._selected_sky_band = None
        with QSignalBlocker(self.band_box):
            self.band_box.clear()
            self.band_box.addItem("Select a band" if len(bands) > 1 else "All sky panels")
            for label in bands:
                self.band_box.addItem(label, label)
            self.band_box.setCurrentIndex(max(0, self.band_box.findData(self._selected_sky_band)))

    def _references_ready(self, layer: Layer, band: str | None = None) -> bool:
        rows = self.panels.properties.rows
        if layer != "sky" and any(
            not rows[index].source_linked for index, _ in self.project.foreground_inputs()
        ):
            return False
        if (
            layer == "composition"
            and self.project.workflow == "sky-ground"
            and any(
                not rows[index].source_linked
                for index, panel in enumerate(self.project.panels)
                if panel.role != "sky"
            )
        ):
            return False
        for index in self.project.color_indices():
            row = rows[index]
            if not row.source_linked:
                return False
            if band is not None and row.values["Band"] != band:
                continue
            if not row.linked or (
                row.panel.wcs_sidecar is not None and row.values["WCS"] == "Invalid"
            ):
                return False
        return True

    def _update_ground_drag(self) -> None:
        """Offer the ground drag target only on a layered GPU scene of a current solution."""
        self.layer_view_bar.set_ground_drag_available(
            self._layer() == "composition"
            and self.project.current_ground_solution() is not None
            and self.viewport.shows_layered_scene()
        )

    def _layer_controls(self) -> None:
        draft = self._preview_state.crop
        cropping = draft is not None
        straightening = self._line_draft is not None
        idle = not self._is_running() and not cropping
        layer = self._layer()
        selection = self._preview_selection()
        overview = self._preview_state.current(selection)
        fitted_grid = overview.fitted_grid if overview is not None else None
        frame = self._preview_state.frame
        sky = bool(self.project.color_indices())
        self.layer_box.setEnabled(idle and bool(self.project.panels))
        layered = layer == "composition" and self.project.workflow == "sky-ground"
        self.layer_view_bar.setVisible(layered)
        self.layer_view_bar.setEnabled(
            idle and layered and self.project.current_ground_solution() is not None
        )
        self._update_ground_drag()
        show_band = layer == "sky" and self.band_box.count() > 2
        self.band_label.setVisible(show_band)
        self.band_box.setVisible(show_band)
        self.band_box.setEnabled(idle and show_band)
        self.overlap_check.setEnabled(
            frame is not None and frame.common_coverage is not None and self.viewport.held is None
        )
        self._overlap_overlay_action.setVisible(layer == "composition")
        self._overlap_overlay_action.setEnabled(self.overlap_check.isEnabled())
        self.auto_frame_check.setVisible(layer == "sky")
        self._outlines_overlay_action.setVisible(layer == "sky")
        self.auto_frame_check.setEnabled(idle and layer == "sky")
        with QSignalBlocker(self.auto_frame_check):
            self.auto_frame_check.setChecked(self.project.auto_frame_preview)
        can_adopt = layer == "sky" and fitted_grid is not None
        self.use_preview_grid_button.setVisible(can_adopt)
        self.use_preview_grid_button.setEnabled(idle and can_adopt)
        has_sky_overview = self._preview_state.sky_overview(selection) is not None
        self.edit_crop_button.setVisible(layer == "sky" and not cropping)
        self.edit_crop_button.setEnabled(idle and not straightening and has_sky_overview)
        self.straighten_button.setVisible(layer == "sky" and not cropping)
        self.straighten_button.setEnabled(
            idle
            and not straightening
            and has_sky_overview
            and self.project.current_alignment() is not None
        )
        self.crop_controls.setVisible(cropping)
        self.straighten_controls.setVisible(straightening and not cropping)
        self.grid_summary.setVisible(not cropping and not straightening)
        line_count = len(self._line_draft) if self._line_draft is not None else 0
        lines_ready = straightening and not self._is_running()
        self.apply_straighten_button.setEnabled(lines_ready and line_count > 0)
        self.remove_last_line_button.setEnabled(lines_ready and line_count > 0)
        self.clear_lines_button.setEnabled(lines_ready and line_count > 0)
        self.close_straighten_button.setEnabled(straightening)
        crop_ready = cropping and self.job is None
        self.apply_crop_button.setEnabled(crop_ready and self.viewport.crop is not None)
        self.auto_crop_button.setEnabled(
            crop_ready and draft is not None and draft.suggested is not None
        )
        self.cancel_crop_button.setEnabled(crop_ready)
        spec = self.project.render
        ready = False
        if draft is not None:
            width, height = draft.grid.size
            grid_line = f"Full sky grid · {width:,} × {height:,} px"
        elif self.project.auto_frame_preview and fitted_grid is None:
            grid_line = "Fit to solved sky panels"
        else:
            preview_spec = fitted_grid or spec
            ra, dec = preview_spec.center
            framing = preview_spec.output_region()
            grid_line = (
                f"ICRS {preview_spec.projection}  ·  RA {ra:.7g}°, Dec {dec:.7g}°"
                f"  ·  {framing.width} × {framing.height} px"
                f"  ·  {preview_spec.scale_arcsec:g} arcsec/px"
            )
        if layer == "sky":
            summary = grid_line
            band = self._sky_band()
            ready = (
                sky
                and self._inspected_panels is self.project.panels
                and (self.band_box.count() <= 2 or band is not None)
            )
            if band is not None:
                summary += f"  ·  {band}"
            if not sky and self.project.halpha_indices():
                summary = ONLY_HALPHA
        elif layered:
            # Sky + Ground: the composition needs the current ground solution, not the 2D path.
            if not sky:
                summary = (
                    ONLY_HALPHA
                    if self.project.halpha_indices()
                    else "Include sky panels to compose the sky and ground layers."
                )
            elif self.project.current_ground_solution() is None:
                summary = GROUND_STALE
            else:
                summary = f"Sky + Ground composition  ·  {grid_line}"
                ready = True
        elif layer == "ground":
            if self.project.current_ground_solution() is None:
                summary = GROUND_STALE
            else:
                summary = f"Sky + Ground ground layer  ·  {grid_line}"
                ready = True
        self.grid_summary.setText(summary)
        references_ready = self._references_ready(layer, self._sky_band())
        ready = ready and references_ready
        self._preview_needs_panels = not ready
        photo = self._photo_preview_ready()
        self.start_button.setText("Export Photo Mosaic…" if photo else "Export Mosaic…")
        self.start_button.setEnabled(idle and ready)
        self.preview_settings.export_button.setText(self.start_button.text())
        self.preview_settings.export_button.setEnabled(self.start_button.isEnabled())
        self.scientific_export.setEnabled(idle and ready and layer == "sky")
        self.preview_button.setEnabled(idle and ready)
        self.plate_solve_action.setEnabled(idle and sky)
        can_align = idle and len(self.project.sky_indices()) >= 2
        self.align_button.setEnabled(can_align)
        self.align_sky_action.setEnabled(can_align)
        state = self._workflow_state()
        self._refresh_align_highlight(state)
        self._refresh_solve_info_action(state)
        self._refresh_workflow_chrome(state, ready=ready, has_frame=frame is not None)
        action = None
        if idle:
            if not self.project.panels:
                action = self.add_button
            elif ready:
                action = self.start_button if frame is not None else self.preview_button
        self._set_primary_action(action)

        if not self.project.panels:
            hint = (
                "In Panels, choose Add Panels… to add linear FITS, TIFF, XISF or camera RAW files."
            )
        elif isinstance(self.job, PreviewJob):
            hint = "Preparing the preview…"
        elif not idle:
            hint = "Wait for the current operation to finish."
        elif layer == "sky" and not sky:
            hint = "Enable Sky for a panel in the table to build a sky preview."
        elif layer == "sky" and self._inspected_panels is not self.project.panels:
            hint = "Checking panel metadata…"
        elif show_band and self._sky_band() is None:
            hint = "Select a sky band to build a preview."
        elif not references_ready:
            hint = "Check the panel file and WCS links before building a preview."
        elif ready:
            hint = "Choose Build Preview to see the mosaic."
        else:
            hint = summary
        self.viewport.set_empty_hint(hint)
        self._update_outlines()

    def _sync_button_icon(self, button: QPushButton) -> None:
        icon_map = {
            self.add_button: "add",
            self.align_button: "align",
            self.preview_button: "refresh",
            self.start_button: "export",
        }
        name = icon_map.get(button)
        if name is None:
            return
        tokens = theme_tokens()
        color = (
            tokens.accent_text
            if bool(button.property("primary")) and button.isEnabled()
            else tokens.text
        )
        button.setIcon(ui_icon(name, color=color, size=14))

    def _set_primary_action(self, button: QPushButton | None) -> None:
        previous = self._primary_action
        if previous is button:
            if button is not None:
                self._sync_button_icon(button)
            return
        self._primary_action = button
        for action in (previous, button):
            if action is not None:
                action.setProperty("primary", action is button)
                self._sync_button_icon(action)
                repolish(action)

    @Slot()
    def _band_changed(self) -> None:
        self._selected_sky_band = cast(str | None, self.band_box.currentData())
        self._layer_changed()

    @Slot()
    def _user_chose_layer(self) -> None:
        self._layer_chosen = True

    @Slot()
    def _layer_changed(self) -> None:
        self._show_layer(keep=False)

    def _show_layer(self, *, keep: bool) -> None:
        self._scene_view_only = False
        self._clear_preview(keep=keep)
        self._queue_live_preview()
        self._layer_controls()
        self.progress.setValue(0)
        if self.job is None:
            self._show_job_progress(False)
        self.status.setText("")

    def _layer_view_changed(self) -> None:
        view = self.layer_view_bar.view
        self.viewport.set_layer_view(view)
        if self._layer() == "composition" and self.viewport.shows_layered_scene():
            # The GPU scene holds both layers; the view is a shader uniform. The CPU frame
            # and the layer report still belong to the earlier view.
            self._scene_view_only = True
            return
        self.layer_view_bar.set_report(None)
        self._layer_changed()

    @Slot()
    def _layered_scene_lost(self) -> None:
        """After a GPU failure, rebuild a CPU frame that shows an earlier layer view."""
        self._update_ground_drag()
        if self.viewport.held is not None or self._scene_view_only:
            self._picture_selection = None  # the CPU picture is not what the scene showed
        if self._scene_view_only:
            self.layer_view_bar.set_report(None)
            self._show_layer(keep=True)
            if self._preview_state.crop is None:
                self._start_preview()
        elif self.viewport.held is not None:
            self._hold_picture()

    def _selection_changed(self) -> None:
        index = self.panels.currentIndex().row()
        rows = self.panels.properties.rows
        if 0 <= index < len(rows):
            self._selected_panel = rows[index].panel.source.path
        self.viewport.select_outline(self._selected_panel)
        selected = 0 <= index < len(rows) and not self._is_running()
        editable = selected and self._preview_state.crop is None
        source_ready = editable and rows[index].source_linked
        for control in (
            self.relink_action,
            self.panel_button,
            self.remove_action,
        ):
            control.setEnabled(editable)
        self.mask_action.setEnabled(source_ready)
        self.control_points_action.setEnabled(source_ready and len(rows) >= 2)
        self.lens_groups_action.setEnabled(editable)
        self.check_foreground.setEnabled(source_ready)
        self.panel_links_action.setEnabled(
            not self._is_running()
            and self._preview_state.crop is None
            and len(self.project.sky_indices()) >= 2
        )
        self.propose_mask.setEnabled(source_ready)
        self.renew_masks_action.setEnabled(
            not self._is_running()
            and self._preview_state.crop is None
            and self.project.workflow == "sky-ground"
            and bool(self._auto_mask_indices())
        )
        self._context_panel_settings.setEnabled(editable)
        self.revalidate_solve_action.setEnabled(
            source_ready and index in self.project.sky_indices()
        )
        info = self._panel_inspection(index)
        self.solve_details_action.setEnabled(
            selected
            and (
                index in self._solve_outcomes
                or (info is not None and info.wcs_status in ("Embedded", "Sidecar"))
            )
        )
        self.solve_summary_details.setEnabled(self.solve_details_action.isEnabled())
        self._sync_panel_inspector(index, info, source_ready=source_ready, can_link=len(rows) >= 2)

    @Slot(bool)
    def _toggle_panel_inspector(self, visible: bool) -> None:
        self._preferences.setValue(_PANEL_INSPECTOR_SETTING, visible)
        self._sync_panel_inspector_visibility()

    def _sync_panel_inspector_visibility(self) -> None:
        show = (
            self.pages.currentIndex() == _PANELS
            and bool(self.project.panels)
            and self.panel_inspector_toggle.isChecked()
        )
        was_hidden = self.panel_inspector_dock.isHidden()
        self.inspector_tabs.setVisible(show)
        self.panel_inspector_dock.setVisible(show)
        if show and was_hidden:
            self.resizeDocks([self.panel_inspector_dock], [312], Qt.Orientation.Horizontal)

    def _sync_panel_inspector(
        self,
        index: int,
        info: PanelInspection | None,
        *,
        source_ready: bool,
        can_link: bool,
    ) -> None:
        self._sync_panel_inspector_visibility()
        rows = self.panels.properties.rows
        if not (0 <= index < len(rows)):
            self.panel_inspector.set_panel(-1, None, None)
            return
        row = rows[index]
        status_val = row.values.get("Status")
        align_val = row.values.get("Alignment")
        needs_optics = status_val in ("Needs focal length", "Needs pixel size")
        white_balance_note = (
            raw_white_balance_note(self.project.photo_settings, info.camera_model)
            if info is not None
            and info.descriptor is not None  # the camera of an unreadable file is unknown
            and row.panel.source.path.suffix.casefold() in RAW_SUFFIXES
            else None
        )
        self.panel_inspector.set_panel(
            index,
            row.panel,
            info,
            status_text=str(status_val) if status_val else None,
            alignment_text=str(align_val) if align_val else None,
            preview=row.preview,
            can_link=can_link,
            source_ready=source_ready,
            needs_optics=needs_optics,
            white_balance_note=white_balance_note,
        )

    @Slot(QPoint)
    def _popup_panel_context(self, position: QPoint) -> None:
        if self.panel_button.isEnabled():
            self._panel_context_menu.popup(position)

    @Slot(object)
    def _select_preview_panel(self, path: Path) -> None:
        self._selected_panel = path
        self._filter_panels()

    @Slot()
    def _show_preview_panel(self) -> None:
        self.navigation.setCurrentRow(_PANELS)
        index = self.panels.currentIndex()
        if index.isValid():
            self.panels.scrollTo(index)
            self.panels.setFocus()
        elif self._selected_panel is not None and self.clear_filters_button.isEnabled():
            self.status.setText("The selected panel is hidden. Choose Clear Filters to reveal it.")
            self.clear_filters_button.setFocus()

    @Slot()
    def _update_outlines(self) -> None:
        if not hasattr(self, "show_panels_button"):
            return
        selection = self._preview_selection()
        visible = self.panel_outlines.isChecked() and selection.layer == "sky"
        self.viewport.show_outlines(visible)
        overview = self._preview_state.current(selection)
        missing = (
            [f"{item.source.name}: {item.reason}" for item in overview.outlines if item.reason]
            if visible and overview
            else []
        )
        self.outline_status.setText(missing[0] if missing else "")
        self.outline_status.setToolTip("\n".join(missing))
        self.outline_status.setVisible(bool(missing))
        self.show_panels_button.setText("Show in Panels" if visible else "Show Panels")
        self.show_panels_button.setVisible(
            (visible or self._preview_needs_panels) and self._preview_state.crop is None
        )

    def _confirm_discard(self) -> bool:
        if self.project == self._saved:
            return True
        response = QMessageBox.question(
            self,
            "Unsaved project",
            "Save changes to this project?",
            _Button.Save | _Button.Discard | _Button.Cancel,
            _Button.Save,
        )
        return response == _Button.Discard or (response == _Button.Save and self._save())

    def _set_project(
        self,
        project: MosaicProject,
        path: Path | None,
        statuses: dict[FileReference, str] | None = None,
    ) -> None:
        self._close_inline_editors(return_to_panels=False)
        self._last_export_path = None
        self.open_export_folder_button.hide()
        self._preview_timer.stop()
        self._settings_preview_timer.stop()
        self.preview_settings.set_pending_update(False)
        self._pending_preview = False
        self._live_ready = self._live_pending = False
        self._clear_preview(keep=False)
        self._refit_offers.clear()
        self.preview_settings.set_refit(None)
        self.preview_settings.set_field(None)
        self.viewport.reset_tone_choice()
        self.preview_settings.halpha_only.setChecked(False)
        self._halpha_checked = None
        self._solved_panels = ()
        self._solve_outcomes.clear()
        self._auto_solve_paths.clear()
        self._solve_info_offered = False
        self._skipped_solves.clear()
        self._selected_panel = None
        self._set_solve_summary("")
        self._selected_sky_band = None
        self._layer_chosen = False
        self._invalidate_panel_inspection()
        self._invalidate_enhancement_status()
        self._history = EditHistory(project)
        self._revision += 1
        self._saved = None if project.load_notes else project
        self.project_path = path
        self.progress.setValue(0)
        self._show_job_progress(False)
        self.panels.selectionModel().clear()
        self._refresh(statuses=statuses)
        self._clear_panel_filters()
        self._advance_workflow()

    def _new(self) -> None:
        if self._confirm_discard():
            self._new_project()

    def _new_project(self) -> None:
        self.navigation.setCurrentRow(_PANELS)
        self._set_project(_empty_project(), None)
        self._report_operation("New project.")

    def _open(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Open Project", "", _PROJECT_FILTER)
        if not name:
            return
        self._open_from_desktop(Path(name))

    def _open_from_desktop(self, path: Path) -> None:
        if self._refuse_while_running():
            return
        self._launch_job(ProjectOpenJob(path, self), f"Opening {path.name}…")

    def _finish_project_open(self, job: ProjectOpenJob) -> None:
        if job.cancellation_requested or self._close_after_job:
            self._report_operation("Opening cancelled.")
            return
        if job.result is None:
            self._error("Open failed", ValueError(job.error or "Unknown error."))
            return
        self._show_opened(job.result, job.path, confirm_discard=True, statuses=job.statuses)

    def _open_project(self, path: Path, *, confirm_discard: bool = False) -> None:
        project = load_project(path)
        self._show_opened(project, path, confirm_discard=confirm_discard)

    def _show_opened(
        self,
        project: MosaicProject,
        path: Path,
        *,
        confirm_discard: bool,
        statuses: dict[FileReference, str] | None = None,
    ) -> None:
        if confirm_discard:
            saved = self._saved
            if not self._confirm_discard():
                return
            if (
                saved is not self._saved
                and self._saved is not None
                and self.project_path is not None
                and self.project_path.resolve() == path.resolve()
            ):
                # The discard prompt saved this file after we loaded it.
                project = self._saved
        self._set_project(project, path, statuses=statuses)
        self._remember_recent(path)
        if project.load_notes:
            self._report_operation(f"Opened {path.name}.", detail=" ".join(project.load_notes))
        else:
            self._report_operation(f"Opened {path.name}.")

    def _refresh_project_start(self) -> None:
        empty = self.project_path is None and not self.project.panels
        self.open_button.setVisible(empty)
        self.empty_card.setVisible(not self.project.panels)
        self._sync_panel_inspector_visibility()
        self.panel_content.setCurrentWidget(
            self.recent_list if empty and self._recent_projects else self.panels
        )

    def _set_recent(self, projects: tuple[Path, ...]) -> None:
        if not self._workspace_restored:
            return
        self._recent_projects = recent_projects([str(path) for path in projects])
        self._preferences.setValue(RECENT_KEY, [str(path) for path in self._recent_projects])
        self._refresh_recent()

    def _remember_recent(self, path: Path) -> None:
        self._set_recent((path.absolute(), *self._recent_projects))

    def _refresh_recent(self) -> None:
        self.recent_menu.clear()
        self.recent_list.clear()
        for path in self._recent_projects:
            label = f"{path.name} — {path.parent}"
            item = QListWidgetItem(label)
            item.setToolTip(str(path))
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            self.recent_list.addItem(item)
            action = self.recent_menu.addAction(label.replace("&", "&&"))
            action.setToolTip(str(path))
            action.triggered.connect(
                lambda _checked=False, path=path: self._open_from_desktop(path)
            )
        if self._recent_projects:
            self.recent_menu.addSeparator()
            self.recent_menu.addAction(
                "Remove Unavailable Projects", self._remove_unavailable_recents
            )
            self.recent_menu.addAction("Clear Recent Projects", lambda: self._set_recent(()))
        else:
            self.recent_menu.addAction("No recent projects").setEnabled(False)
        self._refresh_project_start()

    @Slot(QListWidgetItem)
    def _open_recent_item(self, item: QListWidgetItem) -> None:
        self._open_from_desktop(Path(item.data(Qt.ItemDataRole.UserRole)))

    @Slot()
    def _remove_unavailable_recents(self) -> None:
        if self._refuse_while_running() or not self._recent_projects:
            return
        self._launch_job(RecentCheckJob(self._recent_projects, self), "Checking recent projects…")

    def _finish_recent_check(self, job: RecentCheckJob) -> None:
        if job.cancellation_requested or self._close_after_job:
            self._report_operation("Recent project check cancelled.")
            return
        if job.result is None:
            self._report_operation(
                "Could not check the recent projects.", detail=job.error or "Unknown error."
            )
            return
        unavailable = set(job.result)
        available = tuple(path for path in self._recent_projects if path not in unavailable)
        removed = len(self._recent_projects) - len(available)
        self._set_recent(available)
        self._report_operation(f"Removed {removed} unavailable recent project(s).")

    def _save(self) -> bool:
        if self.project_path is None:
            return self._save_as()
        return self._write(self.project_path, replace_existing=True)

    def _save_as(self) -> bool:
        name, _ = QFileDialog.getSaveFileName(
            self,
            "Save Project As",
            str(self.project_path or ""),
            _PROJECT_FILTER,
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not name:
            return False
        path = Path(name)
        if not path.suffix:
            path = path.with_suffix(".astromosaic")
        existing = path.exists() or path.is_symlink()
        if (
            existing
            and QMessageBox.question(
                self,
                "Replace project?",
                f"Replace {path.name}?",
                _Button.Yes | _Button.No,
                _Button.No,
            )
            != _Button.Yes
        ):
            return False
        return self._write(path, replace_existing=existing)

    def _write(self, path: Path, *, replace_existing: bool) -> bool:
        try:
            self._save_project(path, replace_existing=replace_existing)
        except (OSError, ValueError, OverflowError) as error:
            self._error("Save failed", error)
            return False
        return True

    def _save_project(self, path: Path, *, replace_existing: bool) -> None:
        save_project(path, self.project, replace_existing=replace_existing)
        # A saved manifest is migrated: its load notes no longer apply (they do not take
        # part in equality, so the saved state still matches the current project).
        saved = self.project
        self.project_path = path
        self._saved = replace(saved, load_notes=()) if saved.load_notes else saved
        self._remember_recent(path)
        self._refresh(self.panels.currentIndex().row())
        self._report_operation(f"Saved {path.name}.")

    def _add(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, "Add Panels", "", PANEL_FILES)
        if not names:
            return
        try:
            self._add_paths(tuple(map(Path, names)))
        except (OSError, ValueError) as error:
            self._error("Add failed", error)

    def _add_paths(self, paths: tuple[Path, ...]) -> None:
        """Add panels; camera RAW files are checked in the background first."""
        if self._refuse_while_running():
            return
        if any(path.suffix.casefold() in RAW_SUFFIXES for path in paths):
            self._launch_job(PanelIntakeJob(paths, self), "Checking panel files…")
            return
        self._add_sources(tuple(FileReference.capture(path) for path in paths))

    def _add_sources(self, sources: tuple[FileReference, ...]) -> None:
        known = {panel.source.path for panel in self.project.panels}
        additions = []
        for source in sources:
            if source.path not in known:
                additions.append(ProjectPanel(source))
                known.add(source.path)
        start = len(self.project.panels)
        added = self._commit_project(
            replace(self.project, panels=self.project.panels + tuple(additions)), "Add Panels"
        )
        if added:
            # The foreground check started below reads the pictures of the new panels.
            self._thumbnails_tried.update(
                (panel.source.path, panel.source.fingerprint) for panel in additions
            )
        self._refresh(start)
        if added:
            self._auto_solve_paths = {panel.source.path for panel in additions}
            self._skipped_solves.difference_update(self._auto_solve_paths)
            self._solve_info_offered = False
            count = len(sources) - len(additions)
            skipped = f" Skipped {count} duplicate panel(s)." if count else ""
            self._report_operation(f"Added {len(additions)} panel(s).{skipped}")
            indices = tuple(range(start, len(self.project.panels)))
            self._launch_job(
                ForegroundJob(self.project, indices, self, after_add=True), "Checking foreground…"
            )
        else:
            self._report_operation("Panels already added.")

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if not event.mimeData().hasUrls() or not event.possibleActions() & Qt.DropAction.CopyAction:
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        if not urls or not event.possibleActions() & Qt.DropAction.CopyAction:
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        if self._is_running() or self._close_after_job or self._preview_state.crop is not None:
            self._report_operation("Finish or cancel the current operation before dropping files.")
            return
        if any(not url.isLocalFile() for url in urls):
            self._report_operation("Drop local project or panel files.")
            return
        paths = tuple(Path(url.toLocalFile()) for url in urls)
        suffixes = {path.suffix.casefold() for path in paths}
        if suffixes == {".astromosaic"} and len(paths) == 1:
            self._open_from_desktop(paths[0])
        elif ".astromosaic" in suffixes:
            self._report_operation("Drop one project by itself or a group of panel files.")
        elif suffixes <= _PANEL_SUFFIXES:
            self._launch_job(PanelIntakeJob(paths, self), "Checking dropped panel files…")
        else:
            self._report_operation(
                "Drop an AstroMosaic project or FITS, TIFF, XISF or camera RAW panels."
            )

    def _relink(self) -> None:
        index = self.panels.currentIndex().row()
        panel = self.project.panels[index]
        name, _ = QFileDialog.getOpenFileName(
            self, "Relink Panel", panel.source.path.name, PANEL_FILES
        )
        if name:
            try:
                self._relink_panel(index, Path(name))
            except (OSError, ValueError) as error:
                self._error("Relink failed", error)

    def _relink_panel(self, index: int, path: Path) -> None:
        """Replace a panel's source; a camera RAW file is checked in the background first."""
        if self._refuse_while_running():
            return
        project = self.project.relink_panel(index, path)
        if path.suffix.casefold() in RAW_SUFFIXES:
            self._launch_job(PanelRelinkJob(index, path, self), "Checking panel file…")
            return
        self._commit_relink(project, index, path)

    def _commit_relink(self, project: MosaicProject, index: int, path: Path) -> None:
        if not self._commit_project(project, "Relink Panel"):
            self._invalidate_panel_inspection()
        self._refresh(index)
        self._report_operation(f"Relinked {path.name}.")

    def _finish_relink(self, job: PanelRelinkJob) -> None:
        if job.cancellation_requested:
            self._report_operation("Relink cancelled.")
            return
        path = job.paths[0]
        try:
            if job.result is None:
                raise ValueError(job.error or "Unknown error.")
            project = self.project.relink_panel(job.index, path)
        except (OSError, ValueError) as error:
            self._report_operation("Relink failed.", detail=str(error))
            return
        self._commit_relink(project, job.index, path)

    def _refuse_while_running(self) -> bool:
        """A job can start while a file dialog is open; a second one would replace it."""
        if self._is_running():
            self._report_operation("Finish or cancel the current operation first.")
            return True
        return False

    def _session_panel(self, number: int) -> int:
        if not 1 <= number <= len(self.project.panels):
            raise ValueError("The panel number is outside the active project.")
        return number - 1

    def _session_command(self, arguments: Namespace, directory: Path) -> str | None:
        action = arguments.action
        dirty = self.project != self._saved
        if action in {"new", "open", "close"} and dirty and not arguments.discard:
            raise ValueError(
                "The active project has unsaved changes. Run session save or pass --discard."
            )
        match action:
            case "status":
                return json.dumps(
                    {
                        "schema_version": 1,
                        "project": str(self.project_path) if self.project_path else None,
                        "dirty": dirty,
                        "panels": len(self.project.panels),
                    },
                    sort_keys=True,
                )
            case "new":
                self._new_project()
            case "open":
                self._open_project(directory / arguments.path)
            case "close":
                if dirty:
                    self._set_project(MosaicProject(), None)
                QTimer.singleShot(0, self.close)
            case "save":
                if arguments.path is None:
                    if self.project_path is None:
                        raise ValueError("Supply a project filename for the first save.")
                    self._save_project(self.project_path, replace_existing=True)
                else:
                    path = directory / arguments.path
                    if not path.suffix:
                        path = path.with_suffix(".astromosaic")
                    self._save_project(path, replace_existing=arguments.replace)
            case "add":
                self._add_paths(tuple(directory / path for path in arguments.paths))
            case "relink":
                self._relink_panel(self._session_panel(arguments.panel), directory / arguments.path)
            case "use-preview-grid":
                self._adopt_preview_grid()
            case "export-photo":
                self._export_photo_to(directory / arguments.output)
            case "preview" | "export":
                if not self.project.panels:
                    raise ValueError("Add panels to the active project first.")
                if action == "preview":
                    if not self._references_ready(self._layer(), self._sky_band()):
                        raise ValueError(
                            "Check the panel Link and WCS columns before building a preview."
                        )
                    if arguments.grid is not None:
                        if self._layer() != "sky":
                            raise ValueError("Select the sky layer to set the sky preview grid.")
                        self._set_auto_frame(arguments.grid == "auto")
                    self._preview()
                else:
                    layer: Layer = arguments.layer or self._layer()
                    band = arguments.band if arguments.band is not None else self._sky_band()
                    if arguments.band is not None and layer != "sky":
                        raise ValueError("Select a band only for the sky layer.")
                    if not self._references_ready(layer, band if layer == "sky" else None):
                        raise ValueError("Check the panel Link and WCS columns before exporting.")
                    self._export_to(
                        directory / arguments.output, layer, band if layer == "sky" else None
                    )
            case "solve":
                sky = self.project.sky_indices()
                if not sky:
                    raise ValueError("The active project has no sky panels.")
                index = (
                    self._session_panel(arguments.panel) if arguments.panel is not None else None
                )
                if index is not None and index not in sky:
                    raise ValueError("The selected panel is excluded from the sky layer.")
                self._start_plate_solve(index)
        return None

    def _remove(self) -> None:
        index = self.panels.currentIndex().row()
        panels = self.project.panels
        removed = panels[index].source.path
        kept = [other for other in range(len(panels)) if other != index]
        self._invalidate_enhancement_status()
        if self._commit_project(
            replace(
                self.project,
                panels=panels[:index] + panels[index + 1 :],
                control_pairs=reindexed(self.project.control_pairs, kept),
                straighten_lines=reindexed_lines(self.project.straighten_lines, kept),
            ),
            "Remove Panel",
        ):
            self._skipped_solves.discard(removed)
            self._auto_solve_paths.discard(removed)
        self._refresh(index)
        self._report_operation(f"Removed {removed.name}.")

    def _panel_settings(self) -> None:
        index = self.panels.currentIndex().row()
        panels = self.project.panels
        dialog = PanelSettings(panels[index], self)
        info = self._panel_inspection(index)
        dialog.show_embedded_optics(
            info.embedded_optics if info is not None else PanelOptics(),
            info.camera_model if info is not None else None,
            catalog_pitch=info.catalog_pixel_size if info is not None else False,
        )
        if info is not None:
            dialog.band_override.setPlaceholderText(info.filter_name or "")
            dialog.photo_source_info.setText(info.photo_color_hint or "Source unavailable")
        self._panel_dialog = (index, dialog)
        try:
            while dialog.exec():
                try:
                    panel = dialog.settings()
                except (OSError, ValueError) as error:
                    self._error("Invalid panel settings", error)
                    continue
                self._update_panel(index, panel)
                break
        finally:
            self._panel_dialog = None
            dialog.deleteLater()

    def _update_panel(
        self,
        index: int,
        panel: ProjectPanel,
        *,
        summary: str | None = None,
        label: str = "Change Panel Settings",
    ) -> None:
        panels = self.project.panels
        previous = panels[index]
        if not self._commit_project(
            replace(self.project, panels=panels[:index] + (panel,) + panels[index + 1 :]), label
        ):
            return
        # Table edits only change how the project uses the inspected source.
        if self._inspected_panels is panels and panel == replace(
            previous,
            optics=panel.optics,
            include_sky=panel.include_sky,
            halpha=panel.halpha,
            weight=panel.weight,
            band_override=panel.band_override,
            photo_profile=panel.photo_profile,
            photo_ev=panel.photo_ev,
        ):
            self._inspected_panels = self.project.panels
            if self._solved_panels is panels:
                self._solved_panels = self.project.panels
        self._refresh(index)
        self._report_operation(summary or f"Updated settings for {panel.source.path.name}.")

    @Slot(str)
    def _invalid_panel_edit(self, detail: str) -> None:
        self._report_operation("Invalid panel edit.", detail=detail)

    def _set_role(self, role: PanelRole | None) -> None:
        """Give the current panel a role, or let detection choose it when ``role`` is None."""
        index = self.panels.currentIndex().row()
        if index < 0 or (self.job is not None and not isinstance(self.job, PreviewJob)):
            return
        panel = self.project.panels[index]
        updated = panel.with_automatic_role() if role is None else panel.with_role(role)
        if updated == panel:
            return
        name = "detected automatically" if role is None else ROLE_LABELS[role]
        self._update_panel(
            index,
            updated,
            summary=f"{panel.source.path.name} is now {name}.",
            label="Set Panel Role",
        )
        if self.project.workflow == "sky-ground":
            self._launch_auto_masks((index,))

    def _set_automatic_role(self) -> None:
        self._set_role(None)

    def _mode_changed(self, position: int) -> None:
        workflow = _WORKFLOWS[position]
        if workflow == self.project.workflow:
            return
        busy = self.job is not None and not isinstance(self.job, PreviewJob)
        if busy or not self._commit_project(
            replace(self.project, workflow=workflow), "Change Mode"
        ):
            self._refresh_mode()
            return
        self._refresh(self.panels.currentIndex().row())
        message = f"Working mode: {self.mode_box.currentText()}."
        manual = sum(p.role == "sky" and p.role_manual for p in self.project.panels)
        if workflow == "sky-ground" and manual:
            message += (
                f" {manual} panel(s) are set to Sky by hand and keep no mask;"
                " choose Role → Automatic to detect their ground."
            )
        self._report_operation(message)
        if workflow == "sky-ground":
            self._launch_auto_masks()

    def _dismiss_mode_banner(self) -> None:
        self._mode_banner_dismissed = True
        self.mode_banner.hide()

    def _refresh_mode(self) -> None:
        with QSignalBlocker(self.mode_box):
            self.mode_box.setCurrentIndex(_WORKFLOWS.index(self.project.workflow))
        layers = self._available_layers()
        current_items = tuple(self.layer_box.itemData(i) for i in range(self.layer_box.count()))
        selected = self._layer()
        ground_solution = self.project.current_ground_solution()
        prefer_composition = (
            not self._layer_chosen
            and self.project.workflow == "sky-ground"
            and ground_solution is not None
            and any(panel.status == "placed" for panel in ground_solution.panels)
        )
        target = (
            "composition" if prefer_composition else (selected if selected in layers else "sky")
        )
        if current_items != layers or self.layer_box.currentData() != target:
            with QSignalBlocker(self.layer_box):
                if current_items != layers:
                    self.layer_box.clear()
                    for item in layers:
                        self.layer_box.addItem(_LAYER_LABELS[item], item)
                self.layer_box.setCurrentIndex(layers.index(target))
        ground = sum(panel.role != "sky" for panel in self.project.panels)
        offer = self.project.workflow == "simple" and ground > 0 and not self._mode_banner_dismissed
        if offer:
            plural = "" if ground == 1 else "s"
            self.mode_banner_text.setText(
                f"Ground found in {ground} panel{plural}. Use Sky + Ground mode?"
            )
        self.mode_banner.setVisible(offer)

    def _keep_mask_displays(
        self, project: MosaicProject, displays: dict[int, NDArray[np.uint8]]
    ) -> None:
        for index, display in displays.items():
            source = project.panels[index].source
            self._mask_displays[(source.path, source.fingerprint)] = display

    def _mask_preview(self, panel: ProjectPanel) -> tuple[bytes, int, int] | None:
        source = panel.source
        display = self._mask_displays.get((source.path, source.fingerprint))
        if display is None:
            return None
        mask = panel.source_mask
        role = panel.role
        if role == "ground":
            labels: NDArray[np.uint8] | None = np.full(display.shape, FOREGROUND, np.uint8)
        elif mask is not None:
            labels = mask.grid()
        else:
            # A Sky panel joins the sky whole; a Sky + Ground panel without a mask stays plain.
            labels = np.full(display.shape, SKY, np.uint8) if role == "sky" else None
        digest = "none" if labels is None else sha256(labels.tobytes()).hexdigest()
        key = (source.path, source.fingerprint, digest)
        preview = self._mask_previews.get(key)
        if preview is None:
            if len(self._mask_previews) > 512:
                self._mask_previews.clear()
            rgba = mask_preview(display, labels)
            preview = self._mask_previews[key] = (rgba.tobytes(), rgba.shape[1], rgba.shape[0])
        return preview

    def _panel_double_clicked(self, index: QModelIndex) -> None:
        if index.isValid() and COLUMNS[index.column()] == "Mask":
            self._edit_mask()

    def _auto_mask_indices(self, indices: tuple[int, ...] | None = None) -> tuple[int, ...]:
        panels = self.project.panels
        return tuple(
            index
            for index in (range(len(panels)) if indices is None else indices)
            if needs_estimate(panels[index]) or may_hide_ground(panels[index])
        )

    def _launch_auto_masks(self, indices: tuple[int, ...] | None = None) -> None:
        selected = self._auto_mask_indices(indices)
        if not selected:
            return
        if self._is_running():
            # A running job (often a live preview) finishes first; the estimate follows it.
            pending = self._pending_auto_masks or ()
            self._pending_auto_masks = tuple(sorted({*pending, *selected}))
            return
        self._pending_auto_masks = None
        self._launch_job(AutoMaskJob(self.project, selected, self), "Estimating sky masks…")

    def _renew_auto_masks(self) -> None:
        if self._is_running() or self.project.workflow != "sky-ground":
            return
        indices = self._auto_mask_indices()
        if not indices:
            return
        self._launch_job(
            AutoMaskJob(self.project, indices, self, renew=True),
            "Renewing automatic sky masks…",
        )

    def _run_pending_auto_masks(self) -> None:
        pending, self._pending_auto_masks = self._pending_auto_masks, None
        if pending is not None and self.project.workflow == "sky-ground":
            count = len(self.project.panels)
            self._launch_auto_masks(tuple(index for index in pending if index < count))

    def _finish_auto_masks(self, job: AutoMaskJob) -> None:
        self._keep_mask_displays(job.project, job.displays)
        if job.result is None or job.cancellation_requested:
            self._mask_job_status(job)
            return
        label = "Renew Automatic Masks" if job.renew else "Auto Sky Masks"
        self._commit_project(job.result, label)
        self._refresh(self.panels.currentIndex().row())
        self.progress.setValue(100)
        message = self._auto_mask_summary(job, job.result)
        if job.problems:
            self._report_operation(message, detail=job.problems[0])
        else:
            self._report_operation(message)
        self._advance_workflow()

    @staticmethod
    def _auto_mask_summary(job: AutoMaskJob, result: MosaicProject) -> str:
        done = len(job.indices) - len(job.failed)
        parts = [f"Sky masks failed for {len(job.failed)} panel(s)."] if job.failed else []
        if not job.renew:
            if done:
                parts.append(f"Estimated sky masks for {done} panel(s).")
            return " ".join(parts)
        changed = sum(
            before.source_mask != after.source_mask
            for before, after in zip(job.project.panels, result.panels, strict=True)
        )
        if changed:
            parts.append(
                f"Renewed the automatic masks of {done} panel(s); {changed} changed."
                " Run Align to place the ground again."
            )
        elif done:
            parts.append(f"Renewed the automatic masks of {done} panel(s); none changed.")
        kept = len(result.panels) - len(job.indices)
        if kept:
            parts.append(
                f"{kept} panel(s) with an edited or attached mask or set to Sky by hand were kept."
            )
        return " ".join(parts)

    def _check_foreground(self) -> None:
        index = self.panels.currentIndex().row()
        if index >= 0 and not self._is_running():
            self._launch_job(ForegroundJob(self.project, (index,), self), "Checking foreground…")

    def _edit_mask(self) -> None:
        self._open_mask_editor(propose=False)

    def _propose_mask(self) -> None:
        self._open_mask_editor(propose=True)

    def _open_mask_editor(self, *, propose: bool) -> None:
        index = self.panels.currentIndex().row()
        if index >= 0 and not self._is_running():
            name = self.project.panels[index].source.path.name
            self._launch_job(
                MaskEditorJob(self.project, index, propose, self), f"Preparing sky mask for {name}…"
            )

    def _edit_control_points(self) -> None:
        index = self.panels.currentIndex().row()
        if index < 0 or self._is_running() or len(self.project.panels) < 2:
            return
        other = index + 1 if index + 1 < len(self.project.panels) else index - 1
        self._open_control_points_pair(index, other, "sky")

    def _open_control_points_pair(self, first: int, other: int, layer: ControlLayer) -> None:
        if self._is_running() or first == other:
            return
        self._launch_job(
            ControlPointJob(self.project, first, other, layer, self),
            f"Preparing control points for panels {first + 1} and {other + 1}…",
        )

    def _finish_control_points(self, job: ControlPointJob) -> None:
        if job.result is None or job.cancellation_requested or self._close_after_job:
            self._mask_job_status(job)
            return
        self.progress.setValue(100)
        layer = cast(ControlLayer, job.layer)
        first = job.left
        other = job.right
        names = (
            self.project.panels[first].source.path.name,
            self.project.panels[other].source.path.name,
        )
        all_names = [panel.source.path.name for panel in self.project.panels]
        current = pair_points(self.project.control_pairs, layer, first, other)
        initial_points: tuple[ControlPoint, ...] = tuple(
            (float(row[0]), float(row[1]), float(row[2]), float(row[3])) for row in current
        )
        self._close_inline_editors(return_to_panels=False)
        view = ControlPointsView(
            names,
            layer,
            (job.result.left, job.result.right),
            initial_points,
            all_names=all_names,
            first_index=first,
            second_index=other,
            ground_available=self.project.workflow == "sky-ground",
            parent=self._points_studio_page,
        )
        revision = self._revision
        view.applied.connect(
            lambda: self._commit_inline_control_points(first, other, layer, revision)
        )
        view.cancelled.connect(
            lambda: self._close_inline_editor("Control point editing cancelled.")
        )
        view.pair_change_requested.connect(
            lambda new_other, new_layer: self._switch_control_points_pair(
                first,
                other,
                layer,
                revision,
                initial_points,
                new_other,
                cast(ControlLayer, new_layer),
            )
        )
        self.active_control_points = view
        self._points_studio_layout.addWidget(view)
        self.navigation.setEnabled(False)
        self.pages.setCurrentIndex(_POINTS_STUDIO)
        self._refresh_history_actions()
        self.status.setText(
            f"Editing {layer} control points for panels {first + 1} and {other + 1}."
        )

    def _switch_control_points_pair(
        self,
        first: int,
        other: int,
        layer: ControlLayer,
        revision: int,
        initial_points: tuple[ControlPoint, ...],
        new_other: int,
        new_layer: ControlLayer,
    ) -> None:
        view = self.active_control_points
        if view is None:
            return
        if self._is_running():
            view.reset_pair_selectors()
            return
        if view.points != initial_points:
            response = QMessageBox.question(
                self,
                "Unsaved control points",
                "Apply changes to the current control point pair before switching?",
                _Button.Apply | _Button.Discard | _Button.Cancel,
                _Button.Apply,
            )
            if response == _Button.Cancel:
                view.reset_pair_selectors()
                return
            if response == _Button.Apply:
                if not self._commit_inline_control_points(first, other, layer, revision):
                    return
        self._open_control_points_pair(first, new_other, new_layer)

    def _commit_inline_control_points(
        self, left: int, right: int, layer: ControlLayer, revision: int
    ) -> bool:
        view = self.active_control_points
        if view is None:
            return False
        points = view.points
        self._close_inline_editors(return_to_panels=True)
        if revision != self._revision:
            self._report_operation("Control point editing cancelled.")
            return False
        try:
            pairs = (
                with_pair(
                    self.project.control_pairs,
                    make_pair(layer, left, right, points),
                )
                if points
                else without_pairs(self.project.control_pairs, layer=layer, panels=(left, right))
            )
        except ValueError as error:
            self._error("Could not save control points", error)
            return False
        if self._commit_project(replace(self.project, control_pairs=pairs), "Edit Control Points"):
            self._refresh(self.panels.currentIndex().row())
            self._report_operation(
                f"Saved {len(points)} control point pair(s) for panels {left + 1} and "
                f"{right + 1}. Run Align to use them."
            )
            return True
        return False

    def _close_inline_editors(self, *, return_to_panels: bool) -> None:
        for attr in ("active_mask_editor", "active_control_points"):
            widget = getattr(self, attr)
            if widget is not None:
                setattr(self, attr, None)
                widget.setParent(None)
                widget.deleteLater()
        self._mask_editor_context = None
        self.navigation.setEnabled(True)
        if return_to_panels:
            self.navigation.setCurrentRow(_PANELS)
            self.pages.setCurrentIndex(_PANELS)
        self._refresh_history_actions()

    def _close_inline_editor(self, message: str) -> None:
        self._close_inline_editors(return_to_panels=True)
        self._report_operation(message)

    def _edit_lens_groups(self) -> None:
        if self._is_running() or not self.project.panels:
            return
        names = [panel.source.path.name for panel in self.project.panels]
        dialog = LensGroupsDialog(names, [p.lens_group for p in self.project.panels], self)
        try:
            if not dialog.exec():
                return
            groups = dialog.groups()
        finally:
            dialog.deleteLater()
        try:
            panels = tuple(
                replace(panel, lens_group=group)
                for panel, group in zip(self.project.panels, groups, strict=True)
            )
        except ValueError as error:
            self._error("Invalid lens group", error)
            return
        if self._commit_project(replace(self.project, panels=panels), "Edit Lens Groups"):
            self._refresh(self.panels.currentIndex().row())
            self._report_operation("Lens groups saved. Run Align to use them.")

    def _settings(self) -> None:
        selected_band = self._sky_band()
        inputs = set()
        for index in self.project.color_indices():
            inspection = self._panel_inspection(index)
            if inspection is None or inspection.descriptor is None:
                continue
            band = self.project.panels[index].sky_band(
                inspection.filter_name, self.project.filter_name
            )
            if selected_band is None or band == selected_band:
                descriptor = inspection.descriptor
                unit = (
                    "sRGB"
                    if descriptor.icc_encoding == "srgb"
                    else descriptor.unit or "no brightness unit"
                )
                inputs.add(f"{band} · {unit}")
        overview = self._preview_state.current(self._preview_selection())
        dialog = ProjectSettings(
            self.project,
            self,
            # A composition preview reports its grid for viewer drags, not for editing.
            preview_grid=(
                overview.fitted_grid if overview is not None and self._layer() == "sky" else None
            ),
            suggested_rotation=overview.suggested_rotation if overview is not None else None,
            level=(
                overview.level if overview is not None and self._layer() == "sky" else None
            ),
            input_metadata=", ".join(sorted(inputs)),
            projection_keeps_grid=self._projection_keeps_grid_preference(),
        )
        try:
            while dialog.exec():
                try:
                    settings = dialog.settings()
                except (OSError, ValueError, OverflowError) as error:
                    self._error("Invalid mosaic settings", error)
                    continue
                keeps_grid = dialog.projection_keeps_grid.isChecked()
                self._preferences.setValue(_PROJECTION_KEEPS_GRID_SETTING, keeps_grid)
                self.preview_settings.set_projection_keeps_grid(keeps_grid)
                self._commit_project(settings, "Change Mosaic Settings")
                self._refresh(self.panels.currentIndex().row())
                self._report_operation("Mosaic settings applied.")
                break
        finally:
            dialog.deleteLater()

    def _projection_keeps_grid_preference(self) -> bool:
        return bool(self._preferences.value(_PROJECTION_KEEPS_GRID_SETTING, True, type=bool))

    @Slot(bool)
    def _toggle_preview_settings_panel(self, visible: bool) -> None:
        self._preferences.setValue(_PREVIEW_SETTINGS_PANEL_SETTING, visible)
        self._sync_preview_settings_visibility()

    def _sync_preview_settings_visibility(self) -> None:
        visible = (
            self.preview_settings_action.isChecked() and not self.focus_mode_action.isChecked()
        )
        self.preview_settings.setVisible(visible)
        self.viewport.set_display_bar_visible(not visible)

    def _can_start_settings_preview(self, had_preview: bool) -> bool:
        if self._close_after_job or not self.project.panels or self._preview_state.crop is not None:
            return False
        if had_preview:
            return True
        alignment = self.project.current_alignment()
        if alignment is not None and any(panel.status != "unplaced" for panel in alignment.panels):
            return True
        return self._inspected_panels is self.project.panels and self._references_ready(
            self._layer(), self._sky_band()
        )

    @Slot(object)
    def _preview_settings_changed(self, project: MosaicProject) -> None:
        if (
            self._close_after_job
            or self._preview_state.crop is not None
            or (self._is_running() and not isinstance(self.job, PreviewJob))
        ):
            self.preview_settings.set_project(self.project)
            self.viewport.set_photo_color(self.project.photo_color)
            self._show_halpha(
                self.project.halpha, self.preview_settings.halpha_only.isChecked()
            )
            return
        previous = self.project
        if self._viewer_shows_change(project):
            color = project.photo_color != previous.photo_color
            self._history.commit(project, "Change Photo Color" if color else "Change H-alpha")
            self._refresh(self.panels.currentIndex().row())
            return
        if (
            project.render != previous.render
            or project.auto_frame_preview != previous.auto_frame_preview
        ):
            before, after = previous.render, project.render
            same_plane = (before.projection, before.panini_distance) == (
                after.projection, after.panini_distance
            )
            fitted = same_plane and project.auto_frame_preview == previous.auto_frame_preview
            label = "Fit Grid Size" if fitted else "Change Projection"
        elif project.photo_settings != previous.photo_settings:
            label = "Change Light Settings"
        elif project.halpha != previous.halpha:
            label = "Change H-alpha"
        elif project.ground_offset != previous.ground_offset:
            label = "Adjust ground layer"
        else:
            return
        had_preview = (
            self._preview_state.current(self._preview_selection()) is not None
            or self.viewport.frame is not None
        )
        if not self._commit_project(project, label):
            self.preview_settings.set_project(self.project)
            return
        if project.render != previous.render:
            refit = self._refit_offers.changed(previous, project)
            if refit is not None:  # else an undo can show the last offer again
                self.preview_settings.set_refit(refit)
        self._refresh(self.panels.currentIndex().row())
        self._preview_timer.stop()
        self._live_pending = False
        if self._can_start_settings_preview(had_preview):
            self.preview_settings.set_pending_update(True)
            self._settings_preview_timer.start()
            self._show_held_title()

    @Slot()
    def _trigger_settings_preview(self) -> None:
        self.preview_settings.set_pending_update(False)
        if self._close_after_job or self._preview_state.crop is not None or not self.project.panels:
            return
        if isinstance(self.job, PreviewJob) and not self.command_panel.is_running:
            self._pending_preview = True
            self._cancel()
            return
        if self._is_running():
            return
        self._start_preview()

    def _gpu_acceleration_preference(self) -> bool:
        return bool(self._preferences.value(_GPU_ACCELERATION_SETTING, True, type=bool))

    def _gpu_export_preference(self) -> bool:
        """Off until chosen: its pixels differ slightly from those of the CPU."""
        return bool(self._preferences.value(_GPU_EXPORT_SETTING, False, type=bool))

    def _split_export_preference(self) -> bool:
        return bool(self._preferences.value(_SPLIT_EXPORT_SETTING, False, type=bool))

    def _set_split_export(self, enabled: bool) -> None:
        self._preferences.setValue(_SPLIT_EXPORT_SETTING, enabled)

    def _vram_percent_preference(self) -> int:
        low, high = (round(share * 100) for share in VRAM_SHARE_RANGE)
        default = round(DEFAULT_VRAM_SHARE * 100)
        percent = cast(int, self._preferences.value(_VRAM_SHARE_SETTING, default, type=int))
        return min(max(percent, low), high)

    def _gpu_settings(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("GPU Acceleration")
        dialog.setMinimumWidth(370)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        enabled = QCheckBox("Enable GPU acceleration for previews")
        enabled.setChecked(self._gpu_acceleration_preference())
        enabled.setEnabled(self._allow_gpu_preview)
        layout.addWidget(enabled)
        exports = QCheckBox("Also draw large Sky + Ground photo exports on the GPU")
        exports.setObjectName("gpuExport")
        exports.setChecked(self._gpu_export_preference())
        exports.setEnabled(self._allow_gpu_preview)
        exports.setToolTip(
            "For exports from 50 megapixels. Color and brightness match a CPU export on average; "
            "the noise differs slightly from pixel to pixel, and single pixels at the edge "
            "between sky and ground can differ strongly. The CPU takes over when the GPU fails "
            "or its picture does not match."
        )
        layout.addWidget(exports)
        help_text = QLabel(
            "AstroMosaic uses the CPU automatically when GPU acceleration is unavailable."
            if self._allow_gpu_preview
            else "CPU preview is forced for this session by --cpu-preview."
        )
        help_text.setProperty("muted", True)
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        memory_row = QHBoxLayout()
        memory_row.addWidget(QLabel("Video memory for preview textures"))
        memory = QSpinBox()
        memory.setRange(*(round(share * 100) for share in VRAM_SHARE_RANGE))
        memory.setSuffix(" %")
        memory.setValue(self._vram_percent_preference())
        memory.setToolTip(
            "Share of the graphics card's dedicated memory the preview may fill with image "
            "pages. Past it, the least recently shown pages are released and the view draws "
            "from coarser levels. Used when the driver reports its memory, else 1 GiB."
        )
        memory_row.addWidget(memory)
        layout.addLayout(memory_row)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_button is not None:
            ok_button.setProperty("primary", True)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            if accepted and memory.value() != self._vram_percent_preference():
                self._preferences.setValue(_VRAM_SHARE_SETTING, memory.value())
                self.viewport.set_vram_share(memory.value() / 100)
            if accepted and self._allow_gpu_preview:
                if exports.isChecked() != self._gpu_export_preference():
                    self._preferences.setValue(_GPU_EXPORT_SETTING, exports.isChecked())
                requested = enabled.isChecked()
                if requested != self._use_gpu_preview:
                    self._preferences.setValue(_GPU_ACCELERATION_SETTING, requested)
                    self._use_gpu_preview = requested
                    if self._detail_job is not None:
                        self._detail_job.cancel()
                    self.viewport.set_gpu_enabled(requested)
        finally:
            dialog.deleteLater()

    def _plate_solve_settings(self) -> None:
        dialog = PlateSolveSettings(self)
        dialog.operation_summary.connect(self.command_panel.append_summary)
        try:
            if dialog.exec():
                self._report_operation("Saved local plate solve settings.")
        finally:
            dialog.deleteLater()

    def _rc_astro_settings(self) -> None:
        dialog = RcAstroSettings(self)
        dialog.operation_summary.connect(self.command_panel.append_summary)
        try:
            if dialog.exec():
                self._report_operation("Saved RC Astro settings.")
                self._set_running()
        finally:
            dialog.deleteLater()
        self._sync_enhance_tab()

    def _selected_panel_rows(self) -> tuple[int, ...]:
        model = self.panels.selectionModel()
        rows = sorted(
            {
                index.row()
                for index in model.selectedRows()
                if 0 <= index.row() < len(self.project.panels)
                and not self.panels.isRowHidden(index.row())
            }
        )
        if not rows:
            current = self.panels.currentIndex()
            if (
                current.isValid()
                and 0 <= current.row() < len(self.project.panels)
                and not self.panels.isRowHidden(current.row())
            ):
                rows = [current.row()]
        return tuple(rows)

    def _restore_panel_selection(
        self, rows: tuple[int, ...], current: int | None = None
    ) -> None:
        valid = [
            row
            for row in rows
            if 0 <= row < len(self.panels.properties.rows) and not self.panels.isRowHidden(row)
        ]
        if not valid:
            return
        active = current if current in valid else valid[0]
        model = self.panels.selectionModel()
        with QSignalBlocker(model):
            model.clearSelection()
            flags = (
                QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
            )
            for row in valid:
                model.select(self.panels.model().index(row, 0), flags)
            model.setCurrentIndex(
                self.panels.model().index(active, 0),
                QItemSelectionModel.SelectionFlag.NoUpdate,
            )
        self._selection_changed()
        self._sync_enhance_tab()

    def _sync_enhance_tab(self) -> None:
        if not hasattr(self, "enhance_tab"):
            return
        prefs = load_rc_astro_preferences()
        can_run = locate_rc_astro(prefs) is not None
        run_hint = (
            ""
            if can_run
            else "Install the RC Astro CLI, then use Settings > RC Astro… to check it."
        )
        can_open_settings = not self._is_running()
        can_edit = bool(self.project.panels) and can_open_settings
        self.enhance_tab.set_state(
            self.project,
            self._selected_panel_rows(),
            self._enhancement_states,
            can_edit=can_edit,
            can_run=can_run,
            run_hint=run_hint,
            can_open_settings=can_open_settings,
            details=self._enhancement_details,
        )

    @Slot(bool, object)
    def _enhance_settings_edited(self, enabled: bool, settings: EnhancementSettings) -> None:
        if self._is_running() or not self.project.panels:
            return
        saved_rows = self._selected_panel_rows()
        current_row = self.panels.currentIndex().row()
        updated = replace(
            self.project,
            enhancement=ProjectEnhancement(
                enabled=enabled,
                settings=settings,
                tools=self.project.enhancement.tools,
            ),
        )
        if updated != self.project and self._commit_project(updated, "Change RC Astro enhancement"):
            self._refresh(saved_rows[0] if saved_rows else -1)
            self._restore_panel_selection(saved_rows, current=current_row)

    @Slot(object, bool)
    def _enhance_panels_toggled(self, rows: tuple[int, ...], flag: bool) -> None:
        if self._is_running() or not self.project.panels:
            return
        valid = {row for row in rows if 0 <= row < len(self.project.panels)}
        if not valid:
            return
        saved_rows = self._selected_panel_rows()
        current_row = self.panels.currentIndex().row()
        panels = tuple(
            replace(panel, enhance=flag) if index in valid else panel
            for index, panel in enumerate(self.project.panels)
        )
        updated = replace(self.project, panels=panels)
        label = "Enhance selected panels" if flag else "Stop enhancing selected panels"
        if updated != self.project and self._commit_project(updated, label):
            self._refresh(saved_rows[0] if saved_rows else -1)
            self._restore_panel_selection(saved_rows, current=current_row)

    @Slot(object)
    def _run_enhance(self, indices: object = None) -> None:
        if self._is_running() or not self.project.panels:
            return
        prefs = load_rc_astro_preferences()
        if locate_rc_astro(prefs) is None:
            return
        subset: tuple[int, ...] | None = None
        if isinstance(indices, tuple):
            valid = tuple(
                i
                for i in indices
                if isinstance(i, int)
                and not isinstance(i, bool)
                and 0 <= i < len(self.project.panels)
            )
            if not valid:
                self._report_operation("No enhanced panel selected.")
                return
            subset = valid
        if self._enhancement_status_job is not None:
            self._enhancement_status_job.cancel()
        self._enhancement_status_again = False
        message = (
            "Enhancing selected panels with RC Astro…"
            if subset is not None
            else "Enhancing panels with RC Astro…"
        )
        self._launch_job(
            EnhanceJob(self.project, prefs.executable, prefs.device, self, indices=subset),
            message,
        )

    def _finish_enhance(self, job: EnhanceJob) -> None:
        if job.cancelled or job.cancellation_requested:
            self.progress.setValue(0)
            self._report_operation("Enhancement cancelled.")
            self._start_enhancement_status(force=True)
            self._sync_enhance_tab()
            return
        if job.result is None or job.error is not None:
            detail = job.error or "Unknown error."
            self.progress.setValue(0)
            self.command_panel.append_summary(f"RC Astro error: {detail}")
            self._report_operation("Enhancement failed.", detail=detail)
            self._start_enhancement_status(force=True)
            self._sync_enhance_tab()
            return
        project_with_tools, report = job.result
        self.progress.setValue(100)
        self._commit_project(project_with_tools, "Build enhanced panels")
        if report.built:
            self._picture_selection = None  # other pixels, perhaps with the same settings
            self._clear_preview()
        self._start_enhancement_status(force=True)
        self._refresh(self.panels.currentIndex().row())
        self._sync_enhance_tab()
        panels = self.project.panels
        for index in report.built:
            name = panels[index].source.path.name
            timings = ", ".join(
                f"{product.upper()} {secs:.1f} s"
                for product, secs in report.seconds.get(index, {}).items()
            )
            line = (
                f"Panel {index + 1} ({name}): {timings}"
                if timings
                else f"Panel {index + 1} ({name})"
            )
            self.command_panel.append_summary(line)
        for index in report.reused:
            name = panels[index].source.path.name
            self.command_panel.append_summary(f"Panel {index + 1} ({name}): reused from cache")
        for index, messages in report.warnings.items():
            for message in messages:
                self.command_panel.append_summary(
                    f"RC Astro warning (panel {index + 1}): {message}"
                )
        self._report_operation(
            f"Enhanced {len(report.built)} panel(s) ({len(report.reused)} reused)."
        )

    def _plate_solve(self) -> None:
        self._start_plate_solve()

    def _revalidate_plate_solve(self) -> None:
        index = self.panels.currentIndex().row()
        if index in self.project.sky_indices():
            self._start_plate_solve(index)

    def _plate_solve_details(self) -> None:
        index = self.panels.currentIndex().row()
        info = self._panel_inspection(index)
        outcome = self._solve_outcomes.get(index)
        has_wcs = info is not None and info.wcs_status in ("Embedded", "Sidecar")
        if outcome is None and not has_wcs:
            return
        quality: dict[str, object] = {}
        attempts: list[dict[str, object]] = []
        if outcome is not None:
            quality = outcome.quality or {}
            attempts = [asdict(attempt) for attempt in outcome.attempts]
            has_wcs = has_wcs or outcome.sidecar is not None
        if (info is not None and info.wcs_status == "Sidecar") or (
            outcome is not None and outcome.sidecar is not None
        ):
            reference = self.project.panels[index].wcs_sidecar
            assert reference is not None
            try:
                if reference.status() != "Ready":
                    raise ValueError("The WCS sidecar changed. Reopen the project to verify it.")
                quality, saved_attempts = read_solution_diagnostics(reference.path)
                if outcome is None:
                    attempts = saved_attempts
            except (OSError, ValueError) as error:
                if outcome is None:
                    self._report_operation("Could not read plate solve details.", detail=str(error))
                    return
                has_wcs = False
                quality = {}
        dialog = PlateSolveDetails(
            quality,
            self,
            attempts=attempts,
            solve_error=outcome.error if outcome is not None else None,
            has_wcs=has_wcs,
        )
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _panel_links(self) -> None:
        if self._is_running() or len(self.project.sky_indices()) < 2:
            return
        self._launch_job(PanelLinksJob(self.project, self), "Matching stars between sky panels…")

    def _align_sky(self) -> None:
        if self._is_running() or len(self.project.sky_indices()) < 2:
            return
        solve = load_plate_solve_settings()
        star_catalog = load_star_catalog_folder()
        options = AlignOptions(
            astap=solve.astap,
            astap_catalog=solve.astap_catalog,
            astap_database=solve.astap_database,
            star_catalog=star_catalog,
        )
        message = "Aligning sky panels…"
        if (solve.astap is None or solve.astap_catalog is None) and not catalog_ready(
            star_catalog
        ):
            message = (
                "Aligning sky panels without ASTAP; set it in Plate Solve Settings to anchor them…"
            )
        ground = self.project.workflow == "sky-ground"
        if ground:
            message = message.replace("sky panels", "sky panels, then the ground")
        self._launch_job(AlignJob(self.project, options, self, ground=ground), message)

    def _finish_align(self, job: AlignJob) -> None:
        if job.cancellation_requested or job.cancelled:
            self._report_operation("Alignment cancelled.")
            return
        result = job.result
        if result is None or result.solution is None:
            self._report_operation(
                "Could not align the sky panels.", detail=job.error or "Unknown error."
            )
            return
        self.progress.setValue(100)
        # A ground solution made for an older sky alignment must not stay beside the new one.
        aligned = replace(self.project, alignment=result.solution, ground_solution=None)
        summary = result.summary()
        if job.ground_result is not None:
            aligned = replace(aligned, ground_solution=job.ground_result.solution)
            placed = sum(p.status == "placed" for p in job.ground_result.solution.panels)
            total = sum(panel.role != "sky" for panel in aligned.panels)
            summary += f" Ground: placed {placed} of {total} panel(s)."
        elif job.ground_error is not None:
            summary += f" Ground not aligned: {job.ground_error}"
        aligned = with_panorama_grid(self.project, aligned)
        if aligned.render.projection != self.project.render.projection:
            summary += " Panned panels: the grid uses Panorama (MER) to keep the horizon level."
        self._commit_project(aligned, "Align Sky Panels")
        self._refresh(self.panels.currentIndex().row())
        self._advance_workflow()
        self._report_operation(summary)
        usable_sky = any(panel.status != "unplaced" for panel in result.solution.panels)
        usable_ground = job.ground_result is not None and any(
            panel.status == "placed" for panel in job.ground_result.solution.panels
        )
        if not self._close_after_job and (usable_sky or usable_ground):
            if (job.ground_error is not None or not usable_ground) and self._layer() != "sky":
                sky_index = self.layer_box.findData("sky")
                if sky_index >= 0:
                    with QSignalBlocker(self.layer_box):
                        self.layer_box.setCurrentIndex(sky_index)
                    self._layer_controls()
            self.navigation.setCurrentRow(_PREVIEW)
            self._start_preview()

    def _finish_panel_links(self, job: PanelLinksJob) -> None:
        if job.cancellation_requested or job.cancelled:
            self._report_operation("Panel linking cancelled.")
            return
        if job.result is None:
            self._report_operation(
                "Could not link the sky panels.", detail=job.error or "Unknown error."
            )
            return
        self.progress.setValue(100)
        graph = job.result
        self._report_operation(
            f"Linked {len(graph.accepted)} of {len(graph.links)} tried panel pairs "
            f"into {len(graph.components)} group(s)."
        )
        if self._close_after_job:
            return
        dialog = PanelLinksDialog(graph, self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _start_plate_solve(
        self, selected_panel: int | None = None, *, indices: tuple[int, ...] | None = None
    ) -> None:
        if self._is_running() or not self.project.sky_indices():
            return
        if indices is not None and not indices:
            return
        if self.project_path is None:
            local_data = QStandardPaths.writableLocation(
                QStandardPaths.StandardLocation.AppLocalDataLocation
            )
            if not local_data:
                self._report_operation("Could not locate local application data for WCS sidecars.")
                return
            directory = Path(local_data) / "wcs"
        else:
            directory = self.project_path.with_name(f"{self.project_path.name}.wcs")
        options = replace(load_plate_solve_settings(), revalidate=selected_panel is not None)
        job = PlateSolveJob(
            self.project,
            options,
            directory,
            self,
            selected_panel=selected_panel,
            indices=indices,
        )
        self._set_solve_summary("Checking WCS eligibility…")
        job.batch_progress.connect(self._plate_solve_batch_progress)
        message = "Preparing plate solve for sky panels that need a WCS…"
        if selected_panel is not None:
            name = self.project.panels[selected_panel].source.path.name
            message = f"Revalidating plate solution for {name}…"
        self._launch_job(job, message)

    @Slot(str)
    def _plate_solve_batch_progress(self, text: str) -> None:
        if self.sender() is self.job and self.cancel_button.isEnabled():
            self._set_solve_summary(text)

    def _set_solve_summary(self, text: str) -> None:
        self.solve_summary.setText(text)
        self.solve_summary.setVisible(bool(text))
        self.solve_summary_details.setVisible(bool(text))

    def _photo_preview_ready(self) -> bool:
        return self._preview_state.photo_overview(self._preview_selection()) is not None

    def _start(self) -> None:
        self._choose_export_path(photo=self._photo_preview_ready())

    def _start_scientific(self) -> None:
        self._choose_export_path(photo=False)

    def _choose_export_path(self, *, photo: bool) -> None:
        if self._is_running() or not self.project.panels:
            return
        request = self._export_request(photo=photo)
        if request is None:
            self._report_operation("Build a covered sRGB sky preview before exporting a photo.")
            return
        self._launch_job(ExportReviewJob(request, self), "Checking export settings…")

    def _export_request(self, *, photo: bool) -> ExportRequest | None:
        selection = self._preview_selection()
        if not photo:
            return ExportRequest(selection.project, selection.layer, selection.band)
        overview = self._preview_state.photo_overview(selection)
        if overview is None:
            return None
        layered = selection.layer in ("composition", "ground")
        return ExportRequest(
            selection.project,
            selection.layer,
            selection.band,
            selection.project.render if layered else overview.grid,
            self.viewport.photo_tone(),
        )

    def _read_pref_int(self, key: str, default: int) -> int:
        value = self._preferences.value(key, default)
        if isinstance(value, bool):
            return default
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            try:
                return int(value.strip())
            except ValueError:
                return default
        return default

    def _read_pref_bool(self, key: str, default: bool) -> bool:
        value = self._preferences.value(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in ("true", "1", "yes"):
                return True
            if lowered in ("false", "0", "no"):
                return False
        return default

    def _photo_choices_preference(self) -> ExportChoices:
        raw_format = self._preferences.value(_PHOTO_FORMAT_SETTING, "TIFF")
        format_name = raw_format if isinstance(raw_format, str) else "TIFF"
        depths: dict[str, int] = {
            name: self._read_pref_int(key, DEFAULT_DEPTH[name])
            for name, key in _PHOTO_DEPTH_SETTINGS
        }
        alpha = self._read_pref_bool(_PHOTO_ALPHA_SETTING, True)
        quality = self._read_pref_int(_PHOTO_QUALITY_SETTING, DEFAULT_QUALITY)
        smooth = self._read_pref_bool(_PHOTO_SMOOTH_SETTING, False)
        return ExportChoices(format_name, depths, alpha, quality, smooth)

    def _save_photo_choices_preference(self, choices: ExportChoices) -> None:
        self._preferences.setValue(_PHOTO_FORMAT_SETTING, choices.format_name)
        for name, key in _PHOTO_DEPTH_SETTINGS:
            if name in choices.depths:
                self._preferences.setValue(key, choices.depths[name])
        self._preferences.setValue(_PHOTO_ALPHA_SETTING, choices.alpha)
        self._preferences.setValue(_PHOTO_QUALITY_SETTING, choices.quality)
        self._preferences.setValue(_PHOTO_SMOOTH_SETTING, choices.smooth)

    def _confirm_export_review(
        self, description: ExportDescription
    ) -> tuple[OutputFormat, Path, Path | None, PhotoOptions] | None:
        destination: Path | None = None
        if self._export_folder is not None:
            stem = self.project_path.stem if self.project_path is not None else "mosaic"
            suffix = description.formats[0].suffixes[0]
            destination = self._export_folder / f"{stem}-{description.layer}{suffix}"
        dialog = ExportReview(
            description,
            self,
            destination=destination,
            preview_frame=self.viewport.toned_frame if self.viewport.held is None else None,
            midtones=self.viewport.midtones.value() / 100.0,
            preserve_tone=self.viewport.tone_box.currentIndex() == 1,
            color=self.project.photo_color,
            remembered=self._photo_choices_preference() if description.photo else None,
        )
        try:
            if not dialog.exec():
                return None
            path = dialog.destination()
            alpha = alpha_path(path) if dialog.write_alpha and description.alpha else None
            if description.photo:
                self._save_photo_choices_preference(dialog.choices)
            return dialog.output, path, alpha, dialog.photo_options
        finally:
            dialog.deleteLater()

    def _finish_export_review(self, job: ExportReviewJob) -> None:
        if job.cancellation_requested or self._close_after_job:
            self._report_operation("Export review cancelled.")
            return
        if job.result is None:
            self._report_render_failure("Export review failed.", job)
            return
        revision = self._revision
        photo = job.request.photo_grid is not None
        confirmed = self._confirm_export_review(job.result)
        if confirmed is None:
            self._report_operation("Export review cancelled.")
            return
        _output, path, alpha, photo_options = confirmed
        if revision != self._revision or job.request != self._export_request(photo=photo):
            self._report_operation("Export settings changed. Review the export again.")
            return
        self._export_folder = path.parent
        if photo:
            self._export_photo_to(path, alpha=alpha, options=photo_options)
        else:
            self._export_to(path, job.request.layer, job.request.band, alpha=alpha)

    def _export_photo_to(
        self,
        path: Path,
        *,
        alpha: Path | None = None,
        options: PhotoOptions = DEFAULT_PHOTO,
    ) -> None:
        overview = self._preview_state.photo_overview(self._preview_selection())
        if overview is None:
            raise ValueError("Build a covered sRGB sky preview before exporting a photo.")
        # The preview may show an earlier photo color; the export takes the current one.
        selection = self._preview_selection()
        layered = selection.layer in ("composition", "ground")
        is_fits = photo_format(path) == "FITS"
        renderer = None
        if layered and not is_fits and self._allow_gpu_preview and self._gpu_export_preference():
            renderer = gpu_export.OpenGLExportRenderer(self._vram_percent_preference() / 100)
        self._launch_job(
            MosaicJob(
                selection.project,
                path,
                self,
                selection.layer if layered else "sky",
                band=selection.band,
                photo_grid=selection.project.render if layered else overview.grid,
                photo_tone=self.viewport.photo_tone(),
                photo_options=options,
                alpha_destination=alpha,
                renderer=renderer,
                split_export=self._split_export_preference(),
                star_catalog=load_star_catalog_folder(),
            ),
            f"Preparing photo mosaic export to {path.name}…",
        )

    def _export_to(
        self, path: Path, layer: Layer, band: str | None, *, alpha: Path | None = None
    ) -> None:
        self._launch_job(
            MosaicJob(
                self.project,
                path,
                self,
                layer,
                band=band,
                alpha_destination=alpha,
                split_export=self._split_export_preference(),
            ),
            f"Preparing {layer} mosaic export to {path.name}…",
        )

    def _clear_preview(self, *, keep: bool = True) -> None:
        """Drop the preview; its picture stays to look at when ``keep`` is true."""
        self._preview_state.clear()
        if isinstance(self.job, PreviewJob):
            self.job.cancel()
        self._clear_preview_view(keep=keep)

    def _clear_preview_view(self, *, keep: bool = True) -> None:
        self._close_line_tool()
        self._detail_timer.stop()
        if self._detail_job is not None:
            self._detail_job.cancel()
        self.overlap_check.setEnabled(False)
        self._view_waiting = False
        if keep and self.project.panels and self.viewport.frame is not None:
            self._hold_picture()
        else:
            self._picture_selection = None
            self.preview_title.setText("Preview")
            self.viewport.set_crop(None)
            self.viewport.set_frame(None)
            self.preview_settings.set_preview_frame(None)
            self.viewport.set_outlines(())
        self._update_outlines()

    def _hold_picture(self) -> None:
        """Keep the picture until a new preview replaces it, and say what it shows."""
        self.viewport.hold_frame("right" if self._picture_is_right() else "old")
        self._show_held_title()

    def _picture_is_right(self) -> bool:
        """Whether the picture shows the current settings, as the drag of a GPU scene does."""
        shown, wanted = self._picture_selection, self._preview_selection()
        if shown is None or self._preview_state.crop is not None:
            return False
        if shown != wanted:  # guides change no pixel, and a layered scene draws every view
            view = wanted.view if self.viewport.shows_layered_scene() else shown.view
            project = replace(shown.project, guides=wanted.project.guides)
            shown = replace(shown, project=project, view=view)
        return shown == wanted

    def _show_held_title(self) -> None:
        held, job = self.viewport.held, self.job
        if held is None:
            return
        updating = (
            (isinstance(job, PreviewJob) and not job.cancellation_requested)
            or self._pending_preview
            or self._settings_preview_timer.isActive()
        )
        if not updating:
            text = "Outdated"
        else:
            text = "Updating" if held == "right" else "Updating, previous settings shown"
        self.preview_title.setText(text)

    @Slot(bool)
    def _drag_ended(self, _moved: bool) -> None:
        """Show the picture that waited for the drag, unless the drag made it outdated."""
        if not self._view_waiting:
            return
        self._view_waiting = False
        if self._preview_state.frame is not None:  # a saved drag has dropped it
            self._update_preview_view()

    @Slot(bool)
    def _toggle_live_preview(self, enabled: bool) -> None:
        if enabled and self._preview_state.current(self._preview_selection()) is None:
            self._queue_live_preview()
        elif not enabled:
            self._preview_timer.stop()
            self._adaptive_timer.stop()
            self._live_pending = False

    def _queue_live_preview(self) -> None:
        if self._live_ready and self.live_preview_action.isChecked() and self._layer() == "sky":
            self._live_pending = True
            self._preview_timer.start()

    @Slot()
    def _live_preview(self) -> None:
        if (
            not self._live_pending
            or self._close_after_job
            or self._preview_state.crop is not None
            or self._line_draft is not None
        ):
            return
        if (
            self._is_running()
            or self._inspection_job is not None
            or QApplication.activeModalWidget()
        ):
            self._preview_timer.start()
            return
        selected = self._sky_band()
        if self._layer() != "sky" or (self.band_box.count() > 2 and selected is None):
            return
        if not self._references_ready("sky", selected):
            return
        ready = False
        for index in self.project.color_indices():
            info = self._panel_inspection(index)
            if info is None:
                return
            band = self.project.panels[index].sky_band(info.filter_name, self.project.filter_name)
            if selected is None or selected == band:
                if info.wcs_status not in ("Embedded", "Sidecar"):
                    return
                ready = True
        if ready:
            self._start_preview()

    @Slot()
    def _view_changed(self) -> None:
        if self.pages.currentIndex() != _PREVIEW:
            return
        overview = self._preview_state.current(self._preview_selection())
        if (
            overview is None
            or self.viewport.frame is None
            or self.job is not None
            or self._close_after_job
        ):
            return
        edge = self.viewport.overview_edge()
        if (
            self.live_preview_action.isChecked()
            and self._preview_state.crop is None
            and overview.selection.layer == "sky"
            and not self.viewport.is_close_view()
            and overview.overview_edge
            and abs(edge - overview.overview_edge) >= 256
        ):
            self._adaptive_timer.start()
        else:
            self._adaptive_timer.stop()
        self._detail_timer.start()

    @Slot()
    def _refresh_adaptive_preview(self) -> None:
        if (
            self.pages.currentIndex() != _PREVIEW
            or self._is_running()
            or self._close_after_job
            or self._line_draft is not None
            or QApplication.activeModalWidget() is not None
        ):
            return
        selection = self._preview_selection()
        edge = self.viewport.overview_edge()
        overview = self._preview_state.current(selection)
        if (
            overview is None
            or self._preview_state.crop is not None
            or self.viewport.is_close_view()
            or abs(edge - overview.overview_edge) < 256
        ):
            return
        request = self._preview_state.start_adaptive(overview)
        job = PreviewJob(
            request,
            self,
            adaptive_edge=edge,
            resolution_scale=self.viewport.resolution_scale(),
            gpu_scene=self.viewport.gpu_scene_enabled,
            client=self._preview_client,
            star_catalog=load_star_catalog_folder(),
        )
        job.worker_lost.connect(self._report_lost_worker)
        self._launch_job(job, "Updating the preview for this window size…")

    def _request_scene_detail(self) -> None:
        """Build finer GPU node grids once a close view settles."""
        if self._close_after_job or self._scene_detail_job is not None:
            return
        request = self.viewport.scene_detail_request()
        if request is None:
            return
        job = self._scene_detail_job = SceneDetailJob(*request, self, client=self._preview_client)
        job.worker_lost.connect(self._report_lost_worker)
        job.finished.connect(self._finish_scene_detail)
        job.start()

    @Slot()
    def _finish_scene_detail(self) -> None:
        job, self._scene_detail_job = self._scene_detail_job, None
        assert job is not None
        if job.result is not None and not job.cancellation_requested:
            self.viewport.set_scene_detail(job.result)
        elif job.error is not None:
            logging.getLogger(__name__).info("GPU detail grids failed. %s", job.error)
        job.deleteLater()
        if self._close_after_job:
            self._finish_close_if_ready()
        elif (
            job.error is None
            and self.pages.currentIndex() == _PREVIEW
            and not isinstance(self.job, PreviewJob)
        ):
            self._request_scene_detail()  # the view may have moved meanwhile

    @Slot()
    def _request_detail(self) -> None:
        if self.pages.currentIndex() != _PREVIEW:
            return
        self._request_scene_detail()
        window = self.viewport.visible_detail()
        if window is None:
            if self.viewport.draws_native_pixels:
                self.viewport.clear_detail()
            if self._detail_job is not None:
                self._detail_job.cancel()
            return
        overview = self._preview_state.current(self._preview_selection())
        if (
            overview is None
            or overview.frame.tone_levels is None
            or self._is_running()
            or self._close_after_job
        ):
            return
        if self._detail_job is not None:
            if not self.viewport.wants_detail(self._detail_job.window):
                self._detail_job.cancel()
            return
        job = self._detail_job = PreviewDetailJob(
            overview, self, window, client=self._preview_client,
            star_catalog=load_star_catalog_folder(),
        )
        job.worker_lost.connect(self._report_lost_worker)
        self._detail_revision = self._revision
        job.finished.connect(self._finish_detail)
        job.start()

    @Slot()
    def _finish_detail(self) -> None:
        job, self._detail_job = self._detail_job, None
        assert job is not None
        if self.job is not None:
            self.job.start()
        elif (
            not self._close_after_job
            and self._detail_revision == self._revision
            and self._preview_state.current(self._preview_selection()) is job.overview
        ):
            if not job.cancellation_requested and job.result is not None:
                self.viewport.set_detail(job.window, job.result)
                self._request_detail()  # the view's next tiles
            elif job.error is None:
                self._detail_timer.start()
        job.deleteLater()
        self._finish_close_if_ready()

    @Slot(bool)
    def _set_auto_frame(self, enabled: bool) -> None:
        if enabled != self.project.auto_frame_preview:
            self._commit_project(
                replace(self.project, auto_frame_preview=enabled), "Change Sky Framing"
            )
            self._refresh(self.panels.currentIndex().row())

    @Slot()
    def _adopt_preview_grid(self) -> None:
        overview = self._preview_state.sky_overview(self._preview_selection())
        grid = overview.fitted_grid if overview is not None else None
        if self._is_running() or grid is None:
            raise ValueError("Build an automatically framed sky preview first.")
        self._commit_project(
            replace(self.project, render=grid, auto_frame_preview=False), "Use Preview Grid"
        )
        self._preview_state.adopt_grid(self.project)
        self._picture_selection = self._preview_selection()
        self._refresh(self.panels.currentIndex().row())
        self._report_operation("Applied the preview grid to the sky export settings.")

    @Slot(object)
    def _apply_guides(self, guides: tuple[Guide, ...]) -> None:
        """Save guide edits from the preview rulers; they change no rendered output."""
        if self._commit_project(replace(self.project, guides=guides), "Edit Guides"):
            self._refresh_history_actions()

    def _apply_dragged_ground(self, offset: GroundOffset) -> None:
        """Save the ground offset of a ground drag in the viewer and rebuild the preview."""
        if not self._can_save_drag():
            self.viewport.set_ground_offset(self.project.ground_offset)
            self._report_operation("Wait for the running task to finish before moving the ground.")
            return
        self._commit_project(replace(self.project, ground_offset=offset), "Adjust ground layer")
        self._picture_selection = self._preview_selection()  # the drag drew it there
        self._refresh(self.panels.currentIndex().row())
        self._restart_preview()
        self._report_operation(
            f"Moved the ground layer to yaw {offset.yaw:+.2f}°, pitch {offset.pitch:+.2f}°, "
            f"roll {offset.roll:+.2f}°."
        )

    def _can_save_drag(self) -> bool:
        """A drag is saved at once, also while a preview runs; other work must end first."""
        previewing = isinstance(self.job, PreviewJob) and not self.command_panel.is_running
        return self._preview_state.crop is None and (previewing or not self._is_running())

    def _restart_preview(self) -> None:
        """Preview the current project, after the running preview has stopped."""
        if self._is_running():
            self._pending_preview = True
            self._cancel()
        else:
            self._start_preview()

    def _apply_dragged_grid(self, grid: RenderSpec) -> None:
        """Save the center and roll of a sky drag in the viewer and rebuild the preview."""
        if not self._can_save_drag():
            self.viewport.cancel_sky_drag()
            self._report_operation("Wait for the running task to finish before moving the sky.")
            return
        previous = self.project
        self._commit_project(
            replace(
                previous,
                render=grid,
                auto_frame_preview=False,
                frame_locks=previous.frame_locks | {"center"},
            ),
            "Move Sky Grid",
        )
        self._picture_selection = self._preview_selection()  # the drag drew it there
        self._refresh(self.panels.currentIndex().row())
        self._restart_preview()
        if self.viewport.held == "right":
            self.viewport.set_sky_grid(grid, self.viewport.level)  # the next drag starts here
        ra, dec = grid.center
        text = f"Moved the sky grid to RA {ra:.5g}°, Dec {dec:.5g}°, roll {grid.rotation_deg:.4g}°."
        self._report_operation(text)

    @Slot()
    def _resolution_changed(self) -> None:
        if (
            not self._close_after_job
            and self._preview_state.crop is None
            and self._preview_state.current(self._preview_selection()) is not None
        ):
            self._preview()

    def _preview(self) -> None:
        if self._is_running() or not self.project.panels:
            return
        self.navigation.setCurrentRow(_PREVIEW)
        self._start_preview()

    def _start_preview(self) -> None:
        if self._is_running() or not self.project.panels:
            return
        edge = self.viewport.overview_edge()
        selection = self._preview_selection()
        request = self._preview_state.start(selection)
        self._clear_preview_view()
        self._live_pending = False
        self._preview_timer.stop()
        layer = selection.layer
        self._live_ready = self._live_ready or layer == "sky"
        job = PreviewJob(
            request,
            self,
            adaptive_edge=edge,
            resolution_scale=self.viewport.resolution_scale(),
            gpu_scene=self.viewport.gpu_scene_enabled,
            client=self._preview_client,
            star_catalog=load_star_catalog_folder(),
        )
        job.worker_lost.connect(self._report_lost_worker)
        job.proxy_ready.connect(self._show_proxy)
        self._launch_job(job, f"Preparing {layer} preview…")

    @Slot()
    def _start_crop(self) -> None:
        if self._is_running():
            return
        self._close_line_tool()
        request = self._preview_state.start_crop(self._preview_selection())
        if request is None:
            return
        draft = self._preview_state.crop
        assert draft is not None
        self._clear_preview_view()
        self._show_crop_bounds(draft.grid.output_region())
        job = PreviewJob(
            request,
            self,
            adaptive_edge=self.viewport.overview_edge(),
            resolution_scale=self.viewport.resolution_scale(),
            gpu_scene=self.viewport.gpu_scene_enabled,
            client=self._preview_client,
            star_catalog=load_star_catalog_folder(),
        )
        job.worker_lost.connect(self._report_lost_worker)
        job.proxy_ready.connect(self._show_proxy)
        self._launch_job(job, "Preparing the full sky grid for crop editing…")

    @Slot(object)
    def _show_crop_bounds(self, crop: Region) -> None:
        draft = self._preview_state.crop
        if draft is not None:
            width, height = draft.grid.size
            self.crop_bounds.setText(
                f"Crop {crop.x}, {crop.y} · {crop.width} × {crop.height} / {width} × {height} px"
            )

    @Slot()
    def _reset_crop(self) -> None:
        draft = self._preview_state.crop
        if draft is not None and (crop := draft.suggested) is not None:
            self.viewport.set_crop(crop, editing=True)
            self._show_crop_bounds(crop)

    @Slot()
    def _apply_crop(self) -> None:
        crop = self.viewport.crop
        if self._is_running() or crop is None:
            return
        grid = self._preview_state.grid_for_crop(self._preview_selection(), crop)
        if grid is None:
            return
        previous = self.project
        self._commit_project(
            replace(
                previous,
                render=grid,
                auto_frame_preview=False,
                frame_locks=previous.frame_locks | {"crop"},
            ),
            "Apply Crop",
        )
        self._clear_preview()
        self._refresh(self.panels.currentIndex().row())
        self._preview()

    @Slot()
    def _restore_crop_preview(self) -> None:
        if self._preview_state.crop is None:
            return
        overview = self._preview_state.restore_crop(self._preview_selection())
        self._clear_preview_view()
        if overview is not None:
            self.preview_title.setText("Visual Preview" if overview.visual_only else "Preview")
            self._update_preview_view()
        self._set_running()
        if self.pages.currentIndex() == _PREVIEW and self.edit_crop_button.isEnabled():
            self.edit_crop_button.setFocus()
        self._report_operation("Crop changes discarded.")

    @Slot()
    def _start_line_tool(self) -> None:
        if (
            self._is_running()
            or self._preview_state.crop is not None
            or self.project.current_alignment() is None
        ):
            return
        overview = self._preview_state.sky_overview(self._preview_selection())
        if overview is None:
            return
        self._preview_timer.stop()
        self._adaptive_timer.stop()
        self._line_draft = self.project.straighten_lines
        self.viewport.set_line_tool(True)
        self._sync_line_draft()
        self._layer_controls()

    @Slot()
    def _close_line_tool(self) -> None:
        if self._line_draft is None and not self.viewport.line_tool:
            return
        self._line_draft = None
        self.viewport.set_lines(())
        self.viewport.set_line_tool(False)
        self._layer_controls()

    def _sync_line_draft(self) -> None:
        draft = self._line_draft
        if draft is None:
            return
        overview = self._preview_state.sky_overview(self._preview_selection())
        if overview is None:
            self._close_line_tool()
            return
        cameras = sky_cameras(self.project)
        ends = output_lines(draft, cameras, overview.grid)
        self.viewport.set_lines(
            [(item, line.kind) for item, line in zip(ends, draft, strict=True)]
        )
        if not draft:
            text = "Draw a line along a trunk, a wall or the horizon."
        else:
            tilts = [abs(t) for t in line_tilts(draft, cameras, overview.grid) if t is not None]
            noun = "line" if len(draft) == 1 else "lines"
            tilt_text = f"largest tilt {max(tilts):.1f}°" if tilts else "outside this view"
            text = f"{len(draft)} {noun} · {tilt_text}. Draw along trunks, walls or the horizon."
        self.straighten_text.setText(text)

    @Slot(object, object)
    def _line_drawn(self, first: tuple[float, float], second: tuple[float, float]) -> None:
        draft = self._line_draft
        if draft is None:
            return
        if len(draft) >= MAX_LINES:
            self._report_operation(f"At most {MAX_LINES} straighten lines are allowed.")
            return
        overview = self._preview_state.sky_overview(self._preview_selection())
        if overview is None:
            self._close_line_tool()
            return
        try:
            line = line_from_output(overview.grid, sky_cameras(self.project), first, second)
        except ValueError as error:
            self._report_operation(str(error))
            return
        if line is None:
            self._report_operation("Draw both ends on an aligned panel.")
            return
        self._line_draft = (*draft, line)
        self._sync_line_draft()
        self._layer_controls()

    @Slot()
    def _remove_last_line(self) -> None:
        if self._line_draft:
            self._line_draft = self._line_draft[:-1]
            self._sync_line_draft()
            self._layer_controls()

    @Slot()
    def _clear_lines(self) -> None:
        if self._line_draft is not None:
            self._line_draft = ()
            self._sync_line_draft()
            self._layer_controls()

    @Slot()
    def _apply_straighten(self) -> None:
        draft = self._line_draft
        if self._is_running() or not draft:
            return
        overview = self._preview_state.sky_overview(self._preview_selection())
        if overview is None:
            self._close_line_tool()
            return
        if overview.level is None:
            self._error(
                "Straighten failed",
                ValueError(
                    "This preview has no level pose. Rebuild the preview before straightening."
                ),
            )
            return
        framing = SkyFraming(overview.grid, overview.level, overview.fitted)
        try:
            project, result = straighten_view(
                replace(self.project, straighten_lines=draft), framing
            )
        except ValueError as error:
            self._error("Straighten failed", error)
            return
        self._close_line_tool()
        self._commit_project(project, "Straighten")
        self._clear_preview()
        self._refresh(self.panels.currentIndex().row())
        self._preview()
        before = [abs(t) for t in result.before if t is not None]
        after = [abs(t) for t in result.after if t is not None]
        noun = "line" if len(draft) == 1 else "lines"
        if before and after:
            message = (
                f"Straightened {len(draft)} {noun}: "
                f"largest tilt {max(before):.1f}° → {max(after):.1f}°."
            )
        else:
            message = f"Straightened {len(draft)} {noun}."
        if not result.pitch_solved:
            message += (
                " The lines lie in one direction; add one elsewhere in the panorama for a sure result."
            )
        self._report_operation(message)

    @Slot(object, bool)
    def _show_proxy(self, frame: DisplayFrame, visual_only: bool) -> None:
        job = self.job
        if (
            isinstance(job, PreviewJob)
            and self.sender() is job
            and self._job_revision == self._revision
            and not job.cancellation_requested
            and self._preview_state.show_proxy(job.request, self._preview_selection(), frame)
        ):
            if (
                self.viewport.held == "right"
                and self.viewport.shows_scene()
                and frame.gpu_scene is None
            ):
                return  # coarser than the kept scene, which already shows the same view
            self.preview_title.setText("Visual Preview" if visual_only else "Preview")
            self._update_preview_view()

    def _update_preview_view(self) -> None:
        if self.viewport.dragging:
            self._view_waiting = True  # a new scene would end the drag
            return
        self._view_waiting = False
        frame = self._preview_state.frame
        assert frame is not None
        self._picture_selection = (
            self._preview_selection() if self._preview_state.crop is None else None
        )
        self.overlap_check.setEnabled(frame.common_coverage is not None)
        self._paint_display()
        overview = self._preview_state.current(self._preview_selection())
        self.viewport.set_outlines(overview.outlines if overview is not None else ())
        self._update_outlines()
        sky_grid = None
        if self._layer() == "sky":
            draft = self._preview_state.crop
            crop = Region(0, 0, *frame.output_size) if draft is None else draft.grid.output_region()
            self.viewport.set_crop(crop, editing=draft is not None and self.job is None)
            if draft is None and overview is not None:
                sky_grid = overview.fitted_grid or self.project.render
        elif overview is not None:
            # For the grid and horizon lines, and the panorama and ground drags of a GPU scene.
            sky_grid = overview.fitted_grid
        level = overview.level if overview is not None else None
        if (
            overview is None
            and self._preview_state.crop is None
            and not self.project.auto_frame_preview
            and self.viewport.shows_scene()
        ):
            # A first picture with its scene: its grid is known, so drags work already.
            sky_grid, level = self.project.render, self.viewport.level
        self.viewport.set_sky_grid(sky_grid, level)
        self._update_ground_drag()

    @Slot()
    def _paint_display(self) -> None:
        frame = self._preview_state.frame
        if frame is not None:
            self.viewport.set_frame(frame, highlight_common=self.overlap_check.isChecked())
        self.preview_settings.set_preview_frame(frame)

    def _launch_job(self, job: _Job, message: str) -> None:
        self.open_export_folder_button.hide()
        self._adaptive_timer.stop()
        self._detail_timer.stop()
        self.job = job
        self._job_revision = self._revision
        if isinstance(job, PlateSolveJob):
            job.solve_progress.connect(self._plate_solve_progress)
            self._set_solve_elapsed(0)
            self.progress.setToolTip("Plate Solve progress is based on completed steps.")
            self._solve_timer.start()
        else:
            job.progress.connect(self._progress)
            job.stage_changed.connect(self._job_stage)
            self.progress.setToolTip("")
        job.finished.connect(self._finished)
        self.progress.setValue(0)
        self.status.setToolTip("")
        self._set_running()
        self._report_operation(message)
        if isinstance(job, PlateSolveJob):
            self._refresh(self.panels.currentIndex().row())
        if isinstance(job, PreviewJob) and self._scene_detail_job is not None:
            self._scene_detail_job.cancel()
        if self._detail_job is None:
            job.start()
        else:
            self._detail_job.cancel()

    def _show_job_progress(self, visible: bool, *, timed: bool = False) -> None:
        self.progress.setVisible(visible)
        self.progress_percent.setVisible(visible)
        self.progress_elapsed.setVisible(visible and timed)
        self._update_activity_indicator()

    def _background_busy(self) -> bool:
        return (
            self.job is not None
            or self._inspection_job is not None
            or self._enhancement_status_job is not None
            or self._thumbnail_job is not None
            or self._detail_job is not None
            or self._scene_detail_job is not None
            or self.command_panel.is_running
        )

    @Slot()
    def _update_activity_indicator(self) -> None:
        self.activity_indicator.set_active(self._background_busy())

    @Slot(int)
    def _show_job_percentage(self, percentage: int) -> None:
        self.progress_percent.setText(f"{percentage}%")

    def _set_solve_elapsed(self, seconds: float) -> None:
        minutes, seconds_int = divmod(int(seconds), 60)
        self.progress_elapsed.setText(f"Elapsed {minutes}:{seconds_int:02d}")

    @Slot()
    def _update_solve_elapsed(self) -> None:
        if isinstance(self.job, PlateSolveJob):
            self._set_solve_elapsed(monotonic() - self.job.queued_at)

    @Slot(QWidget, QWidget)
    def _remember_workspace_focus(self, previous: QWidget | None, current: QWidget | None) -> None:
        if not isValid(self) or current is None or not isValid(self.pages):
            return
        page = self.pages.currentWidget()
        if page is not None and page.isAncestorOf(current):
            self._workspace_focus[self.pages.currentIndex()] = current

    def _focus_workspace(self, reason: Qt.FocusReason = Qt.FocusReason.OtherFocusReason) -> bool:
        index = self.pages.currentIndex()
        remembered = self._workspace_focus.get(index)
        default: QWidget = self.add_button if not self.project.panels else self.panels
        alternatives: tuple[QWidget, ...]
        if index == _PREVIEW:
            default = self.auto_frame_check
            alternatives = (self.layer_box, self.viewport.fit_button, self.exit_focus_button)
        else:
            alternatives = (self.add_button,)
        targets = (remembered, default, *alternatives)
        for target in targets:
            if (
                target is not None
                and isValid(target)
                and target.isVisibleTo(self)
                and target.isEnabled()
                and target.focusPolicy() != Qt.FocusPolicy.NoFocus
            ):
                target.setFocus(reason)
                return True
        return False

    def focusNextPrevChild(self, next: bool) -> bool:
        if (
            next
            and self.focusWidget() is self.navigation
            and self._focus_workspace(Qt.FocusReason.TabFocusReason)
        ):
            return True
        return super().focusNextPrevChild(next)

    @Slot()
    def _switch_workspace(self) -> None:
        selected = self.navigation.selectedIndexes()
        if not selected:
            return
        index = selected[0].row()
        if index == self.pages.currentIndex():
            return
        self.navigation.setCurrentRow(index)
        remembered = self._workspace_focus.get(index)
        self.pages.setCurrentIndex(index)
        if remembered is not None and isValid(remembered):
            self._workspace_focus[index] = remembered
        if index == _PANELS:
            self._close_line_tool()
            self.focus_mode_action.setChecked(False)
            self._adaptive_timer.stop()
            self._detail_timer.stop()
        else:
            QTimer.singleShot(0, self._view_changed)
        self.focus_mode_action.setEnabled(index == _PREVIEW)
        self.navigation.setFocus()

    @Slot(bool)
    def _set_preview_focus_mode(self, active: bool) -> None:
        focused = self.focusWidget()
        restore_focus = (
            focused is self.exit_focus_button
            or (active and focused is self.command_toggle)
            or (focused is not None and self.command_dock.isAncestorOf(focused))
        )
        self.exit_focus_button.setVisible(active)
        self._header_dock.setVisible(not active)
        self._header_bar.setVisible(not active)
        self._sync_preview_settings_visibility()
        self._sync_command_display()
        if restore_focus and not self._focus_workspace():
            self.navigation.setFocus()

    @Slot()
    def _toggle_command_panel(self) -> None:
        if self._command_display == "expanded":
            self._command_display = "collapsed"
            self._sync_command_display()
        else:
            self._show_command_panel(True)

    @Slot(bool)
    def _show_command_panel(self, visible: bool) -> None:
        focused = self.focusWidget()
        restore_focus = (
            not visible
            and focused is not None
            and (self.command_dock.isAncestorOf(focused) or focused is self.command_toggle)
        )
        self._command_display = "expanded" if visible else "hidden"
        if visible:
            self.focus_mode_action.setChecked(False)
        self._sync_command_display()
        if visible and self.command_panel.entry.isEnabled():
            self.command_panel.entry.setFocus()
        elif restore_focus and not self._focus_workspace():
            self.navigation.setFocus()

    def _sync_command_display(self) -> None:
        display = "hidden" if self.focus_mode_action.isChecked() else self._command_display
        expand = display == "expanded"
        was_hidden = self.command_dock.isHidden()
        area = self.dockWidgetArea(self.command_dock)
        if not expand and not was_hidden and not self.command_dock.isFloating():
            self._dock_size = self._current_dock_size(area)
        self.command_dock.setVisible(expand)
        if expand and was_hidden and not self.command_dock.isFloating():
            output_height = self.command_panel.output.minimumSizeHint().height()
            transcript_height = 68 if self.height() < 720 else 100
            dock_height = self.command_dock.minimumSizeHint().height() + max(
                0, transcript_height - output_height
            )
            self.resizeDocks(
                [self.command_dock], [self._dock_size or dock_height], self._dock_orientation(area)
            )
        self.command_toggle.setText("Hide Console" if expand else "Console")
        self.command_toggle.setVisible(display != "hidden")
        with QSignalBlocker(self.command_panel_action):
            self.command_panel_action.setChecked(display != "hidden")

    @staticmethod
    def _dock_orientation(area: Qt.DockWidgetArea) -> Qt.Orientation:
        sides = (Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea)
        return Qt.Orientation.Horizontal if area in sides else Qt.Orientation.Vertical

    def _current_dock_size(self, area: Qt.DockWidgetArea) -> int:
        if self._dock_orientation(area) == Qt.Orientation.Horizontal:
            return self.command_dock.width()
        return self.command_dock.height()

    @Slot()
    def _command_running_changed(self) -> None:
        if self.command_panel.is_running and self._detail_job is not None:
            self._detail_job.cancel()
        self._set_running()
        self._finish_close_if_ready()

    @Slot()
    def _command_feedback(self) -> None:
        if self.job is not None:
            return
        panel = self.command_panel
        self.status.setText(panel.status.text())
        self.cancel_button.setEnabled(panel.cancel_button.isEnabled())
        if panel.is_running:
            self.progress.setRange(0, panel.progress.maximum())
            self.progress.setValue(panel.progress.value())
            self._show_job_progress(True)
            self.progress_percent.setVisible(panel.progress.maximum() > 0)

    def _set_running(self) -> None:
        running = self._is_running()
        can_edit = not running and self._preview_state.crop is None
        self._show_job_progress(running, timed=isinstance(self.job, PlateSolveJob))
        self._show_held_title()
        self.cancel_button.setVisible(running)
        if self.command_panel.is_running:
            self._command_feedback()
        else:
            self.progress.setRange(0, 100)
            self.cancel_button.setEnabled(
                self.job is not None and not self.job.cancellation_requested
            )
        for action in self._file_actions:
            action.setEnabled(can_edit)
        self.recent_menu.setEnabled(can_edit)
        self.plate_solve_settings_action.setEnabled(can_edit)
        self.rc_astro_settings_action.setEnabled(can_edit)
        self.gpu_settings_action.setEnabled(can_edit)
        self.split_export_action.setEnabled(can_edit)
        self._sync_enhance_tab()
        self.viewport.resolution_box.setEnabled(can_edit)
        self._editor.setEnabled(can_edit)
        self.settings_button.setEnabled(can_edit)
        self.preview_settings.setEnabled(
            not self.command_panel.is_running
            and self._preview_state.crop is None
            and (self.job is None or isinstance(self.job, PreviewJob))
        )
        self.preview_settings.settings_button.setEnabled(can_edit)
        self._layer_controls()
        self.command_panel.set_available(self.job is None and self._preview_state.crop is None)
        self._refresh_history_actions()
        self._selection_changed()

    @Slot(object, object)
    def _progress(self, done: int, total: int) -> None:
        job = self.job
        if self._job_revision != self._revision:
            return
        self.progress.setValue((100 * done) // total)
        if job is not None and not isinstance(job, EnhanceJob) and self.cancel_button.isEnabled():
            self.status.setText(f"{job.progress_label} {done:,} / {total:,} {job.progress_units}.")

    @Slot(str)
    def _job_stage(self, stage: str) -> None:
        if self.job is None or not self.cancel_button.isEnabled():
            return
        if stage == "photo-overlap":
            self.status.setText("Measuring photo overlaps…")
        elif stage == "photo-stars":
            self.status.setText("Checking stellar flux…")
        elif isinstance(self.job, EnhanceJob):
            self.status.setText(stage)
            suffix = " · starting"
            if stage.endswith(suffix):
                label = stage.removesuffix(suffix)
                if label.startswith("Panel "):
                    label = "panel " + label.removeprefix("Panel ")
                self.command_panel.append_summary(f"Enhancing {label}…")

    @Slot(int, str)
    def _plate_solve_progress(self, percentage: int, status: str) -> None:
        if isinstance(self.job, PlateSolveJob) and self.cancel_button.isEnabled():
            self.status.setText(status)
            self.progress.setValue(percentage)

    @Slot()
    def _finished(self) -> None:
        job, self.job = self.job, None
        assert job is not None
        drawn = job.close_renderer() if isinstance(job, MosaicJob) else None
        self._set_running()
        if self._pending_auto_masks is not None:
            QTimer.singleShot(0, self._run_pending_auto_masks)
        if self._pending_preview and isinstance(job, PreviewJob) and not self._close_after_job:
            self._pending_preview = False
            self._start_preview()
            return
        if isinstance(job, ProjectOpenJob):
            self._finish_project_open(job)
        elif isinstance(job, RecentCheckJob):
            self._finish_recent_check(job)
        elif self._job_revision != self._revision:
            if isinstance(job, PlateSolveJob):
                self._solve_timer.stop()
            self._refresh(self.panels.currentIndex().row())
        elif isinstance(job, PreviewJob):
            self._finish_preview(job)
        elif isinstance(job, ExportReviewJob):
            self._finish_export_review(job)
        elif isinstance(job, PanelRelinkJob):
            self._finish_relink(job)
        elif isinstance(job, PanelIntakeJob):
            if job.result is not None and not job.cancellation_requested:
                self.navigation.setCurrentRow(_PANELS)
                self._add_sources(job.result)
            elif job.cancellation_requested:
                self._report_operation("Panel intake cancelled.")
            else:
                self._report_operation(
                    "Could not add panels.", detail=job.error or "Unknown error."
                )
        elif isinstance(job, ForegroundJob):
            self._finish_foreground_check(job)
        elif isinstance(job, AutoMaskJob):
            self._finish_auto_masks(job)
        elif isinstance(job, MaskEditorJob):
            self._finish_mask_editor(job)
        elif isinstance(job, ControlPointJob):
            self._finish_control_points(job)
        elif isinstance(job, PlateSolveJob):
            self._finish_plate_solve(job)
        elif isinstance(job, PanelLinksJob):
            self._finish_panel_links(job)
        elif isinstance(job, AlignJob):
            self._finish_align(job)
        elif isinstance(job, EnhanceJob):
            self._finish_enhance(job)
        elif job.result is not None:
            self.progress.setValue(100)
            self._last_export_path = job.destination
            self.open_export_folder_button.show()
            text = f"Saved {job.destination.name} · {job.result.covered_pixels:,} covered pixels."
            if job.result.common_pixels is not None:
                text += f" Both layers cover {job.result.common_pixels:,} pixels."
            self._report_operation(text)
            if drawn is not None:
                self.command_panel.append_summary(drawn)
            if job.result.photo is not None:
                for line in job.result.photo.lines():
                    self.command_panel.append_summary(line)
            if job.result.tonal is not None:
                for line in job.result.tonal.lines():
                    self.command_panel.append_summary(line)
            self._append_halpha(job.result.halpha)
        elif job.cancelled:
            self.progress.setValue(0)
            self._report_operation("Mosaic cancelled.")
        else:
            self.progress.setValue(0)
            self._report_render_failure("Mosaic failed.", job)
            self._refresh(self.panels.currentIndex().row())
        job.deleteLater()
        self._finish_close_if_ready()

    def _finish_plate_solve(self, job: PlateSolveJob) -> None:
        self._solve_timer.stop()
        panels = list(self.project.panels)
        solved = 0
        for outcome in job.outcomes:
            if outcome.sidecar is not None:
                panels[outcome.index] = replace(panels[outcome.index], wcs_sidecar=outcome.sidecar)
                solved += 1
        if solved:
            self._commit_project(replace(self.project, panels=tuple(panels)), "Apply Plate Solve")
        self._solved_panels = self.project.panels
        self._solve_outcomes = {outcome.index: outcome for outcome in job.outcomes}
        # Only the automatic chain (_advance_workflow) passes explicit indices.
        auto_solve = job.indices is not None and bool(self._auto_solve_paths)
        self._auto_solve_paths.clear()
        self._refresh(self.panels.currentIndex().row())
        completed = len(job.outcomes)
        if not job.cancelled and job.error is None:
            self.progress.setValue(100)
        summary = f"{solved} solved, {completed - solved} failed."
        mask_needed = any(
            outcome.error and "Apply a sky mask or mark the panel Sky only" in outcome.error
            for outcome in job.outcomes
        )
        guidance = " Apply a sky mask to affected panels." if mask_needed else ""
        terminal = "Cancelled. " if job.cancelled else f"Stopped. {job.error} " if job.error else ""
        self._set_solve_summary(terminal + job.summary() + guidance)
        self.status.setToolTip(
            f"Batch elapsed {job.elapsed_seconds:.2f} s. Queue {job.queue_seconds:.2f} s. "
            f"Eligibility check {job.eligibility_seconds:.2f} s."
        )
        if job.cancelled:
            self._report_operation(f"Plate solve cancelled. {summary}")
        elif job.error is not None:
            self._report_operation(f"Plate solve stopped. {summary}", detail=job.error)
        elif not job.total:
            self._report_operation("All sky panels already have a usable WCS.")
        else:
            self._report_operation(f"Plate solve finished. {summary}{guidance}")
        self._set_solve_elapsed(job.elapsed_seconds)
        self._show_job_progress(True, timed=True)
        self._advance_workflow()
        if auto_solve and not job.cancelled and job.error is None and self.align_button.isDefault():
            self.status.setText(_ALIGN_NEXT_STATUS)

    def _finish_preview(self, job: PreviewJob) -> None:
        request = job.request
        selection = self._preview_selection()
        result = job.result
        if result is None or job.cancellation_requested:
            if not self._preview_state.accepts(request, selection):
                return
            if request.adaptive_from is not None:
                self._preview_state.finish_adaptive()
                if job.cancellation_requested:
                    self._report_operation("Preview update cancelled.")
                else:
                    self._report_render_failure("Preview update failed.", job)
                return
            if request.crop_grid is not None:
                self._restore_crop_preview()
                if job.cancellation_requested:
                    self._report_operation("Crop preview cancelled.")
                else:
                    self._report_render_failure("Crop preview failed.", job)
                return
            self._clear_preview()
            self.progress.setValue(0)
            if job.cancellation_requested:
                self._report_operation("Preview cancelled.")
            else:
                self._report_render_failure("Preview failed.", job)
                self._refresh(self.panels.currentIndex().row())
            return

        overview = self._preview_state.complete(request, selection, result)
        if overview is None:
            return
        self.layer_view_bar.set_report(result.layers)
        self._scene_view_only = False
        if request.crop_grid is not None:
            self.preview_title.setText("Crop Preview")
            self._update_preview_view()
            self._set_running()
            if self.pages.currentIndex() == _PREVIEW:
                self.viewport.focus_crop()
            self._report_operation(
                "Arrows move the crop. Shift+arrows resize. Ctrl+arrows pan. Esc cancels."
            )
            return

        self._refit_offers.picture(overview)
        self.preview_settings.set_field(overview.field)
        self.preview_title.setText("Visual Preview" if overview.visual_only else "Preview")
        self._update_preview_view()
        self._layer_controls()
        self.progress.setValue(100)
        frame = overview.frame
        width, height = frame.size
        layer = overview.selection.layer
        label = (
            "Visual sky preview (sRGB)" if overview.visual_only else f"{layer.capitalize()} preview"
        )
        text = (
            f"{label} · {width} × {height} samples."
            if frame.has_coverage
            else "No coverage at this preview resolution."
        )
        if layer == "sky" and not frame.has_coverage:
            if job.project.auto_frame_preview:
                text += " Try a smaller selection or choose a sky grid in Mosaic Settings."
            else:
                text += " Enable Auto Frame or choose a grid that covers the sky panels."
        if frame.common_coverage is not None:
            text += f" Both layers cover {int(frame.common_coverage.sum()):,} preview samples."
        self._report_operation(text)
        if result.photo is not None:
            for line in result.photo.lines():
                self.command_panel.append_summary(line)
        if result.tonal is not None:
            # The preview names only the largest step; exports list more and the notes.
            for line in result.tonal.lines(worst=1, notes=False):
                self.command_panel.append_summary(line)
        if frame.star_color is not None:
            self.command_panel.append_summary(frame.star_color.line())
        reported = self._halpha_left_out()
        self._halpha_checked = job.project, frame.halpha_report
        if self._halpha_left_out() != reported:
            self._refresh(self.panels.currentIndex().row())
        self._append_halpha(frame.halpha_report)
        self._view_changed()

    def _finish_foreground_check(self, job: ForegroundJob) -> None:
        self._keep_mask_displays(job.project, job.displays)
        # Pictures a cancelled check did not reach are read in the background instead.
        sources = [job.project.panels[index].source for index in job.indices]
        self._thumbnails_tried.difference_update(
            {(source.path, source.fingerprint) for source in sources} - self._mask_displays.keys()
        )
        self._start_mask_thumbnails()
        if job.result is None or job.cancellation_requested:
            self._mask_job_status(job)
            return
        project, problems = job.result
        if job.after_add:
            if job.indices[:1] == (0,):
                # A new project starts in the mode its panels suggest, within the same edit.
                project = replace(project, workflow=detect_workflow(project))
            if self._history.complete_edit(job.project, project):
                self._revision += 1
        else:
            self._commit_project(project, "Check Foreground")
        self._refresh(self.panels.currentIndex().row())
        self.progress.setValue(100)
        if problems:
            self._report_operation(
                f"Foreground check failed for {len(problems)} panel(s).", detail=problems[0]
            )
        else:
            self._report_operation(f"Checked {len(job.indices)} panel(s) for foreground.")
        if self.project.workflow == "sky-ground":
            self._launch_auto_masks(job.indices)
        if not self._is_running():
            self._advance_workflow()

    def _workflow_facts(self) -> WorkflowFacts:
        running = (
            set(self.job.indices)
            if isinstance(self.job, PlateSolveJob) and self.job.indices is not None
            else set()
        )
        panels = []
        for index, panel in enumerate(self.project.panels):
            solve: SolveState
            if index in running:
                solve = "running"
            elif (outcome := self._solve_outcomes.get(index)) is not None:
                solve = "solved" if outcome.sidecar is not None else "failed"
            elif panel.source.path in self._skipped_solves or (
                panel.source.path not in self._auto_solve_paths
            ):
                solve = "skipped"
            else:
                solve = "none"
            panels.append(panel_facts(panel, self._panel_inspection(index), solve))
        return WorkflowFacts(
            tuple(panels),
            solver_ready(load_plate_solve_settings()),
            bool(self._auto_solve_paths),
            catalog_ready=catalog_ready(load_star_catalog_folder()),
        )

    def _workflow_state(self) -> WorkflowState:
        return workflow_state(self.project, self._workflow_facts())

    def _refresh_workflow_chrome(
        self, state: WorkflowState, *, ready: bool, has_frame: bool
    ) -> None:
        count = len(self.project.panels)
        mode = "Sky + Ground" if self.project.workflow == "sky-ground" else "Simple"
        alignment = self.project.current_alignment()
        aligned = alignment is not None and any(p.status != "unplaced" for p in alignment.panels)

        align_state: Literal["neutral", "active", "done"] = "neutral"
        if count == 0:
            states: tuple[StepState, StepState, StepState] = ("active", "pending", "pending")
            hint = "Add panels or open a project to begin."
            align_summary = ""
        elif state.step in ("complete-optics", "solve"):
            states = ("active", "pending", "pending")
            hint = (
                "Solving sky panels…"
                if state.step == "solve"
                else "Complete camera optics or solve panels."
            )
            align_summary = "Waiting on solve"
        elif state.step == "align" and not aligned:
            states = ("done", "active", "pending")
            hint = "Next: click Align to register panels."
            align_summary = "Ready to align"
            align_state = "active"
        elif aligned or ready or has_frame:
            states = ("done", "done", "active")
            hint = (
                "Preview ready — adjust settings or Export Mosaic."
                if has_frame
                else "Next: open Preview to inspect and export."
            )
            align_summary = "Aligned" if aligned else "Ready to preview"
            align_state = "done" if aligned else "active"
        else:
            states = ("active", "pending", "pending")
            hint = "Check panel links and masks."
            align_summary = "Not aligned"

        self._stepper.set_states(states, hint, panel_count=count)
        self._sidebar_summary.update_summary(
            mode=mode, panel_count=count, align_status=align_summary, align_state=align_state
        )

    def _solve_info_state(self) -> tuple[WorkflowState, WorkflowFacts]:
        facts = self._workflow_facts()
        panels = tuple(
            replace(item, solve="none" if item.solve == "skipped" else item.solve)
            for item in facts.panels
        )
        manual_facts = replace(facts, panels=panels, auto_solve=True)
        return workflow_state(self.project, manual_facts), manual_facts

    def _refresh_solve_info_action(self, state: WorkflowState) -> None:
        if not hasattr(self, "solve_info_action"):
            return
        if not (state.missing_optics or state.to_solve):
            state, _facts = self._solve_info_state()
        enabled = (
            not self._is_running()
            and self._preview_state.crop is None
            and bool(state.missing_optics or state.to_solve)
        )
        self.solve_info_action.setEnabled(enabled)
        if hasattr(self, "solve_info_link"):
            self.solve_info_link.setVisible(enabled)

    def _refresh_align_highlight(self, state: WorkflowState) -> None:
        if not hasattr(self, "align_button"):
            return
        highlight = state.step == "align" and self.align_button.isEnabled()
        changed = (
            self.align_button.isDefault() != highlight
            or bool(self.align_button.property("primary")) != highlight
        )
        self.align_button.setDefault(highlight)
        self.align_button.setProperty("primary", highlight)
        self.align_button.setToolTip(_ALIGN_NEXT_TOOLTIP if highlight else _ALIGN_TOOLTIP)
        self._sync_button_icon(self.align_button)
        if changed:
            repolish(self.align_button)
            if highlight:
                self.status.setText(_ALIGN_NEXT_STATUS)

    def _advance_workflow(self) -> None:
        facts = self._workflow_facts()
        state = workflow_state(self.project, facts)
        self._refresh_align_highlight(state)
        self._refresh_solve_info_action(state)
        if (
            self._close_after_job
            or self._is_running()
            or self._inspection_job is not None
            or self._preview_state.crop is not None
        ):
            return
        if state.step == "complete-optics" and not self._solve_info_offered:
            self._solve_info_offered = True
            self._open_solve_info_dialog(state, facts)
            return
        if state.step == "solve":
            self._start_plate_solve(indices=state.to_solve)

    def _complete_solve_info(self) -> None:
        if self._is_running() or self._preview_state.crop is not None:
            return
        state, facts = self._solve_info_state()
        if not (state.missing_optics or state.to_solve):
            return
        self._open_solve_info_dialog(state, facts)

    def _open_solve_info_dialog(self, state: WorkflowState, facts: WorkflowFacts) -> None:
        rows = camera_rows(state, facts)
        if not rows:
            return
        options = load_plate_solve_settings()
        dialog = SolveInfoDialog(rows, options, self)
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            new_options = dialog.solve_options() if accepted else None
            new_optics = dialog.optics() if accepted else {}
        finally:
            dialog.deleteLater()
        if not accepted:
            self._skipped_solves.update(
                self.project.panels[index].source.path
                for index in (*state.missing_optics, *state.to_solve)
            )
            self._auto_solve_paths.clear()
            self._report_operation(
                "Plate solve skipped; Align uses star links and its own anchor solves."
            )
            self._refresh(self.panels.currentIndex().row())
            self._advance_workflow()
            return
        if new_options is not None:
            try:
                save_plate_solve_settings(new_options)
            except OSError as error:
                self._error("Could not save plate solve settings", error)
                return
        if new_optics:
            previous_panels = self.project.panels
            panels = list(previous_panels)
            for index, optics in new_optics.items():
                panel = panels[index]
                panels[index] = replace(panel, optics=panel.optics.with_overrides(optics))
            if self._commit_project(
                replace(self.project, panels=tuple(panels)), "Complete Plate Solve Info"
            ):
                if self._inspected_panels is previous_panels:
                    self._inspected_panels = self.project.panels
                if self._solved_panels is previous_panels:
                    self._solved_panels = self.project.panels
            self._refresh(self.panels.currentIndex().row())
        for index in (*state.missing_optics, *state.to_solve):
            path = self.project.panels[index].source.path
            self._skipped_solves.discard(path)
            self._auto_solve_paths.add(path)
        self._advance_workflow()

    def _open_last_export_folder(self) -> None:
        if self._last_export_path is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_export_path.parent)))

    @Slot(bool)
    def _on_theme_switch_toggled(self, dark: bool) -> None:
        target = self._theme_actions["Dark" if dark else "Light"]
        if not target.isChecked():
            target.trigger()

    def _refresh_theme_icons(self) -> None:
        with QSignalBlocker(self.theme_switch):
            self.theme_switch.setChecked(self._theme_actions["Dark"].isChecked())
        self.theme_switch.update()
        self.navigation.refresh_icons()
        self.viewport.refresh_icons()
        self.preview_settings.refresh_icons()
        self.panel_inspector.refresh_icons()
        self.open_button.setIcon(ui_icon("open", size=14))
        self._sync_button_icon(self.add_button)
        self._sync_button_icon(self.align_button)
        self.panel_button.setIcon(ui_icon("settings", size=14))
        self.panel_inspector_toggle.setIcon(ui_icon("inspector", size=14))
        self.edit_crop_button.setIcon(ui_icon("crop", size=14))
        self.settings_button.setIcon(ui_icon("settings", size=14))
        self._sync_button_icon(self.preview_button)
        self._sync_button_icon(self.start_button)
        self.command_toggle.setIcon(ui_icon("terminal", size=14))
        self.open_export_folder_button.setIcon(ui_icon("open", size=14))

    def _finish_mask_editor(self, job: MaskEditorJob) -> None:
        if job.display is not None:
            self._keep_mask_displays(job.project, {job.index: job.display})
        if job.result is None or job.cancellation_requested:
            self._mask_job_status(job)
            return
        if self._close_after_job:
            self._report_operation("Sky mask editing cancelled.")
            return
        self.progress.setValue(100)
        panel = self.project.panels[job.index]
        self.status.setText(f"Edit the sky mask for {panel.source.path.name}.")
        self._close_inline_editors(return_to_panels=False)
        view = MaskEditorView(
            panel.source.path.name,
            job.result,
            proposed=job.propose,
            attached=panel.sky_mask is not None,
            parent=self._mask_studio_page,
        )
        revision = self._revision
        self._mask_editor_context = (job.index, revision, job.result.saved)
        view.applied.connect(self._commit_inline_mask)
        view.cancelled.connect(lambda: self._close_inline_editor("Sky mask editing cancelled."))
        self.active_mask_editor = view
        self._mask_studio_layout.addWidget(view)
        self.navigation.setEnabled(False)
        self.pages.setCurrentIndex(_MASK_STUDIO)
        self._refresh_history_actions()

    def _commit_inline_mask(self) -> None:
        view = self.active_mask_editor
        context = self._mask_editor_context
        if view is None or context is None:
            return
        index, revision, saved_mask = context
        mask = view.result_mask
        self._close_inline_editors(return_to_panels=True)
        if revision != self._revision or not (0 <= index < len(self.project.panels)):
            self._report_operation("Sky mask editing cancelled.")
            return
        panel = self.project.panels[index]
        if (panel.sky_mask is not None and mask is not None and mask == saved_mask) or (
            panel.sky_mask is None and mask == panel.source_mask and panel.mask_state is None
        ):
            self._report_operation("Sky mask kept.")
            return
        message = "Sky mask applied." if mask is not None else "Sky mask removed."
        previous = panel.source_mask.sky_fingerprint if panel.source_mask is not None else None
        current = mask.sky_fingerprint if mask is not None else None
        if panel.wcs_sidecar is not None and (panel.sky_mask is not None or previous != current):
            message += " Recompute or clear the WCS sidecar for the new mask revision."
        override = panel.foreground_override
        if override == "sky-only" and mask is not None and FOREGROUND in mask.labels:
            override = None
        self._update_panel(
            index,
            replace(
                panel,
                source_mask=mask,
                sky_mask=None,
                foreground_override=override,
                mask_state=None,
            ),
            summary=message,
            label="Edit Sky Mask",
        )

    def _mask_job_status(
        self, job: ForegroundJob | AutoMaskJob | MaskEditorJob | ControlPointJob
    ) -> None:
        self.progress.setValue(0)
        name = job.label.capitalize()
        if job.cancellation_requested:
            self._report_operation(f"{name} cancelled.")
        else:
            self._report_operation(f"{name} failed.", detail=job.error or "No result was returned.")

    def _cancel(self) -> None:
        if self.job is not None:
            self.job.cancel()
            self._show_held_title()
            self.cancel_button.setEnabled(False)
            self.status.setText(f"Cancelling {self.job.label}…")
            if isinstance(self.job, PlateSolveJob):
                self._set_solve_summary("Cancelling Plate Solve…")
        else:
            self.command_panel.cancel()

    @Slot()
    def _report_lost_worker(self) -> None:
        if self._worker_loss_shown or self._close_after_job:
            return
        self._worker_loss_shown = True
        self._report_operation("The preview process stopped. Previews run in the window.")

    def _report_operation(self, summary: str, *, detail: str = "") -> None:
        if not self._is_running():
            self._show_job_progress(False)
        message = f"{summary} {detail}" if detail else summary
        self.status.setText(message)
        self.command_panel.append_summary(summary)

    def _report_render_failure(
        self, summary: str, job: ExportReviewJob | MosaicJob | PreviewJob
    ) -> None:
        requirement = job.calibration_requirement
        if requirement is not None:
            self._report_operation(f"{summary} {_CALIBRATION_GUIDANCE[requirement]}")
        else:
            self._report_operation(summary, detail=job.error or "No result was returned.")

    def _error(self, title: str, error: Exception) -> None:
        self.command_panel.append_summary(f"{title}.")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(str(error))
        box.exec()
        box.deleteLater()

    def _finish_close_if_ready(self) -> None:
        if (
            self._close_after_job
            and not self._is_running()
            and self._inspection_job is None
            and self._enhancement_status_job is None
            and self._detail_job is None
            and self._scene_detail_job is None
            and self._thumbnail_job is None
        ):
            self._close_after_job = False
            QTimer.singleShot(0, self.close)

    def closeEvent(self, event: QCloseEvent) -> None:
        if (
            self._is_running()
            or self._inspection_job is not None
            or self._enhancement_status_job is not None
            or self._detail_job is not None
            or self._scene_detail_job is not None
            or self._thumbnail_job is not None
        ):
            self._close_after_job = True
            self._preview_timer.stop()
            self._settings_preview_timer.stop()
            self._adaptive_timer.stop()
            self._detail_timer.stop()
            self._preview_client.begin_close()
            self._cancel()
            if self._inspection_job is not None:
                self._inspection_job.cancel()
            if self._enhancement_status_job is not None:
                self._enhancement_status_job.cancel()
            if self._thumbnail_job is not None:
                self._thumbnail_job.cancel()
            if self._detail_job is not None:
                self._detail_job.cancel()
            if self._scene_detail_job is not None:
                self._scene_detail_job.cancel()
            event.ignore()
        elif self._confirm_discard():
            self._preview_timer.stop()
            self._settings_preview_timer.stop()
            self._adaptive_timer.stop()
            self._detail_timer.stop()
            self._solve_timer.stop()
            self._activity_timer.stop()
            app = QApplication.instance()
            if isinstance(app, QApplication):
                with suppress(RuntimeError):
                    app.focusChanged.disconnect(self._remember_workspace_focus)
            self._save_workspace()
            self.viewport.release_opengl()
            self._set_project(_empty_project(), None)
            self._preview_client.close()
            event.accept()
        else:
            self._preview_client.cancel_close()
            self._pending_preview = False  # closing has cancelled its predecessor for good
            self._show_held_title()
            event.ignore()
            self._start_panel_inspection()
            self._start_enhancement_status()
