"""Sharpen the sky/ground boundary of a coarse mask on the image's own edges (S3).

The editor grid is about 19 source pixels per cell, too coarse for the composed edge along
a ridge or a tree line. Inside a band around the boundary, every pixel is assigned to sky
or ground again: the ground indicator of the saved labels is smoothed with a guided filter
whose guide is the image's brightness, and thresholded at one half. Labels outside the
band, and in columns that hold only one label, are not touched. The result depends only on
the labels and the pixels inside ``refinement_halo`` of a pixel, so any tiling gives the
same labels.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import maximum_filter1d, uniform_filter

from astromosaic.core import PanelDescriptor, Region
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.io import PanelSource

EDGE_BAND_CELLS = 2  # cells on each side of the boundary that the refinement may reassign
_STRIPS = 16  # evenly spaced strips that give the guide's variance
_STRIP_ROWS = 16


@dataclass(slots=True)
class _RefinerScope:
    """Refiners already measured in one scope, so a panel's strips are read once."""

    context: JobContext
    # Keyed by the mask object and the source descriptor; the value keeps the mask alive
    # so its id cannot be reused by another mask while the scope is open.
    refiners: dict[tuple[int, PanelDescriptor], tuple[SourceMask, EdgeRefiner | None]] = field(
        default_factory=dict
    )


_SCOPE: ContextVar[_RefinerScope | None] = ContextVar("edge_refiner_scope", default=None)


@contextmanager
def shared_refiners(context: JobContext = DEFAULT_JOB_CONTEXT) -> Iterator[None]:
    """Share each panel's refiner between the layer sets opened inside this block.

    A Sky + Ground panel opens once for the sky set and once for the ground set with the same
    mask object; inside the block the second ``EdgeRefiner.for_panel`` reuses the first
    result instead of reading the strips again. ``context`` lets the strip reads stop on
    cancellation when the caller does not pass a context of its own.
    """
    token = _SCOPE.set(_RefinerScope(context))
    try:
        yield
    finally:
        _SCOPE.reset(token)


def refinement_halo(band_px: int, radius: int) -> int:
    """Pixels around a tile that ``refine_labels`` needs to give tiling-independent labels."""
    return band_px + 2 * radius + 1


def _box(values: NDArray[np.floating], radius: int) -> NDArray[np.float32]:
    return np.asarray(uniform_filter(values, size=2 * radius + 1, mode="nearest"), dtype=np.float32)


def refine_labels(
    luma: NDArray[np.floating],
    labels: NDArray[np.uint8],
    band_px: int,
    radius: int,
    eps: float,
) -> NDArray[np.uint8]:
    """Labels with every sky/ground boundary pixel band reassigned on the guide image."""
    guide = np.asarray(luma, dtype=np.float32)
    sky, ground = labels == SKY, labels == FOREGROUND
    # A boundary lies between vertically adjacent sky and ground pixels of one column.
    change = np.zeros(labels.shape, dtype=np.bool_)
    flip = (sky[1:] & ground[:-1]) | (ground[1:] & sky[:-1])
    change[1:] |= flip
    change[:-1] |= flip
    if not change.any():
        return labels
    band = maximum_filter1d(change.astype(np.uint8), size=2 * band_px + 1, axis=0) > 0
    indicator = ground.astype(np.float32)
    mean_g, mean_p = _box(guide, radius), _box(indicator, radius)
    covariance = _box(guide * indicator, radius) - mean_g * mean_p
    variance = _box(guide * guide, radius) - mean_g * mean_g
    slope = covariance / (variance + np.float32(eps))
    offset = mean_p - slope * mean_g
    smooth = _box(slope, radius) * guide + _box(offset, radius)
    refined = labels.copy()
    inside = band & (sky | ground)
    refined[inside] = np.where(smooth[inside] > 0.5, FOREGROUND, SKY).astype(np.uint8)
    return refined


@dataclass(frozen=True, slots=True)
class EdgeRefiner:
    """The refinement settings of one panel, fixed once so every tile uses the same ones."""

    band_px: int
    radius: int
    eps: float

    @property
    def halo(self) -> int:
        return refinement_halo(self.band_px, self.radius)

    def refine(
        self,
        pixels: NDArray[np.floating],
        valid: NDArray[np.bool_],
        labels: NDArray[np.uint8],
    ) -> NDArray[np.uint8]:
        """Refine the labels of a tile read with at least ``halo`` pixels around its core."""
        luma = pixels.mean(axis=-1) if pixels.ndim == 3 else pixels
        usable = valid & np.isfinite(luma)
        fill = float(np.median(luma[usable])) if usable.any() else 0.0
        return refine_labels(
            np.where(usable, luma, fill), labels, self.band_px, self.radius, self.eps
        )

    @classmethod
    def for_panel(
        cls, source: PanelSource, mask: SourceMask, context: JobContext | None = None
    ) -> EdgeRefiner | None:
        """Settings from the mask's cell size and a few strips of the image; None when the
        mask has no boundary to refine.

        Inside ``shared_refiners`` a panel already measured with the same mask object is not
        read again, and the scope's context is used when ``context`` is None.
        """
        if SKY not in mask.labels or FOREGROUND not in mask.labels:
            return None
        scope = _SCOPE.get()
        key = (id(mask), source.descriptor)
        if scope is not None and key in scope.refiners:
            return scope.refiners[key][1]
        if context is None:
            context = scope.context if scope is not None else DEFAULT_JOB_CONTEXT
        width = source.descriptor.width
        columns, _ = bounded_grid((width, source.descriptor.height), MASK_EDGE)
        cell = max(1, round(width / columns))
        variance = _strip_variance(source, context)
        refiner = cls(EDGE_BAND_CELLS * cell, max(2, cell), max(1e-3 * variance, 1e-12))
        if scope is not None:
            scope.refiners[key] = (mask, refiner)
        return refiner


def _strip_variance(source: PanelSource, context: JobContext) -> float:
    """Brightness variance of evenly spaced full-width strips of the source."""
    width, height = source.descriptor.width, source.descriptor.height
    samples = []
    for top in np.linspace(0, max(0, height - _STRIP_ROWS), _STRIPS).astype(int):
        context.check_cancelled()
        tile = source.read_tile(Region(0, int(top), width, min(_STRIP_ROWS, height - int(top))))
        luma = tile.pixels.mean(axis=-1) if tile.pixels.ndim == 3 else tile.pixels
        samples.append(luma[tile.valid & np.isfinite(luma)].ravel()[::7])
    values = np.concatenate(samples) if samples else np.zeros(1)
    return float(np.var(values)) if values.size > 1 else 1.0
