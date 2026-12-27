"""Two-layer composition of a Sky + Ground project (S3 of the Sky + Ground workflow).

The sky layer and the ground layer are rendered on one output grid, each by the tiled
renderer of ``pipeline.mosaic``, and blended per tile::

    output = alpha * ground + (1 - alpha) * sky

``alpha`` is the ground layer's coverage, smoothed so the join has no stair step. Each
layer is internally consistent, so the mask decides which one shows; no buffer holds a
whole layer.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import gaussian_filter

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.pipeline.gpu_scene import ALPHA_SIGMA_PX
from astromosaic.pipeline.mosaic import (
    GAP_FILL_CODE,
    LayerReport,
    _add_seconds,
    _PreparedMosaic,
    _RasterPlan,
    _RenderedTile,
    _Scale,
    _WorkingBudget,
)

_TRUNCATE = 3.0  # the Gaussian reaches int(3 sigma + 0.5) pixels; a tile halo covers exactly that

type LayerView = Literal["composite", "sky", "ground", "horizon-check", "alpha"]


def _radius(sigma: float) -> int:
    return int(_TRUNCATE * sigma + 0.5)


def ground_alpha(valid: NDArray[np.bool_], sigma: float = ALPHA_SIGMA_PX) -> NDArray[np.float32]:
    """Gaussian-smoothed ground validity: 1 well inside the ground, 0 well outside."""
    alpha = gaussian_filter(valid.astype(np.float32), sigma, mode="nearest", truncate=_TRUNCATE)
    return np.asarray(np.clip(alpha, 0.0, 1.0), dtype=np.float32)


def blend_layers(
    sky: _RenderedTile, ground: _RenderedTile, alpha: NDArray[np.float32]
) -> _RenderedTile:
    """One layer where the other is invalid, the alpha-weighted mean where both are valid.

    Contribution codes: 1 sky, 2 ground, 3 both.
    """
    sky_valid, ground_valid = sky.tile.valid, ground.tile.valid
    both = sky_valid & ground_valid

    def expand(mask: NDArray[np.bool_]) -> NDArray[np.bool_]:
        return mask if sky.tile.pixels.ndim == 2 else mask[..., None]

    weight = alpha if sky.tile.pixels.ndim == 2 else alpha[..., None]
    mixed = weight * ground.tile.pixels + (1.0 - weight) * sky.tile.pixels
    pixels = np.where(
        expand(both),
        mixed,
        np.where(expand(ground_valid & ~sky_valid), ground.tile.pixels, sky.tile.pixels),
    ).astype(np.float32, copy=False)
    valid = sky_valid | ground_valid
    pixels[~valid] = np.nan
    contributions = sky_valid.astype(np.uint8) + np.uint8(2) * ground_valid.astype(np.uint8)
    halpha = sky.halpha
    if halpha is not None:  # the H-alpha light belongs to the sky's share of each pixel
        halpha = halpha.copy()
        share = np.where(ground_valid, 1.0 - alpha, np.float32(1))
        halpha[..., 1] *= np.where(sky_valid, share, np.float32(0))
    return _RenderedTile(
        Tile(sky.tile.region, pixels, valid),
        sky.rejected_coordinates + ground.rejected_coordinates,
        contributions,
        both,
        _add_seconds(sky.seconds, ground.seconds),
        halpha=halpha,
    )


def _crop(rendered: _RenderedTile, region: Region) -> _RenderedTile:
    """The part of a rendered tile inside ``region`` (a sub-rectangle of the tile's region)."""
    source = rendered.tile.region
    rows = slice(region.y - source.y, region.y - source.y + region.height)
    columns = slice(region.x - source.x, region.x - source.x + region.width)
    tile = rendered.tile
    return _RenderedTile(
        Tile(region, tile.pixels[rows, columns], tile.valid[rows, columns]),
        rendered.rejected_coordinates,
        None if rendered.contributions is None else rendered.contributions[rows, columns],
        None if rendered.common_coverage is None else rendered.common_coverage[rows, columns],
        rendered.seconds,
    )


def _grown(region: Region, halo: int, raster: tuple[int, int]) -> Region:
    x, y = max(0, region.x - halo), max(0, region.y - halo)
    right = min(raster[0], region.x + region.width + halo)
    bottom = min(raster[1], region.y + region.height + halo)
    return Region(x, y, right - x, bottom - y)


@dataclass(frozen=True, slots=True)
class _LayerRender:
    """Renders one tile of a layer view; an object, so that it can go to another process."""

    sky: _PreparedMosaic
    ground: _PreparedMosaic
    view: LayerView

    def __call__(
        self, region: Region, scale: _Scale, budget: _WorkingBudget, context: JobContext
    ) -> _RenderedTile | None:
        sky, ground, view = self.sky, self.ground, self.view
        raster = (round(sky.size[0] / scale[0]), round(sky.size[1] / scale[1]))
        sigma = ALPHA_SIGMA_PX / scale[0]
        need_alpha = view in ("composite", "alpha")
        grown = _grown(region, _radius(sigma) if need_alpha else 0, raster)
        pixels = grown.width * grown.height
        blend_bytes = 48 * 1024 + (64 + 8 * sky.channels) * pixels
        if not budget.reserve(blend_bytes):
            return None
        local = _WorkingBudget(budget.limit - blend_bytes)
        try:
            above = below = None
            if view != "ground":
                above = sky.try_tile(region, scale, local, context)
                if above is None:
                    return None
            if view != "sky":
                below = ground.try_tile(grown, scale, local, context)
                if below is None:
                    return None
        finally:
            budget.reserve(local.peak + blend_bytes)
        if view == "sky":
            assert above is not None
            return above
        assert below is not None
        if view == "ground":
            return _crop(below, region)
        cropped = _crop(below, region)
        shape = (region.height, region.width)
        if need_alpha:
            rows = slice(region.y - grown.y, region.y - grown.y + region.height)
            columns = slice(region.x - grown.x, region.x - grown.x + region.width)
            weight = ground_alpha(below.tile.valid, sigma)[rows, columns]
        else:  # the horizon check shows both layers at half weight
            weight = np.full(shape, 0.5, dtype=np.float32)
        if view == "alpha":
            return _RenderedTile(
                Tile(region, weight, np.ones(shape, dtype=np.bool_)),
                cropped.rejected_coordinates,
                seconds=cropped.seconds,
            )
        assert above is not None
        blended = replace(blend_layers(above, cropped, weight), ground_weight=weight)
        horizon = cropped.tile.valid.any() and not cropped.tile.valid.all()
        if horizon and sky.gap_band_px > 0 and blended.contributions is not None:
            # Fill pixels are sky pixels that the plain sky layer does not have and the
            # ground layer does not cover; resampling cannot tag them, so the tile is
            # rendered once more without the fill.
            local = _WorkingBudget(budget.limit)
            plain = sky.try_tile(region, scale, local, context, plain=True, coverage_only=True)
            budget.reserve(local.peak)
            if plain is not None:
                gap = above.tile.valid & ~plain.tile.valid & ~cropped.tile.valid
                blended.contributions[gap] |= GAP_FILL_CODE
        return blended


def layered_raster(
    sky: _PreparedMosaic, ground: _PreparedMosaic, *, view: LayerView = "composite"
) -> _RasterPlan:
    """The tiled renderer of one layer view of the sky and ground sets on their shared grid."""
    if sky.channels != ground.channels:
        raise ValueError("The sky and ground layers need the same channel layout.")
    if sky.size != ground.size:
        raise ValueError("The sky and ground layers need the same output grid.")
    header = sky.header.copy()
    header["LAYERS"] = (True, "Layer contribution raster present")
    header.add_history(f"CPU two-layer composition, view {view}.")
    header.add_history("Layer codes 0 uncovered, 1 sky, 2 ground, 3 both; +4 sky gap fill.")
    composite = view in ("composite", "horizon-check")

    report = (
        LayerReport(len(ground.panels), gap_fit_fallback=sky.gap_fit_fallback) if composite else None
    )
    return _RasterPlan(
        _LayerRender(sky, ground, view),
        len(sky.panels) + len(ground.panels),
        1 if view == "alpha" else sky.channels,
        header,
        sky.size,
        sky.spec,
        refinement=sky.refinement,
        seam_width=0.0 if composite else None,
        footprint_bytes=sky.footprint_bytes + ground.footprint_bytes,
        layers=report,
        star_color=sky.star_color if view != "alpha" else None,
        halpha_report=sky.halpha_report if view not in ("alpha", "ground") else None,
    )
