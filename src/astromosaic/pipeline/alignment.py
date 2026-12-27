"""Align a project's sky panels: panel graph, bundle adjustment, anchors and catalog matching.

The CLI ``align`` command and the desktop Align action share this flow
([reorientation plan, Section 5](../../../docs/core_base_update.md#5-sky-geometry-camera-model-and-multi-anchor-placement)).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

from astromosaic.alignment.features import StarList
from astromosaic.alignment.graph import (
    PanelGraph,
    build_panel_graph,
    graph_report,
    reversed_turns,
)
from astromosaic.alignment.links import PairLink
from astromosaic.alignment.solution import AlignmentSolution
from astromosaic.core.job import JobContext
from astromosaic.geometry.camera import LensProjection
from astromosaic.io import PanelSource
from astromosaic.pipeline.enhancement import EnhancedRaster
from astromosaic.pipeline.panel_pool import PanelPool, panel_pool
from astromosaic.pipeline.project_enhancement import resolve_enhancements
from astromosaic.storage.project import MosaicProject

if TYPE_CHECKING:
    from astromosaic.alignment.bundle import AdjustedComponent
    from astromosaic.alignment.focal_search import GroupFocal
    from astromosaic.astrometry.star_catalog import StarCatalog
    from astromosaic.geometry import PanelGeometry


@dataclass(frozen=True, slots=True)
class AlignOptions:
    projection: LensProjection = "rectilinear"
    all_pairs: bool = False
    anchors: bool = True
    astap: Path | None = None
    astap_catalog: Path | None = None
    astap_database: str = "auto"
    anchor_budget_seconds: float = 120.0
    catalog_match: bool = True
    # The bundled wide-field star catalog (R8): a folder, or None for the default places.
    star_catalog: Path | None = None
    pattern_anchors: bool = True


@dataclass(frozen=True, slots=True)
class AlignResult:
    graph: PanelGraph
    solution: AlignmentSolution | None  # None when only the panel graph was built
    report: dict[str, object]
    focal_searches: tuple[GroupFocal, ...] = ()

    def summary(self) -> str:
        if self.solution is None:
            return "No alignment was computed."
        panels = self.solution.panels
        placed = sum(panel.status != "unplaced" for panel in panels)
        anchored = sum(panel.status == "anchored" for panel in panels)
        frames = len(self.solution.frames)
        text = f"Placed {placed} of {len(panels)} panel(s) in {frames} frame(s)"
        if anchored:
            text += f"; {anchored} anchored on the sky"
        elif placed:
            text += "; not anchored on the sky (relative frame, no sky WCS)"
        for item in self.focal_searches:
            if item.changed and item.found_mm is not None:
                text += (
                    f". The focal length {item.given_mm:g} mm does not fit the stars; "
                    f"{item.found_mm:.1f} mm was used for panel(s) "
                    + ", ".join(str(index + 1) for index in item.panels)
                )
        return text + "."


def _open_star_catalog(options: AlignOptions) -> tuple[StarCatalog | None, dict[str, object]]:
    """The bundled star catalog and a report of where it was found, or why it is missing."""
    from astromosaic.astrometry.star_catalog import CatalogError, StarCatalog, find_catalog

    bundled_match = options.catalog_match and options.astap_catalog is None
    if not (options.pattern_anchors or bundled_match):
        return None, {"status": "off"}
    directory = find_catalog(options.star_catalog)
    if directory is None:
        return None, {"status": "missing", "reason": "No star catalog component was found."}
    try:
        catalog = StarCatalog.open(directory)
    except CatalogError as error:
        return None, {"status": "invalid", "path": str(directory), "reason": str(error)}
    return catalog, {"status": "found", "path": str(directory), "version": catalog.version}


def _check_focal_lengths(
    project: MosaicProject,
    graph: PanelGraph,
    options: AlignOptions,
    catalog: StarCatalog,
    context: JobContext,
    pool: PanelPool,
) -> tuple[PanelGraph, list[GroupFocal]]:
    """Find the focal length of lens groups that were given a wrong one (Q-071)."""
    from astromosaic.alignment.focal_search import correct_focal_lengths

    return correct_focal_lengths(
        graph,
        catalog,
        context,
        all_pairs=options.all_pairs,
        control_pairs=project.control_pairs,
        names=_lens_group_names(project),
        pool=pool,
    )


def _independent_sidecars(
    project: MosaicProject, indices: Iterable[int], budget: int, context: JobContext
) -> dict[int, PanelGeometry]:
    """Saved plate solves of the panels, without those derived from an earlier alignment."""
    from astromosaic.astrometry.solve import load_solution
    from astromosaic.storage.project import open_project_sky_panel

    sidecars = {}
    for index in indices:
        panel = project.panels[index]
        if panel.wcs_sidecar is None:
            continue
        try:
            with open_project_sky_panel(panel, budget, context) as source:
                geometry, detail = load_solution(panel.wcs_sidecar.path, source)
        except (OSError, ValueError):
            continue  # a stale or unreadable sidecar is not an anchor
        if detail.startswith("camera-model"):
            continue  # derived from an earlier alignment, so not an independent anchor
        sidecars[index] = geometry
    return sidecars


def _place_unplaced(
    project: MosaicProject,
    graph: PanelGraph,
    solution: AlignmentSolution,
    options: AlignOptions,
    catalog: StarCatalog | None,
    searches: Sequence[GroupFocal],
    budget: int,
    context: JobContext,
) -> tuple[AlignmentSolution, dict[str, object]]:
    """Place panels without links by their own plate solve or star pattern (Q-071)."""
    from astromosaic.alignment.place_panels import place_unplaced_panels, placement_report

    # The panels of an unanchored frame may have to solve one by one as well.
    loose = [
        item.index
        for item in graph.panels
        if item.stars is not None
        and solution.panels[item.index].status in ("unplaced", "unanchored")
    ]
    lenses = {
        index: item.result.lens
        for item in searches
        if item.result.lens is not None
        for index in item.panels
    }
    solution, run = place_unplaced_panels(
        solution,
        graph,
        sidecars=_independent_sidecars(project, loose, budget, context),
        catalog=catalog if options.pattern_anchors else None,
        lenses=lenses,
        names=_lens_group_names(project),
        context=context,
    )
    return solution, placement_report(run)


def _lens_group_names(project: MosaicProject) -> dict[int, str]:
    return {
        index: panel.lens_group
        for index, panel in enumerate(project.panels)
        if panel.lens_group is not None
    }


def _anchor_alignment(
    project: MosaicProject,
    solution: AlignmentSolution,
    stars: Mapping[int, StarList],
    options: AlignOptions,
    catalog: StarCatalog | None,
    budget: int,
    context: JobContext,
    enhanced: Mapping[int, EnhancedRaster] | None = None,
) -> tuple[AlignmentSolution, list[dict[str, object]]]:
    """Fix each frame on the sky from checked sidecar and central-crop solves."""
    from astromosaic.alignment.anchor_solve import (
        PATTERN_BUDGET_SECONDS,
        AstapCrops,
        anchor_report,
        anchor_solution,
        collect_anchors,
    )
    from astromosaic.storage.project import open_project_sky_panel

    placed = [i for i in range(len(project.panels)) if solution.camera(i) is not None]
    sidecars = _independent_sidecars(project, placed, budget, context)
    astap = None
    if options.astap is not None and options.astap_catalog is not None:
        astap = AstapCrops(
            options.astap,
            options.astap_catalog,
            options.astap_database,
            budget_seconds=options.anchor_budget_seconds,
        )

    enhanced_map = {} if enhanced is None else enhanced

    def open_source(index: int) -> AbstractContextManager[PanelSource]:
        return open_project_sky_panel(
            project.panels[index], budget, context, enhanced_map.get(index)
        )

    run = collect_anchors(
        solution,
        sidecars,
        open_source=open_source,
        stars=stars,
        astap=astap,
        catalog=catalog if options.pattern_anchors else None,
        pattern_budget_seconds=min(PATTERN_BUDGET_SECONDS, options.anchor_budget_seconds),
        context=context,
        on_stage=context.on_stage,
    )
    solution = anchor_solution(solution, run)
    return solution, anchor_report(solution, run)


def _catalog_alignment(
    solution: AlignmentSolution,
    links: Sequence[PairLink],
    stars: Mapping[int, StarList],
    options: AlignOptions,
    catalog: StarCatalog | None,
    context: JobContext,
) -> tuple[AlignmentSolution, dict[str, object]]:
    """Match the catalog over every panel of each anchored frame and adjust with it."""
    from astromosaic.alignment.catalog_match import (
        astap_catalog_query,
        catalog_adjust_frame,
        catalog_report,
    )

    anchored = [n for n, frame in enumerate(solution.frames) if frame.status == "anchored"]
    if not anchored:
        return solution, {"status": "skipped", "reason": "No frame is anchored."}
    if options.astap_catalog is not None:
        query = astap_catalog_query(options.astap_catalog, options.astap_database, context)
        source = "astap"
    elif catalog is not None:
        from astromosaic.astrometry.star_catalog import catalog_query

        query = catalog_query(catalog)
        source = "bundled"
    else:
        return solution, {"status": "skipped", "reason": "No star catalog is available."}
    if context.on_stage is not None:
        context.on_stage("Matching catalog stars in every panel")
    frames = []
    for number in anchored:
        before = solution.frames[number]
        result = catalog_adjust_frame(solution, number, links, stars, query, context=context)
        if result is not None:
            verified = [item.panel for item in result.matches if item.accepted]
            solution = solution.with_catalog_adjustment(number, result.component, verified)
        frames.append(catalog_report(number, before, solution.frames[number], result))
    return solution, {"status": "done", "catalog": source, "frames": frames}


def adjust_graph(graph: PanelGraph) -> tuple[PanelGraph, tuple[AdjustedComponent, ...]]:
    """Adjust every linked component; turned panels get the direction that fits better.

    Links fit no principal point, so they cannot tell a camera turned to the left from one
    turned to the right. The decentering of the adjustment can. A wrong direction may also
    hide the decentering, so the other one is tried whenever those terms were tested.
    """
    from astromosaic.alignment.bundle import adjust_components

    def adjust(graph: PanelGraph, panels: Sequence[int]) -> AdjustedComponent:
        stars = {item.index: item.stars for item in graph.panels if item.stars is not None}
        return adjust_components([panels], graph.links, stars, graph.lenses)[0]

    adjusted = []
    for panels in graph.components:
        if len(panels) < 2:
            continue
        component = adjust(graph, panels)
        turned = [index for index in panels if graph.panels[index].turns]
        if turned and component.extended_tested:
            other_graph = reversed_turns(graph, turned)
            other = adjust(other_graph, panels)
            if other.p50_px < component.p50_px:
                graph, component = other_graph, other
        adjusted.append(component)
    return graph, tuple(adjusted)


def align_project(
    project: MosaicProject,
    options: AlignOptions,
    budget: int,
    context: JobContext,
    *,
    links_only: bool = False,
) -> AlignResult:
    """Build the panel graph and, unless ``links_only``, the placed and anchored solution."""
    enhanced = resolve_enhancements(
        project, project.sky_indices(), context, required=False, max_tile_bytes=budget
    )
    catalog: StarCatalog | None = None
    catalog_status: dict[str, object] = {"status": "off"}
    searches: list[GroupFocal] = []
    with panel_pool(context) as pool:
        graph = build_panel_graph(
            project,
            budget,
            context,
            projection=options.projection,
            all_pairs=options.all_pairs,
            on_stage=context.on_stage,
            enhanced=enhanced,
            pool=pool,
        )
        context.check_cancelled()
        if links_only:
            return AlignResult(graph, None, graph_report(graph))
        if options.anchors:
            catalog, catalog_status = _open_star_catalog(options)
            if catalog is not None and options.pattern_anchors:
                graph, searches = _check_focal_lengths(
                    project, graph, options, catalog, context, pool
                )
    from astromosaic.alignment.bundle import adjustment_report
    from astromosaic.alignment.focal_search import focal_report
    from astromosaic.alignment.solution import solution_from_adjustment

    if context.on_stage is not None:
        context.on_stage("Adjusting panel rotations and the lens")
    graph, adjusted = adjust_graph(graph)
    stars = {item.index: item.stars for item in graph.panels if item.stars is not None}
    context.check_cancelled()
    report = graph_report(graph)
    report["adjustment"] = adjustment_report(adjusted)
    solution = solution_from_adjustment(
        len(project.panels),
        adjusted,
        project.alignment_sources_key(),
        version("astromosaic"),
        {item.index: item.turns for item in graph.panels},
    )
    if options.anchors:
        report["star_catalog"] = catalog_status
        report["focal_search"] = focal_report(searches)
        solution, report["anchoring"] = _anchor_alignment(
            project, solution, stars, options, catalog, budget, context, enhanced=enhanced
        )
        solution, report["unlinked_panels"] = _place_unplaced(
            project, graph, solution, options, catalog, searches, budget, context
        )
        if options.catalog_match:
            solution, report["catalog"] = _catalog_alignment(
                solution, graph.links, stars, options, catalog, context
            )
    context.check_cancelled()
    return AlignResult(graph, solution, report, tuple(searches))
