"""Run blocking desktop jobs on Qt worker threads."""

import logging
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from threading import Event
from time import monotonic

import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import QObject, QThread, Signal

from astromosaic.alignment.graph import PanelGraph, build_panel_graph
from astromosaic.astrometry.solve import SolveOptions, SolveStep
from astromosaic.astrometry.solve_budget import SolveBudget
from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.core.masks import MASK_EDGE, SKY, UNCLASSIFIED, SourceMask
from astromosaic.display import (
    DEFAULT_MIDTONES,
    DisplayFrame,
    normalize_preview,
    normalize_tile,
    stretch_rgba,
)
from astromosaic.external.rc_astro import RcAstroUnavailable, find_executable, probe
from astromosaic.io import open_panel
from astromosaic.io.fits import open_fits_sky_mask
from astromosaic.io.output_format import DEFAULT_PHOTO, PhotoOptions
from astromosaic.photometry.photo import PhotoTone
from astromosaic.pipeline.alignment import AlignOptions, AlignResult, align_project
from astromosaic.pipeline.gpu_scene import GpuDetail, GpuScene
from astromosaic.pipeline.ground_align import GroundAlignResult, align_ground
from astromosaic.pipeline.masking import (
    DETECTION_EDGE,
    MATCHING_EDGE,
    read_thumbnail,
    suggest_foreground,
)
from astromosaic.pipeline.mosaic import (
    MosaicResult,
    PreviewFrame,
    RenderSpec,
    SkyCalibrationError,
    SkyCalibrationRequirement,
)
from astromosaic.pipeline.preview_request import (
    Answer,
    DetailRequest,
    GridsRequest,
    LayerRequest,
    Picture,
    Request,
    run_request,
)
from astromosaic.pipeline.project_enhancement import (
    EnhanceReport,
    PanelEnhancementState,
    enhance_project,
    panel_enhancement_states,
)
from astromosaic.pipeline.scene_render import SceneRenderer
from astromosaic.pipeline.sky_ground import (
    apply_mask_estimates,
    estimate_panel_masks,
    panel_mask_estimate,
)
from astromosaic.storage.project import (
    FileReference,
    Layer,
    MosaicProject,
    PanelInspection,
    PanelSolveOutcome,
    ProjectPanel,
    inspect_project_panel,
    load_project,
    panels_needing_wcs,
    render_project,
    render_project_composition_photo,
    render_project_layer,
    render_project_photo,
    solve_project_panels,
)
from astromosaic.ui.export_review import ExportDescription, ExportRequest
from astromosaic.ui.preview_client import PreviewClient, WorkerUnavailable
from astromosaic.ui.preview_state import PreviewOverview, PreviewRequest, PreviewResult


class BackgroundJob[Result](QThread):
    progress = Signal(object, object)
    stage_changed = Signal(str)
    worker_lost = Signal()
    label = "job"
    progress_label = "Processing"
    progress_units = "pixels"

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.result: Result | None = None
        self.error: str | None = None
        self.calibration_requirement: SkyCalibrationRequirement | None = None
        self.cancelled = False
        self._cancel = Event()
        self._last_update = 0.0

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancellation_requested(self) -> bool:
        return self._cancel.is_set()

    def _progress(self, done: int, total: int) -> None:
        now = monotonic()
        if done == total or now - self._last_update >= 0.05:
            self._last_update = now
            self.progress.emit(done, total)

    def run(self) -> None:
        try:
            self.result = self.perform(
                JobContext(self._cancel.is_set, self._progress, on_stage=self.stage_changed.emit)
            )
        except MosaicCancelled:
            self.cancelled = True
        except (OSError, RuntimeError, ValueError) as error:
            self.error = str(error)
            if isinstance(error, SkyCalibrationError):
                self.calibration_requirement = error.requirement
        except Exception as error:
            logging.getLogger(__name__).error("Unexpected job error (%s).", type(error).__name__)
            self.error = f"Unexpected job error ({type(error).__name__})."

    def _answer(
        self,
        client: PreviewClient | None,
        request: Request,
        context: JobContext,
        on_picture: Picture | None = None,
    ) -> Answer:
        if client is not None and client.available:
            try:
                return client.run(request, context, on_picture)
            except WorkerUnavailable:
                self.worker_lost.emit()
        return run_request(request, context, on_picture)

    def perform(self, context: JobContext) -> Result:
        raise NotImplementedError


