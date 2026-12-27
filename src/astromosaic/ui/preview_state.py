"""Track which project and grid the desktop preview represents."""

from __future__ import annotations

from dataclasses import dataclass, replace

from astromosaic.core import Region
from astromosaic.core.step_counts import StepCounts
from astromosaic.display import DisplayFrame
from astromosaic.geometry.outline import DetectorOutline
from astromosaic.pipeline.composition import LayerView
from astromosaic.pipeline.framing import (
    GridRefit,
    ShownSky,
    SkyField,
    SkyPose,
    refit_grid,
    shown_sky,
)
from astromosaic.pipeline.mosaic import LayerReport, RenderSpec
from astromosaic.pipeline.photo_fit import PhotoReport
from astromosaic.pipeline.tonal_fit import TonalReport
from astromosaic.storage.project import Layer, MosaicProject


@dataclass(frozen=True, slots=True)
class PreviewSelection:
    project: MosaicProject
    layer: Layer
    band: str | None
    view: LayerView = "composite"  # a Sky + Ground preview aid; exports never read it

    def __eq__(self, other: object) -> bool:
        """Whether both have the same preview. The view applies the photo color and the strength
        and threshold of H-alpha to it, so an export takes them from the current selection,
        never from an equal earlier one."""
        if not isinstance(other, PreviewSelection):
            return NotImplemented
        if (self.layer, self.band, self.view) != (other.layer, other.band, other.view):
            return False
        mine = self.project
        return mine == other.project or mine == replace(
            other.project,
            photo_color=mine.photo_color,
            halpha=replace(
                other.project.halpha,
                strength=mine.halpha.strength,
                threshold=mine.halpha.threshold,
            ),
        )

    __hash__ = None  # type: ignore[assignment]


@dataclass(frozen=True, slots=True, eq=False)
class PreviewRequest:
    selection: PreviewSelection
    crop_grid: RenderSpec | None = None
    adaptive_from: PreviewOverview | None = None


@dataclass(frozen=True, slots=True)
class PreviewResult:
    frame: DisplayFrame
    visual_only: bool = False
    fitted_grid: RenderSpec | None = None
    suggested_crop: Region | None = None
    suggested_rotation: float | None = None
    level: SkyPose | None = None
    field: SkyField | None = None
    photo: PhotoReport | None = None
    overview_edge: int = 0
    tonal: TonalReport | None = None
    outlines: tuple[DetectorOutline, ...] = ()
    layers: LayerReport | None = None
    steps: StepCounts = StepCounts()


@dataclass(frozen=True, slots=True, eq=False)
class PreviewOverview:
    selection: PreviewSelection
    frame: DisplayFrame
    grid: RenderSpec
    visual_only: bool
    fitted: bool
    suggested_rotation: float | None
    overview_edge: int
    outlines: tuple[DetectorOutline, ...] = ()
    level: SkyPose | None = None
    field: SkyField | None = None

    @property
    def fitted_grid(self) -> RenderSpec | None:
        return self.grid if self.fitted else None


@dataclass(frozen=True, slots=True)
class CropDraft:
    previous: PreviewOverview
    suggested: Region | None = None

    @property
    def grid(self) -> RenderSpec:
        return self.previous.grid


