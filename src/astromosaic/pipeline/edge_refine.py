"""Sharpen the sky/ground boundary of a coarse mask on the image's own edges (S3).

The editor grid is about 19 source pixels per cell, too coarse for the composed edge along
a ridge or a tree line. Inside a band around the boundary, every pixel is assigned to sky
or ground again: the ground indicator of the saved labels is smoothed with a guided filter
whose guide is the image's brightness, and thresholded at one half. The filter follows the
saved labels, so a label edge about one cell off the ridge keeps a strip of sky as ground (or
of ground as sky). A second step therefore compares each pixel of the band with the sky and
ground levels measured beyond the band. Labels outside the band are not touched. The result depends only on
the labels and the pixels inside ``refinement_halo`` of a pixel, so any tiling gives the
same labels.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

import cv2
import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import (
    distance_transform_cdt,
    find_objects,
    maximum_filter1d,
)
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
from astromosaic.core.step_counts import record_step
from astromosaic.io import PanelSource
from astromosaic.pipeline.panel_steps import mask_inputs
from astromosaic.pipeline.step_store import Inputs, Step, default_step_store

EDGE_BAND_CELLS = 2  # cells on each side of the boundary that the refinement may reassign
_STRIPS = 16  # evenly spaced strips that give the guide's variance
_STRIP_ROWS = 16
_LEVEL_SMOOTH = 2  # box radius of the brightness compared with the sky and ground levels
_LEVEL_SHARE = 0.005  # smallest share of the level window that each label must fill
_LEVEL_CONTRAST = 0.15  # smallest sky-ground difference, of the sky level, that decides
_SPECK_RADIUS = 5  # box radius around a pixel taken from the ground
_SPECK_SKY = 0.4  # smallest sky share of that box; below it the pixel is noise on the ground
_STAR_RADIUS = 10  # box radius around a bright pixel; mostly sky there means it is a star
_STAR_GROUND = 0.3  # largest ground share of that box for a star

# Cell correction before the pixel refinement (see ``cell_corrected_mask``).
SKY_RETURN_CELLS = 6  # ground cells this close to the sky may go back to the sky
_SKY_REFERENCE_GAP = 2  # sky reference cells keep this many cells from the ground
_SKY_REFERENCE_REACH = 12  # ... and lie within this many cells of it
_WINDOW = 12  # half-width, in cell columns, of the window that holds a cell's references
_NEAREST = 12  # references used per cell: the nearest ones of each label
_MIN_REFERENCES = 3
_TOLERANCE = 4.0  # robust spreads a sky-like cell may differ from the sky references
_SPREAD_FLOOR = 0.02  # of the sky reference level, so a flat sky does not reject every cell
# ... or this share of the sky-ground difference: noise reduction shrinks the measured spread
# far below the real differences between sky cells, and then refused plain sky.
_CONTRAST_FLOOR = 0.08
_LOW_PERCENTILE = 5  # dark detail such as a twig lowers it; stars do not raise it
_HIGH_PERCENTILE = 95  # lit detail such as a bright crown raises it
_RETURN_PASSES = 24  # passes of the inward return, each up to SKY_RETURN_CELLS deep
_RETURN_STEP = 0.06  # largest drop of the sky level across the saved edge of a returned region
_RETURN_GLOW = 0.15  # ... and largest rise: sky glow brightens toward the ridge, haze does not
_STEP_REACH = 6  # cells on each side of that edge that are compared
_STEP_CELLS = 8  # fewer cells than this on one side cannot show a step
_STAR_CELLS = 6  # a ground patch this small inside the sky may be a bright star
GROUND_TAKE_CELLS = 6  # sky cells this close to the ground may become ground
# A sky cell becomes ground when it lies this far from the ground (0) toward the sky (1), at
# most: the median of every color, and the high percentile, which any visible sky raises.
_GROUND_MEDIAN = 0.5
_GROUND_HIGH = 0.6


# Raise a version whenever the code or a constant behind that result changes.
CELL_MASK: Step[bytes | None] = Step(  # the corrected labels; None when no cell changes
    "cell-mask",
    1,
    lambda labels: {} if labels is None else {"labels": np.frombuffer(labels, dtype=np.uint8)},
    lambda data: data["labels"].tobytes() if "labels" in data else None,
)
EDGE_STRIPS: Step[tuple[float, float]] = Step(  # brightness variance and median
    "edge-strips",
    1,
    lambda value: {"value": np.array(value, dtype=np.float64)},
    lambda data: (float(data["value"][0]), float(data["value"][1])),
)


@dataclass(slots=True)
class _RefinerScope:
    """Refiners already measured in one scope, so a panel's strips are read once."""

    context: JobContext
    hand_masks: tuple[SourceMask, ...] = ()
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
def shared_refiners(
    context: JobContext = DEFAULT_JOB_CONTEXT, hand_masks: Iterable[SourceMask] = ()
) -> Iterator[None]:
    """Share each panel's refiner between the layer sets opened inside this block.

    A Sky + Ground panel opens once for the sky set and once for the ground set with the same
    mask object; inside the block the second ``EdgeRefiner.for_panel`` reuses the first
    result instead of reading the strips again. ``context`` lets the strip reads stop on
    cancellation when the caller does not pass a context of its own. ``hand_masks`` are the
    masks the user made: ``cell_corrected_mask`` keeps their sky cells sky.
    """
    token = _SCOPE.set(_RefinerScope(context, tuple(hand_masks)))
    try:
        yield
    finally:
        _SCOPE.reset(token)


