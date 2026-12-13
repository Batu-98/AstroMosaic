"""What the guided flow does next: the shared workflow state of R6a (ADR-0041).

The desktop, the panel status column and ``astromosaic mosaic <project>`` read the
same state. The module inspects no files: callers pass the facts they already know.
"""

from dataclasses import dataclass
from math import atan, degrees
from pathlib import Path
from typing import Literal

from astromosaic.alignment.anchor_solve import PATTERN_MIN_FIELD_DEG
from astromosaic.astrometry.solve import SolveOptions
from astromosaic.storage.project import MosaicProject, PanelInspection, ProjectPanel

WcsState = Literal["Embedded", "Sidecar", "Missing", "Invalid", "Unavailable"]
SolveState = Literal["none", "running", "solved", "failed", "skipped"]
PanelStep = Literal[
    "checking",
    "needs-focal",
    "needs-pixel",
    "waiting",
    "solving",
    "solved",
    "wcs-in-file",
    "solve-failed",
    "not-solved",
    "catalog-anchor",
    "ground-panel",
]
ProjectStep = Literal["add-panels", "complete-optics", "solve", "align", "ready"]

STATUS_TEXT: dict[PanelStep, str] = {
    "checking": "Checking…",
    "needs-focal": "Needs focal length",
    "needs-pixel": "Needs pixel size",
    "waiting": "Waiting to solve",
    "solving": "Solving…",
    "solved": "Solved",
    "wcs-in-file": "WCS in file",
    "solve-failed": "Solve failed",
    "not-solved": "Not solved",
    "catalog-anchor": "Anchored at Align",
    "ground-panel": "Ground panel",
}


@dataclass(frozen=True, slots=True)
class PanelFacts:
    """What the caller knows about one panel; ``wcs`` is None until it was inspected."""

    wcs: WcsState | None
    focal_mm: float | None
    pixel_um: float | None  # a camera-catalog estimate counts as known
    pixel_estimated: bool
    camera: str | None
    solve: SolveState = "none"
    field_deg: float | None = None


@dataclass(frozen=True, slots=True)
class WorkflowFacts:
    panels: tuple[PanelFacts, ...]
    solver_ready: bool
    auto_solve: bool  # True only in the session chain that follows Add Panels
    catalog_ready: bool = False


@dataclass(frozen=True, slots=True)
class WorkflowState:
    step: ProjectStep
    panels: tuple[PanelStep, ...]
    to_solve: tuple[int, ...]
    missing_optics: tuple[int, ...]

    def status_text(self, index: int) -> str:
        return STATUS_TEXT[self.panels[index]]


def panel_facts(
    panel: ProjectPanel, info: PanelInspection | None, solve: SolveState = "none"
) -> PanelFacts:
    """Facts of one panel: typed optics win over the embedded ones."""
    embedded = info.embedded_optics if info is not None else None
    optics = embedded.with_overrides(panel.optics) if embedded is not None else panel.optics
    estimated = (
        info is not None and info.catalog_pixel_size and panel.optics.pixel_size_x_um is None
    )
    field_deg: float | None = None
    if (
        optics.focal_length_mm is not None
        and optics.focal_length_mm > 0
        and optics.pixel_size_x_um is not None
        and info is not None
        and info.descriptor is not None
    ):
        long_px = max(info.descriptor.width, info.descriptor.height)
        field_deg = degrees(
            2 * atan(long_px * optics.pixel_size_x_um * 1e-3 / 2 / optics.focal_length_mm)
        )
    return PanelFacts(
        info.wcs_status if info is not None else None,
        optics.focal_length_mm,
        optics.pixel_size_x_um,
        estimated and optics.pixel_size_x_um is not None,
        info.camera_model if info is not None else None,
        solve,
        field_deg,
    )


def catalog_ready(configured: Path | None = None) -> bool:
    """Whether a bundled star catalog component can be found."""
    from astromosaic.astrometry.star_catalog import find_catalog

    return find_catalog(configured) is not None


def solver_ready(options: SolveOptions) -> bool:
    """A plate-solve setup the solver accepts: ASTAP with its catalog, or Gaia DR3."""
    astap = options.astap is not None and options.astap_catalog is not None
    gaia = options.gaia_catalog is not None and options.gaia_index is not None
    return astap or gaia


def _panel_step(
    facts: PanelFacts, sky: bool, auto_solve: bool, catalog_ready: bool = False
) -> PanelStep:
    if not sky:
        return "ground-panel"
    if facts.wcs is None:
        return "checking"
    if facts.wcs == "Embedded":
        return "wcs-in-file"
    if facts.wcs == "Sidecar" or facts.solve == "solved":
        return "solved"
    if facts.solve == "running":
        return "solving"
    if facts.solve == "failed":
        return "solve-failed"
    if catalog_ready and facts.field_deg is not None and facts.field_deg >= PATTERN_MIN_FIELD_DEG:
        return "catalog-anchor"
    if facts.solve == "skipped" or not auto_solve:
        return "not-solved"
    if facts.focal_mm is None:
        return "needs-focal"
    if facts.pixel_um is None:
        return "needs-pixel"
    return "waiting"


def workflow_state(project: MosaicProject, facts: WorkflowFacts) -> WorkflowState:
    """The project step, one step per panel and the panels the flow solves next."""
    if len(facts.panels) != len(project.panels):
        raise ValueError("Give one fact per panel.")
    sky = set(project.sky_indices())
    # Pattern anchors work on the frames Align places, which need two sky panels.
    catalog = facts.catalog_ready and len(sky) >= 2
    steps = tuple(
        _panel_step(item, index in sky, facts.auto_solve, catalog)
        for index, item in enumerate(facts.panels)
    )
    to_solve = tuple(i for i, step in enumerate(steps) if step == "waiting")
    missing = tuple(i for i, step in enumerate(steps) if step in ("needs-focal", "needs-pixel"))
    step: ProjectStep
    if not project.panels:
        step = "add-panels"
    elif missing or (to_solve and not facts.solver_ready):
        step = "complete-optics"
    elif to_solve:
        step = "solve"
    elif project.current_alignment() is None or _ground_pending(project):
        step = "align"
    else:
        step = "ready"
    return WorkflowState(step, steps, to_solve, missing)


def _ground_pending(project: MosaicProject) -> bool:
    if project.workflow != "sky-ground":
        return False
    if all(panel.role == "sky" for panel in project.panels):
        return False
    return project.current_ground_solution() is None
