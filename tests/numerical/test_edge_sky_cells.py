"""Cells of an automatic mask that plainly carry the wrong label change before refinement.

The automatic estimate can label a dome of sky cells above a ridge or a bush as ground, taller
than the pixel refinement's band. ``cell_corrected_mask`` compares each ground cell near the
sky with nearby sky and ground cells and gives back the ones that look like sky. It also
gives the ground the sky cells that are as dark as the ground they join, such as a summit.
"""

import warnings
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from numpy.typing import NDArray

from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.io import open_panel
from astromosaic.pipeline.edge_refine import (
    _row_median,
    _without_step,
    cell_corrected_mask,
    shared_refiners,
)

WIDTH, HEIGHT = 3840, 1280
COLUMNS, ROWS = bounded_grid((WIDTH, HEIGHT), MASK_EDGE)
CELL = WIDTH // COLUMNS  # 10 px
RIDGE = 800  # first ground row of the flat part
DOME = slice(150, 170)  # cell columns of the false ground dome
DOME_CELLS = 4


def _truth() -> NDArray[np.bool_]:
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
    return np.asarray(y >= RIDGE + 40 * np.sin(x / 300.0))


def _image(truth: NDArray[np.bool_], ground_level: float, seed: int = 0) -> NDArray[np.float32]:
    """Sky brightening toward the horizon with stars, and textured ground."""
    rng = np.random.default_rng(seed)
    y = np.arange(HEIGHT, dtype=np.float32)[:, None]
    sky = 80.0 + 30.0 * (y / HEIGHT) + rng.normal(0, 3.0, (HEIGHT, WIDTH))
    stars = rng.random((HEIGHT, WIDTH)) < 0.004
    sky = np.where(stars, sky + 400.0, sky)
    ground = ground_level + rng.normal(0, 6.0, (HEIGHT, WIDTH))
    return np.asarray(np.where(truth, ground, sky), np.float32)


def _cells(truth: NDArray[np.bool_]) -> NDArray[np.float64]:
    """The ground share of each mask cell."""
    rows = (np.arange(HEIGHT) * ROWS) // HEIGHT
    columns = (np.arange(WIDTH) * COLUMNS) // WIDTH
    share = np.zeros((ROWS, COLUMNS))
    np.add.at(share, (rows[:, None], columns[None, :]), truth.astype(np.float64))
    counts = np.zeros((ROWS, COLUMNS))
    np.add.at(counts, (rows[:, None], columns[None, :]), 1.0)
    return share / counts


def _mask_with_dome(share: NDArray[np.float64]) -> tuple[SourceMask, NDArray[np.bool_]]:
    """The estimator's labels (ground with a one-cell margin) and a dome of sky labelled ground."""
    ground = share > 0.0
    ground[1:] |= ground[:-1].copy()  # one-cell margin above the ground
    dome = np.zeros_like(ground)
    for column in range(DOME.start, DOME.stop):
        top = int(np.argmax(ground[:, column]))
        dome[top - DOME_CELLS : top, column] = True
    labels = np.where(ground | dome, FOREGROUND, SKY).astype(np.uint8)
    return SourceMask((WIDTH, HEIGHT), labels.tobytes()), dome


def _write(tmp_path: Path, image: NDArray[np.float32]) -> Path:
    path = tmp_path / "panel.fits"
    fits.writeto(path, image)
    return path


def _corrected(path: Path, mask: SourceMask) -> NDArray[np.uint8]:
    with open_panel(path) as raw:
        return cell_corrected_mask(raw, mask).grid()


def test_a_false_ground_dome_over_dark_ground_returns_to_the_sky(tmp_path: Path) -> None:
    truth = _truth()
    share = _cells(truth)
    mask, dome = _mask_with_dome(share)
    grid = _corrected(_write(tmp_path, _image(truth, 30.0)), mask)
    assert np.all(grid[dome] == SKY)
    # No cell holding real ground goes to the sky.
    assert np.all(grid[share >= 0.1] == FOREGROUND)


def test_a_false_ground_dome_over_bright_ground_returns_to_the_sky(tmp_path: Path) -> None:
    truth = _truth()
    share = _cells(truth)
    mask, dome = _mask_with_dome(share)
    grid = _corrected(_write(tmp_path, _image(truth, 180.0)), mask)
    assert np.all(grid[dome] == SKY)
    assert np.all(grid[share >= 0.1] == FOREGROUND)


def test_thin_branches_in_the_dome_stay_ground(tmp_path: Path) -> None:
    truth = _truth()
    share = _cells(truth)
    mask, dome = _mask_with_dome(share)
    image = _image(truth, 30.0)
    branches = np.zeros_like(truth)
    rows = np.flatnonzero(dome.any(axis=1))
    top, bottom = rows.min() * CELL, (rows.max() + 1) * CELL
    for x in range(DOME.start * CELL + 5, DOME.stop * CELL, 2 * CELL):
        branches[top:bottom, x : x + 2] = True  # a 2 px twig through every other column
    image[branches] = 30.0
    grid = _corrected(_write(tmp_path, image), mask)
    twig_cells = _cells(branches) > 0.0
    assert np.all(grid[twig_cells & dome] == FOREGROUND)