def refinement_halo(band_px: int, radius: int) -> int:
    """Pixels around a tile that ``refine_labels`` needs to give tiling-independent labels."""
    guided = band_px + 2 * radius + 1
    levels = _level_reach(band_px) + band_px
    return max(guided, levels) + _LEVEL_SMOOTH + _SPECK_RADIUS + _STAR_RADIUS


def _level_reach(band_px: int) -> int:
    """Box radius of the sky and ground levels: past the band on both sides of the boundary."""
    return 2 * band_px


def _box(values: NDArray[np.floating], radius: int) -> NDArray[np.float32]:
    size = (2 * radius + 1, 2 * radius + 1)
    data = np.asarray(values, dtype=np.float32)
    return np.asarray(cv2.blur(data, size, borderType=cv2.BORDER_REPLICATE), dtype=np.float32)


def _near(labels: NDArray[np.bool_], reach: int) -> NDArray[np.bool_]:
    kernel = np.ones((2 * reach + 1, 2 * reach + 1), dtype=np.uint8)
    grown = cv2.dilate(
        labels.astype(np.uint8), kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0
    )
    return np.asarray(grown > 0, dtype=np.bool_)


def refine_labels(
    luma: NDArray[np.floating],
    labels: NDArray[np.uint8],
    band_px: int,
    radius: int,
    eps: float,
) -> NDArray[np.uint8]:
    """Labels with the sky/ground boundary band reassigned on the guide image."""
    guided = guided_labels(luma, labels, band_px, radius, eps)
    return _level_labels(np.asarray(luma, dtype=np.float32), labels, guided, band_px)


