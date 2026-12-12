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

import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import distance_transform_cdt, maximum_filter1d, uniform_filter
from scipy.ndimage import label as ndimage_label
from scipy.spatial import cKDTree

from astromosaic.core import PanelDescriptor, Region
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.core.masks import (
    FOREGROUND,
    MASK_EDGE,
    SKY,
    SourceMask,
    bounded_grid,
    grid_cells,
)
from astromosaic.io import PanelSource

EDGE_BAND_CELLS = 2  # cells on each side of the boundary that the refinement may reassign
_STRIPS = 16  # evenly spaced strips that give the guide's variance
_STRIP_ROWS = 16

# Cell correction before the pixel refinement (see ``sky_corrected_mask``).
SKY_RETURN_CELLS = 6  # ground cells this close to the sky may go back to the sky
_SKY_REFERENCE_GAP = 2  # sky reference cells keep this many cells from the ground
_SKY_REFERENCE_REACH = 12  # ... and lie within this many cells of it
_WINDOW = 12  # half-width, in cell columns, of the window that holds a cell's references
_NEAREST = 12  # references used per cell: the nearest ones of each label
_MIN_REFERENCES = 3
_TOLERANCE = 4.0  # robust spreads a sky-like cell may differ from the sky references
_SPREAD_FLOOR = 0.02  # of the sky reference level, so a flat sky does not reject every cell
_LOW_PERCENTILE = 5  # dark detail such as a twig lowers it; stars do not raise it
_HIGH_PERCENTILE = 95  # lit detail such as a bright crown raises it


