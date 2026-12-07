"""Ground cells of an automatic mask that are plain sky return to the sky before refinement.

The automatic estimate can label a dome of sky cells above a ridge or a bush as ground, taller
than the pixel refinement's band. ``sky_corrected_mask`` compares each ground cell near the
sky with nearby sky and ground cells and gives back the ones that look like sky.
"""

from pathlib import Path

import numpy as np
from astropy.io import fits
from numpy.typing import NDArray

from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.io import open_panel
from astromosaic.pipeline.edge_refine import shared_refiners, sky_corrected_mask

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
        return sky_corrected_mask(raw, mask).grid()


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


def test_a_mask_without_both_labels_comes_back_unchanged(tmp_path: Path) -> None:
    truth = _truth()
    labels = np.full((ROWS, COLUMNS), SKY, dtype=np.uint8)
    mask = SourceMask((WIDTH, HEIGHT), labels.tobytes())
    with open_panel(_write(tmp_path, _image(truth, 30.0))) as raw:
        assert sky_corrected_mask(raw, mask) is mask


def test_the_shared_scope_corrects_a_mask_once(tmp_path: Path) -> None:
    truth = _truth()
    mask, _ = _mask_with_dome(_cells(truth))
    path = _write(tmp_path, _image(truth, 30.0))
    with shared_refiners():
        with open_panel(path) as raw:
            first = sky_corrected_mask(raw, mask)
        with open_panel(path) as raw:
            second = sky_corrected_mask(raw, mask)
    assert second is first
