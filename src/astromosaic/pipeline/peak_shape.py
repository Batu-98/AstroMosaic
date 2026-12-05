"""Tell stars from glints: measure the width of thumbnail peaks on the source pixels.

On the mask thumbnail a star and a glint on lit foliage are both a single bright cell.
On the source a star has the frame's narrow point spread, while a glint is several
times wider. A peak wider than the frame's typical star is a glint and does not count
as a star in the sky estimate. Lit foliage leaves a cluster of glints; a lone wide peak
among stars, such as a bright sky patch between dark branches, still counts as a star:
removing it could empty a sparse star window and turn that sky into ground.
"""

from math import ceil

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import label, uniform_filter

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.io import PanelSource

# Tuned on pano16-denoise and panaroma1 (2026-12-05): glints are two to three times as wide as stars.
_WIDE_FACTOR = 1.6  # of the frame's typical star width
_MIN_CELL = 3.0  # source pixels per cell; below this a glint fits in one cell like a star
_RADIUS = 7  # half side of the measuring window, source pixels
_RECENTER = 4  # source pixels; how far the window may move onto a brighter pixel
_CORE = 0.1  # share of the peak; fainter pixels are left out of the moments
_FWHM_PER_SIGMA = 2.3548  # 2 * sqrt(2 * ln 2), the Gaussian FWHM over its sigma
_MIN_STARS = 20  # measured peaks needed to know the frame's star width
_REFERENCE_ROWS = 0.25  # the top of the frame, mostly sky, sets the star width
_CLUSTER_WINDOW = 31  # cells; the sky estimate's star-free window
_CLUSTER_SHARE = 0.5  # of the peaks in that window that must be wide
_CLUSTER_COUNT = 3  # wide peaks in that window


def _width(window: NDArray[np.float64]) -> float:
    """Core width: 2.355 times the per-axis RMS spread of the bright core around the peak.

    The core is cut at ``_CORE`` of the peak, so this is less than a true FWHM; only its
    ratio to the frame's typical star is used.
    """
    border = np.concatenate((window[0], window[-1], window[:, 0], window[:, -1]))
    values = np.clip(window - np.median(border), 0.0, None)
    # The window is centered on the peak; a brighter neighbor at its edge is not measured.
    peak = float(values[_RADIUS, _RADIUS])
    if not np.isfinite(peak) or peak <= 0:
        return float("nan")
    # Only the bright core joined to the peak: a neighboring star would widen the moments.
    cores, _ = label(values > _CORE * peak)
    values = np.where(cores == cores[_RADIUS, _RADIUS], values, 0.0)
    total = float(values.sum())
    y, x = np.mgrid[: window.shape[0], : window.shape[1]]
    mx, my = float((values * x).sum()) / total, float((values * y).sum()) / total
    xx = float((values * (x - mx) ** 2).sum()) / total
    yy = float((values * (y - my) ** 2).sum()) / total
    xy = float((values * (x - mx) * (y - my)).sum()) / total
    variance = float(np.linalg.eigvalsh(np.array([[xx, xy], [xy, yy]])).mean())
    return _FWHM_PER_SIGMA * float(np.sqrt(max(variance, 0.0)))


def _window(pixels: NDArray[np.float64], y: int, x: int) -> NDArray[np.float64] | None:
    if y < _RADIUS or x < _RADIUS:
        return None
    window = pixels[y - _RADIUS : y + _RADIUS + 1, x - _RADIUS : x + _RADIUS + 1]
    if window.shape != (2 * _RADIUS + 1,) * 2 or np.isnan(window).any():
        return None
    return window


def _centered(pixels: NDArray[np.floating], y: int, x: int) -> NDArray[np.float64] | None:
    """The window around the brightest pixel within ``_RECENTER`` of (y, x).

    The cell's brightest pixel can sit on the tail of a glint centered in the next cell;
    measured there, the glint would be cut off and look narrow.
    """
    window = _window(np.asarray(pixels, dtype=np.float64), y, x)
    if window is None:
        return None
    near = window[
        _RADIUS - _RECENTER : _RADIUS + _RECENTER + 1, _RADIUS - _RECENTER : _RADIUS + _RECENTER + 1
    ]
    dy, dx = np.unravel_index(int(np.argmax(near)), near.shape)
    return _window(
        np.asarray(pixels, dtype=np.float64), y + int(dy) - _RECENTER, x + int(dx) - _RECENTER
    )