class _ProjectJob[Result](BackgroundJob[Result]):
    def __init__(self, project: MosaicProject, parent: QObject) -> None:
        super().__init__(parent)
        self.project = project


def file_statuses(project: MosaicProject, context: JobContext) -> dict[FileReference, str]:
    statuses: dict[FileReference, str] = {}
    for panel in project.panels:
        for _role, ref in panel.references():
            context.check_cancelled()
            statuses[ref] = ref.status()
    return statuses


class PanelInspectionJob(_ProjectJob[tuple[PanelInspection, ...]]):
    """Read and validate lightweight panel metadata off the UI thread."""

    def __init__(self, project: MosaicProject, parent: QObject) -> None:
        super().__init__(project, parent)
        self.statuses: dict[FileReference, str] = {}

    def perform(self, context: JobContext) -> tuple[PanelInspection, ...]:
        inspections = tuple(inspect_project_panel(panel, context) for panel in self.project.panels)
        self.statuses = file_statuses(self.project, context)
        return inspections


class ProjectOpenJob(BackgroundJob[MosaicProject]):
    """Load a project file and check its panel references off the UI thread."""

    label = "project open"

    def __init__(self, path: Path, parent: QObject) -> None:
        super().__init__(parent)
        self.path = path
        self.statuses: dict[FileReference, str] = {}

    def perform(self, context: JobContext) -> MosaicProject:
        context.check_cancelled()
        project = load_project(self.path)
        self.statuses = file_statuses(project, context)
        context.check_cancelled()
        return project


class RecentCheckJob(BackgroundJob[tuple[Path, ...]]):
    """Find recent project paths that are no longer files."""

    label = "recent projects check"
    progress_label = "Checking projects"
    progress_units = "projects"

    def __init__(self, paths: tuple[Path, ...], parent: QObject) -> None:
        super().__init__(parent)
        self.paths = paths

    def perform(self, context: JobContext) -> tuple[Path, ...]:
        missing = []
        for count, path in enumerate(self.paths, start=1):
            context.check_cancelled()
            if not path.is_file():
                missing.append(path)
            if context.on_progress is not None:
                context.on_progress(count, len(self.paths))
        context.check_cancelled()
        return tuple(missing)


class EnhancementStatusJob(_ProjectJob[tuple[PanelEnhancementState, ...]]):
    """Evaluate per-panel RC Astro enhancement status off the UI thread."""

    def perform(self, context: JobContext) -> tuple[PanelEnhancementState, ...]:
        return tuple(panel_enhancement_states(self.project, context))


class EnhanceJob(BackgroundJob[tuple[MosaicProject, EnhanceReport]]):
    """Build missing RC Astro enhancement cache entries for a project."""

    label = "RC Astro enhancement"
    progress_label = "Enhancing panels"
    progress_units = "panels"

    def __init__(
        self,
        project: MosaicProject,
        executable: Path | None,
        device: str | None,
        parent: QObject,
        indices: tuple[int, ...] | None = None,
    ) -> None:
        super().__init__(parent)
        self.project = project
        self.executable = executable
        self.device = device
        self.indices = indices

    def perform(self, context: JobContext) -> tuple[MosaicProject, EnhanceReport]:
        found = find_executable(self.executable)
        if found is None:
            raise RcAstroUnavailable("The RC Astro CLI was not found.")
        setup = probe(found)
        return enhance_project(
            self.project,
            setup,
            context,
            indices=self.indices,
            device=self.device,
        )


class PanelIntakeJob(BackgroundJob[tuple[FileReference, ...]]):
    """Check the complete drop before committing a project edit."""

    label = "panel intake"
    progress_label = "Checking panels"
    progress_units = "files"

    def __init__(self, paths: tuple[Path, ...], parent: QObject) -> None:
        super().__init__(parent)
        self.paths = paths

    def perform(self, context: JobContext) -> tuple[FileReference, ...]:
        sources = []
        for count, path in enumerate(self.paths, start=1):
            context.check_cancelled()
            try:
                source = FileReference.capture(path)
                with open_panel(source.path):
                    pass
                if source.status() != "Ready":
                    raise ValueError("The input changed during the check.")
            except (OSError, ValueError) as error:
                raise ValueError(f"Cannot read {path.name}. {error}") from error
            sources.append(source)
            if context.on_progress is not None:
                context.on_progress(count, len(self.paths))
        context.check_cancelled()
        return tuple(sources)