def test_a_bright_star_leaves_no_ground_patch_in_the_returned_sky(tmp_path: Path) -> None:
    truth = _truth()
    share = _cells(truth)
    mask, dome = _mask_with_dome(share)
    image = _image(truth, 30.0)
    row = int(np.flatnonzero(dome[:, 160])[1])  # inside the dome, away from the real ground
    top, left = row * CELL, 160 * CELL
    image[top + 3 : top + 7, left + 3 : left + 7] = 5000.0
    grid = _corrected(_write(tmp_path, image), mask)
    assert np.all(grid[dome] == SKY)
    assert np.all(grid[share >= 0.1] == FOREGROUND)


def test_a_star_patch_that_meets_the_ground_at_a_corner_returns(tmp_path: Path) -> None:
    truth = _truth()
    share = _cells(truth)
    ground = share > 0.0
    top = int(np.argmax(ground[:, 160]))
    patch = np.zeros_like(ground)
    patch[top - 3 : top - 1, 159:161] = True
    patch[top - 1, 161] = True  # meets the patch above and the ground only at corners
    ground[top, 161] = False
    ground[top, 162] = True
    mask = SourceMask(
        (WIDTH, HEIGHT), np.where(ground | patch, FOREGROUND, SKY).astype(np.uint8).tobytes()
    )
    image = _image(truth, 30.0)
    for row, column in np.argwhere(patch):
        y, x = row * CELL + 3, column * CELL + 3
        image[y : y + 4, x : x + 4] = 5000.0
    grid = _corrected(_write(tmp_path, image), mask)
    assert np.all(grid[patch & (share == 0.0)] == SKY)


SUMMIT_CELLS = 5


def _with_summit(truth: NDArray[np.bool_]) -> tuple[NDArray[np.bool_], SourceMask]:
    """A summit above the ridge, and a mask that labels all of it sky."""
    labels = np.where(_cells(truth) > 0.0, FOREGROUND, SKY).astype(np.uint8)
    x = np.arange(WIDTH)
    ridge = np.argmax(truth, axis=0)
    height = SUMMIT_CELLS * CELL * np.clip(1 - np.abs(x - 1600) / 120.0, 0, None)
    summit = np.arange(HEIGHT)[:, None] >= (ridge - height)[None, :]
    return summit, SourceMask((WIDTH, HEIGHT), labels.tobytes())


def test_a_summit_labelled_sky_becomes_ground(tmp_path: Path) -> None:
    summit, mask = _with_summit(_truth())
    share = _cells(summit)
    grid = _corrected(_write(tmp_path, _image(summit, 30.0)), mask)
    assert (mask.grid()[share >= 0.99] == SKY).sum() > 20  # the mask misses the summit
    assert np.all(grid[share >= 0.99] == FOREGROUND)
    assert np.all(grid[(share == 0.0) & (mask.grid() == SKY)] == SKY)


def test_sky_the_user_painted_stays_sky(tmp_path: Path) -> None:
    summit, mask = _with_summit(_truth())
    path = _write(tmp_path, _image(summit, 30.0))
    with shared_refiners(hand_masks=[mask]):
        grid = _corrected(path, mask)
    assert np.all(grid[mask.grid() == SKY] == SKY)


def test_a_dark_cloud_on_the_ridge_stays_sky(tmp_path: Path) -> None:
    truth = _truth()
    cloud, mask = _with_summit(truth)
    image = _image(truth, 30.0)
    image[cloud & ~truth] *= 0.75  # a quarter darker than the sky, still far from the ground
    grid = _corrected(_write(tmp_path, image), mask)
    assert np.all(grid[mask.grid() == SKY] == SKY)


def test_a_bright_cloud_beside_bright_ground_stays_sky(tmp_path: Path) -> None:
    truth = _truth()
    cloud, mask = _with_summit(truth)
    image = _image(truth, 180.0)
    image[cloud & ~truth] = 170.0
    grid = _corrected(_write(tmp_path, image), mask)
    assert np.all(grid[mask.grid() == SKY] == SKY)


def test_a_dark_patch_that_does_not_touch_the_ground_stays_sky(tmp_path: Path) -> None:
    truth = _truth()
    _, mask = _with_summit(truth)
    image = _image(truth, 30.0)
    image[RIDGE - 110 : RIDGE - 80, 1600:1640] = 30.0
    grid = _corrected(_write(tmp_path, image), mask)
    assert np.all(grid[mask.grid() == SKY] == SKY)


def test_a_mask_without_both_labels_comes_back_unchanged(tmp_path: Path) -> None:
    truth = _truth()
    labels = np.full((ROWS, COLUMNS), SKY, dtype=np.uint8)
    mask = SourceMask((WIDTH, HEIGHT), labels.tobytes())
    with open_panel(_write(tmp_path, _image(truth, 30.0))) as raw:
        assert cell_corrected_mask(raw, mask) is mask


