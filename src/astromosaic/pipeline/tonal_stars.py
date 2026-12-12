"""Star flux pairs for the R5a joint tonal solve.

Around each overlap sample point, the brightest unsaturated star in a small window of
the first panel is centroided, carried through the sky into the second panel and
found there again. Both are measured with the same circular aperture and a local
annulus on full-resolution cutouts read from the original files. The flux ratio of one star
depends only on the two panels' gains and vignetting, so it fixes the gains that the
smooth sky alone cannot separate from offsets and planes.

Only the green channel of color panels is measured: stars of a few pixels fall on
different Bayer photosites in the two panels, and the interpolated red and blue fluxes
scatter by about 35% against 18% for green (panaroma1). The solve treats the gain
change of a panel as achromatic.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from typing import TYPE_CHECKING, Protocol

import numpy as np
from numpy.typing import NDArray

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.photometry.tonal import StarPairs, TonalSamples

if TYPE_CHECKING:
    from astromosaic.pipeline.tonal_fit import TonalPanel

type FloatArray = NDArray[np.float64]


class FullFrame(Protocol):
    """Full-resolution pixels of a panel, read one region at a time (thread safe)."""

    @property
    def width(self) -> int: ...

    @property
    def height(self) -> int: ...

    def read(self, region: Region) -> Tile: ...


_SEARCH = 24  # half size of the search window around a sample point
_FIND = 5  # half size of the window that finds the star again in the other panel
_CORE = 7.0  # aperture radius; wide enough for comatic stars near the corners
_ANNULUS = (10.0, 14.0)
_HALF = 15  # half size of the measurement cutout; covers the annulus
_MIN_SNR = 30.0  # peak above the background, in background standard deviations
_MAX_OFFSET = 3.0  # pixels between the predicted and the found position
_PLATEAU = 0.97  # fraction of the peak that marks a flat (saturated) top
_MAX_PLATEAU = 2  # pixels near the peak allowed besides the peak itself
_GREEN = 1
_WORKERS = 4
_GEOMETRY_LOCK = Lock()


def _cutouts(
    level: FullFrame, x: FloatArray, y: FloatArray, half: int
) -> tuple[NDArray[np.float64], NDArray[np.bool_], NDArray[np.int64], NDArray[np.int64]]:
    """Square cutouts around integer centers; invalid where any pixel is missing."""
    column = np.rint(x).astype(np.int64)
    row = np.rint(y).astype(np.int64)
    inside = (
        (column >= half) & (row >= half)
        & (column < level.width - half) & (row < level.height - half)
    )  # fmt: skip
    steps = np.arange(-half, half + 1)
    size = steps.size
    pixels = np.full((x.size, size, size, 3), np.nan)
    ok = np.zeros(x.size, dtype=np.bool_)
    indices = np.flatnonzero(inside)
    for index in indices:
        tile = level.read(Region(int(column[index]) - half, int(row[index]) - half, size, size))
        data = np.asarray(tile.pixels, dtype=np.float64)
        if data.ndim == 2:
            data = np.repeat(data[..., None], 3, axis=2)
        pixels[index] = data[..., :3]
        ok[index] = bool(np.all(tile.valid))
    return pixels, ok, column, row


def _brightest(pixels: NDArray[np.float64]) -> tuple[FloatArray, FloatArray, FloatArray]:
    """Offset of the brightest pixel from the cutout center, and its SNR.

    The cutouts are wholly valid; a non-finite value counts as the background.
    """
    luma = pixels.mean(axis=3)
    count, size, _ = luma.shape
    flat = luma.reshape(count, -1)
    finite = np.isfinite(flat)
    peak = np.argmax(np.where(finite, flat, -np.inf), axis=1)
    py, px = np.divmod(peak, size)
    if not finite.all():
        flat = np.where(finite, flat, np.median(flat[finite]) if finite.any() else 0.0)
    background = np.median(flat, axis=1)
    sigma = 1.4826 * np.median(np.abs(flat - background[:, None]), axis=1)
    value = flat[np.arange(count), peak]
    snr = (value - background) / np.maximum(sigma, 1e-12)
    half = (size - 1) / 2
    return px - half, py - half, snr


def _photometry(pixels: NDArray[np.float64]) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
    """Per-channel aperture flux around the cutout center; False when saturated or weak."""
    size = pixels.shape[1]
    half = (size - 1) / 2
    yy, xx = np.mgrid[0:size, 0:size] - half
    distance = np.hypot(xx, yy)
    core = distance <= _CORE
    annulus = (distance >= _ANNULUS[0]) & (distance <= _ANNULUS[1])
    background = np.median(pixels[:, annulus, :], axis=1)  # (n, 3)
    flux = (pixels[:, core, :] - background[:, None, :]).sum(axis=1)
    luma = pixels.mean(axis=3)
    peak = luma[:, core].max(axis=1)
    plateau = np.count_nonzero(luma[:, core] >= _PLATEAU * peak[:, None], axis=1) - 1
    good = np.all(flux > 0, axis=1) & (plateau <= _MAX_PLATEAU)
    return flux, good


def measure_star_pairs(
    panels: Sequence[TonalPanel], samples: TonalSamples, context: JobContext
) -> StarPairs | None:
    """Star flux pairs near the overlap samples; panels need ``full`` and ``geometry``."""
    parts: dict[str, list[NDArray[np.generic]]] = {
        key: [] for key in ("first", "second", "channel", "fa", "fb", "ra", "rb")
    }
    keys = [
        (int(i), int(j))
        for i, j in np.unique(np.stack((samples.first, samples.second), axis=1), axis=0)
    ]

    def one(pair: tuple[int, int]) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray] | None:
        context.check_cancelled()
        i, j = pair
        a, b = panels[i], panels[j]
        full_a, full_b = a.full, b.full
        if full_a is None or full_b is None:
            return None
        rows = np.flatnonzero((samples.first == i) & (samples.second == j))
        x = (samples.first_uv[rows, 0] + 1) / 2 * (a.width - 1)
        y = (samples.first_uv[rows, 1] + 1) / 2 * (a.height - 1)
        return _measure(a, b, full_a, full_b, x, y)

    # NumPy releases the GIL in the cutout gathers and medians.
    workers = max(1, min(_WORKERS, os.cpu_count() or 1, len(keys)))
    with ThreadPoolExecutor(workers, thread_name_prefix="astromosaic-stars") as pool:
        results = list(pool.map(one, keys))
    for (i, j), found in zip(keys, results, strict=True):
        if found is None:
            continue
        flux_a, flux_b, radius_a, radius_b = found
        count = flux_a.shape[0]
        channel = _GREEN if flux_a.shape[1] == 3 else 0
        parts["first"].append(np.full(count, i))
        parts["second"].append(np.full(count, j))
        parts["channel"].append(np.full(count, channel))
        parts["fa"].append(flux_a[:, channel])
        parts["fb"].append(flux_b[:, channel])
        parts["ra"].append(radius_a)
        parts["rb"].append(radius_b)
    if not parts["first"]:
        return None
    return StarPairs(
        first=np.concatenate(parts["first"]).astype(np.int64),
        second=np.concatenate(parts["second"]).astype(np.int64),
        channel=np.concatenate(parts["channel"]).astype(np.int64),
        first_flux=np.concatenate(parts["fa"]).astype(np.float64),
        second_flux=np.concatenate(parts["fb"]).astype(np.float64),
        first_radius=np.concatenate(parts["ra"]).astype(np.float64),
        second_radius=np.concatenate(parts["rb"]).astype(np.float64),
    )


def _measure(
    a: TonalPanel,
    b: TonalPanel,
    full_a: FullFrame,
    full_b: FullFrame,
    x: FloatArray,
    y: FloatArray,
) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray] | None:
    pixels, ok, column, row = _cutouts(full_a, x, y, _SEARCH)
    if not ok.any():
        return None
    dx, dy, snr = _brightest(pixels[ok])
    keep = snr >= _MIN_SNR
    if not keep.any():
        return None
    sx = column[ok][keep] + dx[keep]
    sy = row[ok][keep] + dy[keep]
    cut_a, ok_a, _, _ = _cutouts(full_a, sx, sy, _HALF)
    with _GEOMETRY_LOCK:  # a WCS-backed geometry is not safe to share between threads
        mapped = b.geometry.inverse(a.geometry.forward(sx, sy))
    bx, by = mapped[:, 0], mapped[:, 1]
    finite = np.isfinite(bx) & np.isfinite(by)
    bx, by = np.where(finite, bx, -1e9), np.where(finite, by, -1e9)
    near, ok_near, near_column, near_row = _cutouts(full_b, bx, by, _FIND)
    ok_b = finite & ok_near
    offset_x = np.zeros(sx.size)
    offset_y = np.zeros(sx.size)
    if ok_b.any():
        found_x, found_y, _ = _brightest(near[ok_b])
        offset_x[ok_b], offset_y[ok_b] = found_x, found_y
    tx = near_column + offset_x
    ty = near_row + offset_y
    ok_b &= np.hypot(tx - bx, ty - by) <= _MAX_OFFSET
    cut_b, ok_cut_b, _, _ = _cutouts(full_b, tx, ty, _HALF)
    use = ok_a & ok_b & ok_cut_b
    if not use.any():
        return None
    flux_a, good_a = _photometry(cut_a[use])
    flux_b, good_b = _photometry(cut_b[use])
    good = good_a & good_b
    if not good.any():
        return None
    channels = 1 if a.level.pixels.ndim == 2 else a.level.pixels.shape[2]
    ra = _radius(a, sx[use][good], sy[use][good])
    rb = _radius(b, tx[use][good], ty[use][good])
    return flux_a[good][:, :channels], flux_b[good][:, :channels], ra, rb


def _radius(panel: TonalPanel, x: FloatArray, y: FloatArray) -> FloatArray:
    cx, cy = panel.center
    return np.asarray(np.hypot(x - cx, y - cy) / panel.radius, dtype=np.float64)
