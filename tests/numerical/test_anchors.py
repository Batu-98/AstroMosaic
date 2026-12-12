"""Check catalog anchors: the correctness check, the consistency check and persistence."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
from astropy.coordinates import SkyCoord
from astropy.wcs.utils import fit_wcs_from_points
from scipy.spatial.transform import Rotation

from astromosaic.alignment.anchor_solve import anchor_solution, collect_anchors
from astromosaic.alignment.anchors import (
    AGREEMENT_DEG,
    MAX_FIT_PX,
    MAX_PATTERN_FIT_PX,
    anchor_candidate,
    anchor_frame,
    central_crop,
    fit_limit_px,
    rotation_angle_deg,
)
from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.core.job import DEFAULT_JOB_CONTEXT
from astromosaic.geometry import PanelGeometry, read_panel_geometry
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera, spherical

LENS = LensIntrinsics(1200, 800, 1000.0, k1=-0.02)
SKY = Rotation.from_rotvec([0.4, 1.1, -0.3]).as_matrix()  # the true frame orientation
POSES = [Rotation.from_euler("y", angle, degrees=True) for angle in (0, 15, 30, 45)]


def _vector(rotation: Rotation) -> tuple[float, float, float]:
    values = rotation.as_rotvec()
    return float(values[0]), float(values[1]), float(values[2])


def _frame_camera(index: int) -> PanelCamera:
    return PanelCamera(LENS, _vector(POSES[index]))


def _solve(index: int, sky: np.ndarray = SKY, focal_scale: float = 1.0) -> PanelGeometry:
    """A TAN plate solve of the panel's central crop, as a solver would report it."""
    window = central_crop(LENS)
    lens = LensIntrinsics(LENS.width, LENS.height, LENS.focal_px * focal_scale, k1=LENS.k1)
    camera = PanelCamera(lens, _vector(Rotation.from_matrix(sky) * POSES[index]))
    x, y = np.meshgrid(
        np.linspace(window.x, window.x + window.width - 1, 12),
        np.linspace(window.y, window.y + window.height - 1, 12),
    )
    ra, dec, _ = camera.pixels_to_sky(x.ravel(), y.ravel())
    wcs = fit_wcs_from_points((x.ravel(), y.ravel()), SkyCoord(ra, dec, unit="deg"))
    return read_panel_geometry(wcs.to_header(), LENS.width, LENS.height)


def _solution() -> AlignmentSolution:
    frame = SolvedFrame(0, "unanchored", LENS, (), 100, 100, 0.5, 1.0)
    placements = tuple(
        PanelPlacement("unanchored", 0, _vector(pose), 0.5, 1.0) for pose in POSES
    ) + (PanelPlacement("unplaced"),)
    return AlignmentSolution("0" * 64, (frame,), placements, "0.1")


def test_central_crop_covers_about_twenty_degrees() -> None:
    window = central_crop(LENS)
    # 2 * 1000 px * tan(10 degrees) = 353 px on the long side.
    assert (window.width, window.height) == (353, 235)
    assert abs(window.x + window.width / 2 - LENS.width / 2) <= 1


def test_consistent_solves_fix_the_frame_and_a_wrong_solve_is_rejected() -> None:
    window = central_crop(LENS)
    wrong = Rotation.from_euler("x", 2, degrees=True).as_matrix() @ SKY
    candidates = [
        anchor_candidate(i, _frame_camera(i), _solve(i), "wcs-sidecar", window) for i in range(3)
    ]
    candidates.append(anchor_candidate(3, _frame_camera(3), _solve(3, wrong), "astap-crop", window))
    # The wrong solve fits the lens as well as the others; only the network exposes it.
    assert all(candidate.fit_px < 1 for candidate in candidates)
    anchoring = anchor_frame(candidates)
    assert anchoring.rotation is not None
    assert rotation_angle_deg(anchoring.rotation, SKY) < 1e-3
    assert anchoring.accepted == (0, 1, 2)
    rejected = anchoring.checks[3]
    assert not rejected.accepted and rejected.reason is not None
    assert rejected.offset_deg is not None and abs(rejected.offset_deg - 2) < 0.01

    solution = _solution().with_anchoring(0, anchoring)
    assert solution.frames[0].status == "anchored"
    statuses = [panel.status for panel in solution.panels]
    assert statuses == ["anchored", "anchored", "anchored", "linked", "unplaced"]
    # Anchored cameras point on the sky: the frame rotation is applied without leveling.
    cameras = solution.render_cameras(0)
    expected = SKY @ _frame_camera(3).matrix
    assert rotation_angle_deg(cameras[3].matrix, expected) < 1e-3


