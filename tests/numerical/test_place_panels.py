"""Tests for placing unlinked panels and wide-cone catalog queries."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from math import ceil, log, radians
from pathlib import Path

import numpy as np
import pytest
from astropy.coordinates import SkyCoord
from astropy.wcs.utils import fit_wcs_from_points
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.anchors import AnchorCheck, central_crop, rotation_angle_deg
from astromosaic.alignment.bundle import CatalogMatches, adjust_component, unheld_panels
from astromosaic.alignment.catalog_match import catalog_adjust_frame
from astromosaic.alignment.features import COVERAGE_CELL, StarList
from astromosaic.alignment.graph import PanelFeatures, PanelGraph
from astromosaic.alignment.links import PairLink
from astromosaic.alignment.place_panels import place_unplaced_panels
from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.astrometry import star_catalog
from astromosaic.astrometry.star_catalog import (
    CATALOG_FORMAT,
    StarCatalog,
    catalog_query,
    write_component,
)
from astromosaic.geometry import PanelGeometry, read_panel_geometry
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera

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
POSES = (
    Rotation.identity(),
    Rotation.from_euler("y", 5.0, degrees=True),
    Rotation.from_euler("y", 10.0, degrees=True),
)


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


def _random_star_list(seed: int, count: int = 300) -> StarList:
    rng = np.random.default_rng(seed)
    sx = rng.uniform(0.0, LENS.width, count)
    sy = rng.uniform(0.0, LENS.height, count)
    flux = 10.0 ** (-0.4 * rng.uniform(5.0, 8.5, count))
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
        fwhm=np.full(count, 2.5, dtype=np.float64),
        elongation=np.ones(count, dtype=np.float64),
        coverage=coverage,
        valid_count=LENS.width * LENS.height,
    )


def _tan_sidecar(index: int) -> PanelGeometry:
    """A TAN plate solve of the panel's central crop."""
    window = central_crop(LENS)
    camera = PanelCamera(LENS, _rotvec(Rotation.from_matrix(TRUTH) * POSES[index]))
    x, y = np.meshgrid(
        np.linspace(window.x, window.x + window.width - 1, 12),
        np.linspace(window.y, window.y + window.height - 1, 12),
    )
    ra, dec, _ = camera.pixels_to_sky(x.ravel(), y.ravel())
    wcs = fit_wcs_from_points((x.ravel(), y.ravel()), SkyCoord(ra, dec, unit="deg"))
    return read_panel_geometry(wcs.to_header(), LENS.width, LENS.height)


@pytest.fixture(scope="module")
def synthetic_catalog(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, StarCatalog, FloatArray, FloatArray]:
    directory = tmp_path_factory.mktemp("place_catalog")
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


def _panel_stars(vectors: FloatArray, magnitudes: FloatArray) -> dict[int, StarList]:
    return {
        index: _synthetic_star_list(
            PanelCamera(LENS, _rotvec(pose)), vectors, magnitudes, seed=30 + index
        )
        for index, pose in enumerate(POSES)
    }


def _graph(stars: dict[int, StarList]) -> PanelGraph:
    panels = tuple(PanelFeatures(index, "detected", stars[index], LENS) for index in sorted(stars))
    lenses = {index: LENS for index in stars}
    return PanelGraph(panels, (), (), 0.0, 0.0, 0, lenses)


def _anchored_solution() -> AlignmentSolution:
    frame = SolvedFrame(
        0,
        "anchored",
        LENS,
        (),
        100,
        100,
        0.5,
        1.0,
        sky_rotation=_rotvec(Rotation.from_matrix(TRUTH)),
        anchors=(AnchorCheck(0, "wide-pattern", True, 1.0),),
    )
    placements = (
        PanelPlacement("anchored", 0, _rotvec(POSES[0]), 0.5, 1.0),
        PanelPlacement("linked", 0, _rotvec(POSES[1]), 0.5, 1.0),
        PanelPlacement("unplaced"),
    )
    return AlignmentSolution("0" * 64, (frame,), placements, "0.1")


