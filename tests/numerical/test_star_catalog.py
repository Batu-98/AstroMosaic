"""Tests for the bundled wide-field star catalog."""

from __future__ import annotations

import hashlib
import json
import shutil
from math import cos, log, radians
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.spatial import cKDTree

from astromosaic.astrometry.star_catalog import (
    CATALOG_FORMAT,
    STAR_DTYPE,
    CatalogError,
    StarCatalog,
    catalog_query,
    cell_index,
    cone_cells,
    default_catalog_dirs,
    find_catalog,
    unit_from_records,
    write_component,
)
from astromosaic.geometry.camera import angular_distance, spherical, unit_vectors

FloatArray = NDArray[np.float64]

CAP_CENTER = np.array([0.3, -0.5, 0.8124038404635961], dtype=np.float64)
CAP_CENTER /= np.linalg.norm(CAP_CENTER)
CAP_RADIUS_DEG = 50.0


def _rotation_to_axis(target: FloatArray) -> FloatArray:
    """Rotation matrix mapping +z to ``target``."""
    z = target / np.linalg.norm(target)
    helper = np.array([1.0, 0.0, 0.0]) if abs(z[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    x = np.cross(helper, z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    return np.column_stack((x, y, z))


def _write_synthetic_catalog(
    directory: Path, *, seed: int = 123, count: int = 20_000
) -> tuple[Path, FloatArray, FloatArray]:
    rng = np.random.default_rng(seed)
    cos_min = np.cos(radians(CAP_RADIUS_DEG))
    z = 1.0 - rng.random(count) * (1.0 - cos_min)
    phi = rng.uniform(0.0, 2.0 * np.pi, count)
    sin_theta = np.sqrt(1.0 - z * z)
    local = np.column_stack((sin_theta * np.cos(phi), sin_theta * np.sin(phi), z))
    vectors = local @ _rotation_to_axis(CAP_CENTER).T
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
    return directory, vectors, magnitudes


@pytest.fixture(scope="module")
def synthetic_catalog(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, FloatArray, FloatArray]:
    directory = tmp_path_factory.mktemp("star_catalog")
    return _write_synthetic_catalog(directory)


def test_cone_cells_covers_all_stars_within_radius_across_poles_and_ra_wrap() -> None:
    rng = np.random.default_rng(505)

    def sample_positions(n: int) -> tuple[FloatArray, FloatArray]:
        pole_n = n // 10
        wrap_n = n // 10
        rest_n = n - pole_n - wrap_n
        pole_ra = rng.uniform(0.0, 360.0, pole_n)
        pole_dec = np.where(
            rng.random(pole_n) < 0.5,
            rng.uniform(87.0, 90.0, pole_n),
            rng.uniform(-90.0, -87.0, pole_n),
        )
        wrap_ra = np.where(
            rng.random(wrap_n) < 0.5,
            rng.uniform(0.0, 5.0, wrap_n),
            rng.uniform(355.0, 360.0, wrap_n),
        )
        wrap_dec = rng.uniform(-75.0, 75.0, wrap_n)
        rest_ra = rng.uniform(0.0, 360.0, rest_n)
        rest_dec = np.degrees(np.arcsin(rng.uniform(-1.0, 1.0, rest_n)))
        return (
            np.concatenate((pole_ra, wrap_ra, rest_ra)),
            np.concatenate((pole_dec, wrap_dec, rest_dec)),
        )

    star_ra, star_dec = sample_positions(2000)
    star_cells = cell_index(star_ra, star_dec)
    star_vectors = unit_vectors(star_ra, star_dec)

    query_ra, query_dec = sample_positions(2000)
    query_vectors = unit_vectors(query_ra, query_dec)
    radii = rng.uniform(0.5, 30.0, 2000)

    dots = query_vectors @ star_vectors.T
    for index in range(2000):
        inside = dots[index] >= cos(radians(float(radii[index])))
        needed = set(star_cells[inside].tolist())
        ra = float(query_ra[index])
        dec = float(query_dec[index])
        radius = float(radii[index])
        covered = set(cone_cells(ra, dec, radius))
        assert needed.issubset(covered)


def test_catalog_round_trip_and_cone_matches_brute_force(
    synthetic_catalog: tuple[Path, FloatArray, FloatArray],
) -> None:
    directory, input_vectors, input_magnitudes = synthetic_catalog
    catalog = StarCatalog.open(directory)

    all_indices = np.arange(len(catalog.stars), dtype=np.intp)
    stored_vectors = catalog.vectors(all_indices)
    stored_magnitudes = catalog.magnitudes(all_indices)

    tree = cKDTree(stored_vectors)
    _, nearest = tree.query(input_vectors)
    angles = angular_distance(input_vectors, stored_vectors[nearest])
    assert float(angles.max()) < 1e-6
    assert float(np.max(np.abs(input_magnitudes - stored_magnitudes[nearest]))) < 0.001

    radius = radians(10.0)
    brightest = 50
    got = catalog.cone(CAP_CENTER, radius, brightest)

    raw = np.stack([catalog.stars["x"], catalog.stars["y"], catalog.stars["z"]], axis=1)
    raw64 = raw.astype(np.float64)
    inside = raw64 @ CAP_CENTER >= cos(radius) * np.linalg.norm(raw64, axis=1)
    candidates = np.flatnonzero(inside)
    order = np.argsort(catalog.stars["mag"][candidates], kind="stable")[:brightest]
    expected = candidates[order].astype(np.intp)
    assert np.array_equal(got, expected)


def test_star_catalog_open_validates_manifest_and_checksums(
    synthetic_catalog: tuple[Path, FloatArray, FloatArray],
    tmp_path: Path,
) -> None:
    source_dir, _, _ = synthetic_catalog

    with pytest.raises(CatalogError):
        StarCatalog.open(tmp_path / "missing")

    wrong_format = tmp_path / "wrong_format"
    shutil.copytree(source_dir, wrong_format)
    manifest = json.loads((wrong_format / "manifest.json").read_text(encoding="utf-8"))
    manifest["format"] = "wrong-format"
    (wrong_format / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CatalogError):
        StarCatalog.open(wrong_format)

    corrupt = tmp_path / "corrupt"
    shutil.copytree(source_dir, corrupt)
    stars_file = corrupt / "stars.npy"
    data = bytearray(stars_file.read_bytes())
    data[-1] ^= 0xFF
    stars_file.write_bytes(bytes(data))
    with pytest.raises(CatalogError):
        StarCatalog.open(corrupt)
    opened = StarCatalog.open(corrupt, verify=False)
    assert opened.version == "test-1"

    missing_file = tmp_path / "missing_file"
    shutil.copytree(source_dir, missing_file)
    (missing_file / "cells.npy").unlink()
    with pytest.raises(CatalogError):
        StarCatalog.open(missing_file)


def test_star_catalog_open_rejects_corrupt_manifest_and_layouts(
    synthetic_catalog: tuple[Path, FloatArray, FloatArray],
    tmp_path: Path,
) -> None:
    source_dir, _, _ = synthetic_catalog

    def copy_case(name: str) -> Path:
        case_dir = tmp_path / name
        shutil.copytree(source_dir, case_dir)
        return case_dir

    list_manifest = copy_case("list_manifest")
    (list_manifest / "manifest.json").write_text(json.dumps([]), encoding="utf-8")
    with pytest.raises(CatalogError) as exc_info:
        StarCatalog.open(list_manifest)
    assert type(exc_info.value) is CatalogError

    missing_stars_entry = copy_case("missing_stars_entry")
    manifest = json.loads((missing_stars_entry / "manifest.json").read_text(encoding="utf-8"))
    del manifest["files"]["stars.npy"]
    (missing_stars_entry / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CatalogError) as exc_info:
        StarCatalog.open(missing_stars_entry)
    assert type(exc_info.value) is CatalogError

    bad_epoch = copy_case("bad_epoch")
    manifest = json.loads((bad_epoch / "manifest.json").read_text(encoding="utf-8"))
    manifest["epoch"] = "soon"
    (bad_epoch / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CatalogError) as exc_info:
        StarCatalog.open(bad_epoch)
    assert type(exc_info.value) is CatalogError

    non_monotonic_cells = copy_case("non_monotonic_cells")
    cells = np.load(non_monotonic_cells / "cells.npy").copy()
    cells[1] = 1
    cells[2] = 0
    np.save(non_monotonic_cells / "cells.npy", cells)
    manifest = json.loads((non_monotonic_cells / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"]["cells.npy"] = hashlib.sha256(
        (non_monotonic_cells / "cells.npy").read_bytes()
    ).hexdigest()
    (non_monotonic_cells / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CatalogError) as exc_info:
        StarCatalog.open(non_monotonic_cells)
    assert type(exc_info.value) is CatalogError

    bad_quad_index = copy_case("bad_quad_index")
    stars = np.load(bad_quad_index / "stars.npy", mmap_mode="r")
    quads0 = np.load(bad_quad_index / "quads-0.npy").copy()
    if len(quads0) == 0:
        pytest.skip("quads-0.npy is empty in synthetic catalog")
    quads0["stars"][0, 0] = len(stars)
    np.save(bad_quad_index / "quads-0.npy", quads0)
    manifest = json.loads((bad_quad_index / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"]["quads-0.npy"] = hashlib.sha256(
        (bad_quad_index / "quads-0.npy").read_bytes()
    ).hexdigest()
    (bad_quad_index / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CatalogError) as exc_info:
        StarCatalog.open(bad_quad_index)
    assert type(exc_info.value) is CatalogError


def test_star_catalog_code_tree_caches_per_instance(
    synthetic_catalog: tuple[Path, FloatArray, FloatArray],
) -> None:
    directory, _, _ = synthetic_catalog
    first = StarCatalog.open(directory)
    second = StarCatalog.open(directory)

    tree_a = first.code_tree(0)
    tree_b = first.code_tree(0)
    tree_other = second.code_tree(0)

    assert tree_a is tree_b
    assert tree_a is not tree_other


def test_unit_from_records_applies_proper_motion() -> None:
    records = np.zeros(1, dtype=STAR_DTYPE)
    records["x"] = 1.0
    records["y"] = 0.0
    records["z"] = 0.0
    records["pm_ra"] = 1000
    records["pm_dec"] = 0

    unmoved = unit_from_records(records, epoch=None, catalog_epoch=2017.5)
    assert np.allclose(unmoved, [[1.0, 0.0, 0.0]], atol=1e-12)

    moved = unit_from_records(records, epoch=2027.5, catalog_epoch=2017.5)
    expected_rad = radians(10.0 / 3600.0)
    angle = float(angular_distance(unmoved, moved)[0])
    assert abs(angle - expected_rad) / expected_rad < 0.01
    assert moved[0, 1] > 0.0


def test_catalog_query_returns_brightest_unique_stars_within_radius(
    synthetic_catalog: tuple[Path, FloatArray, FloatArray],
) -> None:
    directory, _, _ = synthetic_catalog
    catalog = StarCatalog.open(directory)
    ra, dec = spherical(CAP_CENTER)
    center = (float(ra[0]), float(dec[0]))
    radius_deg = 8.0
    limit = 25

    items = catalog_query(catalog)(center, radius_deg, limit)
    assert 0 < len(items) <= limit
    mags = [star.magnitude for star in items]
    assert mags == sorted(mags)
    assert len({star.identifier for star in items}) == len(items)

    item_vectors = unit_vectors(
        np.array([star.ra_deg for star in items]),
        np.array([star.dec_deg for star in items]),
    )
    angles = np.degrees(
        angular_distance(item_vectors, np.broadcast_to(CAP_CENTER, item_vectors.shape))
    )
    assert np.all(angles <= radius_deg + 1e-6)


def test_find_catalog_prefers_configured_and_falls_back_to_localappdata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from astromosaic.astrometry import star_catalog

    monkeypatch.setattr(star_catalog, "default_catalog_dirs", default_catalog_dirs)

    configured = tmp_path / "configured"
    configured.mkdir()
    (configured / "manifest.json").write_text("{}", encoding="utf-8")
    assert find_catalog(configured) == configured

    local_app_data = tmp_path / "appdata"
    default_dir = local_app_data / "AstroMosaic" / "catalog"
    default_dir.mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))

    missing = tmp_path / "missing"
    assert find_catalog(missing) is None

    (default_dir / "manifest.json").write_text("{}", encoding="utf-8")
    assert find_catalog(missing) == default_dir