def test_a_solve_that_does_not_fit_the_lens_is_rejected() -> None:
    window = central_crop(LENS)
    candidate = anchor_candidate(
        0, _frame_camera(0), _solve(0, focal_scale=1.2), "astap-crop", window
    )
    anchoring = anchor_frame([candidate])
    assert anchoring.rotation is None
    assert "fits the lens model" in (anchoring.checks[0].reason or "")


def test_disagreeing_solves_without_a_majority_leave_the_frame_unanchored() -> None:
    window = central_crop(LENS)
    wrong = Rotation.from_euler("z", 5, degrees=True).as_matrix() @ SKY
    candidates = [
        anchor_candidate(0, _frame_camera(0), _solve(0), "wcs-sidecar", window),
        anchor_candidate(1, _frame_camera(1), _solve(1, wrong), "wcs-sidecar", window),
    ]
    assert rotation_angle_deg(candidates[0].rotation, candidates[1].rotation) > AGREEMENT_DEG
    anchoring = anchor_frame(candidates)
    assert anchoring.rotation is None and anchoring.accepted == ()
    solution = _solution().with_anchoring(0, anchoring)
    assert solution.frames[0].status == "unanchored"
    assert solution.panels[0].status == "unanchored"


def test_collected_sidecar_anchors_persist_through_the_manifest_json() -> None:
    solution = _solution()
    run = collect_anchors(solution, {0: _solve(0), 2: _solve(2)}, context=DEFAULT_JOB_CONTEXT)
    anchored = anchor_solution(solution, run)
    data = anchored.to_json()
    assert data["format"] == 3
    restored = AlignmentSolution.from_json(data, len(anchored.panels))
    assert restored == anchored
    sky = restored.frames[0].sky_rotation
    assert sky is not None
    assert rotation_angle_deg(Rotation.from_rotvec(sky).as_matrix(), SKY) < 1e-3

    # A format 1 solution (before anchors) still opens unanchored.
    old = solution.to_json()
    old["format"] = 1
    for frame in old["frames"]:  # type: ignore[attr-defined]
        del frame["sky_rotation_vector"], frame["anchors"], frame["catalog"]
    for panel in old["panels"]:  # type: ignore[attr-defined]
        del panel["catalog_kept"], panel["catalog_p95_px"]
    assert AlignmentSolution.from_json(old, len(solution.panels)) == solution


def test_predicted_crop_center_matches_the_solved_direction() -> None:
    from astromosaic.alignment.anchor_solve import _predicted_center

    window = central_crop(LENS)
    ra, dec = _predicted_center(_frame_camera(1), window, SKY)
    geometry = _solve(1)
    center = geometry.forward(
        np.array([window.x + (window.width - 1) / 2]),
        np.array([window.y + (window.height - 1) / 2]),
    )
    expected_ra, expected_dec = spherical(center.cartesian.xyz.value.reshape(3, -1).T)
    # The TAN fit of the distorted lens differs by about one arcsecond.
    assert abs(ra - expected_ra[0]) < 1e-3 and abs(dec - expected_dec[0]) < 1e-3


def _crop_solve(index: int) -> PanelGeometry:
    """A TAN solve of the central crop in crop pixels, as ASTAP reports it."""
    window = central_crop(LENS)
    camera = PanelCamera(LENS, _vector(Rotation.from_matrix(SKY) * POSES[index]))
    x, y = np.meshgrid(
        np.linspace(window.x, window.x + window.width - 1, 12),
        np.linspace(window.y, window.y + window.height - 1, 12),
    )
    ra, dec, _ = camera.pixels_to_sky(x.ravel(), y.ravel())
    pixels = (x.ravel() - window.x, y.ravel() - window.y)
    wcs = fit_wcs_from_points(pixels, SkyCoord(ra, dec, unit="deg"))
    return read_panel_geometry(wcs.to_header(), window.width, window.height)


