from pathlib import Path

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
    SourceMask,
    bounded_grid,
    grid_cells,
)
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.io import open_panel
from astromosaic.pipeline.ground_stitch_features import GroundFeatures, detect_ground_features

pytest.importorskip("cv2")

_SIZE = (400, 300)
_BUDGET = 256 * 1024**2


def _texture(scale: float = 1.0) -> NDArray[np.float32]:
    rng = np.random.default_rng(7)
    fine = gaussian_filter(rng.random((_SIZE[1], _SIZE[0])), 1.5)
    coarse = gaussian_filter(rng.random((_SIZE[1], _SIZE[0])), 6.0)
    image = (fine - fine.min()) / np.ptp(fine) + 2 * (coarse - coarse.min()) / np.ptp(coarse)
    result: NDArray[np.float32] = (image * scale).astype(np.float32)
    return result


def _mask(sky_rows: int, *, bottom_sky_rows: int = 0) -> SourceMask:
    width, height = _grid_size()
    labels = np.full((height, width), FOREGROUND, dtype=np.uint8)
    labels[:sky_rows] = SKY
    if bottom_sky_rows:
        labels[height - bottom_sky_rows :] = SKY
    return SourceMask(_SIZE, labels.tobytes())


def _grid_size() -> tuple[int, int]:
    return bounded_grid(_SIZE, MASK_EDGE)


def _detect(tmp_path: Path, mask: SourceMask, scale: float = 1.0, **options: int) -> GroundFeatures:
    path = tmp_path / "panel.fits"
    fits.writeto(path, _texture(scale), overwrite=True)
    lens = LensIntrinsics(_SIZE[0], _SIZE[1], 300.0)
    with open_panel(path) as source:
        return detect_ground_features(source, mask, lens, 3, _BUDGET, JobContext(), **options)


def test_features_stay_inside_the_ground_label_margin(tmp_path: Path) -> None:
    margin = 2
    mask = _mask(_grid_size()[1] // 2)
    found = _detect(tmp_path, mask, margin_cells=margin)

    assert found.panel == 3
    assert found.source_size == _SIZE
    assert found.x.size > 20
    assert found.descriptors.shape == (found.x.size, 128)
    assert found.descriptors.dtype == np.float32
    width, height = mask.size
    distance = distance_transform_cdt(mask.grid() != SKY, metric="chessboard")
    columns = grid_cells(0, _SIZE[0], _SIZE[0], width)
    rows = grid_cells(0, _SIZE[1], _SIZE[1], height)
    cx = columns[np.floor(found.x).astype(int)]
    cy = rows[np.floor(found.y).astype(int)]
    assert np.all(mask.grid()[cy, cx] == FOREGROUND)
    assert np.all(distance[cy, cx] >= margin)
    assert found.ground_cells > 0


def test_no_features_on_a_strip_thinner_than_the_margin(tmp_path: Path) -> None:
    height = _grid_size()[1]
    # A three-row ground strip between sky above and below: every cell is within
    # one cell of sky, so a two-cell margin leaves nothing.
    labels = np.full((height, _grid_size()[0]), SKY, dtype=np.uint8)
    labels[100:103] = FOREGROUND
    mask = SourceMask(_SIZE, labels.tobytes())
    found = _detect(tmp_path, mask, margin_cells=3)

    assert found.x.size == 0
    assert found.y.size == 0
    assert found.descriptors.shape == (0, 128)
    assert found.rays.shape == (0, 3)
    assert found.ground_cells == 0


def test_dark_terrain_gives_features(tmp_path: Path) -> None:
    found = _detect(tmp_path, _mask(_grid_size()[1] // 3), scale=0.02)

    assert found.x.size >= 100


def test_rays_are_unit_vectors(tmp_path: Path) -> None:
    found = _detect(tmp_path, _mask(_grid_size()[1] // 3))

    assert found.rays.shape == (found.x.size, 3)
    assert found.rays.dtype == np.float64
    assert found.x.dtype == np.float64
    assert found.x.size > 0
    np.testing.assert_allclose(np.linalg.norm(found.rays, axis=1), 1.0, atol=1e-12)
    assert np.all(found.rays[:, 2] > 0)
