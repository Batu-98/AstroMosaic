"""Sky-masked star detection for the panel graph.

Unlike ``astrometry.stars``, which keeps isolated stars for photometry, this
detector keeps many stars spread over the whole valid sky so that panel edges
and narrow overlaps are represented
([reorientation plan, Section 5.2](../../../docs/core_base_update.md#52-panel-graph-from-stars)).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from typing import Any, cast

import numpy as np
import sep
from numpy.typing import NDArray
from scipy.ndimage import binary_erosion

from astromosaic.astrometry.stars import astrometry_pixels
from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.io import PanelSource
from astromosaic.pipeline.step_store import Step

DEFAULT_STAR_LIMIT = 2000
COVERAGE_CELL = 32  # source pixels per side of a coverage cell
_HALO = 32
_TILE = 1024
_MIN_TILE = 128
_PER_PIXEL_BYTES = 64  # SEP background, residual, masks and erosion scratch
_GRID_CELLS = 64
_MASK_CLEARANCE = 3  # pixels between a detection and invalid samples
_MAX_SIGMA = 8.0
_MAX_ELONGATION = 3.0
_EXTRACT_ATTEMPTS = 4
_EMPTY_OBJECTS = np.dtype(
    [(name, np.float64) for name in ("x", "y", "a", "b", "flux", "peak")] + [("flag", np.int16)]
)
_FAST_THRESHOLD_FACTOR = 3.0
_TILE_STAR_FACTOR = 3.0  # stars wanted per tile, relative to an even share
_MIN_TILE_STARS = 20

FloatArray = NDArray[np.float64]


class FeatureBudgetError(ValueError):
    """A detection tile and its halo do not fit the working budget."""


@dataclass(frozen=True, slots=True)
class StarList:
    """Detected stars of one panel, in zero-based source pixels."""

    width: int
    height: int
    x: FloatArray
    y: FloatArray
    flux: FloatArray
    peak: FloatArray
    fwhm: FloatArray
    elongation: FloatArray
    # Coverage cells (COVERAGE_CELL px) with at least half of their samples valid.
    coverage: NDArray[np.bool_]
    valid_count: int | None = None  # valid samples; coverage cells when not given

    def __len__(self) -> int:
        return int(self.x.size)

    @property
    def valid_pixels(self) -> float:
        if self.valid_count is not None:
            return float(self.valid_count)
        return float(np.count_nonzero(self.coverage)) * COVERAGE_CELL**2

    def subset(self, indices: NDArray[np.intp]) -> StarList:
        return StarList(
            self.width,
            self.height,
            self.x[indices],
            self.y[indices],
            self.flux[indices],
            self.peak[indices],
            self.fwhm[indices],
            self.elongation[indices],
            self.coverage,
            self.valid_count,
        )


def _grid_shape(width: int, height: int) -> tuple[int, int]:
    columns = max(1, round(np.sqrt(_GRID_CELLS * width / height)))
    rows = max(1, round(_GRID_CELLS / columns))
    return columns, rows


def spread_selection(
    x: FloatArray, y: FloatArray, flux: FloatArray, width: int, height: int, limit: int
) -> NDArray[np.intp]:
    """Pick up to ``limit`` stars: the brightest of each grid cell first, then by flux."""
    if x.size <= limit:
        return np.asarray(np.argsort(-flux, kind="stable"), dtype=np.intp)
    columns, rows = _grid_shape(width, height)
    cell = np.clip((y * rows / height).astype(np.intp), 0, rows - 1) * columns + np.clip(
        (x * columns / width).astype(np.intp), 0, columns - 1
    )
    order = np.lexsort((-flux, cell))
    sorted_cells = cell[order]
    first = np.r_[0, np.flatnonzero(np.diff(sorted_cells)) + 1]
    rank = np.arange(order.size) - np.repeat(first, np.diff(np.r_[first, order.size]))
    quota = max(1, limit // (2 * columns * rows))
    chosen = order[rank < quota]
    if chosen.size < limit:
        rest = np.setdiff1d(np.arange(x.size), chosen, assume_unique=True)
        rest = rest[np.argsort(-flux[rest], kind="stable")][: limit - chosen.size]
        chosen = np.concatenate((chosen, rest))
    chosen = chosen[:limit]
    return np.asarray(chosen[np.argsort(-flux[chosen], kind="stable")], dtype=np.intp)


def detection_tile(source: PanelSource, budget: int) -> tuple[int, int]:
    """The side of a detection tile and the bytes one takes.

    The side changes the background grid, and with it the stars that are found. It therefore
    follows from the whole budget, however many panels are measured at once.
    """
    step = _TILE
    while step >= _MIN_TILE:
        window = Region(0, 0, step + 2 * _HALO, step + 2 * _HALO)
        needed = source.tile_bytes(window) + _PER_PIXEL_BYTES * window.width * window.height
        if needed <= budget:
            return step, needed
        step //= 2
    raise FeatureBudgetError("The working budget cannot fit a star detection tile and its halo.")


def _extract(
    residual: NDArray[np.float32],
    rms: NDArray[np.float32],
    masked: NDArray[np.bool_],
    threshold: float,
) -> NDArray[np.void]:
    """Run SEP, raising the threshold when a dense field fills its pixel buffers.

    A tile that still exceeds SEP's limits yields no detections instead of failing
    the panel; the remaining tiles keep the panel measurable.
    """
    for attempt in range(_EXTRACT_ATTEMPTS):
        try:
            return cast(
                NDArray[np.void],
                sep.extract(
                    residual,
                    threshold * 1.6**attempt,
                    err=rms,
                    mask=masked,
                    minarea=4,
                    # No deblending: blends fail the shape cut, and deblending large
                    # foreground blobs overflows SEP's sub-object limit.
                    deblend_nthresh=1,
                    deblend_cont=1.0,
                ),
            )
        except Exception as error:  # noqa: BLE001 - SEP reports buffer limits as Exception
            if not any(word in str(error).lower() for word in ("full", "overflow", "limit")):
                raise
    return cast(NDArray[np.void], np.empty(0, dtype=_EMPTY_OBJECTS))


def _detect(data: NDArray[np.float32], valid: NDArray[np.bool_], threshold: float) -> FloatArray:
    """Return tile-relative rows of x, y, flux, peak, FWHM and elongation."""
    masked = ~valid
    filled = np.ascontiguousarray(np.where(valid, data, np.float32(0)), dtype=np.float32)
    background = sep.Background(filled, mask=masked, bw=32, bh=32, fw=3, fh=3)
    residual = filled - background.back()
    rms = np.maximum(background.rms(), np.finfo(np.float32).eps)
    objects = _extract(residual, rms, masked, threshold)
    if not len(objects):
        return np.empty((0, 6))
    a, b = objects["a"], np.maximum(objects["b"], 1e-6)
    sigma = np.sqrt(a * b)
    keep = (
        (sigma >= 0.5)
        & (sigma <= _MAX_SIGMA)
        & (a <= _MAX_ELONGATION * b)
        & ((objects["flag"] & sep.OBJ_TRUNC) == 0)
        & (objects["flux"] > 0)
    )
    objects, a, b, sigma = objects[keep], a[keep], b[keep], sigma[keep]
    if not len(objects):
        return np.empty((0, 6))
    x, y, flags = sep.winpos(residual, objects["x"], objects["y"], sigma, mask=masked)
    good = (flags == 0) & np.isfinite(x) & np.isfinite(y)
    return np.column_stack(
        (
            x[good],
            y[good],
            objects["flux"][good],
            objects["peak"][good],
            2.355 * sigma[good],
            (a / b)[good],
        )
    ).astype(np.float64)


def detect_stars(
    source: PanelSource,
    max_working_bytes: int,
    context: JobContext,
    *,
    limit: int = DEFAULT_STAR_LIMIT,
    threshold: float = 5.0,
) -> StarList:
    """Detect stars on the valid (sky-masked) samples of one panel."""
    if limit < 1:
        raise ValueError("Keep at least one star.")
    width, height = source.descriptor.width, source.descriptor.height
    step, _ = detection_tile(source, max_working_bytes)
    columns = ceil(width / COVERAGE_CELL)
    rows = ceil(height / COVERAGE_CELL)
    coverage_counts = np.zeros((rows, columns), dtype=np.int64)
    # Tiles and the coverage grid share edges when the step is a multiple of the cell.
    assert step % COVERAGE_CELL == 0
    pool: list[FloatArray] = []  # columns: x, y, flux, peak, fwhm, elongation
    total = ceil(width / step) * ceil(height / step)
    per_tile = max(_MIN_TILE_STARS, ceil(_TILE_STAR_FACTOR * limit / total))
    done = 0
    for top in range(0, height, step):
        for left in range(0, width, step):
            context.check_cancelled()
            owned = Region(left, top, min(step, width - left), min(step, height - top))
            tile = source.read_tile(owned, halo=_HALO)
            valid = tile.valid
            ox, oy = owned.x - tile.region.x, owned.y - tile.region.y
            inner = valid[oy : oy + owned.height, ox : ox + owned.width]
            cell_rows, cell_columns = (
                ceil(owned.height / COVERAGE_CELL),
                ceil(owned.width / COVERAGE_CELL),
            )
            padded = np.zeros((cell_rows * COVERAGE_CELL, cell_columns * COVERAGE_CELL), dtype=bool)
            padded[: owned.height, : owned.width] = inner
            counts = padded.reshape(cell_rows, COVERAGE_CELL, cell_columns, COVERAGE_CELL).sum(
                axis=(1, 3)
            )
            r0, c0 = owned.y // COVERAGE_CELL, owned.x // COVERAGE_CELL
            coverage_counts[r0 : r0 + cell_rows, c0 : c0 + cell_columns] = counts

            if np.count_nonzero(inner) >= 64:
                clear = binary_erosion(valid, iterations=_MASK_CLEARANCE, border_value=1)
                pixels = astrometry_pixels(tile)
                # A high threshold is much faster in dense Milky Way fields; fall back to
                # the requested one only where too few stars are found.
                found = _detect(pixels, valid, _FAST_THRESHOLD_FACTOR * threshold)
                if found.shape[0] < per_tile:
                    found = _detect(pixels, valid, threshold)
                ix = np.clip(np.rint(found[:, 0]).astype(np.intp), 0, valid.shape[1] - 1)
                iy = np.clip(np.rint(found[:, 1]).astype(np.intp), 0, valid.shape[0] - 1)
                found[:, 0] += tile.region.x
                found[:, 1] += tile.region.y
                keep = (
                    clear[iy, ix]
                    & (found[:, 0] >= owned.x - 0.5)
                    & (found[:, 0] < owned.x + owned.width - 0.5)
                    & (found[:, 1] >= owned.y - 0.5)
                    & (found[:, 1] < owned.y + owned.height - 0.5)
                )
                pool.append(found[keep])
            done += 1
            if context.on_progress is not None:
                context.on_progress(done, total)
            if len(pool) > 1 and sum(len(part) for part in pool) > 8 * limit:
                merged = np.concatenate(pool)
                chosen = spread_selection(
                    merged[:, 0], merged[:, 1], merged[:, 2], width, height, 4 * limit
                )
                pool = [merged[chosen]]

    context.check_cancelled()
    stars = np.concatenate(pool) if pool else np.empty((0, 6))
    chosen = spread_selection(stars[:, 0], stars[:, 1], stars[:, 2], width, height, limit)
    stars = stars[chosen]
    cell_area = np.zeros_like(coverage_counts)
    cell_area[:] = COVERAGE_CELL**2
    cell_area[-1, :] = cell_area[-1, :] // COVERAGE_CELL * (height - (rows - 1) * COVERAGE_CELL)
    cell_area[:, -1] = cell_area[:, -1] // COVERAGE_CELL * (width - (columns - 1) * COVERAGE_CELL)
    x, y, flux, peak, fwhm, elongation = (
        np.ascontiguousarray(stars[:, i], dtype=np.float64) for i in range(6)
    )
    coverage = coverage_counts * 2 >= cell_area
    valid_count = int(coverage_counts.sum())
    return StarList(width, height, x, y, flux, peak, fwhm, elongation, coverage, valid_count)


_STAR_FILE_FIELDS = ("x", "y", "flux", "peak", "fwhm", "elongation")


def _star_arrays(stars: StarList) -> dict[str, NDArray[Any]]:
    return {
        "size": np.array([stars.width, stars.height]),
        "coverage": stars.coverage,
        "valid_count": np.array(-1 if stars.valid_count is None else stars.valid_count),
        **{name: getattr(stars, name) for name in _STAR_FILE_FIELDS},
    }


def _stars_from(data: Mapping[str, NDArray[Any]]) -> StarList:
    width, height = (int(value) for value in data["size"])
    count = int(data["valid_count"])
    x, y, flux, peak, fwhm, elongation = (
        np.asarray(data[name], dtype=np.float64) for name in _STAR_FILE_FIELDS
    )
    coverage = np.asarray(data["coverage"], dtype=bool)
    valid = None if count < 0 else count
    return StarList(width, height, x, y, flux, peak, fwhm, elongation, coverage, valid)


# The stars of one panel, kept for the next Align. Raise the version with ``detect_stars``.
STAR_LIST: Step[StarList] = Step("star-list", 1, _star_arrays, _stars_from)


def save_star_list(stars: StarList, path: Path) -> None:
    """Write detected star positions and coverage (no image samples) to an ``.npz`` file."""
    with path.open("xb") as handle:
        np.savez_compressed(handle, **cast(dict[str, Any], _star_arrays(stars)))


def load_star_list(path: Path) -> StarList:
    with np.load(path, allow_pickle=False) as data:
        return _stars_from(data)
