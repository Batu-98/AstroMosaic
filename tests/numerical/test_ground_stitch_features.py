from pathlib import Path
from typing import Any

import numpy as np
import pytest
from astropy.io import fits
from numpy.typing import NDArray
from scipy.ndimage import distance_transform_cdt, gaussian_filter

from astromosaic.core.job import JobContext
from astromosaic.core.masks import (
    FOREGROUND,
    MASK_EDGE,
    SKY,
    UNCLASSIFIED,
    SourceMask,
    bounded_grid,
    grid_cells,
)
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.io import open_panel
from astromosaic.pipeline import ground_stitch_features
from astromosaic.pipeline.ground_stitch_features import GroundFeatures, detect_ground_features

pytest.importorskip("cv2")

_SIZE = (400, 300)
_BUDGET = 256 * 1024**2


def _unit(array: NDArray[np.float64]) -> NDArray[np.float64]:
    return (array - array.min()) / np.ptp(array)


def _texture(scale: float = 1.0) -> NDArray[np.float32]:
    rng = np.random.default_rng(7)
    fine = gaussian_filter(rng.random((_SIZE[1], _SIZE[0])), 1.5)
    coarse = gaussian_filter(rng.random((_SIZE[1], _SIZE[0])), 6.0)
    result: NDArray[np.float32] = ((_unit(fine) + 2 * _unit(coarse)) * scale).astype(np.float32)
    return result


def _grid_size() -> tuple[int, int]:
    return bounded_grid(_SIZE, MASK_EDGE)


def _mask(sky_rows: int) -> SourceMask:
    width, height = _grid_size()
    labels = np.full((height, width), FOREGROUND, dtype=np.uint8)
    labels[:sky_rows] = SKY
    return SourceMask(_SIZE, labels.tobytes())


def _detect(
    tmp_path: Path,
    mask: SourceMask,
    image: NDArray[np.float32] | None = None,
    **options: Any,
) -> GroundFeatures:
    path = tmp_path / "panel.fits"
    fits.writeto(path, _texture() if image is None else image, overwrite=True)
    lens = LensIntrinsics(_SIZE[0], _SIZE[1], 300.0)
    with open_panel(path) as source:
        return detect_ground_features(source, mask, lens, 3, _BUDGET, JobContext(), **options)


def _distance_to_non_ground(mask: SourceMask, found: GroundFeatures) -> NDArray[np.int64]:
    width, height = mask.size
    distance = distance_transform_cdt(mask.grid() == FOREGROUND, metric="chessboard")
    columns = grid_cells(0, _SIZE[0], _SIZE[0], width)[np.floor(found.x).astype(int)]
    rows = grid_cells(0, _SIZE[1], _SIZE[1], height)[np.floor(found.y).astype(int)]
    assert np.all(mask.grid()[rows, columns] == FOREGROUND)
    result: NDArray[np.int64] = distance[rows, columns]
    return result


