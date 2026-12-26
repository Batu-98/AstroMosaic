"""Stitch a project's ground panels by ground features, leaving the sky alignment unchanged.

The ground stage (S2 of the Sky + Ground workflow) runs after the sky alignment.
It takes the lens from the sky solution, detects features on the ground label of
every panel that is not of the sky role, matches candidate pairs on a pure
rotation and adjusts each linked group with the lens held. The result is a new
``GroundSolution``; the caller stores it with
``replace(project, ground_solution=result.solution)``.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from importlib.metadata import version
from itertools import combinations
from time import perf_counter

import numpy as np
from numpy.typing import NDArray

from astromosaic.alignment.control_points import pair_points
from astromosaic.alignment.ground_drift import GroundDrift, bridge_links, measure_drift
from astromosaic.alignment.ground_links import (
    candidate_pairs,
    manual_ground_link,
    match_ground_pair,
    with_manual_points,
)
from astromosaic.alignment.ground_solution import GroundPlacement, GroundSolution
from astromosaic.alignment.ground_solve import solve_ground
from astromosaic.alignment.links import PairLink
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, PanelRole
from astromosaic.core.step_counts import record_step
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.io import open_panel
from astromosaic.io.raw_source import development_bytes
from astromosaic.pipeline import ground_stitch_features
from astromosaic.pipeline.ground_stitch_features import (
    GROUND_POINTS,
    GroundFeatures,
    GroundPoints,
    detect_ground_points,
    matching_view,
)
from astromosaic.pipeline.panel_pool import PanelPool, panel_pool
from astromosaic.pipeline.panel_steps import mask_inputs, pixels_inputs
from astromosaic.pipeline.step_store import Inputs, default_step_store
from astromosaic.storage.project import MosaicProject, ProjectPanel

FloatArray = NDArray[np.float64]

# Two or three panels are done before a process could take them.
MIN_PROCESS_PANELS = 4

NEEDS_SKY = "Ground alignment needs a current sky alignment; align the sky first."
NEEDS_GROUND = "No panel has a ground label in its mask; mask the ground first."


@dataclass(frozen=True, slots=True)
class GroundAlignResult:
    solution: GroundSolution
    report: dict[str, object]


def _exclusion(project: MosaicProject, index: int) -> str | None:
    """Why a panel takes no part in the ground stitch, or None when it does."""
    panel = project.panels[index]
    if panel.role == "sky":
        return "sky panel"
    mask = panel.source_mask
    if mask is None:
        if panel.sky_mask is not None:
            return "an attached FITS sky mask has no ground label; edit the mask"
        return "no mask with a ground label"
    if FOREGROUND not in mask.labels:
        return "the mask has no ground label"
    return None


def _lens_for(project: MosaicProject, size: tuple[int, int]) -> tuple[int, LensIntrinsics] | None:
    """The first sky-placed panel whose lens has the image size, and that lens."""
    alignment = project.current_alignment()
    assert alignment is not None
    for index in range(len(project.panels)):
        camera = alignment.camera(index)
        if camera is not None and (camera.intrinsics.width, camera.intrinsics.height) == size:
            return index, camera.intrinsics
    return None


def _sky_rotations(project: MosaicProject, panels: list[int], frame: int) -> dict[int, FloatArray]:
    """Camera-to-frame rotations of the panels placed in one sky frame.

    Rotations of different frames are not comparable, so panels of other frames
    have none here and are tried against every other ground panel.
    """
    alignment = project.current_alignment()
    assert alignment is not None
    rotations: dict[int, FloatArray] = {}
    for index in panels:
        camera = alignment.camera(index)
        if camera is not None and alignment.panels[index].frame == frame:
            rotations[index] = camera.matrix
    return rotations


def _pairs(
    panels: list[int],
    roles: dict[int, PanelRole],
    rotations: dict[int, FloatArray],
    lens: LensIntrinsics,
) -> list[tuple[int, int]]:
    """Candidate pairs; a panel without a comparable sky rotation is paired with all."""
    pairs = set(candidate_pairs(panels, roles, rotations, lens))
    unknown = {panel for panel in panels if panel not in rotations}
    pairs.update(pair for pair in combinations(panels, 2) if unknown.intersection(pair))
    return sorted(pairs)


@dataclass(frozen=True, slots=True)
class _Prepared:
    """What is known about a panel before its features are detected."""

    inputs: Inputs
    bytes: int


def _prepare(project: MosaicProject, index: int, budget: int) -> _Prepared:
    panel = project.panels[index]
    mask = panel.source_mask
    assert mask is not None
    with open_panel(panel.source.path, max_tile_bytes=budget) as source:
        if source.descriptor.fingerprint != panel.source.fingerprint:
            raise ValueError(f"Source file changed: {panel.source.path.name}")
        edge, needed = matching_view(source, budget)
        inputs = (
            pixels_inputs(panel.source.path, source, None, None, False),
            mask_inputs(mask),
            edge,
            str(ground_stitch_features.require_backend().__version__),
        )
    return _Prepared(inputs, needed + development_bytes(panel.source.path))


def detect_panel_points(
    context: JobContext, panel: ProjectPanel, budget: int
) -> GroundPoints | str:
    """The ground features of a panel, or the error that prevents them."""
    mask = panel.source_mask
    assert mask is not None
    try:
        with open_panel(panel.source.path, max_tile_bytes=budget) as source:
            if source.descriptor.fingerprint != panel.source.fingerprint:
                raise ValueError(f"Source file changed: {panel.source.path.name}")
            return detect_ground_points(source, mask, budget, context)
    except (OSError, ValueError) as error:
        return str(error)


def _detect_all(
    project: MosaicProject, panels: list[int], budget: int, pool: PanelPool
) -> Iterator[GroundPoints | str]:
    """The features of ``panels`` in order; those saved by an earlier Align are reused."""
    store = default_step_store()
    prepared: dict[int, _Prepared | str] = {}
    known: dict[int, GroundPoints] = {}
    for index in panels:
        pool.context.check_cancelled()
        try:
            item = _prepare(project, index, budget)
        except (OSError, ValueError) as error:
            prepared[index] = str(error)
            continue
        prepared[index] = item
        found = store.load(GROUND_POINTS, item.inputs)
        if found is not None:
            known[index] = found.value
    missing = {
        index: item
        for index, item in prepared.items()
        if isinstance(item, _Prepared) and index not in known
    }
    limit = 1
    if missing and len(missing) >= MIN_PROCESS_PANELS:
        limit = budget // max(item.bytes for item in missing.values())
    detected = pool.map(
        detect_panel_points, [(project.panels[index], budget) for index in missing], limit=limit
    )
    for index in panels:
        ready = prepared[index]
        if isinstance(ready, str):
            yield ready
        elif index in known:
            yield known[index]
        else:
            points = next(detected)
            if isinstance(points, GroundPoints):
                record_step(GROUND_POINTS.name, "computed")
                if project.panels[index].files_ready():
                    store.save(GROUND_POINTS, ready.inputs, points)
            yield points


def _manual_link(
    features: dict[int, GroundFeatures],
    left: int,
    right: int,
    points: FloatArray,
    lens: LensIntrinsics,
) -> PairLink:
    """Link a pair from its ground control points; keep the added points only if it is accepted.

    The manual points enter the features with zero descriptors. A rejected link must not leave
    them behind, or later pairs of the same panels could match those zero rows.
    """
    left_features, manual_left = with_manual_points(
        features[left], points[:, 0], points[:, 1], lens
    )
    right_features, manual_right = with_manual_points(
        features[right], points[:, 2], points[:, 3], lens
    )
    link = manual_ground_link(left_features, right_features, manual_left, manual_right, lens)
    if link.accepted:
        features[left], features[right] = left_features, right_features
    return link


def _progress(context: JobContext, done: int, total: int) -> None:
    if context.on_progress is not None:
        context.on_progress(done, total)


def _report(solution: GroundSolution, seconds: float) -> dict[str, object]:
    groups: dict[int, list[int]] = {}
    for index, placement in enumerate(solution.panels):
        if placement.group is not None:
            groups.setdefault(placement.group, []).append(index + 1)
    return {
        "panels": [
            {
                "panel": index + 1,
                "status": placement.status,
                "group": None if placement.group is None else placement.group + 1,
                "matches": placement.matches,
                "reason": placement.reason,
            }
            for index, placement in enumerate(solution.panels)
        ],
        "links": [
            {
                "panels": [link.left + 1, link.right + 1],
                "inliers": link.inliers,
                "held_out": link.held_out,
                "held_out_p50_px": link.held_out_p50_px,
                "held_out_p95_px": link.held_out_p95_px,
            }
            for link in solution.links
        ],
        "groups": [groups[group] for group in sorted(groups)],
        "held_out_p95_px": solution.held_out_p95_px,
        "seconds": seconds,
    }


def align_ground(project: MosaicProject, budget: int, context: JobContext) -> GroundAlignResult:
    """Stitch the ground panels of ``project`` into ground groups.

    Raises ``ValueError`` without a current sky alignment or without any panel
    whose mask has a ground label. A panel that cannot take part (sky role, no
    ground label, no lens of its size, unreadable source) is unplaced with its
    reason while the others continue. The project is not changed.
    """
    started = perf_counter()
    alignment = project.current_alignment()
    if alignment is None:
        raise ValueError(NEEDS_SKY)
    count = len(project.panels)
    reasons: dict[int, str] = {}
    for index in range(count):
        reason = _exclusion(project, index)
        if reason is not None:
            reasons[index] = reason
    labelled = [index for index in range(count) if index not in reasons]
    if not labelled:
        raise ValueError(NEEDS_GROUND)
    # A missing OpenCV backend fails the stage, not each panel.
    ground_stitch_features.require_backend()

    # One lens for the stage: that of the first labelled panel with a sky lens of its size.
    chosen: tuple[int, LensIntrinsics] | None = None
    for index in labelled:
        mask = project.panels[index].source_mask
        assert mask is not None
        chosen = _lens_for(project, mask.source_size)
        if chosen is not None:
            break
    if chosen is None:
        lens_panel, lens = -1, None
    else:
        lens_panel, lens = chosen
    panels: list[int] = []
    for index in labelled:
        mask = project.panels[index].source_mask
        assert mask is not None
        if lens is None or mask.source_size != (lens.width, lens.height):
            reasons[index] = "no lens group"
        else:
            panels.append(index)

    features: dict[int, GroundFeatures] = {}
    links: list[PairLink] = []
    drift: GroundDrift | None = None
    if lens is not None and panels:
        frame = alignment.panels[lens_panel].frame
        assert frame is not None
        roles = {index: project.panels[index].role for index in panels}
        rotations = _sky_rotations(project, panels, frame)
        pairs = _pairs(panels, roles, rotations, lens)
        # Pairs with ground control points are always tried (ADR-0042).
        members = set(panels)
        forced = {
            (pair.left, pair.right)
            for pair in project.control_pairs
            if pair.layer == "ground" and {pair.left, pair.right} <= members
        }
        pairs = sorted(set(pairs) | forced)
        total = len(panels) + len(pairs)
        # The detector reads thumbnails with its own progress; report ours only.
        quiet = JobContext(context.is_cancelled, checkpoint=context.checkpoint)
        if context.on_stage is not None:
            context.on_stage("ground features")
        with panel_pool(quiet) as pool:
            found = _detect_all(project, panels, budget, pool)
            for done, (index, detected) in enumerate(zip(panels, found, strict=True), start=1):
                if isinstance(detected, GroundPoints):
                    features[index] = detected.features(index, lens)
                else:
                    reasons[index] = f"{project.panels[index].source.path.name}: {detected}"
                _progress(context, done, total)
                context.check_cancelled()
        if context.on_stage is not None:
            context.on_stage("ground matching")
        for done, (left, right) in enumerate(pairs, start=len(panels) + 1):
            if left in features and right in features:
                link = match_ground_pair(features[left], features[right], lens=lens)
                points = pair_points(project.control_pairs, "ground", left, right)
                if not link.accepted and points.size:
                    link = _manual_link(features, left, right, points, lens)
                links.append(link)
            _progress(context, done, total)
            context.check_cancelled()
        # The ground of all panels drifts against the stars about one axis; the links found so
        # far show it, and it links neighbours that share too few features for a free match.
        drift = measure_drift(links, rotations)
        if drift is not None:
            links = bridge_links(features, links, drift, lens)
            context.check_cancelled()

    sources_key = project.ground_sources_key()
    application = version("astromosaic")
    if lens is None:
        solved = tuple(GroundPlacement("unplaced", reason="no lens group") for _ in range(count))
        solution = GroundSolution(sources_key, solved, (), None, application)
    else:
        solution = solve_ground(features, links, lens, count, sources_key, application, drift=drift)
    placements = tuple(
        GroundPlacement("unplaced", reason=reasons[index]) if index in reasons else placement
        for index, placement in enumerate(solution.panels)
    )
    solution = GroundSolution(
        solution.sources_key,
        placements,
        solution.links,
        solution.held_out_p95_px,
        solution.application_version,
        alignment.geometry_key(),
    )
    return GroundAlignResult(solution, _report(solution, perf_counter() - started))