class PanelRelinkJob(PanelIntakeJob):
    """Check the camera RAW file that replaces the source of one panel."""

    label = "panel relink"
    progress_label = "Checking panel"

    def __init__(self, index: int, path: Path, parent: QObject) -> None:
        super().__init__((path,), parent)
        self.index = index


class ExportReviewJob(BackgroundJob[ExportDescription]):
    label = "export review"

    def __init__(self, request: ExportRequest, parent: QObject) -> None:
        super().__init__(parent)
        self.request = request

    def perform(self, context: JobContext) -> ExportDescription:
        return self.request.review(context)


class PlateSolveJob(_ProjectJob[None]):
    solve_progress = Signal(int, str)
    batch_progress = Signal(str)
    label = "plate solve"
    _eligibility_percent = 10

    def __init__(
        self,
        project: MosaicProject,
        options: SolveOptions,
        directory: Path,
        parent: QObject,
        *,
        selected_panel: int | None = None,
        indices: tuple[int, ...] | None = None,
    ) -> None:
        if selected_panel is not None and indices is not None:
            raise ValueError("Pass either selected_panel or indices, not both.")
        super().__init__(project, parent)
        self.options = options
        self.directory = directory
        self.selected_panel = selected_panel
        self.indices = indices
        self.batch_budget = (
            SolveBudget.begin(options.job_seconds, scope="job")
            if options.job_seconds is not None
            else None
        )
        self.queued_at = monotonic()
        self.queue_seconds = self.eligibility_seconds = self.elapsed_seconds = 0.0
        self.total = 0
        self.scope = (
            1
            if selected_panel is not None
            else len(indices)
            if indices is not None
            else len(project.sky_indices())
        )
        self.reused: int | None = None
        self.outcomes: list[PanelSolveOutcome] = []

    def summary(self, *, active: int | None = None) -> str:
        if self.reused is None:
            return f"WCS eligibility scan incomplete · {self.scope} unprocessed."
        solved = sum(outcome.sidecar is not None for outcome in self.outcomes)
        completed = len(self.outcomes)
        remaining = self.total - completed
        counts = f"{self.reused} reused · {solved} solved · {completed - solved} failed"
        if active is None:
            return f"{counts} · {remaining} unprocessed."
        name = self.project.panels[active].source.path.name
        return f"{counts} · {max(0, remaining - 1)} waiting · {name}"

    def _checking(self, checked: int, total: int) -> None:
        now = monotonic()
        if 0 < checked < total and now - self._last_update < 0.05:
            return
        self._last_update = now
        self.solve_progress.emit(
            self._eligibility_percent * checked // total,
            f"Plate Solve · Checking sky panels for reusable WCS ({checked:,} of {total:,})",
        )
        self.batch_progress.emit(f"Checking WCS eligibility · {checked} of {total} checked.")

    def _panel_progress(self, ordinal: int, index: int, percent: int, phase: str) -> None:
        progress = self._eligibility_percent + (
            (100 - self._eligibility_percent) * (100 * ordinal + percent) // (100 * self.total)
        )
        name = self.project.panels[index].source.path.name
        self.solve_progress.emit(
            progress, f"Plate Solve · Panel {ordinal + 1:,} of {self.total:,} · {name}\n{phase}"
        )
        self.batch_progress.emit(self.summary(active=index))

    def _solve_step(self, ordinal: int, index: int, step: SolveStep) -> None:
        if step.phase == "publish":
            self._panel_progress(ordinal, index, 75, "Saving validated WCS…")
            return
        offset, label = {
            "prepare": (0, "Preparing {backend}"),
            "search": (1, "Searching with {backend}"),
            "validate": (2, "Validating {backend} result"),
        }[step.phase]
        backend = "Gaia DR3" if step.stage == "gaia-dr3" else "ASTAP"
        method = {"hinted": "Hinted", "blind": "Blind", "fov-recovery": "Field-of-view recovery"}
        description = label.format(backend=backend)
        if name := method.get(step.method or ""):
            description += f" · {name}"
        # Within a panel, preparation and publication each have one quarter.
        # The middle half covers preparation, search and validation of the planned attempts.
        percent = 25 + 50 * (3 * (step.attempt - 1) + offset) // (3 * step.attempts)
        self._panel_progress(ordinal, index, percent, f"{description}…")

    def perform(self, context: JobContext) -> None:
        started = monotonic()
        self.queue_seconds = started - self.queued_at
        if self.batch_budget is not None:
            context = self.batch_budget.context(context)
        try:
            try:
                context.check_cancelled()
                if self.selected_panel is not None:
                    indices: tuple[int, ...] = (self.selected_panel,)
                elif self.indices is not None:
                    indices = self.indices
                else:
                    indices = panels_needing_wcs(self.project, context, on_inspected=self._checking)
                context.check_cancelled()
            finally:
                self.eligibility_seconds = monotonic() - started
            self.total = len(indices)
            self.reused = self.scope - self.total
            for outcome in solve_project_panels(
                self.project,
                indices,
                self.options,
                self.directory,
                context,
                job_budget=self.batch_budget,
                on_started=partial(
                    self._panel_progress, percent=0, phase="Reading image and solve hints…"
                ),
                on_step=self._solve_step,
            ):
                self.outcomes.append(outcome)
        finally:
            self.elapsed_seconds = monotonic() - self.queued_at