def test_features_stay_inside_the_ground_label_margin(tmp_path: Path) -> None:
    margin = 2
    mask = _mask(_grid_size()[1] // 2)
    found = _detect(tmp_path, mask, margin_cells=margin)

    assert found.panel == 3
    assert found.source_size == _SIZE
    assert found.x.size > 20
    assert found.descriptors.shape == (found.x.size, 128)
    assert found.descriptors.dtype == np.float32
    assert np.all(_distance_to_non_ground(mask, found) >= margin)
    assert found.ground_cells > 0


def test_no_features_on_a_strip_thinner_than_the_margin(tmp_path: Path) -> None:
    width, height = _grid_size()
    # A three-row ground strip between sky: the deepest row is two cells from sky,
    # so a three-cell margin leaves no ground cell and detection is skipped.
    labels = np.full((height, width), SKY, dtype=np.uint8)
    labels[100:103] = FOREGROUND
    found = _detect(tmp_path, SourceMask(_SIZE, labels.tobytes()), margin_cells=3)

    assert found.x.size == 0
    assert found.y.size == 0
    assert found.descriptors.shape == (0, 128)
    assert found.rays.shape == (0, 3)
    assert found.ground_cells == 0


def test_thin_strip_that_keeps_some_cells_still_respects_the_margin(tmp_path: Path) -> None:
    width, height = _grid_size()
    labels = np.full((height, width), SKY, dtype=np.uint8)
    labels[100:109] = FOREGROUND  # distances 1..5..1; rows 101..107 survive margin 2
    mask = SourceMask(_SIZE, labels.tobytes())
    found = _detect(tmp_path, mask, margin_cells=2)

    assert found.ground_cells == 7 * width
    assert np.all(_distance_to_non_ground(mask, found) >= 2)
    assert found.x.size > 0


def test_unclassified_cells_get_a_margin_and_the_border_does_not(tmp_path: Path) -> None:
    width, height = _grid_size()
    labels = np.full((height, width), FOREGROUND, dtype=np.uint8)
    labels[:, :100] = UNCLASSIFIED
    mask = SourceMask(_SIZE, labels.tobytes())
    found = _detect(tmp_path, mask, margin_cells=2)

    # Column 100 is at distance 1; the rest reach 2 or more. The right and bottom
    # image borders are not boundaries, so those cells are all kept.
    assert found.ground_cells == (width - 101) * height
    assert found.x.size > 20
    assert np.all(_distance_to_non_ground(mask, found) >= 2)
    assert found.x.min() >= 100 * _SIZE[0] / width


def _dim_next_to_bright() -> NDArray[np.float32]:
    rng = np.random.default_rng(11)
    fine = _unit(gaussian_filter(rng.random((_SIZE[1], _SIZE[0])), 1.5))
    image = np.empty((_SIZE[1], _SIZE[0]), dtype=np.float64)
    half = _SIZE[0] // 2
    image[:, :half] = 0.05 + 0.0015 * fine[:, :half]  # dim, very low local contrast
    image[:, half:] = 1.0 + 0.8 * fine[:, half:]  # bright and contrasty
    result: NDArray[np.float32] = image.astype(np.float32)
    return result


def test_clahe_recovers_features_in_low_contrast_terrain(tmp_path: Path) -> None:
    mask = _mask(0)
    image = _dim_next_to_bright()
    with_clahe = _detect(tmp_path, mask, image)
    without = _detect(tmp_path, mask, image, clahe=False)
    half = _SIZE[0] // 2

    dim_with = int(np.count_nonzero(with_clahe.x < half - 20))
    dim_without = int(np.count_nonzero(without.x < half - 20))
    assert dim_with >= 50
    assert dim_with > 2 * dim_without


def test_per_cell_cap_spreads_features_when_strong_ones_cluster(tmp_path: Path) -> None:
    rng = np.random.default_rng(3)
    image = 0.05 * _unit(gaussian_filter(rng.random((_SIZE[1], _SIZE[0])), 1.5))
    spots = np.zeros_like(image)
    spots[4:70:4, 4:70:4] = 1.0  # a dense grid of strong blobs in the top-left corner
    image = (image + 5.0 * gaussian_filter(spots, 1.5)).astype(np.float32)
    found = _detect(tmp_path, _mask(0), image)

    grid_w, grid_h = bounded_grid(_SIZE, 12)
    cx = np.minimum((found.x * grid_w / _SIZE[0]).astype(int), grid_w - 1)
    cy = np.minimum((found.y * grid_h / _SIZE[1]).astype(int), grid_h - 1)
    counts = np.bincount(cy * grid_w + cx, minlength=grid_w * grid_h)

    # The corner cells are saturated, never above the cap.
    assert counts.max() == ground_stitch_features._MAX_PER_CELL
    assert np.count_nonzero(counts) >= 20


def test_rays_are_unit_vectors(tmp_path: Path) -> None:
    found = _detect(tmp_path, _mask(_grid_size()[1] // 3))

    assert found.rays.shape == (found.x.size, 3)
    assert found.rays.dtype == np.float64
    assert found.x.dtype == np.float64
    assert found.x.size > 0
    np.testing.assert_allclose(np.linalg.norm(found.rays, axis=1), 1.0, atol=1e-12)
    assert np.all(found.rays[:, 2] > 0)


def test_empty_result_names_its_cause(tmp_path: Path) -> None:
    width, height = _grid_size()
    labels = np.full((height, width), SKY, dtype=np.uint8)
    labels[100:103] = FOREGROUND
    thin = _detect(tmp_path, SourceMask(_SIZE, labels.tobytes()), margin_cells=3)
    assert thin.empty_reason is not None and "margin" in thin.empty_reason
    sky_only = _detect(
        tmp_path, SourceMask(_SIZE, np.full((height, width), SKY, np.uint8).tobytes())
    )
    assert sky_only.empty_reason is not None and "no ground" in sky_only.empty_reason.lower()
