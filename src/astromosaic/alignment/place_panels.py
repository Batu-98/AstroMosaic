"""Place panels that no star link reached, from their own position on the sky.

Align links panels through the stars they share. A panel whose overlap is too small or
too poor stays *unplaced*, although its own stars or a saved plate solve still give its
direction. Such a panel joins the anchored frame of its lens group: the frame's lens and
sky rotation turn the panel's direction into a pose in that frame, and catalog matching
then holds it there. When no panel of a lens group is linked, or the links gave a frame
that could not be anchored, the panels that solve on their own form the anchored frame.

Only the frame with the most panels is drawn, so a solved panel is not left in a frame
of its own.

[Q-071](../../../questions_open_topics.md#q-071---r8-follow-up-items) item 6
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from time import perf_counter

import numpy as np
from scipy.spatial.transform import Rotation

from astromosaic.alignment.anchor_solve import (
    PATTERN_MIN_FIELD_DEG,
    AnchorAttempt,
    field_deg,
)
from astromosaic.alignment.anchors import (
    AnchorCandidate,
    AnchorCheck,
    anchor_candidate,
    central_crop,
    fit_limit_px,
)
from astromosaic.alignment.features import StarList
from astromosaic.alignment.graph import PanelFeatures, PanelGraph, lens_groups
from astromosaic.alignment.pattern_anchor import pattern_anchor
from astromosaic.alignment.solution import AlignmentSolution
from astromosaic.alignment.turns import turned_camera
from astromosaic.astrometry.star_catalog import StarCatalog
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.geometry import PanelGeometry
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera

BUDGET_SECONDS = 30.0  # all pattern searches for unplaced panels of one alignment
_PANEL_SECONDS = 10.0


@dataclass(slots=True)
class PlacementRun:
    placed: list[int] = field(default_factory=list)
    attempts: list[AnchorAttempt] = field(default_factory=list)


def _solve(
    index: int,
    lens: LensIntrinsics,
    stars: StarList,
    sidecar: PanelGeometry | None,
    catalog: StarCatalog | None,
    deadline: float,
    run: PlacementRun,
    context: JobContext,
    turns: int = 0,
) -> AnchorCandidate | None:
    """The panel's camera-to-sky rotation from its sidecar or its star pattern.

    ``lens`` and ``stars`` are in the orientation of the lens group; the sidecar describes
    the file, which takes ``turns`` quarter turns to get there.
    """
    camera = PanelCamera(lens, (0.0, 0.0, 0.0))
    if sidecar is not None:
        begin = perf_counter()
        try:
            # Without a rotation of its own, the file's camera gives the rotation of the group's.
            own = turned_camera(camera, turns)
            window = central_crop(own.intrinsics)
            found = anchor_candidate(index, own, sidecar, "wcs-sidecar", window)
            limit = fit_limit_px(found.source)
            problem = (
                None
                if found.fit_px <= limit
                else f"The solve fits the lens model at {found.fit_px:.1f} px RMS on the crop."
            )
        except ValueError as error:
            problem = str(error)
        seconds = perf_counter() - begin
        if problem is None:
            run.attempts.append(AnchorAttempt(index, "wcs-sidecar", "candidate", seconds))
            return found
        run.attempts.append(AnchorAttempt(index, "wcs-sidecar", "failed", seconds, problem))
    if catalog is None or field_deg(camera) < PATTERN_MIN_FIELD_DEG:
        return None
    remaining = deadline - perf_counter()
    if remaining <= 1:
        run.attempts.append(
            AnchorAttempt(index, "wide-pattern", "skipped", 0.0, "The pattern budget is spent.")
        )
        return None
    if context.on_stage is not None:
        context.on_stage(f"Matching the star patterns of panel {index + 1}")
    begin = perf_counter()
    result = pattern_anchor(
        index,
        camera,
        stars,
        catalog,
        budget_seconds=min(_PANEL_SECONDS, remaining),
        context=context,
    )
    seconds = perf_counter() - begin
    detail = f"{result.matches} stars matched, log-odds {result.log_odds:.1f}"
    candidate = result.candidate
    reason = result.reason
    if candidate is not None and candidate.fit_px > fit_limit_px(candidate.source):
        reason = f"The match fits the lens model at {candidate.fit_px:.1f} px RMS."
        candidate = None
    if candidate is None:
        run.attempts.append(
            AnchorAttempt(index, "wide-pattern", "failed", seconds, f"{reason} ({detail})")
        )
        return None
    run.attempts.append(AnchorAttempt(index, "wide-pattern", "candidate", seconds, detail))
    return candidate


def place_unplaced_panels(
    solution: AlignmentSolution,
    graph: PanelGraph,
    *,
    sidecars: Mapping[int, PanelGeometry],
    catalog: StarCatalog | None,
    lenses: Mapping[int, LensIntrinsics] | None = None,
    names: Mapping[int, str] | None = None,
    budget_seconds: float = BUDGET_SECONDS,
    context: JobContext = DEFAULT_JOB_CONTEXT,
) -> tuple[AlignmentSolution, PlacementRun]:
    """Add the unplaced panels that solve on their own to their lens group's anchored frame.

    ``lenses`` holds the lenses the focal length search verified on the catalog. They serve
    a group without a frame, and a group whose frames are all unanchored: there every panel
    of the largest frame has to solve on its own, or the frame stays as it is.
    """
    run = PlacementRun()
    deadline = perf_counter() + budget_seconds
    known = lenses or {}
    turns = {item.index: item.turns for item in graph.panels}

    def solve(items: Sequence[PanelFeatures], lens: LensIntrinsics) -> list[AnchorCandidate]:
        found = []
        for item in items:
            context.check_cancelled()
            if item.stars is None:
                continue
            candidate = _solve(
                item.index,
                lens,
                item.stars,
                sidecars.get(item.index),
                catalog,
                deadline,
                run,
                context,
                item.turns,
            )
            if candidate is not None:
                found.append(candidate)
        return found

    for group in lens_groups(graph.panels, names):
        placements = [solution.panels[item.index] for item in group]
        loose = [
            item
            for item, placement in zip(group, placements, strict=True)
            if placement.status == "unplaced"
        ]
        frames = sorted(
            {placement.frame for placement in placements if placement.frame is not None}
        )
        anchored = [n for n in frames if solution.frames[n].status == "anchored"]
        first = group[0].index

        def size(n: int, solution: AlignmentSolution = solution) -> tuple[int, int]:
            return len(solution.frame_panels(n)), -n

        if anchored:
            target = max(anchored, key=size)
            found = solve(loose, solution.frames[target].lens)
            if not found:
                continue
            sky = solution.frames[target].sky_rotation
            assert sky is not None
            to_frame = Rotation.from_rotvec(sky).as_matrix().T
            poses = {
                item.panel: np.asarray(to_frame @ item.rotation, dtype=np.float64) for item in found
            }
            solution = solution.with_sky_panels(target, poses, _checks(found), turns)
        else:
            # A frame whose lens the links fitted badly stays unanchored; with the lens the
            # catalog verified, its panels can solve one by one.
            weak = max(frames, key=size) if frames else None
            if weak is not None and first not in known:
                continue
            inside = set() if weak is None else set(solution.frame_panels(weak))
            items = [item for item in group if item in loose or item.index in inside]
            if len(items) < 2:
                continue
            lens = known[first] if first in known else graph.lenses[first]
            found = solve(items, lens)
            panels = {item.panel for item in found}
            if len(found) < 2 or not inside <= panels:
                continue
            solution = solution.with_sky_frame(
                lens, {item.panel: item.rotation for item in found}, _checks(found), weak, turns
            )
        run.placed.extend(item.panel for item in found)
    return solution, run


def _checks(found: list[AnchorCandidate]) -> tuple[AnchorCheck, ...]:
    return tuple(AnchorCheck(item.panel, item.source, True, item.fit_px) for item in found)


def placement_report(run: PlacementRun) -> dict[str, object]:
    """JSON-ready report with one-based panel numbers."""
    return {
        "placed": [index + 1 for index in sorted(run.placed)],
        "attempts": [
            {
                "panel": attempt.panel + 1,
                "method": attempt.method,
                "outcome": attempt.outcome,
                "seconds": round(attempt.seconds, 2),
                "detail": attempt.detail,
            }
            for attempt in run.attempts
        ],
    }
