"""Check R3 whole-field catalog matching and the catalog terms of the bundle adjustment."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from math import ceil
from typing import Any

import numpy as np
from scipy.spatial.transform import Rotation

from astromosaic.alignment.anchors import AnchorCheck, FrameAnchoring
from astromosaic.alignment.bundle import adjust_components
from astromosaic.alignment.catalog_match import (
    catalog_adjust_frame,
    match_panel,
    panel_catalog,
    panel_cones,
)
from astromosaic.alignment.features import COVERAGE_CELL, StarList, spread_selection
from astromosaic.alignment.graph import PanelFeatures, graph_components, link_panels
from astromosaic.alignment.solution import (
    AlignmentSolution,
    PanelPlacement,
    SolvedFrame,
    solution_from_adjustment,
)
from astromosaic.astrometry.astap_catalog import CatalogStar
from astromosaic.core.job import DEFAULT_JOB_CONTEXT
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera, spherical

WIDTH, HEIGHT = 3000, 2000
TRUE_LENS = LensIntrinsics(WIDTH, HEIGHT, 3000.0, k1=-0.04)
KEY = "0" * 64


def _catalog(rng: np.random.Generator, count: int) -> tuple[np.ndarray, np.ndarray]:
    vectors = rng.normal(size=(count, 3))
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors, rng.uniform(1.0, 9.0, count)


def _query(sky: np.ndarray, magnitude: np.ndarray):  # type: ignore[no-untyped-def]
    ra, dec = spherical(sky)
    order = np.argsort(magnitude)

    def query(center: tuple[float, float], radius: float, brightest: int) -> Sequence[CatalogStar]:
        c = np.radians(center)
        axis = np.array([np.cos(c[1]) * np.cos(c[0]), np.cos(c[1]) * np.sin(c[0]), np.sin(c[1])])
        inside = order[sky[order] @ axis >= np.cos(np.radians(radius))][:brightest]
        return [CatalogStar(str(i), ra[i], dec[i], magnitude[i]) for i in inside]

    return query


def _stars(
    rng: np.random.Generator, sky: np.ndarray, magnitude: np.ndarray, rotation: np.ndarray
) -> StarList:
    """Detected stars of a panel whose camera-to-sky rotation is ``rotation``."""
    x, y, valid = TRUE_LENS.rays_to_pixels(sky @ rotation)
    inside = valid & (x >= 0) & (y >= 0) & (x <= WIDTH - 1) & (y <= HEIGHT - 1)
    inside &= rng.random(inside.size) < 0.85
    ids = np.flatnonzero(inside)
    x = np.r_[x[ids] + rng.normal(0, 0.3, ids.size), rng.uniform(0, WIDTH - 1, 60)]
    y = np.r_[y[ids] + rng.normal(0, 0.3, ids.size), rng.uniform(0, HEIGHT - 1, 60)]
    flux = np.r_[10 ** (-0.4 * magnitude[ids]) * 1e5, rng.uniform(1, 50, 60)]
    chosen = spread_selection(x, y, flux, WIDTH, HEIGHT, 1500)
    coverage = np.ones((ceil(HEIGHT / COVERAGE_CELL), ceil(WIDTH / COVERAGE_CELL)), dtype=bool)
    ones = np.ones(chosen.size)
    return StarList(
        WIDTH, HEIGHT, x[chosen], y[chosen], flux[chosen], flux[chosen], 3 * ones, ones, coverage
    )


def _setup() -> tuple[Any, ...]:
    rng = np.random.default_rng(5)
    sky, magnitude = _catalog(rng, 30000)
    base = Rotation.from_euler("yxz", [0.4, 0.3, -0.2])
    truth = [
        (base * Rotation.from_euler("y", np.radians(25 * index))).as_matrix() for index in range(3)
    ]
    stars = {index: _stars(rng, sky, magnitude, matrix) for index, matrix in enumerate(truth)}
    # A seed lens 1% too long; the links refine focal and k1 relative to it.
    seed = replace(TRUE_LENS, focal_px=TRUE_LENS.focal_px * 1.01, k1=0.0)
    features = [PanelFeatures(index, "detected", stars[index], seed) for index in range(3)]
    links, _, lenses = link_panels(features, DEFAULT_JOB_CONTEXT)
    components = graph_components(links)
    assert components == ((0, 1, 2),)
    adjusted = adjust_components(components, links, stars, lenses, lens_terms=())
    solution = solution_from_adjustment(3, adjusted, KEY, "0.1")
    reference = adjusted[0].reference
    true_frame = truth[reference]
    # The anchor orientation is off by 0.08 degrees about a tilted axis.
    error = Rotation.from_rotvec(np.radians(0.08) * np.array([0.6, -0.48, 0.64])).as_matrix()
    check = AnchorCheck(reference, "wcs-sidecar", True, 1.0, 0.0)
    solution = solution.with_anchoring(0, FrameAnchoring(error @ true_frame, (check,)))
    return rng, sky, magnitude, truth, stars, links, solution


def _angle(first: np.ndarray, second: np.ndarray) -> float:
    return float(np.degrees(Rotation.from_matrix(first @ second.T).magnitude()))


def test_catalog_terms_fix_orientation_and_lens_of_an_anchored_frame() -> None:
    _, sky, magnitude, truth, stars, links, solution = _setup()
    before = solution.render_cameras(0)
    assert max(_angle(before[i].matrix, truth[i]) for i in range(3)) > 0.07

    result = catalog_adjust_frame(solution, 0, links, stars, _query(sky, magnitude))
    assert result is not None
    assert all(item.accepted for item in result.matches)
    assert all(item.matched > 300 and item.matched > 20 * item.chance for item in result.matches)
    component = result.component
    assert component.catalog is not None and component.sky_rotation is not None
    matches, kept, p50, p95 = component.catalog.summary()
    assert kept > 0.95 * matches and p95 < 1.2
    assert abs(component.lens.focal_px / TRUE_LENS.focal_px - 1) < 0.002
    assert abs(component.lens.k1 - TRUE_LENS.k1) < 0.005

    updated = solution.with_catalog_adjustment(
        0, component, [item.panel for item in result.matches if item.accepted]
    )
    after = updated.render_cameras(0)
    assert max(_angle(after[i].matrix, truth[i]) for i in range(3)) < 0.005
    assert {panel.status for panel in updated.panels} == {"anchored"}
    assert updated.frames[0].catalog_kept == kept
    assert all(panel.catalog_kept > 300 for panel in updated.panels)
    restored = AlignmentSolution.from_json(updated.to_json(), 3)
    assert restored == updated


def test_passes_go_on_while_the_widest_radius_limits_the_matches() -> None:
    rng = np.random.default_rng(5)
    sky, magnitude = _catalog(rng, 30000)
    truth = Rotation.from_euler("yxz", [0.4, 0.3, -0.2])
    stars = {0: _stars(rng, sky, magnitude, truth.as_matrix())}
    # The distortion of the lens is unknown, so the first matches scatter by several pixels.
    seed = replace(TRUE_LENS, focal_px=TRUE_LENS.focal_px * 1.003, k1=0.0)
    x, y, z = truth.as_rotvec()
    anchor = AnchorCheck(0, "wcs-sidecar", True, 1.0, 0.0)
    frame = SolvedFrame(
        0, "anchored", seed, (), 0, 0, None, None, sky_rotation=(x, y, z), anchors=(anchor,)
    )
    panel = PanelPlacement("anchored", 0, (0.0, 0.0, 0.0))
    solution = AlignmentSolution(KEY, (frame,), (panel,), "0.1")
    result = catalog_adjust_frame(solution, 0, [], stars, _query(sky, magnitude), passes=1)
    assert result is not None
    assert result.passes == 2
    assert result.matches[0].matched > 1000 and result.matches[0].radius_px < 3
    # Matches within a small radius need no further pass.
    done = catalog_adjust_frame(solution, 0, [], stars, _query(sky, magnitude))
    assert done is not None and done.passes == 2


def test_a_wrong_pose_finds_no_catalog_matches() -> None:
    _, sky, magnitude, truth, stars, _, _ = _setup()
    query = _query(sky, magnitude)
    vector = Rotation.from_matrix(truth[1]).as_rotvec()
    camera = PanelCamera(TRUE_LENS, tuple(vector))
    catalog = panel_catalog(camera, stars[1], query)
    assert match_panel(1, camera, stars[1], catalog).accepted
    # A pose 1.5 degrees away matches only by chance and is rejected.
    wrong = Rotation.from_euler("x", 1.5, degrees=True).as_matrix() @ truth[1]
    vector = Rotation.from_matrix(wrong).as_rotvec()
    camera = PanelCamera(TRUE_LENS, tuple(vector))
    result = match_panel(1, camera, stars[1], panel_catalog(camera, stars[1], query))
    assert not result.accepted and result.reason is not None
    assert result.stars.size == 0


def test_query_cones_stay_within_ten_degrees_and_skip_the_foreground() -> None:
    _, _, _, truth, stars, _, _ = _setup()
    vector = Rotation.from_matrix(truth[0]).as_rotvec()
    camera = PanelCamera(TRUE_LENS, tuple(vector))
    cones = panel_cones(camera, stars[0])
    assert len(cones) >= 4 and all(radius <= 10 for _, radius, _ in cones)
    masked = replace(stars[0], coverage=stars[0].coverage.copy())
    masked.coverage[masked.coverage.shape[0] // 2 :] = False  # foreground in the lower half
    lower = panel_cones(camera, masked)
    assert 0 < len(lower) < len(cones)