def _tile_step(source: PanelSource, halo: int, budget: int) -> int:
    """Tile side that fits the budget, halved from 1024 down to a floor of 64.

    The floor holds whatever the budget: a smaller tile would be mostly halo, so a budget
    too small for a 64 pixel tile is exceeded rather than refused.
    """
    width, height = source.descriptor.width, source.descriptor.height
    step = 1024
    while step > 64:
        side = Region(0, 0, min(width, step + 2 * halo), min(height, step + 2 * halo))
        if 2 * source.tile_bytes(side) <= budget:
            break
        step //= 2
    return step


def peak_widths(
    source: PanelSource, peaks: NDArray[np.bool_], budget: int, context: JobContext
) -> NDArray[np.float64]:
    """Core width in source pixels of each peak cell; NaN elsewhere and where unmeasurable."""
    rows, columns = peaks.shape
    width, height = source.descriptor.width, source.descriptor.height
    widths = np.full(peaks.shape, np.nan)
    if min(width / columns, height / rows) < _MIN_CELL:
        return widths
    cell_x = (np.arange(columns + 1) * width) // columns
    cell_y = (np.arange(rows + 1) * height) // rows
    halo = int(ceil(max(width / columns, height / rows))) + 2 * _RADIUS + 1
    step = _tile_step(source, halo, budget)
    peak_rows, peak_columns = np.nonzero(peaks)
    for top in range(0, height, step):
        for left in range(0, width, step):
            context.check_cancelled()
            inside = (
                (cell_y[peak_rows] >= top)
                & (cell_y[peak_rows] < top + step)
                & (cell_x[peak_columns] >= left)
                & (cell_x[peak_columns] < left + step)
            )
            if not inside.any():
                continue
            region = Region(left, top, min(step, width - left), min(step, height - top))
            tile = source.read_tile(region, halo=halo)
            pixels = np.asarray(tile.pixels, dtype=np.float64)
            if pixels.ndim == 3:
                pixels = pixels.mean(axis=2)
            pixels = np.where(tile.valid, pixels, np.nan)
            origin_x, origin_y = tile.region.x, tile.region.y
            for row, column in zip(peak_rows[inside], peak_columns[inside], strict=True):
                x0, x1 = cell_x[column] - origin_x, cell_x[column + 1] - origin_x
                y0, y1 = cell_y[row] - origin_y, cell_y[row + 1] - origin_y
                cell = pixels[y0:y1, x0:x1]
                if cell.size == 0 or np.isnan(cell).all():
                    continue
                dy, dx = np.unravel_index(int(np.nanargmax(cell)), cell.shape)
                window = _centered(pixels, y0 + int(dy), x0 + int(dx))
                if window is not None:
                    widths[row, column] = _width(window)
    return widths


def glint_peaks(
    source: PanelSource, peaks: NDArray[np.bool_], budget: int, context: JobContext
) -> tuple[NDArray[np.bool_], bool]:
    """Glints and whether they could be looked for.

    Glints are peak cells wider than ``_WIDE_FACTOR`` times the frame's typical star, where
    wide peaks are most of the peaks around them. With fewer than ``_MIN_STARS`` measurable
    peaks the typical star is unknown: no glint is found and the flag is False, so the
    caller can tell that apart from a frame without glints.
    """
    widths = peak_widths(source, peaks, budget, context)
    measured = np.isfinite(widths)
    if measured.sum() < _MIN_STARS:
        return np.zeros(peaks.shape, dtype=np.bool_), False
    top = measured.copy()
    top[int(np.ceil(peaks.shape[0] * _REFERENCE_ROWS)) :] = False
    reference = float(np.median(widths[top if top.sum() >= _MIN_STARS else measured]))
    wide = measured & (widths > _WIDE_FACTOR * reference)
    area = float(_CLUSTER_WINDOW**2)
    near_wide = uniform_filter(wide.astype(np.float64), _CLUSTER_WINDOW, mode="constant") * area
    near_peaks = uniform_filter(peaks.astype(np.float64), _CLUSTER_WINDOW, mode="constant") * area
    # The filter's rounding stays well below half a peak.
    cluster = (near_wide > _CLUSTER_COUNT - 0.5) & (near_wide > _CLUSTER_SHARE * near_peaks - 0.5)
    return np.asarray(wide & cluster, dtype=np.bool_), True


def wide_peaks(
    source: PanelSource, peaks: NDArray[np.bool_], budget: int, context: JobContext
) -> NDArray[np.bool_]:
    """The glint cells of ``glint_peaks``."""
    return glint_peaks(source, peaks, budget, context)[0]