class PreviewState:
    """Accept worker results only for the current request or displayed overview."""

    def __init__(self) -> None:
        self._request: PreviewRequest | None = None
        self._proxy: DisplayFrame | None = None
        self._overview: PreviewOverview | None = None
        self.crop: CropDraft | None = None

    @property
    def frame(self) -> DisplayFrame | None:
        return self._overview.frame if self._overview is not None else self._proxy

    def current(self, selection: PreviewSelection) -> PreviewOverview | None:
        overview = self._overview
        return overview if overview is not None and overview.selection == selection else None

    def sky_overview(self, selection: PreviewSelection) -> PreviewOverview | None:
        if self.crop is not None or selection.layer != "sky":
            return None
        overview = self.current(selection)
        return overview if overview is not None and overview.frame.has_coverage else None

    def photo_overview(self, selection: PreviewSelection) -> PreviewOverview | None:
        """The covered sRGB preview a photo export follows: the sky, or a Sky + Ground layer."""
        if selection.layer in ("composition", "ground") and (
            selection.project.workflow == "sky-ground"
        ):
            overview = self.current(selection) if self.crop is None else None
            if overview is None or not overview.frame.has_coverage:
                return None
        else:
            overview = self.sky_overview(selection)
        return (
            overview if overview is not None and overview.frame.photo_levels is not None else None
        )

    def is_stale(self, selection: PreviewSelection, *, linked: bool) -> bool:
        if self._request is not None:
            return self._request.selection != selection
        return self._overview is not None and (self._overview.selection != selection or not linked)

    def clear(self) -> None:
        self._request = None
        self._proxy = None
        self._overview = None
        self.crop = None

    def start(self, selection: PreviewSelection) -> PreviewRequest:
        self.clear()
        request = self._request = PreviewRequest(selection)
        return request

    def start_adaptive(self, overview: PreviewOverview) -> PreviewRequest:
        assert self._request is None and self.crop is None and self._overview is overview
        request = self._request = PreviewRequest(overview.selection, adaptive_from=overview)
        return request

    def finish_adaptive(self) -> None:
        assert self._request is not None and self._request.adaptive_from is not None
        self._request = None

    def start_crop(self, selection: PreviewSelection) -> PreviewRequest | None:
        previous = self.sky_overview(selection)
        if previous is None:
            return None
        self.clear()
        self.crop = CropDraft(previous)
        request = self._request = PreviewRequest(selection, replace(previous.grid, crop=None))
        return request

    def accepts(self, request: PreviewRequest, selection: PreviewSelection) -> bool:
        return self._request is request and request.selection == selection

    def show_proxy(
        self, request: PreviewRequest, selection: PreviewSelection, frame: DisplayFrame
    ) -> bool:
        if not self.accepts(request, selection):
            return False
        self._proxy = frame
        return True

    def complete(
        self, request: PreviewRequest, selection: PreviewSelection, result: PreviewResult
    ) -> PreviewOverview | None:
        if not self.accepts(request, selection):
            return None
        self._request = None
        self._proxy = None
        if request.adaptive_from is not None:
            previous = request.adaptive_from
            self._overview = replace(
                previous, frame=result.frame, overview_edge=result.overview_edge
            )
            return self._overview
        fitted = (
            result.fitted_grid if request.crop_grid is None and result.frame.has_coverage else None
        )
        if self.crop is not None:
            self.crop = replace(self.crop, suggested=result.suggested_crop)
        self._overview = PreviewOverview(
            request.selection,
            result.frame,
            request.crop_grid or fitted or selection.project.render,
            result.visual_only,
            fitted is not None,
            result.suggested_rotation,
            result.overview_edge,
            result.outlines,
            result.level,
            result.field,
        )
        return self._overview

    def grid_for_crop(self, selection: PreviewSelection, crop: Region) -> RenderSpec | None:
        draft = self.crop
        if draft is None or draft.previous.selection != selection:
            return None
        grid = draft.grid
        return replace(grid, crop=None if crop == Region(0, 0, *grid.size) else crop)

    def restore_crop(self, selection: PreviewSelection) -> PreviewOverview | None:
        if self.crop is None:
            return None
        previous = self.crop.previous
        self.clear()
        if previous.selection == selection:
            # Restore the pixels with a new overview identity for detail workers.
            self._overview = replace(previous)
        return self._overview

    def adopt_grid(self, project: MosaicProject) -> None:
        overview = self._overview
        assert overview is not None and overview.fitted_grid == project.render
        self._overview = replace(
            overview, selection=replace(overview.selection, project=project), fitted=False
        )


class RefitOffers:
    """Compare a fixed grid under a new projection with the last picture before the change.

    Several changes in a row, such as CAR to ZEA to STG, all compare with the first picture,
    since the ones between may already lack a part of it.
    """

    def __init__(self) -> None:
        # The project and grid that the picture belongs to, and what it shows. After a change
        # they are the new ones, while the sky stays that of the picture before it.
        self._shown: tuple[MosaicProject, RenderSpec, ShownSky] | None = None
        self._changed = False

    def clear(self) -> None:
        self._shown = None

    def picture(self, overview: PreviewOverview) -> None:
        """Remember what a finished preview shows, unless it is one of two layers.

        A grid fitted to the sky alone would cut the ground of the whole picture, and the
        other way round.
        """
        selection = overview.selection
        project = selection.project
        layered = project.workflow == "sky-ground" and project.current_ground_solution() is not None
        whole = selection.layer == "composition" and selection.view == "composite"
        if selection.layer == "ground" or (layered and not whole):
            return
        kept = self._shown
        if (
            self._changed
            and kept is not None
            and kept[1] == overview.grid
            and same_view(kept[0], project)
        ):
            return  # the new projection, which may lack a part of the picture before
        self._changed = False
        shown = shown_sky(overview.grid, overview.frame.rgba[..., 3] > 0)
        self._shown = None if shown is None else (project, overview.grid, shown)

    def changed(self, previous: MosaicProject, project: MosaicProject) -> GridRefit | None:
        """The offer after a projection change from ``previous`` to ``project``."""
        shown = self._shown
        if shown is None or previous.auto_frame_preview or project.auto_frame_preview:
            return None
        if _frames_itself(project):
            return None
        if shown[1] != previous.render or not same_view(shown[0], project):
            return None  # that picture had another grid, or a frame of its own
        self._shown, self._changed = (project, project.render, shown[2]), True
        return refit_grid(project.render, shown[2])


def _frames_itself(project: MosaicProject) -> bool:
    """Whether every render fits the grid, since the alignment has no place on the sky.

    A shift is measured in the grid that it was made for, so that grid keeps its size.
    """
    if any(project.render.shift):
        return False
    alignment = project.current_alignment()
    frame = alignment.largest_frame(project.color_indices()) if alignment is not None else None
    if alignment is None or frame is None:
        return False
    return alignment.frames[frame].status == "unanchored"


def same_view(one: MosaicProject, other: MosaicProject) -> bool:
    """Whether both projects put the same panels at the same places on the sky."""
    return (one.panels, one.alignment, one.ground_solution, one.workflow) == (
        other.panels, other.alignment, other.ground_solution, other.workflow
    )