def _level_labels(
    luma: NDArray[np.float32],
    labels: NDArray[np.uint8],
    guided: NDArray[np.uint8],
    band_px: int,
) -> NDArray[np.uint8]:
    """``guided`` with the band's pixels that sit at the other side's brightness reassigned.

    The ground level is a local mean beyond ``band_px`` of the saved boundary; the sky level
    starts at half that distance, because automatic masks err toward ground. Ground within half the difference of the sky level becomes
    sky, on both sides, so rock brighter than the sky stays ground. Sky nearer to the ground
    level becomes ground only where the ground is darker, because a star would otherwise match
    a bright ground. Without both levels or enough contrast the guided label stands.
    """
    sky, ground = labels == SKY, labels == FOREGROUND
    band = (sky & _near(ground, band_px)) | (ground & _near(sky, band_px))
    if not band.any():
        return guided
    reach = _level_reach(band_px)

    def level(reference: NDArray[np.bool_]) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
        share = _box(reference.astype(np.float32), reach)
        total = _box(np.where(reference, luma, np.float32(0)), reach)
        mean = np.asarray(total / np.maximum(share, 1e-6), dtype=np.float32)
        return mean, share > _LEVEL_SHARE

    sky_level, sky_known = level(sky & ~_near(ground, band_px // 2))
    ground_level, ground_known = level(ground & ~band)
    contrast = sky_level - ground_level
    decided = (
        band & sky_known & ground_known & (np.abs(contrast) > _LEVEL_CONTRAST * np.abs(sky_level))
    )
    if not decided.any():
        return guided
    # 0 at the ground level, 1 at the sky level.
    position = (_box(luma, _LEVEL_SMOOTH) - ground_level) / np.where(decided, contrast, 1)
    result = guided.copy()
    returned = decided & (guided == FOREGROUND) & (np.abs(position - 1) < 0.5)
    result[returned] = SKY
    darker = decided & (contrast > 0)
    result[darker & (guided == SKY) & (position < 0.5)] = FOREGROUND
    sky_share = _box((result == SKY).astype(np.float32), _SPECK_RADIUS)
    result[returned & (sky_share < _SPECK_SKY)] = FOREGROUND
    # A star is brighter than both levels; it belongs to the sky that surrounds it.
    bright = darker & (result == FOREGROUND) & (position >= 1.5)
    if bright.any():
        ground_share = _box((result == FOREGROUND).astype(np.float32), _STAR_RADIUS)
        result[bright & (ground_share < _STAR_GROUND)] = SKY
    return result


def guided_labels(
    luma: NDArray[np.floating],
    labels: NDArray[np.uint8],
    band_px: int,
    radius: int,
    eps: float,
) -> NDArray[np.uint8]:
    """Labels with the band around each vertical sky/ground boundary set by a guided filter."""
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
        cls,
        source: PanelSource,
        mask: SourceMask,
        context: JobContext | None = None,
        *,
        pixels: Inputs | None = None,
    ) -> EdgeRefiner | None:
        """Settings from the mask's cell size and a few strips of the image; None when the
        mask has no boundary to refine.

        Inside ``shared_refiners`` a panel already measured with the same mask object is not
        read again, and the scope's context is used when ``context`` is None. With ``pixels``
        (``pixels_inputs`` of the source) the strips are also kept for later renders.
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
        run = context
        variance, median = (
            _strip_statistics(source, run)
            if pixels is None
            else default_step_store().get(
                EDGE_STRIPS, pixels, lambda: _strip_statistics(source, run)
            )
        )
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
    record_step("edge-strips", "computed")
    variance = float(np.var(values)) if values.size > 1 else 1.0
    return variance, float(np.median(values)) if values.size else 0.0


def cell_corrected_mask(
    source: PanelSource,
    mask: SourceMask,
    context: JobContext | None = None,
    *,
    pixels: Inputs | None = None,
) -> SourceMask:
    """``mask`` with the cells near its boundary that plainly carry the wrong label changed.

    The automatic estimate can label a dome of plain sky above a ridge or a bush as ground,
    taller than the pixel refinement's band, and the ground layer then draws that sky with
    the ground's tone. Each ground cell within ``SKY_RETURN_CELLS`` of the sky is compared
    with its nearest sky and ground reference cells on a low and a high percentile of its
    brightness (a twig lowers the first, a lit crown raises the second) and its median color. A cell within
    ``_TOLERANCE`` robust spreads of the sky and nearer to the sky than to the ground goes
    back to the sky when it joins the sky. The test is two-sided, so it holds for ground both
    darker and brighter than the sky.

    One pass cannot return a deeper area of sky, such as a dark corner of the frame, nor a
    strip at the frame edge with no ground nearby to compare it with. For masks the user did
    not make, ``_returned_inward`` then goes on from the new edge.

    The estimate can also leave a summit or a branch in the sky, higher than the pixel
    refinement reaches, which cuts it off flat. Sky cells within ``GROUND_TAKE_CELLS`` of the
    ground that are as dark as the ground nearby then become ground, see ``_ground_like``. Masks
    the user made (``shared_refiners``) keep their sky cells.

    The correction is per cell and per panel, so every tiling sees the same labels. Inside
    ``shared_refiners`` a panel is corrected once. With ``pixels`` (``pixels_inputs`` of the
    source) the result is also kept for later renders.
    """
    if SKY not in mask.labels or FOREGROUND not in mask.labels:
        return mask
    scope = _SCOPE.get()
    key = (id(mask), source.descriptor)
    if scope is not None and key in scope.corrected:
        return scope.corrected[key][1]
    if context is None:
        context = scope.context if scope is not None else DEFAULT_JOB_CONTEXT
    run = context
    by_hand = scope is not None and mask in scope.hand_masks
    labels = (
        _corrected_labels(source, mask, run, by_hand)
        if pixels is None
        else default_step_store().get(
            CELL_MASK,
            (pixels, mask_inputs(mask), by_hand),
            lambda: _corrected_labels(source, mask, run, by_hand),
        )
    )
    corrected = mask if labels is None else SourceMask(mask.source_size, labels)
    if scope is not None:
        scope.corrected[key] = (mask, corrected)
    return corrected


def _corrected_labels(
    source: PanelSource, mask: SourceMask, context: JobContext, by_hand: bool
) -> bytes | None:
    """The labels of ``cell_corrected_mask``; None when no cell changes."""
    grid = mask.grid()
    sky, ground = grid == SKY, grid == FOREGROUND
    candidates, sky_references, ground_references = _return_cells(grid)
    features = _cell_features(
        source, mask, candidates | sky_references | ground_references, context
    )
    returned = _sky_like(features, candidates, sky_references, ground_references)
    joined, _ = ndimage_label(sky | returned)
    returned &= np.isin(joined, np.unique(joined[sky]))
    if not by_hand:
        deeper, features = _returned_inward(
            source, mask, np.where(returned, SKY, grid).astype(np.uint8), features, context
        )
        returned |= deeper
        candidates, sky_references, ground_references = _return_cells(
            np.where(returned, SKY, grid).astype(np.uint8)
        )
        ground_references &= ~_false_ground(features, sky_references, ground_references)
    returned |= _star_patches(
        ground & ~returned,
        _sky_like(
            np.delete(features, 1, axis=-1),
            candidates,
            sky_references,
            ground_references,
            alone=not by_hand,
        ),
    )
    result = np.where(returned, SKY, grid).astype(np.uint8)
    if by_hand:
        taken = np.zeros(grid.shape, dtype=np.bool_)
    else:
        taken = _taken_by_ground(source, mask, result, features, context)
    result[taken] = FOREGROUND
    record_step("cell-mask", "computed")
    return result.tobytes() if returned.any() or taken.any() else None


def _within(cells: NDArray[np.bool_], reach: int) -> NDArray[np.bool_]:
    """The cells at most ``reach`` cells from one of ``cells``, which must not be empty."""
    distance = distance_transform_cdt(~cells, metric="chessboard")
    return np.asarray(distance <= reach, dtype=np.bool_)


def _return_cells(
    grid: NDArray[np.uint8],
) -> tuple[NDArray[np.bool_], NDArray[np.bool_], NDArray[np.bool_]]:
    """Ground cells that may return to the sky, and the sky and ground cells to compare with."""
    sky, ground = grid == SKY, grid == FOREGROUND
    to_sky = distance_transform_cdt(~sky, metric="chessboard")
    to_ground = distance_transform_cdt(~ground, metric="chessboard")
    return (
        ground & (to_sky <= SKY_RETURN_CELLS),
        sky & (to_ground > _SKY_REFERENCE_GAP) & (to_ground <= _SKY_REFERENCE_REACH),
        ground & (to_sky > SKY_RETURN_CELLS) & (to_sky <= SKY_RETURN_CELLS + _SKY_REFERENCE_REACH),
    )


def _false_ground(
    features: NDArray[np.float64],
    sky_references: NDArray[np.bool_],
    ground_references: NDArray[np.bool_],
) -> NDArray[np.bool_]:
    """The ground references that match the sky themselves."""
    none = np.zeros_like(ground_references)
    return _sky_like(features, ground_references, sky_references, none, alone=True)


def _returned_inward(
    source: PanelSource,
    mask: SourceMask,
    grid: NDArray[np.uint8],
    features: NDArray[np.float64],
    context: JobContext,
) -> tuple[NDArray[np.bool_], NDArray[np.float64]]:
    """Ground cells of ``grid`` that continue the sky inward, and the features with new cells.

    Each pass compares the cells next to the sky with the sky beside them, so the reference
    follows a gradient such as vignetting. Ground references that look like sky themselves
    belong to the same wrong area and do not count; where none are left, the cell has to match
    the sky alone. Ground in haze can match it as well, but it meets the sky with a step of
    brightness, which wrongly labelled sky does not (``_without_step``).
    """
    start = grid
    changed = np.ones(grid.shape, dtype=np.bool_)  # cells whose references may have changed
    for _ in range(_RETURN_PASSES):
        sky, ground = grid == SKY, grid == FOREGROUND
        if not sky.any() or not ground.any():
            break
        candidates, sky_references, ground_references = _return_cells(grid)
        candidates &= changed
        if not candidates.any():
            break
        ground_references &= _within(candidates, _SKY_REFERENCE_REACH + SKY_RETURN_CELLS)
        features = _with_missing(
            source, mask, features, candidates | sky_references | ground_references, context
        )
        ground_references &= ~_false_ground(features, sky_references, ground_references)
        returned = _sky_like(features, candidates, sky_references, ground_references, alone=True)
        joined, _ = ndimage_label(sky | returned)
        returned &= np.isin(joined, np.unique(joined[sky]))
        if not returned.any():
            break
        grid = np.where(returned, SKY, grid).astype(np.uint8)
        changed = _within(returned, SKY_RETURN_CELLS + _SKY_REFERENCE_GAP)
    return _without_step(features, start, (grid == SKY) & (start != SKY)), features


def _without_step(
    features: NDArray[np.float64], grid: NDArray[np.uint8], returned: NDArray[np.bool_]
) -> NDArray[np.bool_]:
    """The connected regions of ``returned`` whose level continues that of the sky of ``grid``.

    The cells on both sides of a region's saved edge are fitted with a plane for the glow, a
    term in the squared distance from the frame center for vignetting, and a step at the edge.
    Over many cells the fit finds a step far below the noise of one cell; a step within three of
    its standard errors does not count.
    """
    regions, count = ndimage_label(returned)
    result = np.zeros_like(returned)
    if not count:
        return result
    sky = grid == SKY
    to_sky = distance_transform_cdt(~sky, metric="chessboard")
    measured = np.isfinite(features).all(axis=-1)
    boxes = find_objects(regions)
    rows, columns = grid.shape
    y, x = np.mgrid[0:rows, 0:columns]
    radius = ((x - (columns - 1) / 2) ** 2 + (y - (rows - 1) / 2) ** 2) / (rows * columns / 4)
    for region, box in enumerate(boxes, start=1):
        around = tuple(
            slice(max(0, part.start - _STEP_REACH), part.stop + _STEP_REACH) for part in box
        )
        part = regions[around] == region
        near = distance_transform_cdt(~part, metric="chessboard") <= _STEP_REACH
        # Real ground starts up to two cells behind the saved edge, so skip those if possible.
        inside = part & measured[around] & (to_sky[around] <= _STEP_REACH + 2)
        behind = inside & (to_sky[around] > 2)
        inside = behind if np.count_nonzero(behind) >= _STEP_CELLS else inside
        beside = near & sky[around] & measured[around]
        if min(np.count_nonzero(inside), np.count_nonzero(beside)) < _STEP_CELLS or not _has_step(
            features[around][..., 2:], inside, beside, radius[around]
        ):
            result[around] |= part
    return result


def _has_step(
    levels: NDArray[np.float64],
    inside: NDArray[np.bool_],
    beside: NDArray[np.bool_],
    radius: NDArray[np.float64],
) -> bool:
    """True when some channel changes by a step between the two groups of cells.

    ``radius`` is the squared distance of each cell from the frame center.
    """
    cells = np.argwhere(inside | beside)
    offset = (cells - cells.mean(axis=0)) / _STEP_REACH
    design = np.column_stack(
        [
            np.ones(len(cells)),
            offset,
            radius[cells[:, 0], cells[:, 1]],
            inside[cells[:, 0], cells[:, 1]].astype(np.float64),
        ]
    )
    values = levels[cells[:, 0], cells[:, 1]]
    spread = np.sqrt(np.diagonal(np.linalg.pinv(design.T @ design))[-1])
    for channel in range(values.shape[1]):
        data = values[:, channel] / max(abs(float(np.median(values[:, channel]))), 1e-12)
        solution = np.linalg.lstsq(design, data, rcond=None)[0]
        noise = 1.4826 * float(np.median(np.abs(data - design @ solution)))
        limit = _RETURN_GLOW if solution[-1] > 0 else _RETURN_STEP
        if abs(solution[-1]) > max(limit, 3.0 * noise * spread):
            return True
    return False


def _star_patches(ground: NDArray[np.bool_], dark_like: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """Small separate ground patches that only a bright star keeps from the sky.

    ``dark_like`` marks the cells that match the sky without the high percentile, which one
    bright star raises. A lit crown also raises it, so only patches of a few cells count that
    share no side with other ground after the return to the sky.
    """
    patches, count = ndimage_label(ground)
    sizes = np.bincount(patches.ravel(), minlength=count + 1)
    other = np.bincount(patches[ground & ~dark_like], minlength=count + 1)
    star = (sizes <= _STAR_CELLS) & (other == 0)
    star[0] = False
    return np.asarray(star[patches], dtype=np.bool_)


def _taken_by_ground(
    source: PanelSource,
    mask: SourceMask,
    grid: NDArray[np.uint8],
    features: NDArray[np.float64],
    context: JobContext,
) -> NDArray[np.bool_]:
    """Sky cells of ``grid`` that look like the ground they join.

    ``features`` holds the cells measured so far; the missing ones are read here.
    """
    sky, ground = grid == SKY, grid == FOREGROUND
    if not sky.any() or not ground.any():
        return np.zeros(grid.shape, dtype=np.bool_)
    to_sky = distance_transform_cdt(~sky, metric="chessboard")
    to_ground = distance_transform_cdt(~ground, metric="chessboard")
    candidates = sky & (to_ground <= GROUND_TAKE_CELLS)
    # Sky beyond the candidates, so a mislabelled summit is not its own sky reference.
    sky_references = (
        sky
        & (to_ground > GROUND_TAKE_CELLS)
        & (to_ground <= GROUND_TAKE_CELLS + _SKY_REFERENCE_REACH)
    )
    ground_references = (
        ground
        & (to_sky > _SKY_REFERENCE_GAP)
        & (to_sky <= _SKY_REFERENCE_GAP + _SKY_REFERENCE_REACH)
    )
    measured = _with_missing(
        source, mask, features, candidates | sky_references | ground_references, context
    )
    taken = _ground_like(measured, candidates, sky_references, ground_references)
    joined, _ = ndimage_label(ground | taken)
    return np.asarray(taken & np.isin(joined, np.unique(joined[ground])), dtype=np.bool_)


def _with_missing(
    source: PanelSource,
    mask: SourceMask,
    features: NDArray[np.float64],
    wanted: NDArray[np.bool_],
    context: JobContext,
) -> NDArray[np.float64]:
    """``features`` with the ``wanted`` cells measured that were not measured before."""
    missing = wanted & np.isnan(features).all(axis=-1)
    if not missing.any():
        return features
    return np.where(missing[..., None], _cell_features(source, mask, missing, context), features)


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


def _row_median(values: NDArray[np.float64]) -> NDArray[np.float64]:
    """The median along axis 1 without the NaN values, NaN where a row has no other.

    Equal to ``np.nanmedian``, which warns once per empty row from Python code: millions of
    warnings per panel, and no other thread can work meanwhile.
    """
    ordered = np.sort(values, axis=1)  # NaN last
    counts = np.count_nonzero(~np.isnan(ordered), axis=1, keepdims=True)
    low = np.take_along_axis(ordered, np.maximum(counts - 1, 0) // 2, axis=1)
    high = np.take_along_axis(ordered, counts // 2, axis=1)
    return np.asarray((low + high)[:, 0] / 2.0, dtype=np.float64)


def _sky_like(
    features: NDArray[np.float64],
    candidates: NDArray[np.bool_],
    sky_references: NDArray[np.bool_],
    ground_references: NDArray[np.bool_],
    *,
    alone: bool = False,
) -> NDArray[np.bool_]:
    """Candidate cells whose features match their nearest sky references, not the ground.

    With ``alone`` a cell without enough ground references has to match the sky only.
    """
    measured = np.isfinite(features).all(axis=-1)
    cells = np.argwhere(candidates & measured)
    result = np.zeros(candidates.shape, dtype=np.bool_)
    if not len(cells):
        return result
    sky = _nearest(features, sky_references & measured, cells)
    ground = _nearest(features, ground_references & measured, cells)
    if sky is None or (ground is None and not alone):
        return result
    if ground is None:
        ground = np.full_like(sky, np.nan)
    compared = np.isfinite(ground).all(axis=-1).sum(axis=1) >= _MIN_REFERENCES
    usable = np.isfinite(sky).all(axis=-1).sum(axis=1) >= _MIN_REFERENCES
    if not alone:
        usable &= compared
    with np.errstate(all="ignore"):  # rows without a reference stay NaN and are not usable
        center = _row_median(sky)
        spread = 1.4826 * _row_median(np.abs(sky - center[:, None]))
        ground_center = _row_median(ground)
        ground_center[~compared] = np.nan
        floor = np.fmax(
            _SPREAD_FLOOR * np.abs(center), _CONTRAST_FLOOR * np.abs(center - ground_center)
        )
        spread = np.maximum(spread, np.maximum(floor, 1e-12))
        value = features[cells[:, 0], cells[:, 1]]
        to_sky = np.abs(value - center) / spread
        to_ground = np.abs(value - ground_center) / spread
    like = (
        usable
        & (to_sky.max(axis=1) <= _TOLERANCE)
        & (~compared | (np.linalg.norm(to_ground, axis=1) > np.linalg.norm(to_sky, axis=1)))
    )
    result[cells[like, 0], cells[like, 1]] = True
    return result


def _ground_like(
    features: NDArray[np.float64],
    candidates: NDArray[np.bool_],
    sky_references: NDArray[np.bool_],
    ground_references: NDArray[np.bool_],
) -> NDArray[np.bool_]:
    """Candidate cells that are as dark as their nearest ground references.

    Only ground darker than the sky in every color decides: a glow or a bright cloud beside
    lit ground would otherwise match it. Haze and dark clouds stay sky because they lie near
    the sky level, and a cell that is only partly ground is left to the pixel refinement.
    """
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
    cells, sky, ground = cells[usable], sky[usable], ground[usable]
    if not len(cells):
        return result
    # The high percentile and the color medians; the low one says little about a dark cell.
    sky_level = _row_median(sky[..., 1:])
    ground_level = _row_median(ground[..., 1:])
    contrast = sky_level - ground_level
    decided = (contrast > _LEVEL_CONTRAST * np.abs(sky_level)).all(axis=1)
    offset = features[cells[:, 0], cells[:, 1], 1:] - ground_level
    share = np.r_[_GROUND_HIGH, np.full(contrast.shape[1] - 1, _GROUND_MEDIAN)]
    like = decided & (offset < share * contrast).all(axis=1)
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