def test_place_unplaced_panel_round_trips_and_catalog_adjusts_without_links(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = _panel_stars(vectors, magnitudes)

    placed, run = place_unplaced_panels(
        _anchored_solution(),
        _graph(stars),
        sidecars={},
        catalog=catalog,
    )
    assert run.placed == [2]
    placement = placed.panels[2]
    assert placement.status == "anchored"
    assert placement.frame == 0
    camera = placed.camera(2)
    assert camera is not None
    assert rotation_angle_deg(camera.matrix, POSES[2].as_matrix()) < 0.02
    assert any(check.panel == 2 and check.accepted for check in placed.frames[0].anchors)

    encoded = json.dumps(placed.to_json())
    restored = AlignmentSolution.from_json(json.loads(encoded), len(placed.panels))
    assert restored == placed

    result = catalog_adjust_frame(placed, 0, [], stars, catalog_query(catalog))
    assert result is not None
    assert set(result.component.panels) == {0, 1, 2}
    verified = [item.panel for item in result.matches if item.accepted]
    adjusted = placed.with_catalog_adjustment(0, result.component, verified)
    assert adjusted.frames[0].status == "anchored"
    assert adjusted.frame_panels(0) == (0, 1, 2)


def test_unplaced_panel_with_random_stars_stays_unplaced_and_records_failure(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = _panel_stars(vectors, magnitudes)
    stars[2] = _random_star_list(seed=99, count=300)

    placed, run = place_unplaced_panels(
        _anchored_solution(),
        _graph(stars),
        sidecars={},
        catalog=catalog,
    )
    assert run.placed == []
    assert placed.panels[2].status == "unplaced"
    assert any(attempt.panel == 2 and attempt.outcome == "failed" for attempt in run.attempts)


def test_no_frame_forms_new_anchored_frame_and_single_panel_is_unchanged(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = _panel_stars(vectors, magnitudes)
    loose = AlignmentSolution("0" * 64, (), (PanelPlacement("unplaced"),) * 3, "0.1")

    placed, run = place_unplaced_panels(loose, _graph(stars), sidecars={}, catalog=catalog)
    assert sorted(run.placed) == [0, 1, 2]
    assert len(placed.frames) == 1
    assert placed.frames[0].status == "anchored"
    assert placed.frame_panels(0) == (0, 1, 2)

    single = AlignmentSolution("0" * 64, (), (PanelPlacement("unplaced"),), "0.1")
    same, single_run = place_unplaced_panels(
        single, _graph({0: stars[0]}), sidecars={}, catalog=catalog
    )
    assert same == single
    assert single_run.placed == []


def test_unanchored_frame_needs_verified_lenses_to_replace_in_place(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = _panel_stars(vectors, magnitudes)
    frame = SolvedFrame(0, "unanchored", LENS, (), 100, 100, 0.5, 1.0)
    placements = (
        PanelPlacement("unanchored", 0, _rotvec(POSES[0]), 0.5, 1.0),
        PanelPlacement("unanchored", 0, _rotvec(POSES[1]), 0.5, 1.0),
        PanelPlacement("unplaced"),
    )
    unanchored = AlignmentSolution("0" * 64, (frame,), placements, "0.1")

    unchanged, run_without = place_unplaced_panels(
        unanchored, _graph(stars), sidecars={}, catalog=catalog
    )
    assert unchanged.frames[0].status == "unanchored"
    assert unchanged.panels[2].status == "unplaced"
    assert run_without.placed == []

    replaced, run_with = place_unplaced_panels(
        unanchored,
        _graph(stars),
        sidecars={},
        catalog=catalog,
        lenses={0: LENS, 1: LENS, 2: LENS},
    )
    assert sorted(run_with.placed) == [0, 1, 2]
    assert len(replaced.frames) == 1
    assert replaced.frames[0].status == "anchored"
    assert replaced.frame_panels(0) == (0, 1, 2)
    assert all(panel.frame == 0 and panel.status == "anchored" for panel in replaced.panels)


def test_zero_budget_skips_placement(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = _panel_stars(vectors, magnitudes)

    placed, run = place_unplaced_panels(
        _anchored_solution(),
        _graph(stars),
        sidecars={},
        catalog=catalog,
        budget_seconds=0.0,
    )
    assert run.placed == []
    assert placed.panels[2].status == "unplaced"
    assert any(attempt.panel == 2 and attempt.outcome == "skipped" for attempt in run.attempts)


def test_sidecar_is_used_without_catalog(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, _, vectors, magnitudes = synthetic_catalog
    stars = _panel_stars(vectors, magnitudes)

    placed, run = place_unplaced_panels(
        _anchored_solution(),
        _graph(stars),
        sidecars={2: _tan_sidecar(2)},
        catalog=None,
    )
    assert run.placed == [2]
    assert placed.panels[2].status == "anchored"
    assert placed.panels[2].frame == 0
    camera = placed.camera(2)
    assert camera is not None
    assert rotation_angle_deg(camera.matrix, POSES[2].as_matrix()) < 0.02
    assert any(
        check.panel == 2 and check.accepted and check.source == "wcs-sidecar"
        for check in placed.frames[0].anchors
    )


def test_unheld_panels_follows_accepted_link_chain() -> None:
    links = [
        PairLink(0, 1, True, "linked"),
        PairLink(1, 2, True, "linked"),
        PairLink(2, 3, False, "too few inliers"),
    ]
    assert unheld_panels([0, 1, 2, 3], links, {0}) == {3}


def test_adjust_component_rejects_unconnected_panels_without_initial_or_catalog(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, _, vectors, magnitudes = synthetic_catalog
    stars = _panel_stars(vectors, magnitudes)

    with pytest.raises(ValueError):
        adjust_component([0, 1], [], {0: stars[0], 1: stars[1]}, LENS)


@pytest.mark.parametrize(
    "center",
    [(0.0, 0.0, 1.0), (0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.6, -0.64, -0.48)],
)
def test_wide_cone_matches_narrow_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, center: tuple[float, float, float]
) -> None:
    rng = np.random.default_rng(12)
    vectors = rng.normal(size=(6000, 3))  # the whole sky, both poles included
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    count = len(vectors)
    zeros = np.zeros(count, dtype=np.float64)
    magnitudes = np.round(rng.uniform(2.0, 9.0, count), 2)  # rounded, so some are equal
    write_component(
        tmp_path, vectors, magnitudes, zeros, zeros, zeros, np.zeros(count, dtype=np.uint8)
    )
    files = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in tmp_path.glob("*.npy")
    }
    manifest = {"format": CATALOG_FORMAT, "version": "sky", "epoch": 2017.5, "files": files}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    catalog = StarCatalog.open(tmp_path)
    axis = np.array(center, dtype=np.float64)
    for radius_deg in (7.0, 12.0, 35.0, 80.0):
        for brightest in (1, 20, 700, 5000):
            wide = catalog.cone(axis, radians(radius_deg), brightest)
            with monkeypatch.context() as patch:
                patch.setattr(star_catalog, "_WIDE_CONE", 99.0)
                narrow = catalog.cone(axis, radians(radius_deg), brightest)
            assert wide.size > 0
            np.testing.assert_array_equal(wide, narrow)


def test_catalog_adjustment_keeps_the_sky_position_of_a_panel_nothing_holds(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = _panel_stars(vectors, magnitudes)
    solution, _ = place_unplaced_panels(
        _anchored_solution(), _graph(stars), sidecars={}, catalog=catalog
    )
    before = solution.render_cameras(0)[2].matrix
    stars[2] = _random_star_list(5)  # no link and no catalog match holds panel 2 now

    result = catalog_adjust_frame(solution, 0, [], stars, catalog_query(catalog))

    assert result is not None
    assert [item.accepted for item in result.matches] == [True, True, False]
    adjusted = solution.with_catalog_adjustment(0, result.component, [0, 1])
    assert adjusted.panels[2].catalog_kept == 0
    after = adjusted.render_cameras(0)[2].matrix
    assert rotation_angle_deg(after, before) < 1e-6


def test_catalog_stars_fit_the_extended_lens_terms_when_links_are_missing() -> None:
    true = replace(LENS, k1=-0.05, k2=0.04, cx=20.0, cy=-12.0)
    rng = np.random.default_rng(8)
    x, y = rng.uniform(0, LENS.width - 1, 1200), rng.uniform(0, LENS.height - 1, 1200)
    panel = np.repeat(np.array([0, 1], dtype=np.intp), 600)
    rays, _ = true.pixels_to_rays(x, y)
    poses = np.stack([TRUTH @ POSES[0].as_matrix(), TRUTH @ POSES[1].as_matrix()])
    sky = np.einsum("nij,nj->ni", poses[panel], rays)
    stars = {0: _random_star_list(1), 1: _random_star_list(2)}

    result = adjust_component(
        [0, 1],
        [],
        stars,
        LENS,
        initial={0: np.eye(3), 1: POSES[1].as_matrix()},
        sky_rotation=TRUTH,
        catalog=CatalogMatches(panel, x, y, sky),
    )

    assert {"k2", "cx", "cy"} <= set(result.lens_terms)
    assert result.catalog is not None
    assert result.catalog.summary()[3] < 0.5
    assert result.lens.k2 == pytest.approx(true.k2, abs=0.01)


def test_adjust_component_rejects_a_panel_without_links_and_catalog_matches() -> None:
    stars = {0: _random_star_list(1), 1: _random_star_list(2)}
    initial = {0: np.eye(3), 1: POSES[1].as_matrix()}
    with pytest.raises(ValueError, match="at least one accepted link"):
        adjust_component([0, 1], [], stars, LENS, initial=initial)
    x, y = stars[0].x, stars[0].y
    sky = LENS.pixels_to_rays(x, y)[0] @ TRUTH.T
    matches = CatalogMatches(np.zeros(len(x), dtype=np.intp), x, y, sky)
    with pytest.raises(ValueError, match="neither a link nor catalog matches"):
        adjust_component(
            [0, 1], [], stars, LENS, initial=initial, sky_rotation=TRUTH, catalog=matches
        )