class MosaicJob(_ProjectJob[MosaicResult]):
    label = "mosaic"
    progress_label = "Rendering"

    def __init__(
        self,
        project: MosaicProject,
        destination: Path,
        parent: QObject,
        layer: Layer = "sky",
        *,
        band: str | None = None,
        photo_grid: RenderSpec | None = None,
        photo_tone: PhotoTone | None = None,
        photo_options: PhotoOptions = DEFAULT_PHOTO,
        alpha_destination: Path | None = None,
        renderer: SceneRenderer | None = None,
        split_export: bool = False,
        star_catalog: Path | None = None,
    ) -> None:
        """``renderer`` may draw a layered photo; close it with `close_renderer` at the end.

        ``split_export`` lets a large CPU export use several processes.
        """
        super().__init__(project, parent)
        self.renderer = renderer
        self.destination = destination
        self.layer = layer
        self.band = band
        self.photo_grid = photo_grid
        self.photo_tone = photo_tone
        self.photo_options = photo_options
        self.alpha_destination = alpha_destination
        self.split_export = split_export
        self.star_catalog = star_catalog

    def perform(self, context: JobContext) -> MosaicResult:
        context = replace(
            context, split_export=self.split_export, star_catalog=self.star_catalog
        )
        if self.photo_grid is not None and self.layer in ("composition", "ground"):
            return render_project_composition_photo(
                self.project,
                self.destination,
                context,
                tone=self.photo_tone,
                layer=self.layer,
                alpha_destination=self.alpha_destination,
                renderer=self.renderer,
                options=self.photo_options,
            )
        if self.photo_grid is not None:
            return render_project_photo(
                self.project,
                self.destination,
                context,
                band=self.band,
                grid=self.photo_grid,
                tone=self.photo_tone,
                options=self.photo_options,
            )
        if self.layer == "sky" and self.band is None:
            return render_project(self.project, self.destination, context)
        return render_project_layer(
            self.project,
            self.layer,
            self.destination,
            context,
            band=self.band,
            alpha_destination=self.alpha_destination,
        )


    def close_renderer(self) -> str | None:
        """Close the renderer on the GUI thread; what drew the export, when there was one."""
        renderer, self.renderer = self.renderer, None
        if renderer is None:
            return None
        renderer.close()
        if self.result is None:
            return None
        if self.result.cpu_reason is not None:
            return self.result.cpu_reason
        return {
            "gpu": f"The picture was drawn on the GPU with {renderer.name}.",
            "gpu+cpu": "The picture was drawn on the GPU until it failed, then on the CPU.",
        }.get(
            self.result.backend,
            "The picture was drawn on the CPU: it is small, or the GPU could not draw it.",
        )