def test_a_crop_that_failed_blind_is_retried_hinted(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from contextlib import nullcontext
    from pathlib import Path

    from astromosaic.alignment import anchor_solve

    calls: list[tuple[int, bool]] = []

    def solve_crop(source, window, camera, astap, setup, position, seconds, context):  # type: ignore[no-untyped-def]
        index = int(source)
        calls.append((index, position is not None))
        if index == 0 and position is None:
            raise RuntimeError("No solution found")
        return _crop_solve(index)

    monkeypatch.setattr(anchor_solve, "check_astap_setup", lambda *args: object())
    monkeypatch.setattr(anchor_solve, "_solve_crop", solve_crop)
    # Two panels, as in Test1: the other placements are dropped.
    base = _solution()
    unplaced = PanelPlacement("unplaced")
    solution = AlignmentSolution(
        base.sources_key,
        base.frames,
        (*base.panels[:2], unplaced, unplaced),
        base.application_version,
    )
    run = collect_anchors(
        solution,
        {},
        open_source=lambda index: nullcontext(index),  # type: ignore[arg-type]
        astap=anchor_solve.AstapCrops(Path("astap"), Path("catalog")),
        context=DEFAULT_JOB_CONTEXT,
    )
    # Panel 1 fails blind, Panel 2 solves blind, then Panel 1 solves hinted from that orientation.
    # Both blind searches start together; the order of the calls may vary.
    assert sorted(calls[:2]) == [(0, False), (1, False)] and calls[2:] == [(0, True)]
    assert [(a.panel, a.method, a.outcome) for a in run.attempts] == [
        (0, "blind", "failed"),
        (1, "blind", "candidate"),
        (0, "hinted", "candidate"),
    ]
    assert set(run.anchoring[0].accepted) == {0, 1}


def test_the_first_blind_solve_stops_the_other_searches(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from contextlib import nullcontext
    from pathlib import Path
    from time import perf_counter, sleep

    from astromosaic.alignment import anchor_solve
    from astromosaic.core.job import MosaicCancelled

    def solve_crop(source, window, camera, astap, setup, position, seconds, context):  # type: ignore[no-untyped-def]
        index = int(source)
        if index == 0 and position is None:
            # A slow blind search that only ends when it is stopped.
            limit = perf_counter() + 10
            while perf_counter() < limit:
                if context.is_cancelled():
                    raise MosaicCancelled("stopped")
                sleep(0.01)
            raise TimeoutError
        return _crop_solve(index)

    monkeypatch.setattr(anchor_solve, "check_astap_setup", lambda *args: object())
    monkeypatch.setattr(anchor_solve, "_solve_crop", solve_crop)
    base = _solution()
    unplaced = PanelPlacement("unplaced")
    solution = AlignmentSolution(
        base.sources_key,
        base.frames,
        (*base.panels[:2], unplaced, unplaced),
        base.application_version,
    )
    begin = perf_counter()
    run = collect_anchors(
        solution,
        {},
        open_source=lambda index: nullcontext(index),  # type: ignore[arg-type]
        astap=anchor_solve.AstapCrops(Path("astap"), Path("catalog")),
        context=DEFAULT_JOB_CONTEXT,
    )
    assert perf_counter() - begin < 5
    assert [(a.panel, a.method, a.outcome) for a in run.attempts] == [
        (0, "blind", "stopped"),
        (1, "blind", "candidate"),
        (0, "hinted", "candidate"),
    ]


def test_wide_pattern_anchors_allow_a_looser_lens_fit_than_crop_solves() -> None:
    assert fit_limit_px("wcs-sidecar") == MAX_FIT_PX
    assert fit_limit_px("astap-crop") == MAX_FIT_PX
    assert fit_limit_px("wide-pattern") == MAX_PATTERN_FIT_PX

    window = central_crop(LENS)
    base = [
        anchor_candidate(i, _frame_camera(i), _solve(i), "wcs-sidecar", window) for i in range(3)
    ]

    wide = anchor_frame([replace(c, source="wide-pattern", fit_px=6.0) for c in base])
    assert wide.rotation is not None
    assert wide.accepted == (0, 1, 2)

    crop = anchor_frame([replace(c, source="astap-crop", fit_px=6.0) for c in base])
    assert crop.rotation is None
    assert crop.accepted == ()
    assert len(crop.checks) == 3
    assert all(
        not check.accepted and "fits the lens model" in (check.reason or "")
        for check in crop.checks
    )
