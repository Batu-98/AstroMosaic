"""Take the tiles of a photo export from a scene renderer, with the CPU as its check.

The renderer is passed in, so processing code stays independent of Qt and the GPU. A few
small areas are first rendered both ways. Only a renderer that agrees with the CPU there
draws the export, and the CPU goes on with the first tile that the renderer cannot deliver.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from dataclasses import replace
from typing import Protocol

import numpy as np
from astropy.io import fits

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.io.decode_cache import CachedPanelSource
from astromosaic.photometry.photo import PhotoTone, encode_photo_tile
from astromosaic.pipeline.composition import LayerView
from astromosaic.pipeline.gpu_scene import GpuScene
from astromosaic.pipeline.mosaic import (
    _gpu_scene,
    _PreparedMosaic,
    _ProfileTotals,
    _RasterPlan,
    _RenderedTile,
    _scene_raster,
    _WorkingBudget,
)

TILE = 2048  # output pixels on a side
# Building and checking a scene takes 5 to 9 s. On the measured machine that is won back at
# about 45 megapixels: 273 took 35 s instead of 83 s, and 4 took 14 s instead of 11 s.
MIN_PIXELS = 50_000_000  # smaller exports stay on the CPU
PROBE = 192  # output pixels on a side of an area that both renderers draw
_PROBE_PLACES = ((0.5, 0.5), (0.25, 0.4), (0.75, 0.4), (0.25, 0.65), (0.75, 0.65))
# Limits in 8-bit codes of the file, after the stretch. The CPU rounds sample positions, so
# noise differs pixel by pixel; a channel that is brighter or darker on average is a fault.
_PROBE_P99 = 4.0
_PROBE_BIAS = 0.5
_PROBE_COVERAGE = 0.002  # share of an area whose coverage may differ
_SCENE_EDGE = 1024  # raster edge of the position grids; the viewer's own check bounds them

_LOG = logging.getLogger(__name__)


class SceneRenderer(Protocol):
    """Draws output-scale tiles of a scene as the CPU export would, or raises."""

    @property
    def name(self) -> str: ...

    def close(self) -> None:
        """Release what it holds; it draws nothing afterwards."""
        ...

    def tiles(
        self, scene: GpuScene, regions: Sequence[Region], view: LayerView, context: JobContext,
        memory_bytes: int,
    ) -> Iterator[Tile]:
        """One tile per region, in order, with linear RGB (or mono in RGB) pixels.

        ``memory_bytes`` bounds the panel pixels held in main memory.
        """
        ...


def export_scene(
    sky: _PreparedMosaic, ground: _PreparedMosaic, context: JobContext
) -> GpuScene | None:
    """The scene of an export's own prepared sets, or None to keep the export on the CPU.

    That is for a small picture, and for a panel without native pixels.
    """
    if sky.size[0] * sky.size[1] < MIN_PIXELS:
        return None

    def with_levels(prepared: _PreparedMosaic) -> _PreparedMosaic:
        panels = [
            replace(panel, source=panel.source.with_pyramid())
            if isinstance(panel.source, CachedPanelSource)
            else panel
            for panel in prepared.panels
        ]
        return replace(prepared, panels=panels, preview=True)

    if any(panel.native is None for prepared in (sky, ground) for panel in prepared.panels):
        return None
    raster = _scene_raster(sky.size, _SCENE_EDGE)
    return _gpu_scene(with_levels(sky), raster, context, ground=with_levels(ground))


class SceneTiles:
    """The tiles of a raster from a renderer that passed the check."""

    header: fits.Header  # of the export, naming the renderer

    def __init__(
        self, raster: _RasterPlan, renderer: SceneRenderer, stream: Iterator[Tile],
        regions: Sequence[Region],
    ) -> None:
        self.backend = "gpu"
        self.header = _header(raster.header, renderer.name)
        self._raster = raster
        self._stream = stream
        self._regions = regions

    def close(self) -> None:
        _close(self._stream)

    def tiles(
        self, width: int, height: int, budget: _WorkingBudget, context: JobContext,
        *, profile: _ProfileTotals,
    ) -> Iterator[_RenderedTile]:
        """Every tile, row by row; the CPU renders what is left after a failure."""
        profile.workers, profile.tile_size = 1, TILE
        for number, region in enumerate(self._regions):
            context.check_cancelled()
            try:
                tile = _checked(next(self._stream), region, self._raster.channels)
            except MosaicCancelled:
                raise
            except Exception as error:  # a driver or a file reader may raise anything
                _LOG.warning("The CPU continues an export after a GPU failure. %s", error)
                self.close()
                self.backend = "gpu+cpu" if number else "cpu"
                below = region.y + region.height
                for rest in (
                    Region(region.x, region.y, width - region.x, region.height),
                    Region(0, below, width, height - below) if below < height else None,
                ):
                    if rest is not None:
                        yield from self._raster.tiles(
                            width, height, budget, context, window=rest, export=True,
                            profile=profile,
                        )
                return
            yield _RenderedTile(tile, 0)


def checked_tiles(
    raster: _RasterPlan, sky: _PreparedMosaic, ground: _PreparedMosaic,
    renderer: SceneRenderer, view: LayerView, tone: PhotoTone | None, context: JobContext,
) -> SceneTiles | None:
    """The renderer's tiles of ``raster``, or None when the CPU should draw all of it.

    That is when `export_scene` has no scene, and when the renderer fails or differs.
    """
    try:
        scene = export_scene(sky, ground, context)
        return None if scene is None else _agreeing(raster, scene, renderer, view, tone, context)
    except MosaicCancelled:
        raise
    except Exception as error:  # a driver or a file reader may raise anything
        _LOG.warning("The CPU renders this export instead of %s. %s", renderer.name, error)
        return None


def _agreeing(
    raster: _RasterPlan, scene: GpuScene, renderer: SceneRenderer, view: LayerView,
    tone: PhotoTone | None, context: JobContext,
) -> SceneTiles:
    """The renderer's tiles after a check of a few areas; raises when they differ."""
    width, height = raster.size
    regions = [
        Region(x, y, min(TILE, width - x), min(TILE, height - y))
        for y in range(0, height, TILE)
        for x in range(0, width, TILE)
    ]
    probes = _probes(width, height)
    quiet = replace(context, on_progress=None)
    stream = renderer.tiles(
        scene, (*probes, *regions), view, quiet, raster.spec.working_bytes // 2
    )
    try:
        covered = 0
        for probe in probes:
            context.check_cancelled()
            drawn = _checked(next(stream), probe, raster.channels)
            expected = _on_cpu(raster, probe, quiet)
            covered += int(np.count_nonzero(expected.valid))
            if (difference := _difference(expected, drawn, tone)) is not None:
                raise ValueError(f"Its picture differs from the CPU's: {difference}.")
        if not covered:
            raise ValueError("No checked area holds a picture.")
    except BaseException:
        _close(stream)
        raise
    return SceneTiles(raster, renderer, stream, regions)


