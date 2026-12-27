"""Collect anchor candidates for the frames of an alignment solution.

Saved WCS sidecars are checked first. With the bundled star catalog, the
star patterns of wide-field panels are then matched to it (R8,
[`pattern_anchor`](pattern_anchor.py)). With a local ASTAP setup, central crops
of the remaining panels are then solved: blind until the frame has an
orientation, then hinted at the crop center that orientation predicts
([reorientation plan, Section 5.3](../../../docs/core_base_update.md#53-multi-anchor-sky-placement),
steps 1, 2 and 4). Blind searches run side by side, and the first solve
stops the others. A crop that failed or stopped blind is retried hinted once
another crop gives the frame an orientation. Solving stops when enough candidates
agree or the time budget runs out.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from math import atan, degrees
from pathlib import Path
from threading import Event
from time import perf_counter
from typing import TYPE_CHECKING

import numpy as np
from astropy.io import fits

from astromosaic.alignment.anchors import (
    AnchorCandidate,
    FrameAnchoring,
    anchor_candidate,
    anchor_frame,
    central_crop,
    crop_field_height_deg,
)
from astromosaic.alignment.features import StarList
from astromosaic.alignment.solution import AlignmentSolution
from astromosaic.astrometry.astap_probe import AstapSetup, check_astap_setup, solve_astap
from astromosaic.astrometry.stars import astrometry_pixels
from astromosaic.core import Region
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.geometry import PanelGeometry, read_panel_geometry
from astromosaic.geometry.camera import PanelCamera, spherical
from astromosaic.io import PanelSource

if TYPE_CHECKING:
    from astromosaic.astrometry.star_catalog import StarCatalog

# Enough agreeing solves to outvote one wrong solve; more do not change the result.
ENOUGH_ANCHORS = 3
_CROP_STARS = 30  # fewer detected stars in the crop than this are not worth a solve
# Hinted solves around a wrong orientation keep failing; then search blind again.
_HINTED_FAILURES = 3
# Blind crop searches run side by side; ASTAP runs single-threaded.
_PARALLEL_BLIND = 3
# Star patterns need a wide field: narrower panels are left to ASTAP crops.
PATTERN_MIN_FIELD_DEG = 8.0
PATTERN_BUDGET_SECONDS = 60.0  # all wide-pattern searches of one alignment


@dataclass(frozen=True, slots=True)
class AstapCrops:
    executable: Path
    catalog: Path
    database: str = "auto"
    attempt_seconds: float = 30.0
    budget_seconds: float = 120.0


@dataclass(slots=True)
class AnchorAttempt:
    panel: int
    method: str  # "wcs-sidecar", "wide-pattern", "wide-pattern-hinted", "blind" or "hinted"
    outcome: str  # "candidate", "failed", "skipped", "stopped" or "timeout"
    seconds: float = 0.0
    detail: str | None = None


@dataclass(slots=True)
class AnchorRun:
    anchoring: dict[int, FrameAnchoring] = field(default_factory=dict)
    attempts: list[AnchorAttempt] = field(default_factory=list)


def _stage_crop(source: PanelSource, window: Region, path: Path) -> None:
    tile = source.read_tile(window)
    pixels = np.array(astrometry_pixels(tile), dtype=np.float32)
    valid = tile.valid
    fill = float(np.median(pixels[valid])) if valid.any() else 0.0
    pixels[~valid] = fill
    fits.PrimaryHDU(pixels).writeto(path)


def _crop_stars(stars: StarList | None, window: Region) -> int:
    if stars is None:
        return 0
    inside = (
        (stars.x >= window.x)
        & (stars.x < window.x + window.width)
        & (stars.y >= window.y)
        & (stars.y < window.y + window.height)
    )
    return int(np.count_nonzero(inside))


def _predicted_center(
    camera: PanelCamera, window: Region, rotation: np.ndarray
) -> tuple[float, float]:
    x = np.array([window.x + (window.width - 1) / 2])
    y = np.array([window.y + (window.height - 1) / 2])
    vectors, _ = camera.pixels_to_vectors(x, y)
    ra, dec = spherical(vectors @ rotation.T)
    return float(ra[0] % 360), float(dec[0])


def field_deg(camera: PanelCamera) -> float:
    lens = camera.intrinsics
    return degrees(2 * atan(max(lens.width, lens.height) / 2 / lens.focal_px))


def _pattern_candidates(
    panels: Sequence[int],
    solution: AlignmentSolution,
    stars: Mapping[int, StarList],
    catalog: StarCatalog,
    candidates: list[AnchorCandidate],
    run: AnchorRun,
    deadline: float,
    context: JobContext,
    on_stage: Callable[[str], None] | None,
) -> FrameAnchoring:
    """Add ``wide-pattern`` candidates for the panels of one frame.

    The panel with the most stars is searched blind first. Once the frame has an
    orientation, each other panel is checked against the pose it predicts, which
    needs no search; a panel that fails that check is searched blind while time
    remains.
    """
    from astromosaic.alignment.pattern_anchor import pattern_anchor

    anchoring = anchor_frame(candidates)
    solved = {candidate.panel for candidate in candidates}
    order = sorted(
        (
            index
            for index in panels
            if index not in solved
            and index in stars
            and (camera := solution.group_camera(index)) is not None
            and field_deg(camera) >= PATTERN_MIN_FIELD_DEG
        ),
        key=lambda index: (-len(stars[index].x), index),
    )
    for index in order:
        if _enough(anchoring):
            break
        context.check_cancelled()
        camera = solution.group_camera(index)
        assert camera is not None
        remaining = deadline - perf_counter()
        if anchoring.rotation is None and remaining <= 1:
            # No orientation to check against and no time to search: stop for this frame.
            run.attempts.append(
                AnchorAttempt(index, "wide-pattern", "skipped", 0.0, "The pattern budget is spent.")
            )
            break
        attempts: list[np.ndarray | None] = (
            [] if anchoring.rotation is None else [anchoring.rotation]
        )
        attempts.append(None)  # blind
        for rotation in attempts:
            if rotation is None and remaining <= 1:
                run.attempts.append(
                    AnchorAttempt(
                        index, "wide-pattern", "skipped", 0.0, "The pattern budget is spent."
                    )
                )
                break
            method = "wide-pattern" if rotation is None else "wide-pattern-hinted"
            if on_stage is not None:
                on_stage(f"Matching the star patterns of panel {index + 1}")
            begin = perf_counter()
            result = pattern_anchor(
                index,
                camera,
                stars[index],
                catalog,
                rotation=rotation,
                budget_seconds=min(remaining, 10.0),
                context=context,
            )
            seconds = perf_counter() - begin
            remaining -= seconds
            detail = f"{result.matches} stars matched, log-odds {result.log_odds:.1f}"
            if result.candidate is not None:
                run.attempts.append(AnchorAttempt(index, method, "candidate", seconds, detail))
                candidates.append(result.candidate)
                anchoring = anchor_frame(candidates)
                break
            run.attempts.append(
                AnchorAttempt(index, method, "failed", seconds, f"{result.reason} ({detail})")
            )
    return anchoring


def _enough(anchoring: FrameAnchoring) -> bool:
    return anchoring.rotation is not None and len(anchoring.accepted) >= ENOUGH_ANCHORS


def _solve_crop(
    source: PanelSource,
    window: Region,
    camera: PanelCamera,
    astap: AstapCrops,
    setup: AstapSetup,
    position: tuple[float, float] | None,
    seconds: float,
    context: JobContext,
) -> PanelGeometry:
    """Solve one central crop with ASTAP; the geometry maps crop pixels."""

    def stage(path: Path) -> None:
        _stage_crop(source, window, path)

    candidate = solve_astap(
        astap.executable,
        astap.catalog,
        stage,
        position=position,
        field_height_deg=crop_field_height_deg(camera.intrinsics, window),
        timeout_seconds=seconds,
        database=astap.database,
        setup=setup,
        context=context,
    )
    return read_panel_geometry(candidate.header, window.width, window.height)


def _attempt_crops(
    batch: Sequence[tuple[int, PanelCamera, Region]],
    rotation: np.ndarray | None,
    open_source: Callable[[int], AbstractContextManager[PanelSource]],
    astap: AstapCrops,
    setup: AstapSetup,
    seconds: float,
    context: JobContext,
    on_stage: Callable[[str], None] | None,
) -> list[tuple[tuple[int, PanelCamera, Region], tuple[AnchorAttempt, AnchorCandidate | None]]]:
    """Solve crops concurrently; once one gives a candidate, the others stop."""
    stop = Event()

    def stopped() -> bool:
        return stop.is_set() or (context.is_cancelled is not None and context.is_cancelled())

    local = JobContext(is_cancelled=stopped)

    def attempt(
        item: tuple[int, PanelCamera, Region],
    ) -> tuple[AnchorAttempt, AnchorCandidate | None]:
        index, camera, window = item
        position = None if rotation is None else _predicted_center(camera, window, rotation)
        method = "blind" if position is None else "hinted"
        if on_stage is not None:
            on_stage(f"Solving the central crop of panel {index + 1} ({method})")
        begin = perf_counter()
        try:
            with open_source(index) as source:
                geometry = _solve_crop(
                    source, window, camera, astap, setup, position, seconds, local
                )
            candidate = anchor_candidate(
                index, camera, geometry, "astap-crop", window, offset=(window.x, window.y)
            )
            stop.set()
            return AnchorAttempt(index, method, "candidate", perf_counter() - begin), candidate
        except MosaicCancelled:
            return AnchorAttempt(index, method, "stopped", perf_counter() - begin), None
        except (TimeoutError, subprocess.TimeoutExpired):
            return AnchorAttempt(index, method, "timeout", perf_counter() - begin), None
        except (OSError, RuntimeError, ValueError) as error:
            detail = str(error)
            return AnchorAttempt(index, method, "failed", perf_counter() - begin, detail), None

    if len(batch) == 1:
        results = [attempt(batch[0])]
    else:
        with ThreadPoolExecutor(len(batch), thread_name_prefix="anchor-crop") as pool:
            results = list(pool.map(attempt, batch))
    context.check_cancelled()
    return list(zip(batch, results, strict=True))


def collect_anchors(
    solution: AlignmentSolution,
    sidecars: Mapping[int, PanelGeometry],
    *,
    open_source: Callable[[int], AbstractContextManager[PanelSource]] | None = None,
    stars: Mapping[int, StarList] | None = None,
    astap: AstapCrops | None = None,
    catalog: StarCatalog | None = None,
    pattern_budget_seconds: float = PATTERN_BUDGET_SECONDS,
    context: JobContext,
    on_stage: Callable[[str], None] | None = None,
) -> AnchorRun:
    """Check sidecar solves and crop solves for every frame and return each frame's result.

    ``open_source`` opens a project panel with its sky selection; it is needed
    only for ASTAP crop solves. ``stars`` orders the panels by the stars in their crop
    and, with ``catalog``, gives the star patterns of wide-field panels.
    """
    run = AnchorRun()
    setup: AstapSetup | None = None
    setup_problem: str | None = None
    started = perf_counter()
    pattern_deadline = started + pattern_budget_seconds
    for number in range(len(solution.frames)):
        candidates: list[AnchorCandidate] = []
        panels = solution.frame_panels(number)
        for index in panels:
            camera = solution.camera(index)
            if index not in sidecars or camera is None:
                continue
            begin = perf_counter()
            window = central_crop(camera.intrinsics)
            try:
                candidates.append(
                    anchor_candidate(index, camera, sidecars[index], "wcs-sidecar", window)
                )
                run.attempts.append(
                    AnchorAttempt(index, "wcs-sidecar", "candidate", perf_counter() - begin)
                )
            except ValueError as error:
                run.attempts.append(AnchorAttempt(index, "wcs-sidecar", "failed", 0.0, str(error)))
        anchoring = anchor_frame(candidates)
        if catalog is not None and stars is not None and not _enough(anchoring):
            anchoring = _pattern_candidates(
                panels,
                solution,
                stars,
                catalog,
                candidates,
                run,
                pattern_deadline,
                context,
                on_stage,
            )
        if astap is not None and open_source is not None and not _enough(anchoring):
            if setup is None and setup_problem is None:
                try:
                    setup = check_astap_setup(
                        astap.executable, astap.catalog, astap.database, context
                    )
                except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                    setup_problem = str(error) or "ASTAP is unavailable."
            solved = {candidate.panel for candidate in candidates}
            order = []
            for index in panels:
                camera = solution.camera(index)
                if camera is None or index in solved:
                    continue
                window = central_crop(camera.intrinsics)
                group_camera = solution.group_camera(index)
                assert group_camera is not None
                count = _crop_stars(
                    None if stars is None else stars.get(index),
                    central_crop(group_camera.intrinsics),
                )
                if stars is None or count >= _CROP_STARS:
                    order.append((count, index, camera, window))
            order.sort(key=lambda item: (-item[0], item[1]))
            queue = [(index, camera, window) for _, index, camera, window in order]
            # A crop that failed blind is tried once more, hinted, once the frame has an orientation.
            deferred: list[tuple[int, PanelCamera, Region]] = []
            retried: set[int] = set()
            failures = 0
            while queue or (deferred and anchoring.rotation is not None):
                if not queue:
                    queue, deferred = deferred, []
                    retried.update(item[0] for item in queue)
                if _enough(anchoring):
                    break
                context.check_cancelled()
                if setup is None:
                    run.attempts.append(
                        AnchorAttempt(queue[0][0], "blind", "skipped", 0.0, setup_problem)
                    )
                    break
                remaining = astap.budget_seconds - (perf_counter() - started)
                if remaining <= 1:
                    run.attempts.append(
                        AnchorAttempt(
                            queue[0][0], "blind", "skipped", 0.0, "The anchor budget is spent."
                        )
                    )
                    break
                rotation = anchoring.rotation if failures < _HINTED_FAILURES else None
                # Blind searches run side by side; the first solve stops the others.
                count = _PARALLEL_BLIND if rotation is None else 1
                batch = [queue.pop(0) for _ in range(min(count, len(queue)))]
                seconds = min(astap.attempt_seconds, remaining)
                for (index, camera, window), (attempt, candidate) in _attempt_crops(
                    batch, rotation, open_source, astap, setup, seconds, context, on_stage
                ):
                    run.attempts.append(attempt)
                    if candidate is not None:
                        candidates.append(candidate)
                        failures = 0
                    elif attempt.method == "hinted":
                        failures += 1
                    elif index not in retried:
                        deferred.append((index, camera, window))
                anchoring = anchor_frame(candidates)
        run.anchoring[number] = anchoring
    return run


def anchor_solution(solution: AlignmentSolution, run: AnchorRun) -> AlignmentSolution:
    for number, anchoring in run.anchoring.items():
        solution = solution.with_anchoring(number, anchoring)
    return solution


def anchor_report(solution: AlignmentSolution, run: AnchorRun) -> list[dict[str, object]]:
    def rounded(value: float | None, digits: int = 3) -> float | None:
        return None if value is None else round(float(value), digits)

    attempts: Sequence[AnchorAttempt] = run.attempts
    return [
        {
            "frame": number,
            "status": frame.status,
            "anchors": [
                {
                    "panel": check.panel + 1,
                    "source": check.source,
                    "accepted": check.accepted,
                    "fit_px": rounded(check.fit_px, 2),
                    "offset_deg": rounded(check.offset_deg),
                    "reason": check.reason,
                }
                for check in frame.anchors
            ],
            "attempts": [
                {
                    "panel": attempt.panel + 1,
                    "method": attempt.method,
                    "outcome": attempt.outcome,
                    "seconds": round(attempt.seconds, 2),
                    "detail": attempt.detail,
                }
                for attempt in attempts
                if solution.panels[attempt.panel].frame == number
            ],
        }
        for number, frame in enumerate(solution.frames)
    ]