def test_the_shared_scope_corrects_a_mask_once(tmp_path: Path) -> None:
    truth = _truth()
    mask, _ = _mask_with_dome(_cells(truth))
    path = _write(tmp_path, _image(truth, 30.0))
    with shared_refiners():
        with open_panel(path) as raw:
            first = cell_corrected_mask(raw, mask)
        with open_panel(path) as raw:
            second = cell_corrected_mask(raw, mask)
    assert second is first


def _wall_scene(
    darkening: float = 0.0, haze: float | None = None
) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
    """Sky over a dark wall in the right half, its left end darker by ``darkening``.

    ``haze`` puts ground of that share of the sky level in the lower left instead of sky.
    """
    truth = np.zeros((HEIGHT, WIDTH), dtype=np.bool_)
    truth[600:, 2400:] = True
    image = _image(truth, 30.0)
    x = np.arange(WIDTH, dtype=np.float32)[None, :]
    shade = 1.0 - darkening * np.clip(1.0 - x / 1500.0, 0.0, 1.0)
    image = np.where(truth, image, image * shade).astype(np.float32)
    if haze is not None:
        rng = np.random.default_rng(5)
        y = np.arange(HEIGHT, dtype=np.float32)[:, None]
        level = (80.0 + 30.0 * y / HEIGHT) * haze + rng.normal(0, 3.0, (HEIGHT, WIDTH))
        hazy = np.zeros_like(truth)
        hazy[800:, :1200] = True
        image[hazy] = level.astype(np.float32)[hazy]
        truth = truth | hazy
    return image, truth


def _mask_of(ground: NDArray[np.bool_]) -> SourceMask:
    labels = np.where(ground, FOREGROUND, SKY).astype(np.uint8)
    return SourceMask((WIDTH, HEIGHT), labels.tobytes())


def test_a_strip_of_sky_at_the_frame_edge_far_from_real_ground_returns(tmp_path: Path) -> None:
    image, truth = _wall_scene()
    ground = _cells(truth) > 0.0
    strip = np.zeros_like(ground)
    strip[-5:, 40:60] = True
    grid = _corrected(_write(tmp_path, image), _mask_of(ground | strip))
    assert np.all(grid[strip] == SKY)
    assert np.all(grid[ground] == FOREGROUND)


def test_a_deep_block_of_darkening_sky_returns(tmp_path: Path) -> None:
    image, truth = _wall_scene(darkening=0.3)
    ground = _cells(truth) > 0.0
    corner = np.zeros_like(ground)
    corner[40:, :60] = True  # far deeper than one pass of the correction reaches
    grid = _corrected(_write(tmp_path, image), _mask_of(ground | corner))
    assert np.mean(grid[corner] == SKY) > 0.99
    assert np.all(grid[ground] == FOREGROUND)


def test_hazy_ground_close_to_the_sky_level_stays_ground(tmp_path: Path) -> None:
    image, truth = _wall_scene(haze=0.93)
    ground = _cells(truth) > 0.0
    ground[1:] |= ground[:-1].copy()
    grid = _corrected(_write(tmp_path, image), _mask_of(ground))
    assert np.mean(grid[_cells(truth) >= 0.99] == FOREGROUND) > 0.99


def test_ground_the_user_painted_far_from_the_sky_stays_ground(tmp_path: Path) -> None:
    image, truth = _wall_scene()
    ground = _cells(truth) > 0.0
    corner = np.zeros_like(ground)
    corner[40:, :60] = True
    mask = _mask_of(ground | corner)
    path = _write(tmp_path, image)
    with shared_refiners(hand_masks=[mask]):
        grid = _corrected(path, mask)
    assert np.all(grid[60:, 5:40] == FOREGROUND)


@pytest.mark.parametrize(("change", "kept"), [(0.10, True), (0.20, False), (-0.10, False)])
def test_a_returned_region_may_be_a_little_brighter_but_not_darker(
    change: float, kept: bool
) -> None:
    # Glow brightens toward the ridge (0.10 on panaroma1); hazy ground is darker than the sky.
    rng = np.random.default_rng(9)
    grid = np.full((60, 90), SKY, dtype=np.uint8)
    grid[30:] = FOREGROUND
    returned = np.zeros(grid.shape, dtype=np.bool_)
    returned[30:40, 20:70] = True
    level = np.where(returned, 100.0 * (1.0 + change), 100.0)
    features = level[..., None] + rng.normal(0, 1.0, (*grid.shape, 5))
    result = _without_step(features, grid, returned)
    assert np.array_equal(result, returned if kept else np.zeros_like(returned))


def test_the_row_median_equals_numpys_and_stays_quiet_on_empty_rows() -> None:
    random = np.random.default_rng(5)
    values = random.normal(size=(400, 12, 5)) * 10.0 ** random.integers(-6, 6, (400, 1, 5))
    values[np.arange(12) >= random.integers(0, 13, (400, 1))] = np.nan  # as _nearest fills them
    values[::7, 3] = np.nan  # and anywhere else
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        expected = np.nanmedian(values, axis=1)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        found = _row_median(values)
    assert np.isnan(found).any() and np.isfinite(found).any()
    np.testing.assert_array_equal(found, expected)