class PreviewJob(_ProjectJob[PreviewResult]):
    proxy_ready = Signal(object, bool)
    label = "preview"
    progress_label = "Previewing"

    def __init__(
        self,
        request: PreviewRequest,
        parent: QObject,
        *,
        adaptive_edge: int | None = None,
        resolution_scale: int = 100,
        gpu_scene: bool = False,
        client: PreviewClient | None = None,
        star_catalog: Path | None = None,
    ) -> None:
        super().__init__(request.selection.project, parent)
        self.star_catalog = star_catalog
        self.request = request
        self.adaptive_edge = adaptive_edge
        self.resolution_scale = resolution_scale
        self.gpu_scene = gpu_scene
        self.client = client

    def _publish_proxy(self, preview: PreviewFrame) -> None:
        self.proxy_ready.emit(normalize_preview(preview), preview.visual_only)

    def perform(self, context: JobContext) -> PreviewResult:
        selection = self.request.selection
        crop_grid = self.request.crop_grid
        adaptive = self.request.adaptive_from
        request = LayerRequest(
            self.project,
            selection.layer,
            band=selection.band,
            view=selection.view,
            adaptive_edge=self.adaptive_edge,
            resolution_scale=self.resolution_scale,
            grid=adaptive.grid if adaptive is not None else crop_grid,
            inspect_crop=crop_grid is not None,
            gpu_scene=self.gpu_scene,
            proxies=adaptive is None or selection.layer != "sky",
            star_catalog=self.star_catalog,
        )
        preview = self._answer(self.client, request, context, self._publish_proxy)
        assert isinstance(preview, PreviewFrame)
        frame = normalize_preview(preview)
        context.check_cancelled()
        return PreviewResult(
            frame,
            visual_only=preview.visual_only,
            fitted_grid=preview.fitted_grid,
            suggested_crop=preview.suggested_crop,
            suggested_rotation=preview.suggested_rotation,
            level=preview.level,
            field=preview.field,
            photo=preview.photo,
            overview_edge=self.adaptive_edge or 0,
            tonal=preview.tonal,
            outlines=preview.outlines,
            layers=preview.layers,
            steps=preview.steps,
        )


class PreviewDetailJob(_ProjectJob[DisplayFrame]):
    def __init__(
        self,
        overview: PreviewOverview,
        parent: QObject,
        window: Region,
        *,
        client: PreviewClient | None = None,
        star_catalog: Path | None = None,
    ) -> None:
        super().__init__(overview.selection.project, parent)
        self.star_catalog = star_catalog
        self.overview = overview
        self.window = window
        self.client = client

    def perform(self, context: JobContext) -> DisplayFrame:
        selection = self.overview.selection
        levels = self.overview.frame.tone_levels
        assert levels is not None
        request = DetailRequest(
            self.project,
            selection.layer,
            band=selection.band,
            view=selection.view,
            grid=self.overview.grid,
            window=self.window,
            star_catalog=self.star_catalog,
        )
        frame = self._answer(self.client, request, context)
        assert isinstance(frame, PreviewFrame)
        display = normalize_preview(
            frame, levels=levels, shadows=self.overview.frame.shadow_level
        )
        context.check_cancelled()
        return display


class SceneDetailJob(BackgroundJob[GpuDetail]):
    """Build the GPU viewer's detail node grids for a close view (R4a)."""

    label = "GPU detail grids"

    def __init__(
        self,
        scene: GpuScene,
        window: Region,
        step: int,
        parent: QObject,
        *,
        client: PreviewClient | None = None,
    ) -> None:
        super().__init__(parent)
        self.scene = scene
        self.window = window
        self.step = step
        self.client = client

    def perform(self, context: JobContext) -> GpuDetail:
        request = GridsRequest(self.scene.scene_id, self.window, self.step, self.scene)
        detail = self._answer(self.client, request, context)
        assert isinstance(detail, GpuDetail)
        return detail


def _panel_thumbnail(
    panel: ProjectPanel, edge: int, budget: int, context: JobContext
) -> tuple[Tile, tuple[int, int]]:
    context.check_cancelled()
    with open_panel(panel.source.path, max_tile_bytes=budget) as source:
        descriptor = source.descriptor
        if descriptor.fingerprint != panel.source.fingerprint:
            raise ValueError(f"Source file changed: {panel.source.path.name}")
        return read_thumbnail(source, edge, budget, context), (descriptor.width, descriptor.height)


