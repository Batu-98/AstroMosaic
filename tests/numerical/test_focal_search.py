"""Tests for focal length search over the bundled star catalog."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from math import ceil, log, radians
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.anchors import rotation_angle_deg
from astromosaic.alignment.features import COVERAGE_CELL, StarList
from astromosaic.alignment.focal_search import (
    MAX_FIELD_DEG,
    MIN_FIELD_DEG,
    REACH,
    FocalResult,
    GroupFocal,
    correct_focal_lengths,
    field_deg,
    find_focal,
    focal_report,
    ladder,
)
from astromosaic.alignment.graph import PanelFeatures, PanelGraph, link_panels
from astromosaic.astrometry.star_catalog import CATALOG_FORMAT, StarCatalog, write_component
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext, MosaicCancelled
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


@pytest.fixture(scope="module")
def synthetic_catalog(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, StarCatalog, FloatArray, FloatArray]:
    directory = tmp_path_factory.mktemp("focal_catalog")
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


def test_ladder_starts_at_given_respects_field_bounds_and_empty_for_narrow_lens() -> None:
    rungs = ladder(LENS, REACH)
    assert rungs
    assert rungs[0] == LENS.focal_px
    assert all(
        MIN_FIELD_DEG <= field_deg(replace(LENS, focal_px=focal)) <= MAX_FIELD_DEG
        for focal in rungs
    )
    assert ladder(replace(LENS, focal_px=100_000.0), 2.2) == ()


@pytest.mark.parametrize("factor", [0.65, 1.5])
def test_find_focal_recovers_wrong_given_focal(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
    factor: float,
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = _synthetic_star_list(PanelCamera(LENS, (0.0, 0.0, 0.0)), vectors, magnitudes, seed=11)
    given = replace(LENS, focal_px=LENS.focal_px * factor)

    result = find_focal(stars, given, catalog, ladder(given, REACH))
    assert result.lens is not None
    assert abs(result.lens.focal_px / LENS.focal_px - 1.0) < 0.01
    assert result.rotation is not None
    assert rotation_angle_deg(result.rotation, TRUTH) < 0.05


def test_find_focal_confirms_right_focal_on_first_rung(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = _synthetic_star_list(PanelCamera(LENS, (0.0, 0.0, 0.0)), vectors, magnitudes, seed=12)

    result = find_focal(stars, LENS, catalog, ladder(LENS, REACH))
    assert result.lens is not None
    assert result.rungs == 1
    assert abs(result.lens.focal_px / LENS.focal_px - 1.0) < 0.01


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_find_focal_on_random_stars_returns_none_with_reason(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
    seed: int,
) -> None:
    _, catalog, _, _ = synthetic_catalog
    stars = _random_star_list(seed, count=300)

    result = find_focal(stars, LENS, catalog, ladder(LENS, 1.3))
    assert result.lens is None
    assert result.reason is not None


def test_find_focal_rejects_non_rectilinear_lens(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = _synthetic_star_list(PanelCamera(LENS, (0.0, 0.0, 0.0)), vectors, magnitudes, seed=13)
    fisheye = replace(LENS, projection="equisolid")

    result = find_focal(stars, fisheye, catalog, ladder(LENS, 1.3))
    assert result.lens is None
    assert result.reason is not None


def test_find_focal_cancelled_and_zero_budget(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = _synthetic_star_list(PanelCamera(LENS, (0.0, 0.0, 0.0)), vectors, magnitudes, seed=14)
    cancelled = JobContext(is_cancelled=lambda: True)

    with pytest.raises(MosaicCancelled):
        find_focal(stars, LENS, catalog, ladder(LENS, 1.3), context=cancelled)

    result = find_focal(stars, LENS, catalog, ladder(LENS, 1.3), budget_seconds=0.0)
    assert result.lens is None
    assert result.reason is not None
    assert "ran out of time" in result.reason


def test_correct_focal_lengths_relinks_wrong_group_and_confirms_right_group(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    cam0 = PanelCamera(LENS, _rotvec(Rotation.identity()))
    cam1 = PanelCamera(LENS, _rotvec(Rotation.from_euler("y", 5.0, degrees=True)))
    stars0 = _synthetic_star_list(cam0, vectors, magnitudes, seed=21)
    stars1 = _synthetic_star_list(cam1, vectors, magnitudes, seed=22)

    given = replace(LENS, focal_px=LENS.focal_px * 1.5)
    wrong_panels = (
        PanelFeatures(0, "detected", stars0, given, focal_mm=24.0),
        PanelFeatures(1, "detected", stars1, given, focal_mm=24.0),
    )
    wrong_graph = PanelGraph(wrong_panels, (), (), 0.0, 0.0, 0, {0: given, 1: given})

    corrected, searches = correct_focal_lengths(wrong_graph, catalog, DEFAULT_JOB_CONTEXT)
    assert corrected.components == ((0, 1),)
    assert all(abs(corrected.lenses[i].focal_px / LENS.focal_px - 1.0) < 0.01 for i in (0, 1))
    assert focal_report(searches)[0]["status"] == "corrected"
    assert wrong_graph.components == ()
    assert wrong_graph.lenses == {0: given, 1: given}
    assert all(panel.lens == given for panel in wrong_graph.panels)

    right_panels = (
        PanelFeatures(0, "detected", stars0, LENS, focal_mm=24.0),
        PanelFeatures(1, "detected", stars1, LENS, focal_mm=24.0),
    )
    right_graph = PanelGraph(right_panels, (), (), 0.0, 0.0, 0, {0: LENS, 1: LENS})

    same, right_searches = correct_focal_lengths(right_graph, catalog, DEFAULT_JOB_CONTEXT)
    assert same is right_graph
    assert focal_report(right_searches)[0]["status"] == "confirmed"


def test_group_focal_found_mm_scales_given_mm() -> None:
    found = replace(LENS, focal_px=4000.0)
    group = GroupFocal((0,), 6000.0, 30.0, FocalResult(found), 0)
    assert group.found_mm == pytest.approx(20.0)
    assert GroupFocal((0,), 6000.0, None, FocalResult(found), 0).found_mm is None
    assert GroupFocal((0,), 6000.0, 30.0, FocalResult(None), None).found_mm is None


def test_correcting_one_lens_group_leaves_the_other_group_alone(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    given = replace(LENS, focal_px=LENS.focal_px * 1.5)
    lenses = {0: given, 1: given, 2: LENS, 3: LENS}
    poses = [Rotation.from_euler("y", angle, degrees=True) for angle in (0.0, 5.0, 0.0, 5.0)]
    panels = tuple(
        PanelFeatures(
            index,
            "detected",
            _synthetic_star_list(PanelCamera(LENS, _rotvec(pose)), vectors, magnitudes, 40 + index),
            lenses[index],
        )
        for index, pose in enumerate(poses)
    )
    links, _, fitted = link_panels(panels, DEFAULT_JOB_CONTEXT)
    before = [link for link in links if link.left == 2]
    graph = PanelGraph(panels, tuple(links), (), 0.0, 0.0, 0, fitted)

    corrected, searches = correct_focal_lengths(graph, catalog, DEFAULT_JOB_CONTEXT)

    assert [item.changed for item in searches] == [True, False]
    assert corrected.components == ((0, 1), (2, 3))
    assert len(before) == 1
    assert [link for link in corrected.links if link.left == 2][0] is before[0]
    assert corrected.panels[2] is panels[2]
    assert corrected.lenses[2] == fitted[2]


def test_group_search_names_an_unsupported_lens_and_honours_cancellation(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = _synthetic_star_list(PanelCamera(LENS, (0.0, 0.0, 0.0)), vectors, magnitudes, 50)
    fisheye = replace(LENS, projection="equisolid")
    graph = PanelGraph(
        (PanelFeatures(0, "detected", stars, fisheye),), (), (), 0.0, 0.0, 0, {0: fisheye}
    )

    same, searches = correct_focal_lengths(graph, catalog, DEFAULT_JOB_CONTEXT)
    assert same is graph
    assert searches[0].result.rungs == 0
    assert "rectilinear" in (searches[0].result.reason or "")

    few = stars.subset(np.arange(3, dtype=np.intp))
    with pytest.raises(MosaicCancelled):
        find_focal(few, LENS, catalog, [4000.0], context=JobContext(is_cancelled=lambda: True))


def test_a_narrow_field_is_not_searched(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = _synthetic_star_list(PanelCamera(LENS, (0.0, 0.0, 0.0)), vectors, magnitudes, 51)
    narrow = replace(LENS, focal_px=60_000.0)  # 5.7 degrees; its lower rungs reach 12.6
    graph = PanelGraph(
        (PanelFeatures(0, "detected", stars, narrow),), (), (), 0.0, 0.0, 0, {0: narrow}
    )
    same, searches = correct_focal_lengths(graph, catalog, DEFAULT_JOB_CONTEXT)
    assert same is graph
    assert (searches[0].result.rungs, searches[0].result.tried) == (0, 0)
    assert "too narrow" in (searches[0].result.reason or "")