def _header(header: fits.Header, name: str) -> fits.Header:
    """``header`` with the renderer in the history lines that name the CPU."""
    changed = header.copy()
    lines = [str(line) for line in changed.get("HISTORY", ())]
    changed.remove("HISTORY", ignore_missing=True, remove_all=True)
    for line in lines:
        for work in ("ICRS", "two-layer"):
            line = line.replace(f"CPU {work}", f"{name} {work}")
        changed.add_history(line)
    changed.add_history(f"{name} was checked against the CPU, which draws what it cannot.")
    return changed


def _close(stream: Iterator[Tile]) -> None:
    close = getattr(stream, "close", None)
    if close is not None:
        close()


def _probes(width: int, height: int) -> tuple[Region, ...]:
    edge_x, edge_y = min(PROBE, width), min(PROBE, height)
    return tuple(
        Region(
            min(max(0, round(x * width) - edge_x // 2), width - edge_x),
            min(max(0, round(y * height) - edge_y // 2), height - edge_y),
            edge_x,
            edge_y,
        )
        for x, y in _PROBE_PLACES
    )


def _checked(tile: Tile, region: Region, channels: int) -> Tile:
    """``tile`` in the export's layout; a wrong shape or a non-finite sample is a failure."""
    if tile.region != region or tile.valid.shape != (region.height, region.width):
        raise ValueError("The renderer returned another area.")
    pixels = tile.pixels[..., 0] if channels == 1 else tile.pixels
    if not np.isfinite(pixels[tile.valid]).all():
        raise ValueError("The renderer returned non-finite pixels.")
    pixels[~tile.valid] = np.nan
    return Tile(region, pixels, tile.valid)


def _on_cpu(raster: _RasterPlan, region: Region, context: JobContext) -> Tile:
    shape = (region.height, region.width)
    pixels = np.full(
        shape if raster.channels == 1 else (*shape, raster.channels), np.nan, dtype=np.float32
    )
    valid = np.zeros(shape, dtype=np.bool_)
    budget = _WorkingBudget(raster.spec.working_bytes)
    for rendered in raster.tiles(*raster.size, budget, context, window=region):
        part = rendered.tile.region
        inside = Region(
            part.x - region.x, part.y - region.y, part.width, part.height
        ).slices
        pixels[inside], valid[inside] = rendered.tile.pixels, rendered.tile.valid
    return Tile(region, pixels, valid)


def _difference(expected: Tile, drawn: Tile, tone: PhotoTone | None) -> str | None:
    """What sets two drawings of an area apart in the file, or None when they agree."""
    other = float(np.mean(expected.valid != drawn.valid))
    if other > _PROBE_COVERAGE:
        return f"{other:.2%} of an area is covered in one of them only"
    both = expected.valid & drawn.valid
    if not both.any():
        return None
    codes = []
    for tile in (expected, drawn):
        shown = Tile(tile.region, tile.pixels.copy(), tile.valid)
        encode_photo_tile(shown, tone)
        codes.append(shown.pixels[both].reshape(np.count_nonzero(both), -1) / 257)
    apart = codes[1] - codes[0]
    worst = float(np.percentile(np.abs(apart).max(axis=-1), 99))
    bias = float(np.abs(apart.mean(axis=0, dtype=np.float64)).max())
    _LOG.debug("An export check differs by %.2f codes (P99), %.3f on average.", worst, bias)
    if worst > _PROBE_P99 or bias > _PROBE_BIAS:
        return f"{worst:.1f} of 255 display codes, {bias:.2f} on average"
    return None
