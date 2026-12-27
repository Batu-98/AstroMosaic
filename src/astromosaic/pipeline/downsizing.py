"""Average the source pixels of a photo export that shrinks its panels.

An export samples each output pixel at one point between four source pixels. A grid coarser
than the panels skips the pixels between those points, so a small star keeps, loses or gains
light by where it falls. Here every output pixel becomes the mean of ``samples`` x ``samples``
points spread over its area, in linear light.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from math import ceil

import numpy as np
from numpy.typing import NDArray

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.geometry import TileSky
from astromosaic.pipeline.mosaic import (
    _PreparedMosaic,
    _RasterPlan,
    _RenderedTile,
    _Scale,
    _TileRenderer,
    _WorkingBudget,
)

MAX_SAMPLES = 16  # per output pixel and direction
_TOLERANCE = 0.1  # source pixels; a grid this close to the panels' own scale does not shrink
_PROBES = 96  # places along each side of the output where the spacing is measured
_QUANTILE = 95.0


@dataclass(frozen=True, slots=True)
class _Averaged:
    """A tile renderer over a finer raster; an object, so that it can go to another process."""

    render_tile: _TileRenderer
    samples: int

    def __call__(
        self, region: Region, scale: _Scale, budget: _WorkingBudget, context: JobContext
    ) -> _RenderedTile | None:
        n = self.samples
        fine = Region(region.x * n, region.y * n, region.width * n, region.height * n)
        rendered = self.render_tile(fine, (scale[0] / n, scale[1] / n), budget, context)
        return None if rendered is None else _reduced(rendered, region, n)


def averaged(raster: _RasterPlan, samples: int) -> _RasterPlan:
    """``raster`` with ``samples`` x ``samples`` points in each output pixel; 1 changes nothing."""
    if samples <= 1:
        return raster
    header = raster.header.copy()
    header.add_history(f"Each output pixel averages {samples} x {samples} samples.")
    return replace(
        raster,
        render_tile=_Averaged(raster.render_tile, samples),
        header=header,
        samples=samples,
    )


def needed_samples(sets: Sequence[_PreparedMosaic]) -> int:
    """The samples per direction that leave no source pixel out in nearly all of the output."""
    spacing = max((source_spacing(mosaic) for mosaic in sets), default=1.0)
    return min(MAX_SAMPLES, max(1, ceil(spacing - _TOLERANCE)))


def source_spacing(mosaic: _PreparedMosaic) -> float:
    """Source pixels per output pixel in the panel that the grid shrinks most (its P95)."""
    width, height = mosaic.size
    columns, rows = np.meshgrid(_places(width), _places(height))
    x, y = columns.ravel(), rows.ravel()
    here, right, below = (
        TileSky.from_pixels(mosaic.target, x + dx, y + dy) for dx, dy in ((0, 0), (1, 0), (0, 1))
    )
    widest = 0.0
    for panel in mosaic.panels:
        descriptor = panel.source.descriptor
        shift = panel.correction.shift if panel.correction else (0.0, 0.0)
        x0, y0, usable = here.in_panel(panel.geometry, shift)
        x1, y1, right_ok = right.in_panel(panel.geometry, shift)
        x2, y2, below_ok = below.in_panel(panel.geometry, shift)
        with np.errstate(invalid="ignore"):
            inside = usable & right_ok & below_ok
            inside &= (x0 >= 0) & (x0 < descriptor.width) & (y0 >= 0) & (y0 < descriptor.height)
        if inside.any():
            steps = np.maximum(np.hypot(x1 - x0, y1 - y0), np.hypot(x2 - x0, y2 - y0))[inside]
            widest = max(widest, float(np.percentile(steps, _QUANTILE)))
    return widest


def _places(length: int) -> NDArray[np.float64]:
    count = min(_PROBES, length)
    return (np.arange(count, dtype=np.float64) + 0.5) * length / count - 0.5


def _reduced(rendered: _RenderedTile, region: Region, n: int) -> _RenderedTile:
    """The tile of ``region`` from its finer raster.

    As in the reduced preview levels, a pixel is valid when one of its samples is, and holds
    the mean of the valid ones.
    """
    height, width = region.height, region.width

    def blocks[T: np.generic](values: NDArray[T]) -> NDArray[T]:
        return values.reshape(height, n, width, n, *values.shape[2:])

    tile = rendered.tile
    counts = blocks(tile.valid).sum(axis=(1, 3), dtype=np.int32)
    valid = counts > 0
    mask = tile.valid if tile.pixels.ndim == 2 else tile.valid[..., None]
    sums = blocks(np.where(mask, tile.pixels, np.float32(0))).sum(axis=(1, 3), dtype=np.float64)
    divisor = counts if sums.ndim == 2 else counts[..., None]
    pixels = np.full(sums.shape, np.nan, dtype=np.float32)
    np.divide(sums, divisor, out=pixels, where=divisor > 0, casting="same_kind")
    codes, common, weight = (
        rendered.contributions, rendered.common_coverage, rendered.ground_weight
    )
    return replace(
        rendered,
        tile=Tile(region, pixels, valid),
        contributions=(
            None if codes is None else np.bitwise_or.reduce(blocks(codes), axis=(1, 3))
        ),
        common_coverage=None if common is None else blocks(common).any(axis=(1, 3)),
        ground_weight=(
            None if weight is None
            else blocks(weight).mean(axis=(1, 3), dtype=np.float64).astype(np.float32)
        ),
    )
