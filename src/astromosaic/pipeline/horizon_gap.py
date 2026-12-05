"""Fill the band under a panel's sky boundary so the sky layer reaches the ground layer's ridge.

At a panel other than the placement reference, the ground layer's ridge differs from the
panel's own sky boundary by the drift between exposures, so a band can lie above the ridge
where neither layer has data. ``GapFilledSource`` extends a *Sky + Ground* panel's sky
pixels downward by ``band_px`` rows with a smooth background fitted to the panel's own
star-free sky just above its boundary, plus noise of the local sky level so the strip
does not read as a flat band. The composition uses the fill only where the ground layer
does not cover.

The fill depends only on the source pixel position: a pixel is filled when a sky pixel
lies at most ``band_px`` rows above it in its column, and its noise is a hash of its
absolute position. Preview, export and any tiling therefore see the same pixels.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from astropy.io.fits import Header
from numpy.typing import NDArray
from scipy.ndimage import distance_transform_edt, gaussian_filter

from astromosaic.core import PanelDescriptor, Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, SKY, SourceMask, grid_cells
from astromosaic.io import LabelRefiner, PanelSource

MIN_SAMPLES = 400  # star-free samples needed to fit the 5-term surface (80 per term)
_STRIP_MIN = 64  # source rows above the boundary that the fit reads
_SAMPLES_PER_TILE = 4000
_STEP = 256
_SMOOTH_SIGMA = 12.0  # source pixels; the local colour the fill takes from the sky beside it
_SMOOTH_HALO = 36  # three sigma: the smoothing reaches this far
_SEED = 0x5EED
_MASK64 = np.uint64(0xFFFFFFFFFFFFFFFF)

FloatArray = NDArray[np.float64]


@dataclass(frozen=True, slots=True, eq=False)
class GapModel:
    """A background surface per channel, its noise, and whether it fell back to row copying."""

    coefficients: FloatArray | None  # (5, channels); None in the fallback
    sigma: FloatArray  # noise per channel
    fallback: bool
    size: tuple[int, int]  # source width, height


def _boundaries(mask: SourceMask) -> NDArray[np.int64]:
    """Per source column, the first row from which every row below is ground; -1 if none."""
    width, height = mask.source_size
    grid = mask.grid()
    rows, columns = grid.shape
    ground = grid == FOREGROUND
    below = np.logical_and.accumulate(ground[::-1], axis=0)[::-1]
    first = np.argmax(below, axis=0)
    usable = below[-1] & (first > 0)
    row_cells = grid_cells(0, height, height, rows)
    start = np.searchsorted(row_cells, first, side="left").astype(np.int64)
    start[~usable] = -1
    return np.asarray(start[grid_cells(0, width, width, columns)], dtype=np.int64)


def _design(x: FloatArray, y: FloatArray, size: tuple[int, int]) -> FloatArray:
    u = 2.0 * x / max(size[0] - 1, 1) - 1.0
    v = 2.0 * y / max(size[1] - 1, 1) - 1.0
    return np.stack([np.ones_like(u), u, v, u * u, u * v], axis=1)


def fit_gap_model(
    source: PanelSource, mask: SourceMask, band_px: int, budget: int, context: JobContext
) -> GapModel | None:
    """Fit the fill surface to the star-free sky just above the boundary; None without ground."""
    del budget  # the reads are one 256 px source tile at a time
    boundary = _boundaries(mask)
    if not (boundary >= 0).any():
        return None
    width, height = source.descriptor.width, source.descriptor.height
    strip = max(_STRIP_MIN, band_px)
    xs: list[FloatArray] = []
    ys: list[FloatArray] = []
    values: list[FloatArray] = []
    for top in range(0, height, _STEP):
        for left in range(0, width, _STEP):
            context.check_cancelled()
            region = Region(left, top, min(_STEP, width - left), min(_STEP, height - top))
            edge = boundary[left : left + region.width]
            reach = (edge > top) & (edge - strip < top + region.height)
            if not reach.any():
                continue
            tile = source.read_tile(region)
            rows = np.arange(top, top + region.height)[:, None]
            inside = (
                (rows >= (edge - strip)[None, :])
                & (rows < edge[None, :])
                & (edge >= 0)[None, :]
                & tile.valid
                & (mask.read_labels(region) == SKY)
            )
            row, column = np.nonzero(inside)
            thin = max(1, row.size // _SAMPLES_PER_TILE)
            row, column = row[::thin], column[::thin]
            xs.append((column + left).astype(np.float64))
            ys.append((row + top).astype(np.float64))
            values.append(tile.pixels[row, column].astype(np.float64).reshape(row.size, -1))
    channels = 1 if source.descriptor.channel_layout != "rgb" else 3
    if not xs or sum(v.shape[0] for v in values) < MIN_SAMPLES:
        return GapModel(None, np.zeros(channels), True, (width, height))
    x, y, data = np.concatenate(xs), np.concatenate(ys), np.concatenate(values)
    design = _design(x, y, (width, height))
    keep = np.ones(x.size, dtype=np.bool_)
    for _ in range(3):
        coefficients = np.linalg.lstsq(design[keep], data[keep], rcond=None)[0]
        residual = (data - design @ coefficients).mean(axis=1)
        centre = np.median(residual[keep])
        spread = 1.4826 * np.median(np.abs(residual[keep] - centre))
        keep = (residual - centre < 3 * spread) & (residual - centre > -4 * spread)
        if keep.sum() < MIN_SAMPLES:
            return GapModel(None, np.zeros(channels), True, (width, height))
    coefficients = np.linalg.lstsq(design[keep], data[keep], rcond=None)[0]
    residual = data[keep] - design[keep] @ coefficients
    sigma = 1.4826 * np.median(np.abs(residual - np.median(residual, axis=0)), axis=0)
    return GapModel(coefficients, sigma, False, (width, height))


def _mix(value: NDArray[np.uint64]) -> NDArray[np.uint64]:
    value = (value ^ (value >> np.uint64(33))) * np.uint64(0xFF51AFD7ED558CCD)
    value = (value ^ (value >> np.uint64(33))) * np.uint64(0xC4CEB9FE1A85EC53)
    return value ^ (value >> np.uint64(33))


def _hash_normal(x: NDArray[np.int64], y: NDArray[np.int64], channel: int) -> FloatArray:
    """A standard normal sample that depends only on the absolute pixel position."""
    with np.errstate(over="ignore"):
        base = (
            x.astype(np.uint64) * np.uint64(0x9E3779B97F4A7C15)
            + y.astype(np.uint64) * np.uint64(0xC2B2AE3D27D4EB4F)
            + np.uint64(channel * 0x165667B19E3779F9 + _SEED)
            & _MASK64
        )
        first = _mix(base)
        second = _mix(first + np.uint64(0x27D4EB2F165667C5))
    scale = float(2**-53)
    u1 = ((first >> np.uint64(11)).astype(np.float64) + 0.5) * scale
    u2 = ((second >> np.uint64(11)).astype(np.float64) + 0.5) * scale
    return np.asarray(np.sqrt(-2.0 * np.log(u1)) * np.cos(2.0 * np.pi * u2), dtype=np.float64)


class GapFilledSource:
    """A *Sky + Ground* panel's sky pixels, extended ``band_px`` rows below their lower edge."""

    def __init__(
        self,
        source: PanelSource,
        mask: SourceMask,
        model: GapModel | None,
        band_px: int,
        max_tile_bytes: int,
        refiner: LabelRefiner | None = None,
    ) -> None:
        panel = source.descriptor
        if mask.source_size != (panel.width, panel.height):
            raise ValueError("The saved content mask does not match the source dimensions.")
        self._band = band_px if model is not None else 0
        provenance: tuple[str, ...] = ("project-sky-mask",)
        if refiner is not None:
            provenance += ("edge-refine-v1",)
        if self._band > 0:
            provenance += (f"horizon-gap-v2-{self._band}",)
        self.descriptor: PanelDescriptor = replace(
            panel, mask_provenance=panel.mask_provenance + provenance
        )
        self.sky_mask_fingerprint = mask.sky_fingerprint
        self.photo_metadata = source.photo_metadata
        self._source = source
        self._mask = mask
        self._model = model
        self._refiner = refiner
        self._max_tile_bytes = max_tile_bytes

    @property
    def header(self) -> Header:
        return self._source.header

    @property
    def lock_key(self) -> PanelSource:
        """The raw reader; this source and its ``plain`` twin read one file under one lock."""
        return self._source

    @property
    def fit_fallback(self) -> bool:
        """True when too few star-free samples left the fill a nearest-row copy."""
        return self._model is not None and self._model.fallback

    @property
    def plain(self) -> GapFilledSource:
        """The same panel's sky pixels without any fill."""
        return GapFilledSource(
            self._source, self._mask, None, 0, self._max_tile_bytes, self._refiner
        )

    @property
    def _margin(self) -> int:
        """Source pixels read around a tile: the edge refiner's halo, or the fill's reach."""
        halo = self._refiner.halo if self._refiner is not None else 0
        return halo + (self._band + _SMOOTH_HALO if self._band > 0 else 0)

    def tile_bytes(self, region: Region) -> int:
        margin = self._margin
        grown = Region(region.x, region.y, region.width + 2 * margin, region.height + 2 * margin)
        return self._source.tile_bytes(grown) + 40 * grown.width * grown.height

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        panel = self.descriptor
        actual = region.with_halo(panel.width, panel.height, halo)
        if self.tile_bytes(actual) > self._max_tile_bytes:
            raise ValueError("The gap-filled tile exceeds the configured byte budget.")
        reach = actual.with_halo(panel.width, panel.height, self._margin)
        tile = self._source.read_tile(reach)
        labels = self._mask.read_labels(reach)
        if self._refiner is not None:
            labels = self._refiner.refine(tile.pixels, tile.valid, labels)
        sky = tile.valid & (labels == SKY)
        pixels = np.full_like(tile.pixels, np.nan)
        pixels[sky] = tile.pixels[sky]
        valid = sky
        if self._band > 0 and self._model is not None and sky.any():
            distance, (near_y, near_x) = distance_transform_edt(~sky, return_indices=True)
            fill = tile.valid & ~sky & (distance <= self._band)
            row, column = np.nonzero(fill)
            if row.size:
                pixels[row, column] = self._fill(
                    tile.pixels, sky, near_y[row, column], near_x[row, column], row, column, reach
                )
            valid = sky | fill
        keep_rows = slice(actual.y - reach.y, actual.y - reach.y + actual.height)
        keep_columns = slice(actual.x - reach.x, actual.x - reach.x + actual.width)
        return Tile(actual, pixels[keep_rows, keep_columns], valid[keep_rows, keep_columns])

    def _fill(
        self,
        source: NDArray[np.floating],
        sky: NDArray[np.bool_],
        near_y: NDArray[np.int64],
        near_x: NDArray[np.int64],
        row: NDArray[np.int64],
        column: NDArray[np.int64],
        reach: Region,
    ) -> NDArray[np.floating]:
        """The surface plus the local residual of the nearest sky, plus position-hashed noise."""
        model = self._model
        assert model is not None
        if model.coefficients is None:
            return np.asarray(source[near_y, near_x], dtype=source.dtype)
        samples = source.reshape(source.shape[0], source.shape[1], -1).astype(np.float64)
        rows, columns = np.mgrid[0 : source.shape[0], 0 : source.shape[1]]
        x_all = (columns + reach.x).astype(np.float64).ravel()
        y_all = (rows + reach.y).astype(np.float64).ravel()
        surface = (_design(x_all, y_all, model.size) @ model.coefficients).reshape(samples.shape)
        spread = np.maximum(model.sigma, 1e-12)
        residual = np.clip(samples - surface, -4.0 * spread, 4.0 * spread)
        weight = sky.astype(np.float64)
        total = gaussian_filter(weight, _SMOOTH_SIGMA, mode="constant", truncate=3.0)
        local = np.zeros_like(residual)
        for channel in range(residual.shape[2]):
            local[..., channel] = gaussian_filter(
                residual[..., channel] * weight, _SMOOTH_SIGMA, mode="constant", truncate=3.0
            ) / np.maximum(total, 1e-6)
        x = (column + reach.x).astype(np.int64)
        y = (row + reach.y).astype(np.int64)
        level = surface[row, column] + local[near_y, near_x]
        noise = np.stack(
            [model.sigma[c] * _hash_normal(x, y, c) for c in range(level.shape[1])],
            axis=1,
        )
        values = level + noise
        return np.asarray(values[:, 0] if source.ndim == 2 else values, dtype=source.dtype)
