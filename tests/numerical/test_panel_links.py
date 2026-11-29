"""Check R2 sky-masked star detection and asterism links between panels."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil
from typing import cast

import numpy as np
import pytest
from astropy.io.fits import Header
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from astromosaic.alignment.features import COVERAGE_CELL, StarList, detect_stars, spread_selection
from astromosaic.alignment.links import match_pair
from astromosaic.core import Region, Tile
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext, MosaicCancelled
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.io import PanelSource

WIDTH, HEIGHT = 6000, 4000
TRUE_LENS = LensIntrinsics(WIDTH, HEIGHT, 2700.0, k1=-0.03)


@dataclass
class _Descriptor:
    width: int
    height: int
    channel_layout: str = "mono"


class _ArraySource:
    """A minimal in-memory panel source for detection tests."""

    def __init__(self, pixels: np.ndarray, valid: np.ndarray) -> None:
        self.pixels = pixels.astype(np.float32)
        self.valid = valid
        self.descriptor = _Descriptor(pixels.shape[1], pixels.shape[0])
        self.header = Header()
        self.sky_mask_fingerprint = None
        self.photo_metadata = None
        self.reads = 0

    def tile_bytes(self, region: Region) -> int:
        return region.width * region.height * 5

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        self.reads += 1
        actual = region.with_halo(self.descriptor.width, self.descriptor.height, halo)
        rows, columns = actual.slices
        valid = self.valid[rows, columns].copy()
        pixels = self.pixels[rows, columns].copy()
        pixels[~valid] = np.nan
        return Tile(actual, pixels, valid)


def _star_image(
    rng: np.random.Generator, width: int, height: int, count: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    x = rng.uniform(20, width - 20, count)
    y = rng.uniform(20, height - 20, count)
    flux = 400 * rng.pareto(1.5, count) + 200
    yy, xx = np.mgrid[0:height, 0:width]
    image = np.full((height, width), 100.0) + 0.02 * xx  # sloped background
    sigma = 1.3
    for sx, sy, f in zip(x, y, flux, strict=True):
        x0, x1 = int(sx) - 8, int(sx) + 9
        y0, y1 = int(sy) - 8, int(sy) + 9
        gx, gy = xx[y0:y1, x0:x1], yy[y0:y1, x0:x1]
        image[y0:y1, x0:x1] += (
            f / (2 * np.pi * sigma**2) * np.exp(-((gx - sx) ** 2 + (gy - sy) ** 2) / (2 * sigma**2))
        )
    image += rng.normal(0, 2.0, image.shape)
    return image, x, y


def test_detection_respects_the_sky_mask_and_spreads_stars() -> None:
    rng = np.random.default_rng(3)
    image, x, y = _star_image(rng, 1500, 1000, 600)
    valid = np.ones(image.shape, dtype=bool)
    valid[700:, :] = False  # foreground below row 700
    source = _ArraySource(image, valid)
    stars = detect_stars(cast(PanelSource, source), 64 * 1024**2, DEFAULT_JOB_CONTEXT, limit=200)

    assert len(stars) == 200
    assert stars.y.max() < 700 - 3 + 0.5
    # Every kept detection lies on an injected star.
    distance, _ = cKDTree(np.column_stack((x, y))).query(np.column_stack((stars.x, stars.y)))
    assert np.percentile(distance, 95) < 0.1
    # The 200 stars come from all over the sky part, not only the brightest corner.
    columns = np.histogram(stars.x, bins=5, range=(0, 1500))[0]
    assert columns.min() >= 20
    assert stars.coverage.shape == (ceil(1000 / COVERAGE_CELL), ceil(1500 / COVERAGE_CELL))
    assert stars.coverage[: 700 // COVERAGE_CELL].all()
    assert not stars.coverage[700 // COVERAGE_CELL + 1 :].any()
    assert stars.valid_pixels == 700 * 1500


def test_detection_stops_on_cancellation() -> None:
    rng = np.random.default_rng(4)
    image, _, _ = _star_image(rng, 600, 400, 50)
    source = _ArraySource(image, np.ones(image.shape, dtype=bool))
    calls = iter(range(100))
    context = JobContext(is_cancelled=lambda: next(calls) >= 1)
    with pytest.raises(MosaicCancelled):
        detect_stars(cast(PanelSource, source), 4 * 1024**2, context)


def test_spread_selection_keeps_sparse_cells() -> None:
    x = np.r_[np.full(500, 10.0), 990.0]
    y = np.r_[np.full(500, 10.0), 990.0]
    flux = np.r_[np.full(500, 100.0), 1.0]
    chosen = spread_selection(x, y, flux, 1000, 1000, 50)
    assert 500 in chosen


def _sky(rng: np.random.Generator, count: int) -> tuple[np.ndarray, np.ndarray]:
    vectors = rng.normal(size=(count, 3))
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors, 10 * rng.pareto(1.2, count) + 1


def _panel(
    rng: np.random.Generator,
    sky: np.ndarray,
    flux: np.ndarray,
    rotation: Rotation,
    *,
    noise_px: float = 0.3,
    keep: float = 0.85,
    spurious: int = 100,
    lens: LensIntrinsics = TRUE_LENS,
) -> tuple[StarList, np.ndarray]:
    rays = sky @ rotation.as_matrix()  # camera = R^T * sky
    x, y, valid = lens.rays_to_pixels(rays)
    inside = valid & (x >= 0) & (y >= 0) & (x <= WIDTH - 1) & (y <= HEIGHT - 1)
    inside &= rng.random(inside.size) < keep
    ids = np.flatnonzero(inside)
    x = x[ids] + rng.normal(0, noise_px, ids.size)
    y = y[ids] + rng.normal(0, noise_px, ids.size)
    f = flux[ids] * rng.lognormal(0, 0.1, ids.size)
    x = np.r_[x, rng.uniform(0, WIDTH - 1, spurious)]
    y = np.r_[y, rng.uniform(0, HEIGHT - 1, spurious)]
    f = np.r_[f, 10 * rng.pareto(1.2, spurious) + 1]
    ids = np.r_[ids, np.full(spurious, -1)]
    chosen = spread_selection(x, y, f, WIDTH, HEIGHT, 2000)
    coverage = np.ones((ceil(HEIGHT / COVERAGE_CELL), ceil(WIDTH / COVERAGE_CELL)), dtype=bool)
    ones = np.ones(chosen.size)
    stars = StarList(
        WIDTH, HEIGHT, x[chosen], y[chosen], f[chosen], f[chosen], 3 * ones, ones, coverage
    )
    return stars, ids[chosen]


SEED_LENS = LensIntrinsics(WIDTH, HEIGHT, 2700.0 * 1.03)


def test_overlapping_panels_link_with_rotation_and_lens_terms() -> None:
    rng = np.random.default_rng(11)
    sky, flux = _sky(rng, 40000)
    first = Rotation.from_euler("yxz", [0.3, -0.2, 0.05])
    second = first * Rotation.from_euler("yxz", [np.radians(55), np.radians(4), np.radians(2)])
    left, left_ids = _panel(rng, sky, flux, first)
    right, right_ids = _panel(rng, sky, flux, second)

    link = match_pair(0, 1, left, right, SEED_LENS)

    assert link.accepted, link.reason
    assert link.left_indices is not None and link.right_indices is not None
    truth = second.inv() * first  # left camera ray -> right camera ray
    error = Rotation.from_rotvec(link.rotation_vector) * truth.inv()
    assert np.degrees(error.magnitude()) < 0.01
    correct = left_ids[link.left_indices] == right_ids[link.right_indices]
    assert link.inliers >= 150
    assert np.mean(correct) > 0.98
    assert link.residual_p95_px is not None and link.residual_p95_px < 1.2
    assert link.k1 == pytest.approx(-0.03, abs=0.01)
    assert link.focal_scale * 1.03 == pytest.approx(1.0, abs=0.01)
    assert 0.2 < link.overlap_fraction < 0.6
    assert link.spread > 0.6
    assert link.inliers > 5 * link.expected_chance


def test_panels_without_overlap_do_not_link() -> None:
    rng = np.random.default_rng(12)
    sky, flux = _sky(rng, 40000)
    first = Rotation.from_euler("yxz", [0.3, -0.2, 0.05])
    away = first * Rotation.from_euler("y", np.radians(170))
    left, _ = _panel(rng, sky, flux, first)
    right, _ = _panel(rng, sky, flux, away)
    link = match_pair(0, 1, left, right, SEED_LENS)
    assert not link.accepted


def test_overlap_geometry_with_different_skies_does_not_link() -> None:
    rng = np.random.default_rng(13)
    first = Rotation.from_euler("yxz", [0.3, -0.2, 0.05])
    second = first * Rotation.from_euler("y", np.radians(40))
    left, _ = _panel(rng, *_sky(rng, 40000), first)
    right, _ = _panel(rng, *_sky(rng, 40000), second)
    link = match_pair(0, 1, left, right, SEED_LENS)
    assert not link.accepted
    assert link.inliers < 15 + link.expected_chance + 6 * np.sqrt(link.expected_chance) + 10


def test_align_command_reports_a_missing_project(capsys: pytest.CaptureFixture[str]) -> None:
    from astromosaic.cli import main

    assert main(["align", "missing.astromosaic"]) == 1
    assert "missing.astromosaic" in capsys.readouterr().err


def test_panel_graph_links_a_strip_and_skips_predicted_gaps() -> None:
    from astromosaic.alignment.graph import PanelFeatures, graph_components, link_panels

    rng = np.random.default_rng(21)
    sky, flux = _sky(rng, 40000)
    base = Rotation.from_euler("yxz", [0.3, -0.2, 0.05])
    # A 96-degree-wide lens turned 50 degrees per panel: only neighbors overlap.
    features = [
        PanelFeatures(
            index,
            "detected",
            _panel(rng, sky, flux, base * Rotation.from_euler("y", np.radians(50 * index)))[0],
            SEED_LENS,
        )
        for index in range(5)
    ]
    links, skipped, lenses = link_panels(features, DEFAULT_JOB_CONTEXT)
    accepted = {(link.left, link.right) for link in links if link.accepted}
    assert accepted == {(0, 1), (1, 2), (2, 3), (3, 4)}
    assert graph_components(links) == ((0, 1, 2, 3, 4),)
    # Pairs two or more steps apart are 100 degrees or more apart and are not tried.
    assert skipped == 6
    assert len(links) == 4

    # Four strong links give the group lens; the second pass keeps it fixed.
    assert lenses[0] is lenses[4]
    assert lenses[0].k1 == pytest.approx(-0.03, abs=0.01)
    assert lenses[0].focal_px == pytest.approx(TRUE_LENS.focal_px, rel=0.01)
    assert all(link.k1 == lenses[0].k1 for link in links)
    every, none_skipped, _ = link_panels(features, DEFAULT_JOB_CONTEXT, all_pairs=True)
    assert none_skipped == 0 and len(every) == 10
    assert {(link.left, link.right) for link in every if link.accepted} == accepted


def test_star_lists_round_trip_and_turn_into_a_control_frame(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from astromosaic.alignment.features import load_star_list, save_star_list
    from tools.link_control import rotate_into_frame

    coverage = np.ones((ceil(400 / COVERAGE_CELL), ceil(640 / COVERAGE_CELL)), dtype=bool)
    coverage[:, :5] = False  # the left 160 columns are not sky
    values = np.array([10.0, 600.0])
    stars = StarList(
        640, 400, values, np.array([20.0, 390.0]), values, values, values, values, coverage, 1234
    )
    path = tmp_path / "panel-1.npz"
    save_star_list(stars, path)
    loaded = load_star_list(path)
    assert loaded.valid_count == 1234 and np.array_equal(loaded.coverage, coverage)
    assert np.array_equal(loaded.x, stars.x) and np.array_equal(loaded.y, stars.y)

    # One clockwise quarter turn into a 420 x 660 portrait frame (offsets 10 and 10).
    turned = rotate_into_frame(stars, 1, 420, 660)
    assert turned is not None
    assert np.allclose(turned.x, [399 - 20 + 10, 399 - 390 + 10])
    assert np.allclose(turned.y, [10 + 10, 600 + 10])
    # The invalid left columns become the top rows of the turned frame.
    assert not turned.coverage[: 150 // COVERAGE_CELL].any()
    assert turned.coverage[200 // COVERAGE_CELL : 640 // COVERAGE_CELL, 1:-1].all()
    assert rotate_into_frame(stars, 0, 100, 100) is None


def test_bundle_adjustment_closes_a_full_ring() -> None:
    from dataclasses import replace

    from astromosaic.alignment.bundle import adjust_components, adjustment_report
    from astromosaic.alignment.graph import PanelFeatures, graph_components, link_panels

    rng = np.random.default_rng(31)
    sky, flux = _sky(rng, 40000)
    base = Rotation.from_euler("yxz", [0.3, -0.2, 0.05])
    truth = [base * Rotation.from_euler("y", np.radians(45 * index)) for index in range(8)]
    # The optical axis is off the image center, which the default lens terms cannot fit.
    decentered = replace(TRUE_LENS, cx=12.0, cy=-15.0)
    features = [
        PanelFeatures(
            index,
            "detected",
            _panel(rng, sky, flux, rotation, noise_px=0.5, lens=decentered)[0],
            SEED_LENS,
        )
        for index, rotation in enumerate(truth)
    ]
    links, _, lenses = link_panels(features, DEFAULT_JOB_CONTEXT)
    components = graph_components(links)
    assert components == (tuple(range(8)),)
    # Corrupt one link with 30 wrong star pairs; the adjustment must reject them.
    target = max((link for link in links if link.accepted), key=lambda link: link.inliers)
    assert target.left_indices is not None and target.right_indices is not None
    wrong = rng.permutation(len(features[target.right].stars))[:30]  # type: ignore[arg-type]
    corrupted = replace(
        target,
        left_indices=np.r_[target.left_indices, target.left_indices[:30]],
        right_indices=np.r_[target.right_indices, wrong],
    )
    links = [corrupted if link is target else link for link in links]
    # Perturb every link rotation by 0.02 degrees so the spanning tree drifts; the
    # adjustment works from the star pairs and must not inherit the drift.
    links = [
        replace(
            link,
            rotation_vector=tuple(
                (
                    Rotation.from_rotvec(np.radians(0.02) * rng.normal(size=3) / np.sqrt(3))
                    * Rotation.from_rotvec(link.rotation_vector)
                ).as_rotvec()
            ),
        )
        if link.accepted
        else link
        for link in links
    ]
    stars = {item.index: item.stars for item in features if item.stars is not None}

    (adjusted,) = adjust_components(components, links, stars, lenses)

    # The principal point and the frame orientation trade off weakly, so compare what
    # the mosaic depends on: where each panel's pixels land in its neighbor.
    xs, ys = (
        axis.ravel()
        for axis in np.meshgrid(np.linspace(0, WIDTH - 1, 30), np.linspace(0, HEIGHT - 1, 20))
    )
    for index in range(8):
        other = (index + 1) % 8
        rays, _ = decentered.pixels_to_rays(xs, ys)
        tx, ty, tmapped = decentered.rays_to_pixels(
            rays @ (truth[other].inv() * truth[index]).as_matrix().T
        )
        rays, _ = adjusted.lens.pixels_to_rays(xs, ys)
        fx, fy, fmapped = adjusted.lens.rays_to_pixels(
            rays @ (adjusted.poses[other].T @ adjusted.poses[index]).T
        )
        inside = tmapped & fmapped & (tx >= 0) & (ty >= 0) & (tx < WIDTH) & (ty < HEIGHT)
        transfer = np.hypot(tx - fx, ty - fy)[inside]
        assert np.median(transfer) < 0.3 and transfer.max() < 1.0
    assert adjusted.p95_px < 1.5
    assert adjusted.tree_p95_px > 2 * adjusted.p95_px
    assert adjusted.matches - adjusted.kept >= 25
    assert adjusted.lens.focal_px == pytest.approx(TRUE_LENS.focal_px, rel=0.003)
    assert adjusted.lens.k1 == pytest.approx(-0.03, abs=0.005)
    assert adjusted.extended_tested and "cx" in adjusted.lens_terms
    assert adjusted.p95_px < 0.9 * adjusted.default_p95_px
    assert adjusted.lens.cx == pytest.approx(12.0, abs=1.5)
    assert adjusted.lens.cy == pytest.approx(-15.0, abs=1.5)
    closures = [edge for edge in adjusted.edges if not edge.in_tree]
    assert closures and all(edge.p95_px < 1.5 for edge in closures)

    (report,) = adjustment_report([adjusted])
    assert report["status"] == "unanchored"
    assert report["panels"] == list(range(1, 9))
