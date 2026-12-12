"""Tests for wide-field pattern anchors and pipeline catalog wiring."""

from __future__ import annotations

import hashlib
import json
import shutil
from math import ceil, log, radians
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.anchor_solve import anchor_solution, collect_anchors
from astromosaic.alignment.anchors import rotation_angle_deg
from astromosaic.alignment.features import COVERAGE_CELL, StarList
from astromosaic.alignment.graph import PanelFeatures, link_panels
from astromosaic.alignment.pattern_anchor import (
    ACCEPT_LOG_ODDS,
    MIN_MATCHES,
    pattern_anchor,
)
from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.astrometry.star_catalog import (
    CATALOG_FORMAT,
    StarCatalog,
    write_component,
)
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext, MosaicCancelled
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera
from astromosaic.pipeline.alignment import AlignOptions, _catalog_alignment, _open_star_catalog

FloatArray = NDArray[np.float64]

CAP_CENTER = np.array([0.3, -0.5, 0.8124038404635961], dtype=np.float64)
CAP_CENTER /= np.linalg.norm(CAP_CENTER)
CAP_RADIUS_DEG = 50.0
LENS = LensIntrinsics(6000, 4000, 4000.0)


def _rotation_to_axis(target: FloatArray) -> FloatArray:
    """Rotation matrix mapping +z to ``target``."""
    z = target / np.linalg.norm(target)
    helper = np.array([1.0, 0.0, 0.0]) if abs(z[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    x = np.cross(helper, z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    return np.column_stack((x, y, z))


TRUTH = _rotation_to_axis(CAP_CENTER)


def _rotvec(rotation: Rotation) -> tuple[float, float, float]:
    values = rotation.as_rotvec()
    return float(values[0]), float(values[1]), float(values[2])


def _synthetic_star_list(
    camera: PanelCamera,
    sky_vectors: FloatArray,
    magnitudes: FloatArray,
    seed: int,
) -> StarList:
    rng = np.random.default_rng(seed)
    x, y, valid = camera.vectors_to_pixels(sky_vectors @ TRUTH)
    inside = (
        valid & (x >= 0.0) & (x < LENS.width) & (y >= 0.0) & (y < LENS.height) & (magnitudes < 8.5)
    )
    sx = x[inside] + rng.normal(0.0, 1.0, int(np.count_nonzero(inside)))
    sy = y[inside] + rng.normal(0.0, 1.0, int(np.count_nonzero(inside)))
    smag = magnitudes[inside]
    keep = (sx >= 0.0) & (sx < LENS.width) & (sy >= 0.0) & (sy < LENS.height)
    sx, sy, smag = sx[keep], sy[keep], smag[keep]
    flux = 10.0 ** (-0.4 * (smag + rng.normal(0.0, 0.3, len(smag))))
    coverage = np.ones(
        (ceil(LENS.height / COVERAGE_CELL), ceil(LENS.width / COVERAGE_CELL)), dtype=bool
    )
    return StarList(
        width=LENS.width,
        height=LENS.height,
        x=sx.astype(np.float64),
        y=sy.astype(np.float64),
        flux=flux.astype(np.float64),
        peak=flux.astype(np.float64),
        fwhm=np.full(len(sx), 2.5, dtype=np.float64),
        elongation=np.ones(len(sx), dtype=np.float64),
        coverage=coverage,
        valid_count=LENS.width * LENS.height,
    )


@pytest.fixture(scope="module")
def synthetic_catalog(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, StarCatalog, FloatArray, FloatArray]:
    directory = tmp_path_factory.mktemp("pattern_catalog")
    rng = np.random.default_rng(707)
    count = 20_000
    cos_min = np.cos(radians(CAP_RADIUS_DEG))
    z = 1.0 - rng.random(count) * (1.0 - cos_min)
    phi = rng.uniform(0.0, 2.0 * np.pi, count)
    sin_theta = np.sqrt(1.0 - z * z)
    local = np.column_stack((sin_theta * np.cos(phi), sin_theta * np.sin(phi), z))
    vectors = local @ TRUTH.T
    magnitudes = 10.0 - rng.exponential(1.0 / log(3.0), count)
    colors = np.full(count, np.nan, dtype=np.float64)
    zeros = np.zeros(count, dtype=np.float64)
    source = np.zeros(count, dtype=np.uint8)

    write_component(directory, vectors, magnitudes, colors, zeros, zeros, source)
    files = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.glob("*.npy"))
    }
    manifest = {
        "format": CATALOG_FORMAT,
        "version": "test-1",
        "epoch": 2017.5,
        "files": files,
    }
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return directory, StarCatalog.open(directory), vectors, magnitudes


def test_blind_pattern_search_recovers_truth(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    camera = PanelCamera(LENS, (0.0, 0.0, 0.0))
    stars = _synthetic_star_list(camera, vectors, magnitudes, seed=11)

    result = pattern_anchor(0, camera, stars, catalog)
    assert result.candidate is not None
    assert result.candidate.source == "wide-pattern"
    assert rotation_angle_deg(result.candidate.rotation, TRUTH) < 0.01
    assert result.candidate.fit_px < 2.5
    assert result.log_odds >= ACCEPT_LOG_ODDS
    assert result.matches >= MIN_MATCHES


def test_blind_pattern_search_survives_masked_ground_and_false_stars(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    camera = PanelCamera(LENS, (0.0, 0.0, 0.0))
    base = _synthetic_star_list(camera, vectors, magnitudes, seed=22)

    sky_limit = 0.75 * LENS.height
    keep = base.y < sky_limit
    rng = np.random.default_rng(23)
    false_count = 30
    false_x = rng.uniform(0.0, LENS.width, false_count)
    false_y = rng.uniform(0.0, sky_limit, false_count)
    false_flux = 10.0 ** (-0.4 * rng.uniform(5.0, 8.5, false_count))

    coverage = base.coverage.copy()
    coverage[int(0.75 * coverage.shape[0]) :, :] = False
    masked = StarList(
        width=LENS.width,
        height=LENS.height,
        x=np.concatenate((base.x[keep], false_x)),
        y=np.concatenate((base.y[keep], false_y)),
        flux=np.concatenate((base.flux[keep], false_flux)),
        peak=np.concatenate((base.peak[keep], false_flux)),
        fwhm=np.full(int(np.count_nonzero(keep)) + false_count, 2.5, dtype=np.float64),
        elongation=np.ones(int(np.count_nonzero(keep)) + false_count, dtype=np.float64),
        coverage=coverage,
        valid_count=int(0.75 * LENS.width * LENS.height),
    )

    result = pattern_anchor(0, camera, masked, catalog)
    assert result.candidate is not None
    assert result.candidate.source == "wide-pattern"
    assert rotation_angle_deg(result.candidate.rotation, TRUTH) < 0.01
    assert result.candidate.fit_px < 2.5
    assert result.log_odds >= ACCEPT_LOG_ODDS
    assert result.matches >= MIN_MATCHES


def _false_sky_stars(camera: PanelCamera, seed: int) -> StarList:
    rng = np.random.default_rng(seed)
    count = 1500
    cos_min = np.cos(radians(43.0))
    z = 1.0 - rng.random(count) * (1.0 - cos_min)
    phi = rng.uniform(0.0, 2.0 * np.pi, count)
    sin_theta = np.sqrt(1.0 - z * z)
    rays = np.column_stack((sin_theta * np.cos(phi), sin_theta * np.sin(phi), z))
    mags = 10.0 - rng.exponential(1.0 / log(3.0), count)
    x, y, valid = camera.intrinsics.rays_to_pixels(rays)
    inside = valid & (x >= 0.0) & (x < LENS.width) & (y >= 0.0) & (y < LENS.height) & (mags < 8.5)
    flux = 10.0 ** (-0.4 * mags[inside])
    coverage = np.ones(
        (ceil(LENS.height / COVERAGE_CELL), ceil(LENS.width / COVERAGE_CELL)), dtype=bool
    )
    return StarList(
        width=LENS.width,
        height=LENS.height,
        x=x[inside],
        y=y[inside],
        flux=flux,
        peak=flux,
        fwhm=np.full(len(flux), 2.5, dtype=np.float64),
        elongation=np.ones(len(flux), dtype=np.float64),
        coverage=coverage,
        valid_count=LENS.width * LENS.height,
    )


def test_false_sky_panel_gives_no_candidate(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, _, _ = synthetic_catalog
    camera = PanelCamera(LENS, (0.0, 0.0, 0.0))
    for seed in range(5):
        result = pattern_anchor(
            0, camera, _false_sky_stars(camera, seed), catalog, budget_seconds=5.0
        )
        assert result.candidate is None
        assert result.log_odds < ACCEPT_LOG_ODDS


def test_hinted_pattern_verification_accepts_close_pose_and_rejects_far_pose(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    camera = PanelCamera(LENS, (0.0, 0.0, 0.0))
    stars = _synthetic_star_list(camera, vectors, magnitudes, seed=33)

    near = Rotation.from_euler("x", 0.3, degrees=True).as_matrix() @ TRUTH
    accepted = pattern_anchor(0, camera, stars, catalog, rotation=near)
    assert accepted.candidate is not None
    assert rotation_angle_deg(accepted.candidate.rotation, TRUTH) < 0.01
    assert accepted.tried == 1

    far = Rotation.from_euler("x", 20.0, degrees=True).as_matrix() @ TRUTH
    rejected = pattern_anchor(0, camera, stars, catalog, rotation=far)
    assert rejected.candidate is None


def test_too_few_zone_stars_returns_none_with_reason(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    camera = PanelCamera(LENS, (0.0, 0.0, 0.0))
    full = _synthetic_star_list(camera, vectors, magnitudes, seed=44)
    few = full.subset(np.arange(MIN_MATCHES - 1, dtype=np.intp))

    result = pattern_anchor(0, camera, few, catalog)
    assert result.candidate is None
    assert result.reason is not None


def test_cancelled_context_raises_during_blind_search(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, _, _ = synthetic_catalog
    camera = PanelCamera(LENS, (0.0, 0.0, 0.0))
    false_stars = _false_sky_stars(camera, seed=1)
    cancelled = JobContext(is_cancelled=lambda: True)

    with pytest.raises(MosaicCancelled):
        pattern_anchor(0, camera, false_stars, catalog, context=cancelled)


def test_cancelled_context_raises_during_hinted_verification(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    camera = PanelCamera(LENS, (0.0, 0.0, 0.0))
    stars = _synthetic_star_list(camera, vectors, magnitudes, seed=34)
    cancelled = JobContext(is_cancelled=lambda: True)

    with pytest.raises(MosaicCancelled):
        pattern_anchor(0, camera, stars, catalog, rotation=TRUTH, context=cancelled)


def test_collect_anchors_uses_wide_pattern_blind_then_hinted_and_skips_narrow_fields(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    pose0 = Rotation.identity()
    pose1 = Rotation.from_euler("y", 5.0, degrees=True)
    cam0 = PanelCamera(LENS, _rotvec(pose0))
    cam1 = PanelCamera(LENS, _rotvec(pose1))
    stars0 = _synthetic_star_list(cam0, vectors, magnitudes, seed=55)
    stars1 = _synthetic_star_list(cam1, vectors, magnitudes, seed=56)

    frame = SolvedFrame(0, "unanchored", LENS, (), 100, 100, 0.5, 1.0)
    placements = (
        PanelPlacement("unanchored", 0, _rotvec(pose0), 0.5, 1.0),
        PanelPlacement("unanchored", 0, _rotvec(pose1), 0.5, 1.0),
    )
    solution = AlignmentSolution("0" * 64, (frame,), placements, "0.1")

    run = collect_anchors(
        solution,
        {},
        stars={0: stars0, 1: stars1},
        catalog=catalog,
        context=DEFAULT_JOB_CONTEXT,
    )
    anchoring = run.anchoring[0]
    assert anchoring.rotation is not None
    assert rotation_angle_deg(anchoring.rotation, TRUTH) < 0.01
    assert set(anchoring.accepted) == {0, 1}
    assert all(check.accepted and check.source == "wide-pattern" for check in anchoring.checks)

    methods = [(attempt.method, attempt.outcome) for attempt in run.attempts]
    assert methods == [("wide-pattern", "candidate"), ("wide-pattern-hinted", "candidate")]

    narrow_lens = LensIntrinsics(6000, 4000, 60_000.0)
    narrow_solution = AlignmentSolution(
        "0" * 64,
        (SolvedFrame(0, "unanchored", narrow_lens, (), 100, 100, 0.5, 1.0),),
        (PanelPlacement("unanchored", 0, (0.0, 0.0, 0.0), 0.5, 1.0),),
        "0.1",
    )
    narrow_run = collect_anchors(
        narrow_solution,
        {},
        stars={0: stars0},
        catalog=catalog,
        context=DEFAULT_JOB_CONTEXT,
    )
    assert narrow_run.attempts == []
    assert narrow_run.anchoring[0].rotation is None


def test_open_star_catalog_reports_off_missing_invalid_and_found(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog_dir, _, _, _ = synthetic_catalog

    off_catalog, off_report = _open_star_catalog(
        AlignOptions(pattern_anchors=False, catalog_match=False)
    )
    assert off_catalog is None
    assert off_report["status"] == "off"
    # Without pattern anchors the bundled catalog still serves catalog matching.
    matching_catalog, matching_report = _open_star_catalog(
        AlignOptions(pattern_anchors=False, star_catalog=catalog_dir)
    )
    assert matching_catalog is not None
    assert matching_report["status"] == "found"
    # With an ASTAP catalog for matching and no pattern anchors, it is not needed.
    astap_catalog, astap_report = _open_star_catalog(
        AlignOptions(pattern_anchors=False, astap_catalog=tmp_path, star_catalog=catalog_dir)
    )
    assert astap_catalog is None
    assert astap_report["status"] == "off"

    empty_appdata = tmp_path / "empty_appdata"
    empty_appdata.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(empty_appdata))
    missing_catalog, missing_report = _open_star_catalog(AlignOptions(star_catalog=None))
    assert missing_catalog is None
    assert missing_report["status"] == "missing"

    corrupt_dir = tmp_path / "corrupt_catalog"
    shutil.copytree(catalog_dir, corrupt_dir)
    stars_file = corrupt_dir / "stars.npy"
    raw = bytearray(stars_file.read_bytes())
    raw[-1] ^= 0xFF
    stars_file.write_bytes(bytes(raw))
    invalid_catalog, invalid_report = _open_star_catalog(AlignOptions(star_catalog=corrupt_dir))
    assert invalid_catalog is None
    assert invalid_report["status"] == "invalid"

    found_catalog, found_report = _open_star_catalog(AlignOptions(star_catalog=catalog_dir))
    assert found_catalog is not None
    assert found_report["status"] == "found"
    assert found_report["version"] == found_catalog.version


def test_pattern_budget_expiry_returns_none_with_zero_tried(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, _, _ = synthetic_catalog
    camera = PanelCamera(LENS, (0.0, 0.0, 0.0))
    false_stars = _false_sky_stars(camera, seed=1)

    result = pattern_anchor(0, camera, false_stars, catalog, budget_seconds=0.0)
    assert result.candidate is None
    assert result.reason == "The pattern search ran out of time."
    assert result.tried == 0


def test_mid_search_cancellation_raises_from_inside_search(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, _, _ = synthetic_catalog
    camera = PanelCamera(LENS, (0.0, 0.0, 0.0))
    false_stars = _false_sky_stars(camera, seed=1)
    calls = 0
    limit = 3

    def is_cancelled() -> bool:
        nonlocal calls
        calls += 1
        return calls > limit

    with pytest.raises(MosaicCancelled):
        pattern_anchor(
            0, camera, false_stars, catalog, context=JobContext(is_cancelled=is_cancelled)
        )
    assert calls > limit


def test_collect_anchors_stops_frame_loop_when_pattern_budget_is_spent(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    pose0 = Rotation.identity()
    pose1 = Rotation.from_euler("y", 5.0, degrees=True)
    cam0 = PanelCamera(LENS, _rotvec(pose0))
    cam1 = PanelCamera(LENS, _rotvec(pose1))
    stars = {
        0: _synthetic_star_list(cam0, vectors, magnitudes, seed=61),
        1: _synthetic_star_list(cam1, vectors, magnitudes, seed=62),
    }

    frame = SolvedFrame(0, "unanchored", LENS, (), 100, 100, 0.5, 1.0)
    placements = (
        PanelPlacement("unanchored", 0, _rotvec(pose0), 0.5, 1.0),
        PanelPlacement("unanchored", 0, _rotvec(pose1), 0.5, 1.0),
    )
    solution = AlignmentSolution("0" * 64, (frame,), placements, "0.1")

    run = collect_anchors(
        solution,
        {},
        stars=stars,
        catalog=catalog,
        pattern_budget_seconds=0.0,
        context=DEFAULT_JOB_CONTEXT,
    )
    assert run.anchoring[0].rotation is None
    assert run.anchoring[0].accepted == ()
    assert len(run.attempts) == 1
    assert run.attempts[0].method == "wide-pattern"
    assert run.attempts[0].outcome == "skipped"


def test_catalog_alignment_uses_bundled_catalog_and_skips_when_missing(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    pose0 = Rotation.identity()
    pose1 = Rotation.from_euler("y", 5.0, degrees=True)
    cam0 = PanelCamera(LENS, _rotvec(pose0))
    cam1 = PanelCamera(LENS, _rotvec(pose1))
    stars = {
        0: _synthetic_star_list(cam0, vectors, magnitudes, seed=71),
        1: _synthetic_star_list(cam1, vectors, magnitudes, seed=72),
    }
    features = [PanelFeatures(index, "detected", stars[index], LENS) for index in range(2)]
    links, _, _ = link_panels(features, DEFAULT_JOB_CONTEXT)
    assert any(link.accepted for link in links)

    frame = SolvedFrame(0, "unanchored", LENS, (), 100, 100, 0.5, 1.0)
    placements = (
        PanelPlacement("unanchored", 0, _rotvec(pose0), 0.5, 1.0),
        PanelPlacement("unanchored", 0, _rotvec(pose1), 0.5, 1.0),
    )
    unanchored = AlignmentSolution("0" * 64, (frame,), placements, "0.1")
    run = collect_anchors(
        unanchored,
        {},
        stars=stars,
        catalog=catalog,
        context=DEFAULT_JOB_CONTEXT,
    )
    anchored = anchor_solution(unanchored, run)

    adjusted, report = _catalog_alignment(
        anchored,
        links=links,
        stars=stars,
        options=AlignOptions(),
        catalog=catalog,
        context=JobContext(),
    )
    assert report["status"] == "done"
    assert report["catalog"] == "bundled"
    assert adjusted.frames[0].status == "anchored"

    unchanged, skipped = _catalog_alignment(
        anchored,
        links=links,
        stars=stars,
        options=AlignOptions(),
        catalog=None,
        context=JobContext(),
    )
    assert skipped["status"] == "skipped"
    assert unchanged == anchored