def preview_display(thumb: Tile) -> NDArray[np.uint8]:
    """A grayscale display stretch of a thumbnail for the panel list's mask preview."""
    height, width = thumb.valid.shape
    rgba = stretch_rgba(normalize_tile(thumb, (width, height)), DEFAULT_MIDTONES / 100)
    return np.rint(rgba[..., :3].mean(axis=2)).astype(np.uint8)


class MaskThumbnailJob(_ProjectJob[dict[int, NDArray[np.uint8]]]):
    """Read small display images for the panel previews of a reopened project."""

    read = Signal(int, object)
    label = "mask thumbnails"
    progress_label = "Reading"
    progress_units = "panels"

    def __init__(self, project: MosaicProject, indices: tuple[int, ...], parent: QObject) -> None:
        super().__init__(project, parent)
        self.indices = indices

    def perform(self, context: JobContext) -> dict[int, NDArray[np.uint8]]:
        budget = self.project.render.working_bytes
        displays: dict[int, NDArray[np.uint8]] = {}
        for done, index in enumerate(self.indices):
            self.progress.emit(done, len(self.indices))
            panel = self.project.panels[index]
            try:
                thumb, _ = _panel_thumbnail(
                    panel, DETECTION_EDGE, budget, JobContext(context.is_cancelled)
                )
            except (OSError, ValueError):
                continue  # the Link and Mask columns already report unreadable sources
            display = preview_display(thumb)
            displays[index] = display
            self.read.emit(index, display)
        context.check_cancelled()
        return displays


class ForegroundJob(_ProjectJob[tuple[MosaicProject, tuple[str, ...]]]):
    label = "foreground check"
    progress_label = "Checking"
    progress_units = "panels"

    def __init__(
        self,
        project: MosaicProject,
        indices: tuple[int, ...],
        parent: QObject,
        *,
        after_add: bool = False,
    ) -> None:
        super().__init__(project, parent)
        self.indices = indices
        self.after_add = after_add
        self.displays: dict[int, NDArray[np.uint8]] = {}

    def perform(self, context: JobContext) -> tuple[MosaicProject, tuple[str, ...]]:
        panels = list(self.project.panels)
        problems = []
        budget = self.project.render.working_bytes
        for done, index in enumerate(self.indices, start=1):
            panel = panels[index]
            try:
                thumb, _ = _panel_thumbnail(
                    panel, DETECTION_EDGE, budget, JobContext(context.is_cancelled)
                )
                self.displays[index] = preview_display(thumb)
                panels[index] = replace(panel, foreground_suggestion=suggest_foreground(thumb))
            except (OSError, ValueError) as error:
                problems.append(f"{panel.source.path.name}: {error}")
            if context.on_progress is not None:
                context.on_progress(done, len(self.indices))
        context.check_cancelled()
        return replace(self.project, panels=tuple(panels)), tuple(problems)


class AutoMaskJob(_ProjectJob[MosaicProject]):
    """Estimate automatic sky masks; the window keeps the user's edited and attached masks."""

    label = "automatic sky masks"
    progress_label = "Estimated masks for"
    progress_units = "panels"

    def __init__(
        self,
        project: MosaicProject,
        indices: tuple[int, ...],
        parent: QObject,
        *,
        renew: bool = False,
    ) -> None:
        super().__init__(project, parent)
        self.indices = indices
        self.renew = renew
        self.problems: tuple[str, ...] = ()
        # Problems also hold hints about masks that were made; these panels got no estimate.
        self.failed: tuple[int, ...] = ()
        self.displays: dict[int, NDArray[np.uint8]] = {}

    def perform(self, context: JobContext) -> MosaicProject:
        estimates, self.problems = estimate_panel_masks(
            self.project, self.indices, context, self._keep_display
        )
        self.failed = tuple(index for index in self.indices if index not in estimates)
        return apply_mask_estimates(self.project, estimates)

    def _keep_display(self, index: int, thumb: Tile) -> None:
        self.displays[index] = preview_display(thumb)


class PanelLinksJob(_ProjectJob[PanelGraph]):
    """Detect stars on every sky panel and link the panels by star patterns."""

    label = "panel links"
    progress_label = "Detected stars in"
    progress_units = "panels"

    def perform(self, context: JobContext) -> PanelGraph:
        return build_panel_graph(self.project, self.project.render.working_bytes, context)


