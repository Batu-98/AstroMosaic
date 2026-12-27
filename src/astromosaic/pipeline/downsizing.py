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
from astromosaic.io import PanelSource
from astromosaic.io.decode_cache import CachedPanelSource
from astromosaic.pipeline.mosaic import (
    _Panel,
    _PreparedMosaic,
    _RasterPlan,
    _RenderedTile,
    _Scale,
    _TileRenderer,
    _WorkingBudget,
)

MAX_SAMPLES = 16  # per output pixel and direction
# Source pixels from one sample to the next. Each sample reads two in a row, so none is left
# out below 2; at 1.5 real stars keep their light within about 2% (ADR-0055).
_STEP = 1.5
_TOLERANCE = 0.1  # of a sample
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


def plan_averaging(
    sets: Sequence[_PreparedMosaic],
) -> tuple[list[_PreparedMosaic], int]:
    """``sets`` with the reduced level that each panel is read from, and the samples needed.

    A panel that shrinks by much is read from a level of the decode cache, whose pixels are
    means already, so that fewer samples cover it. Its pixels stay small beside an output
    pixel, and the level is the same in every tile, so the picture does not depend on the tiles.
    """
    planned, widest = [], 1.0
    for mosaic in sets:
        reduced, wide = _on_levels(mosaic)
        widest = max(widest, wide)
        if (layer := reduced.halpha) is not None:
            # The layer is smoothed, so its frames do not ask for more samples: the color
            # picture stays the same with and without them.
            reduced = replace(reduced, halpha=replace(layer, mosaic=_on_levels(layer.mosaic)[0]))
        planned.append(reduced)
    return planned, min(MAX_SAMPLES, max(1, ceil(widest / _STEP - _TOLERANCE)))


def _on_levels(mosaic: _PreparedMosaic) -> tuple[_PreparedMosaic, float]:
    """The panels on their levels, and the most level pixels per output pixel."""
    panels, widest = [], 1.0
    for panel, spacing in zip(mosaic.panels, _spacings(mosaic), strict=True):
        factor = 1
        if spacing is not None:
            narrow, wide = spacing
            factor = _shared_factor(panel, narrow * _level_share(panel))
            widest = max(widest, wide / factor)
        panels.append(panel if factor == 1 else _read_from(panel, factor))
    return replace(mosaic, panels=panels), widest


def _level_share(panel: _Panel) -> float:
    """The largest level pixel for a panel, as a part of an output pixel.

    A level pixel is valid when one of its source pixels is, which moves the edge of a mask
    outward. Masked panels take a finer level, so that the horizon keeps its place.
    """
    return 0.5 if panel.reach is None else 0.25


def _shared_factor(panel: _Panel, limit: float) -> int:
    """The coarsest level up to ``limit`` that every view of the panel has; 1 for none."""
    factors = {1}
    if isinstance(panel.source, CachedPanelSource):
        factors |= {level.factor for level in panel.source.levels}
        if isinstance(panel.plain, CachedPanelSource):
            factors &= {1, *(level.factor for level in panel.plain.levels)}
        elif panel.plain is not None:
            factors = {1}
    return max(factor for factor in factors if factor <= max(1.0, limit))


def _read_from(panel: _Panel, factor: int) -> _Panel:
    def view[T: PanelSource | None](source: T) -> T | CachedPanelSource:
        return (
            source.with_fixed_level(factor) if isinstance(source, CachedPanelSource) else source
        )

    return replace(panel, source=view(panel.source), plain=view(panel.plain))


def source_spacing(mosaic: _PreparedMosaic) -> float:
    """Source pixels per output pixel in the panel that the grid shrinks most."""
    return max((wide for _, wide in filter(None, _spacings(mosaic))), default=0.0)


def _spacings(mosaic: _PreparedMosaic) -> list[tuple[float, float] | None]:
    """Source pixels per output pixel of each panel: nearly the least and nearly the most.

    None for a panel that the measured places do not meet.
    """
    width, height = mosaic.size
    columns, rows = np.meshgrid(_places(width), _places(height))
    x, y = columns.ravel(), rows.ravel()
    here, right, below = (
        TileSky.from_pixels(mosaic.target, x + dx, y + dy) for dx, dy in ((0, 0), (1, 0), (0, 1))
    )
    result: list[tuple[float, float] | None] = []
    for panel in mosaic.panels:
        descriptor = panel.source.descriptor
        shift = panel.correction.shift if panel.correction else (0.0, 0.0)
        x0, y0, usable = here.in_panel(panel.geometry, shift)
        x1, y1, right_ok = right.in_panel(panel.geometry, shift)
        x2, y2, below_ok = below.in_panel(panel.geometry, shift)
        with np.errstate(invalid="ignore"):
            inside = usable & right_ok & below_ok
            inside &= (x0 >= 0) & (x0 < descriptor.width) & (y0 >= 0) & (y0 < descriptor.height)
        if not inside.any():
            result.append(None)
            continue
        across = np.hypot(x1 - x0, y1 - y0)[inside]
        down = np.hypot(x2 - x0, y2 - y0)[inside]
        narrow = np.percentile(np.minimum(across, down), 100 - _QUANTILE)
        wide = np.percentile(np.maximum(across, down), _QUANTILE)
        result.append((float(narrow), float(wide)))
    return result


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
    layer = rendered.halpha
    if layer is not None:
        shares = blocks(layer[..., 1]).sum(axis=(1, 3), dtype=np.float64)
        light = blocks(layer[..., 0] * layer[..., 1]).sum(axis=(1, 3), dtype=np.float64)
        layer = np.zeros((height, width, 2), dtype=np.float32)
        np.divide(light, shares, out=layer[..., 0], where=shares > 0, casting="same_kind")
        np.divide(shares, counts, out=layer[..., 1], where=valid, casting="same_kind")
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
        halpha=layer,
    )