@dataclass(slots=True)
class _RefinerScope:
    """Refiners already measured in one scope, so a panel's strips are read once."""

    context: JobContext
    # Keyed by the mask object and the source descriptor; the value keeps the mask alive
    # so its id cannot be reused by another mask while the scope is open.
    refiners: dict[tuple[int, PanelDescriptor], tuple[SourceMask, EdgeRefiner | None]] = field(
        default_factory=dict
    )
    corrected: dict[tuple[int, PanelDescriptor], tuple[SourceMask, SourceMask]] = field(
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
    fill: float = 0.0  # guide brightness of unusable pixels: the panel's median, not a tile's

    @property
    def halo(self) -> int:
        return refinement_halo(self.band_px, self.radius)

    def refine(
        self,
        pixels: NDArray[np.floating],
        valid: NDArray[np.bool_],
        labels: NDArray[np.uint8],
    ) -> NDArray[np.uint8]:
        """Refine the labels of a tile read with at least ``halo`` pixels around its core.

        Unusable pixels take the panel-wide ``fill``, so the labels do not depend on how the
        image is cut into tiles. A tile without both labels has no boundary to refine.
        """
        if not (labels == SKY).any() or not (labels == FOREGROUND).any():
            return labels
        luma = pixels.mean(axis=-1) if pixels.ndim == 3 else pixels
        usable = valid & np.isfinite(luma)
        return refine_labels(
            np.where(usable, luma, self.fill), labels, self.band_px, self.radius, self.eps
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
        variance, median = _strip_statistics(source, context)
        refiner = cls(EDGE_BAND_CELLS * cell, max(2, cell), max(1e-3 * variance, 1e-12), median)
        if scope is not None:
            scope.refiners[key] = (mask, refiner)
        return refiner


def _strip_statistics(source: PanelSource, context: JobContext) -> tuple[float, float]:
    """Brightness variance and median of evenly spaced full-width strips of the source."""
    width, height = source.descriptor.width, source.descriptor.height
    samples = []
    for top in np.linspace(0, max(0, height - _STRIP_ROWS), _STRIPS).astype(int):
        context.check_cancelled()
        tile = source.read_tile(Region(0, int(top), width, min(_STRIP_ROWS, height - int(top))))
        luma = tile.pixels.mean(axis=-1) if tile.pixels.ndim == 3 else tile.pixels
        samples.append(luma[tile.valid & np.isfinite(luma)].ravel()[::7])
    values = np.concatenate(samples) if samples else np.zeros(0)
    variance = float(np.var(values)) if values.size > 1 else 1.0
    return variance, float(np.median(values)) if values.size else 0.0


def sky_corrected_mask(
    source: PanelSource, mask: SourceMask, context: JobContext | None = None
) -> SourceMask:
    """``mask`` with the ground cells near the sky that look like sky given back to the sky.

    The automatic estimate can label a dome of plain sky above a ridge or a bush as ground,
    taller than the pixel refinement's band, and the ground layer then draws that sky with
    the ground's tone. Each ground cell within ``SKY_RETURN_CELLS`` of the sky is compared
    with its nearest sky and ground reference cells on a low and a high percentile of its
    brightness (a twig lowers the first, a lit crown raises the second) and its median color. A cell within
    ``_TOLERANCE`` robust spreads of the sky and nearer to the sky than to the ground goes
    back to the sky when it joins the sky. The test is two-sided, so it holds for ground both
    darker and brighter than the sky. The correction is per cell and per panel, so every
    tiling sees the same labels. Inside ``shared_refiners`` a panel is corrected once.
    """
    if SKY not in mask.labels or FOREGROUND not in mask.labels:
        return mask
    scope = _SCOPE.get()
    key = (id(mask), source.descriptor)
    if scope is not None and key in scope.corrected:
        return scope.corrected[key][1]
    if context is None:
        context = scope.context if scope is not None else DEFAULT_JOB_CONTEXT
    grid = mask.grid()
    sky, ground = grid == SKY, grid == FOREGROUND
    to_sky = distance_transform_cdt(~sky, metric="chessboard")
    to_ground = distance_transform_cdt(~ground, metric="chessboard")
    candidates = ground & (to_sky <= SKY_RETURN_CELLS)
    sky_references = sky & (to_ground > _SKY_REFERENCE_GAP) & (to_ground <= _SKY_REFERENCE_REACH)
    ground_references = (
        ground & (to_sky > SKY_RETURN_CELLS) & (to_sky <= SKY_RETURN_CELLS + _SKY_REFERENCE_REACH)
    )
    features = _cell_features(
        source, mask, candidates | sky_references | ground_references, context
    )
    returned = _sky_like(features, candidates, sky_references, ground_references)
    joined, _ = ndimage_label(sky | returned)
    returned &= np.isin(joined, np.unique(joined[sky]))
    corrected = (
        SourceMask(mask.source_size, np.where(returned, SKY, grid).astype(np.uint8).tobytes())
        if returned.any()
        else mask
    )
    if scope is not None:
        scope.corrected[key] = (mask, corrected)
    return corrected


def _cell_edges(span: int, cells: int) -> NDArray[np.int64]:
    """The first source pixel of each cell, and ``span`` after the last."""
    index = grid_cells(0, span, span, cells)
    return np.searchsorted(index, np.arange(cells + 1)).astype(np.int64)


def _cell_features(
    source: PanelSource, mask: SourceMask, wanted: NDArray[np.bool_], context: JobContext
) -> NDArray[np.float64]:
    """Per cell: low and high brightness percentiles and each channel's median; NaN elsewhere."""
    width, height = mask.source_size
    columns, rows = mask.size
    x_edges, y_edges = _cell_edges(width, columns), _cell_edges(height, rows)
    channels = 3 if source.descriptor.channel_layout == "rgb" else 1
    features = np.full((rows, columns, 2 + channels), np.nan)
    for row in np.flatnonzero(wanted.any(axis=1)):
        context.check_cancelled()
        cells = np.flatnonzero(wanted[row])
        left, right = int(x_edges[cells[0]]), int(x_edges[cells[-1] + 1])
        top, bottom = int(y_edges[row]), int(y_edges[row + 1])
        if right <= left or bottom <= top:
            continue
        tile = source.read_tile(Region(left, top, right - left, bottom - top))
        pixels = np.asarray(tile.pixels, dtype=np.float64)
        if pixels.ndim == 2:
            pixels = pixels[..., None]
        usable = tile.valid & np.isfinite(pixels).all(axis=-1)
        starts = x_edges[cells] - left
        widths = x_edges[cells + 1] - x_edges[cells]
        span = int(widths.max())
        # One padded block per cell: (cells, rows * span, channels), NaN where not usable.
        offsets = np.arange(span)
        columns_index = np.minimum(starts[:, None] + offsets[None, :], pixels.shape[1] - 1)
        inside = offsets[None, :] < widths[:, None]
        blocks = pixels[:, columns_index]  # rows, cells, span, channels
        keep = usable[:, columns_index] & inside[None]
        blocks = np.where(keep[..., None], blocks, np.nan)
        blocks = blocks.transpose(1, 0, 2, 3).reshape(len(cells), -1, pixels.shape[-1])
        counts = keep.transpose(1, 0, 2).reshape(len(cells), -1).sum(axis=1)
        enough = counts * 2 >= (bottom - top) * widths
        if not enough.any():
            continue
        blocks, counts, measured = blocks[enough], counts[enough], cells[enough]
        luma = np.sort(blocks.mean(axis=-1), axis=1)
        features[row, measured, 0] = _sorted_quantile(luma, counts, _LOW_PERCENTILE / 100)
        features[row, measured, 1] = _sorted_quantile(luma, counts, _HIGH_PERCENTILE / 100)
        ordered = np.sort(blocks, axis=1)
        for channel in range(pixels.shape[-1]):
            features[row, measured, 2 + channel] = _sorted_quantile(
                ordered[..., channel], counts, 0.5
            )
    return features


def _sorted_quantile(
    ordered: NDArray[np.float64], counts: NDArray[np.int64], quantile: float
) -> NDArray[np.float64]:
    """Per row, the linear-interpolated quantile of its first ``counts`` sorted values."""
    position = quantile * (counts - 1)
    low = np.floor(position).astype(np.int64)
    high = np.minimum(low + 1, counts - 1)
    rows = np.arange(ordered.shape[0])
    lower, upper = ordered[rows, low], ordered[rows, high]
    return np.asarray(lower + (upper - lower) * (position - low), dtype=np.float64)


def _sky_like(
    features: NDArray[np.float64],
    candidates: NDArray[np.bool_],
    sky_references: NDArray[np.bool_],
    ground_references: NDArray[np.bool_],
) -> NDArray[np.bool_]:
    """Candidate cells whose features match their nearest sky references, not the ground."""
    measured = np.isfinite(features).all(axis=-1)
    cells = np.argwhere(candidates & measured)
    result = np.zeros(candidates.shape, dtype=np.bool_)
    if not len(cells):
        return result
    sky = _nearest(features, sky_references & measured, cells)
    ground = _nearest(features, ground_references & measured, cells)
    if sky is None or ground is None:
        return result
    usable = (np.isfinite(sky).all(axis=-1).sum(axis=1) >= _MIN_REFERENCES) & (
        np.isfinite(ground).all(axis=-1).sum(axis=1) >= _MIN_REFERENCES
    )
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN rows are not usable anyway
        center = np.nanmedian(sky, axis=1)
        spread = 1.4826 * np.nanmedian(np.abs(sky - center[:, None]), axis=1)
        spread = np.maximum(spread, np.maximum(_SPREAD_FLOOR * np.abs(center), 1e-12))
        value = features[cells[:, 0], cells[:, 1]]
        to_sky = np.abs(value - center) / spread
        to_ground = np.abs(value - np.nanmedian(ground, axis=1)) / spread
    like = (
        usable
        & (to_sky.max(axis=1) <= _TOLERANCE)
        & (np.linalg.norm(to_ground, axis=1) > np.linalg.norm(to_sky, axis=1))
    )
    result[cells[like, 0], cells[like, 1]] = True
    return result


def _nearest(
    features: NDArray[np.float64], references: NDArray[np.bool_], cells: NDArray[np.intp]
) -> NDArray[np.float64] | None:
    """Per cell, the features of its ``_NEAREST`` nearest reference cells within the column
    window, NaN where fewer qualify; None without references."""
    points = np.argwhere(references)
    if not len(points):
        return None
    query = min(len(points), 4 * _NEAREST)
    _, index = cKDTree(points).query(cells, k=query)
    index = np.asarray(index).reshape(len(cells), query)
    near = np.abs(points[index, 1] - cells[:, None, 1]) <= _WINDOW
    # Keep the first _NEAREST in-window references of each row, in distance order.
    rank = np.cumsum(near, axis=1)
    chosen = near & (rank <= _NEAREST)
    picked = np.full((len(cells), _NEAREST, features.shape[-1]), np.nan)
    rows, slots = np.nonzero(chosen)
    reference = points[index[rows, slots]]
    picked[rows, rank[rows, slots] - 1] = features[reference[:, 0], reference[:, 1]]
    return picked