class AlignJob(_ProjectJob[AlignResult]):
    """Link, adjust and anchor the sky panels; the window saves the solution in the project."""

    label = "alignment"
    progress_label = "Detected stars in"
    progress_units = "panels"

    def __init__(
        self,
        project: MosaicProject,
        options: AlignOptions,
        parent: QObject,
        *,
        ground: bool = False,
    ) -> None:
        super().__init__(project, parent)
        self.options = options
        self.ground = ground
        self.ground_result: GroundAlignResult | None = None
        self.ground_error: str | None = None

    def perform(self, context: JobContext) -> AlignResult:
        budget = self.project.render.working_bytes
        result = align_project(self.project, self.options, budget, context)
        if self.ground and result.solution is not None:
            # The ground stage reads the sky solution computed above.
            aligned = replace(self.project, alignment=result.solution)
            try:
                self.ground_result = align_ground(aligned, budget, context)
            except (ValueError, OSError) as error:
                self.ground_error = str(error)
        return result


@dataclass(frozen=True, slots=True)
class MaskEditorFrame:
    image: DisplayFrame
    saved: SourceMask | None
    proposed: SourceMask | None
    attachment_error: str | None


class MaskEditorJob(_ProjectJob[MaskEditorFrame]):
    label = "sky mask"
    progress_label = "Reading mask preview"

    def __init__(self, project: MosaicProject, index: int, propose: bool, parent: QObject) -> None:
        super().__init__(project, parent)
        self.index = index
        self.propose = propose
        self.display: NDArray[np.uint8] | None = None

    def perform(self, context: JobContext) -> MaskEditorFrame:
        panel = self.project.panels[self.index]
        attached = panel.sky_mask
        budget = self.project.render.working_bytes
        thumb, size, estimate = panel_mask_estimate(panel, budget, context)
        self.display = preview_display(thumb)
        saved = panel.source_mask
        attachment_error = None
        if attached is not None:
            try:
                with open_fits_sky_mask(attached.path, *size) as source:
                    if source.descriptor.fingerprint != attached.fingerprint:
                        raise ValueError("The attached FITS mask changed on disk.")
                    proxy = read_thumbnail(
                        source,
                        MASK_EDGE,
                        budget,
                        JobContext(context.is_cancelled),
                        binary_mask=True,
                    )
                labels = np.where(proxy.pixels == 1.0, SKY, UNCLASSIFIED).astype(np.uint8)
                saved = SourceMask(size, labels.tobytes())
            except (OSError, ValueError) as error:
                attachment_error = str(error)
        if saved is not None and saved.source_size != size:
            raise ValueError("The saved sky mask does not match the source dimensions.")
        proposed = estimate.mask
        image = normalize_tile(thumb, size)
        context.check_cancelled()
        return MaskEditorFrame(image, saved, proposed, attachment_error)


# Thumbnail edge of the control point editor: the ground matching view (about 8 source px per
# thumbnail px on a 6000 px panel); Align snaps sky clicks to detected stars.
CONTROL_EDGE = MATCHING_EDGE


@dataclass(frozen=True, slots=True)
class ControlPointFrames:
    left: DisplayFrame
    right: DisplayFrame


class ControlPointJob(_ProjectJob[ControlPointFrames]):
    """Read the two panel thumbnails of the control point editor (R6b)."""

    label = "control points"
    progress_label = "Reading panel previews"

    def __init__(
        self, project: MosaicProject, left: int, right: int, layer: str, parent: QObject
    ) -> None:
        super().__init__(project, parent)
        self.left = left
        self.right = right
        self.layer = layer

    def _frame(self, index: int, context: JobContext) -> DisplayFrame:
        panel = self.project.panels[index]
        budget = self.project.render.working_bytes
        with open_panel(panel.source.path, max_tile_bytes=budget) as source:
            if source.descriptor.fingerprint != panel.source.fingerprint:
                raise ValueError(f"Source file changed: {panel.source.path.name}")
            size = (source.descriptor.width, source.descriptor.height)
            thumb = read_thumbnail(
                source,
                CONTROL_EDGE,
                budget,
                JobContext(context.is_cancelled),
                complete_support=True,
            )
        return normalize_tile(thumb, size)

    def perform(self, context: JobContext) -> ControlPointFrames:
        left = self._frame(self.left, context)
        context.check_cancelled()
        return ControlPointFrames(left, self._frame(self.right, context))
