"""Fill the band under a panel's sky boundary so the sky layer reaches the ground layer's ridge.

At a panel other than the placement reference, the ground layer's ridge differs from the
panel's own sky boundary by the drift between exposures, so a band can lie above the ridge
where neither layer has data. ``GapFilledSource`` extends a *Sky + Ground* panel's sky
pixels downward by ``band_px`` rows with a smooth background fitted to the panel's own
star-free sky just above its boundary, plus noise of the local sky level so the strip
does not read as a flat band. The composition uses the fill only where the ground layer
does not cover. The fill also replaces the ``_EDGE_TRIM`` sky pixels beside the ground: the
lens blur mixes the ridge into them, and where the ridge of another panel lies elsewhere they
would draw a dark line in the sky.

The fill depends only on the source pixel position: a pixel is filled when a sky pixel
lies at most ``band_px`` rows above it in its column, and its noise is a hash of its
absolute position. Preview, export and any tiling therefore see the same pixels.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from typing import Any, Protocol

import numpy as np
from astropy.io.fits import Header
from numpy.typing import NDArray
from scipy.ndimage import distance_transform_edt, gaussian_filter, maximum_filter

from astromosaic.core import PanelDescriptor, Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.core.masks import (
    EDGE_REFINE_MARK,
    FOREGROUND,
    SKY,
    UNCLASSIFIED,
    ContentReach,
    SourceMask,
    grid_cells,
)
from astromosaic.io import (
    LabelRefiner,
    PanelSource,
    SharedReads,
    clipped_samples,
    select_content,
)
from astromosaic.pipeline.step_store import Step

MIN_SAMPLES = 400  # star-free samples needed to fit the 5-term surface (80 per term)
_STRIP_MIN = 64  # source rows above the boundary that the fit reads
_SAMPLES_PER_TILE = 4000
_STEP = 256
_SMOOTH_SIGMA = 12.0  # source pixels; the local colour the fill takes from the sky beside it
_TRUNCATE = 3.0  # the smoothing kernel's extent in sigma
_SMOOTH_HALO = int(_TRUNCATE * _SMOOTH_SIGMA + 0.5)  # the kernel radius scipy uses: 36 px
# Share of the smoothing kernel that sky must fill to give the fill its local colour. A straight
# boundary fills about half of it; a gap between branches a few percent, whose noise and leaf
# blur would then colour the whole area of fill that lies nearest to it.
_MIN_SUPPORT = 0.25
_EDGE_TRIM = 3  # sky pixels beside the ground that hold part of the ridge's blur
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


def _encode_model(model: GapModel | None) -> dict[str, NDArray[Any]]:
    if model is None:
        return {}
    fitted = {} if model.coefficients is None else {"coefficients": model.coefficients}
    return {
        "sigma": model.sigma,
        "fallback": np.array(model.fallback),
        "size": np.array(model.size, dtype=np.int64),
        **fitted,
    }


def _decode_model(data: Mapping[str, NDArray[Any]]) -> GapModel | None:
    if "sigma" not in data:
        return None
    width, height = (int(value) for value in data["size"])
    coefficients = data["coefficients"] if "coefficients" in data else None
    return GapModel(coefficients, data["sigma"], bool(data["fallback"]), (width, height))


# Raise the version whenever ``fit_gap_model`` or one of its constants changes.
GAP_MODEL: Step[GapModel | None] = Step("gap-model", 1, _encode_model, _decode_model)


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


def _surface(
    x: FloatArray, y: FloatArray, size: tuple[int, int], coefficients: FloatArray
) -> FloatArray:
    """The fitted surface at each position, one row per position.

    Summed term by term so a pixel's value does not depend on how many pixels are evaluated
    with it, which a matrix product does not promise.
    """
    terms = _design(x, y, size)
    total = terms[:, :1] * coefficients[0]
    for term in range(1, terms.shape[1]):
        total = total + terms[:, term : term + 1] * coefficients[term]
    return np.asarray(total, dtype=np.float64)


def _span(flags: NDArray[np.bool_]) -> tuple[int, int]:
    """The first set index and one past the last of a nonempty boolean row."""
    hits = np.flatnonzero(flags)
    return int(hits[0]), int(hits[-1]) + 1


def fit_gap_model(
    source: PanelSource, mask: SourceMask, band_px: int, budget: int, context: JobContext
) -> GapModel | None:
    """Fit the fill surface to the star-free sky just above the boundary; None without ground.

    The reads are one 256 px source tile at a time; ``budget`` bounds the bytes the collected
    samples and the fit take, and the fit raises ``ValueError`` rather than exceed it.
    """
    boundary = _boundaries(mask)
    if not (boundary >= 0).any():
        return None
    width, height = source.descriptor.width, source.descriptor.height
    channels = 1 if source.descriptor.channel_layout != "rgb" else 3
    sample_bytes = 8 * (16 + 4 * channels)  # samples, their copies, design rows and residuals
    strip = max(_STRIP_MIN, band_px)
    xs: list[FloatArray] = []
    ys: list[FloatArray] = []
    values: list[FloatArray] = []
    collected = 0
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
            if not row.size:
                continue  # no usable sky above the boundary in this tile
            thin = max(1, row.size // _SAMPLES_PER_TILE)
            row, column = row[::thin], column[::thin]
            collected += row.size
            if collected * sample_bytes > budget:
                raise ValueError("The horizon gap fit samples exceed the configured byte budget.")
            xs.append((column + left).astype(np.float64))
            ys.append((row + top).astype(np.float64))
            values.append(tile.pixels[row, column].astype(np.float64).reshape(row.size, -1))
    if not xs or collected < MIN_SAMPLES:
        return GapModel(None, np.zeros(channels), True, (width, height))
    x, y, data = np.concatenate(xs), np.concatenate(ys), np.concatenate(values)
    design = _design(x, y, (width, height))
    # Below float32 resolution of the data the spread is rounding, not noise; the positive
    # minimum keeps an exactly flat (for example zero-valued) strip from clipping every sample.
    floor = max(float(np.finfo(np.float32).eps) * float(np.abs(data).max()), 1e-30)
    keep = np.ones(x.size, dtype=np.bool_)
    for _ in range(3):
        coefficients = np.linalg.lstsq(design[keep], data[keep], rcond=None)[0]
        residual = (data - design @ coefficients).mean(axis=1)
        centre = np.median(residual[keep])
        spread = max(1.4826 * float(np.median(np.abs(residual[keep] - centre))), floor)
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


def _trimmed(sky: NDArray[np.bool_], ground: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """``sky`` without the pixels beside the ground, except where the trim would leave none.

    Every removed pixel lies close to a kept one, so the fill always covers it; a patch of sky
    too thin for the trim stays whole.
    """
    core = sky & ~maximum_filter(ground, size=2 * _EDGE_TRIM + 1, mode="constant")
    near_core = maximum_filter(core, size=2 * _EDGE_TRIM + 3, mode="constant")
    return np.asarray(core | (sky & ~near_core), dtype=np.bool_)


def _support(sky: NDArray[np.bool_], rows: tuple[int, int], columns: tuple[int, int]) -> FloatArray:
    """The share of the smoothing kernel that sky fills, for a box of ``sky``."""
    y0, x0 = max(0, rows[0] - _SMOOTH_HALO), max(0, columns[0] - _SMOOTH_HALO)
    grown = sky[y0 : rows[1] + _SMOOTH_HALO, x0 : columns[1] + _SMOOTH_HALO].astype(np.float64)
    share = gaussian_filter(grown, _SMOOTH_SIGMA, mode="constant", truncate=_TRUNCATE)
    return np.asarray(
        share[rows[0] - y0 : rows[1] - y0, columns[0] - x0 : columns[1] - x0], dtype=np.float64
    )


@dataclass(frozen=True, slots=True, eq=False)
class GapFill:
    """What the fill changes in one region of a panel's plain sky, one entry per pixel."""

    row: NDArray[np.int64]  # in the region
    column: NDArray[np.int64]
    values: NDArray[np.floating]  # (n,) or (n, channels)
    valid: NDArray[np.bool_]  # False for trimmed sky that the fill does not reach


class FinishedFill(Protocol):
    """A panel's fill, computed before for the whole panel (``pipeline.panel_content``)."""

    def within(self, region: Region) -> GapFill: ...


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
        reads: SharedReads | None = None,
        *,
        fill: FinishedFill | None = None,
    ) -> None:
        panel = source.descriptor
        if mask.source_size != (panel.width, panel.height):
            raise ValueError("The saved content mask does not match the source dimensions.")
        self._reads = reads if reads is not None else SharedReads(source, mask, refiner)
        self._band = band_px if model is not None else 0
        self._finished = fill if self._band > 0 else None
        provenance: tuple[str, ...] = ("project-sky-mask",)
        if refiner is not None:
            provenance += (EDGE_REFINE_MARK,)
        if self._band > 0:
            provenance += (f"horizon-gap-v4-{self._band}",)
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
    def coarse(self) -> PanelSource:
        """The sky pixels of the saved mask cells, without refinement or fill: no halo is read
        around a tile, for small reads such as star cutouts."""
        return select_content(self._source, self._mask, SKY, self._max_tile_bytes)

    @property
    def plain(self) -> GapFilledSource:
        """The same panel's sky pixels without any fill; it shares this view's reads."""
        return GapFilledSource(
            self._source, self._mask, None, 0, self._max_tile_bytes, self._refiner, self._reads
        )

    @property
    def ground(self) -> PanelSource:
        """The same panel's ground pixels, as the ground layer selects them; it shares this
        view's reads, so a cache build can write the ground entry from the sky's strips."""
        return select_content(
            self._source, self._mask, FOREGROUND, self._max_tile_bytes, self._refiner, self._reads
        )

    def build_window(self) -> AbstractContextManager[None]:
        """Share each read window with the panel's other views during a cache build."""
        return self._reads.window()

    def clipped_samples(self, region: Region) -> NDArray[np.bool_] | None:
        return clipped_samples(self._source, region)

    @property
    def content_reach(self) -> ContentReach:
        """The sky cells, plus the fill's reach below them and the refiner's halo."""
        halo = self._refiner.halo if self._refiner is not None else 0
        return ContentReach(self._mask, SKY, halo + self.fill_margin)

    @property
    def _margin(self) -> int:
        """Source pixels read around a tile: the edge refiner's halo, or the fill's reach."""
        return self._reads.halo + (self.fill_margin if self._finished is None else 0)

    @property
    def fill_margin(self) -> int:
        """Source pixels around a tile that the fill depends on."""
        return self._reach + _SMOOTH_HALO + 2 * _EDGE_TRIM + 1 if self._band > 0 else 0

    @property
    def _reach(self) -> int:
        """Fill distance from the trimmed sky: the band below the untrimmed boundary."""
        return self._band + _EDGE_TRIM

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
        # The fill uses every label of the read, so a filled view always reads the file; the
        # plain view reads only its core labels and may take them from a shared window.
        computed = self._band > 0 and self._finished is None
        tile, labels = self._reads.read(reach, fresh=computed)
        sky = tile.valid & (labels == SKY)
        inner = (
            slice(actual.y - reach.y, actual.y - reach.y + actual.height),
            slice(actual.x - reach.x, actual.x - reach.x + actual.width),
        )
        own = tile.pixels[inner]
        valid = sky[inner].copy()
        pixels = np.where(valid[..., None] if own.ndim == 3 else valid, own, own.dtype.type(np.nan))
        fill = None
        if self._finished is not None:
            fill = self._finished.within(actual)
        elif computed:
            fill = self._computed_fill(tile, sky, labels, inner, reach)
        if fill is not None and fill.row.size:
            pixels[fill.row, fill.column] = fill.values
            valid[fill.row, fill.column] = fill.valid
        return Tile(actual, pixels, valid)

    def fills(self, region: Region) -> bool:
        """Whether the fill or the trim beside the ground can change a pixel of ``region``."""
        margin = self.content_reach.margin
        return (
            self._band > 0
            and self._mask.touches(SKY, region, margin)
            and any(self._mask.touches(label, region, margin) for label in (FOREGROUND, UNCLASSIFIED))
        )

    def fill_within(self, region: Region) -> GapFill:
        """The fill of ``region``, computed from the file; reads the margin around it."""
        panel = self.descriptor
        reach = region.with_halo(panel.width, panel.height, self._margin)
        tile, labels = self._reads.read(reach, fresh=True)
        inner = (
            slice(region.y - reach.y, region.y - reach.y + region.height),
            slice(region.x - reach.x, region.x - reach.x + region.width),
        )
        sky = tile.valid & (labels == SKY)
        return self._computed_fill(tile, sky, labels, inner, reach)

    def _computed_fill(
        self,
        tile: Tile,
        plain: NDArray[np.bool_],
        labels: NDArray[np.uint8],
        inner: tuple[slice, slice],
        reach: Region,
    ) -> GapFill:
        """The fill pixels of the inner part of a read, and its trimmed sky without a fill."""
        channels = tile.pixels.shape[2:]
        sky = _trimmed(plain, labels == FOREGROUND)
        lost = plain[inner] & ~sky[inner]
        none = np.zeros(0, dtype=np.int64)
        row = column = none
        values = np.zeros((0, *channels), dtype=tile.pixels.dtype)
        found = self._fill_pixels(tile.valid, sky, inner)
        if found is not None:
            row, column, near_y, near_x = found
            values = np.asarray(
                self._fill(tile.pixels, sky, near_y, near_x, row, column, reach)
            )
            row, column = row - inner[0].start, column - inner[1].start
            lost[row, column] = False
        lost_row, lost_column = np.nonzero(lost)
        empty = np.full((lost_row.size, *channels), np.nan, dtype=tile.pixels.dtype)
        return GapFill(
            np.concatenate((row, lost_row)),
            np.concatenate((column, lost_column)),
            np.concatenate((values, empty)),
            np.concatenate(
                (np.ones(row.size, dtype=np.bool_), np.zeros(lost_row.size, dtype=np.bool_))
            ),
        )

    def _fill_pixels(
        self, readable: NDArray[np.bool_], sky: NDArray[np.bool_], inner: tuple[slice, slice]
    ) -> tuple[NDArray[np.int64], ...] | None:
        """Reach coordinates of the tile's fill pixels and of their nearest sky; None if none.

        Only a box that holds every fill candidate of the tile plus ``band`` around it takes
        the distance transform: a sky pixel nearer than ``band`` to the tile lies inside it.
        """
        band = self._reach
        height, width = sky.shape
        candidates = readable[inner] & ~sky[inner]
        if not candidates.any():
            return None
        top, left = inner[0].start, inner[1].start
        bottom, right = inner[0].stop, inner[1].stop
        near = (
            slice(max(0, top - band), min(height, bottom + band)),
            slice(max(0, left - band), min(width, right + band)),
        )
        near_sky = sky[near]
        if not near_sky.any():
            return None
        rows, columns = _span(candidates.any(axis=1)), _span(candidates.any(axis=0))
        sky_rows, sky_columns = _span(near_sky.any(axis=1)), _span(near_sky.any(axis=0))
        # Fill lies within ``band`` of sky: clip the candidates' box to the grown sky box.
        y0 = max(top + rows[0], near[0].start + sky_rows[0] - band)
        y1 = min(top + rows[1], near[0].start + sky_rows[1] + band)
        x0 = max(left + columns[0], near[1].start + sky_columns[0] - band)
        x1 = min(left + columns[1], near[1].start + sky_columns[1] + band)
        if y0 >= y1 or x0 >= x1:
            return None
        ey0, ey1 = max(0, y0 - band), min(height, y1 + band)
        ex0, ex1 = max(0, x0 - band), min(width, x1 + band)
        window = ~sky[ey0:ey1, ex0:ex1]
        if window.all():
            return None
        distance, (near_y, near_x) = distance_transform_edt(window, return_indices=True)
        box = (slice(y0 - ey0, y1 - ey0), slice(x0 - ex0, x1 - ex0))
        fill = readable[y0:y1, x0:x1] & window[box] & (distance[box] <= band)
        row, column = np.nonzero(fill)
        if not row.size:
            return None
        near_row = near_y[box][row, column].astype(np.int64) + ey0
        near_column = near_x[box][row, column].astype(np.int64) + ex0
        if self._model is not None and self._model.coefficients is not None:
            # Take the colour from the nearest sky with enough samples around it, if any is in
            # reach; which pixels are filled does not change.
            supported = ~window & (_support(sky, (ey0, ey1), (ex0, ex1)) >= _MIN_SUPPORT)
            if supported.any():
                distance, (near_y, near_x) = distance_transform_edt(~supported, return_indices=True)
                better = distance[box][row, column] <= band
                near_row[better] = near_y[box][row, column][better] + ey0
                near_column[better] = near_x[box][row, column][better] + ex0
        return row.astype(np.int64) + y0, column.astype(np.int64) + x0, near_row, near_column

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
        coefficients = model.coefficients
        if coefficients is None:
            return np.asarray(source[near_y, near_x], dtype=source.dtype)
        # The smoothing reaches _SMOOTH_HALO pixels, so smoothing only the box around the
        # nearest sky pixels plus that halo gives the same values there as the whole tile.
        height, width = source.shape[0], source.shape[1]
        y0 = max(0, int(near_y.min()) - _SMOOTH_HALO)
        y1 = min(height, int(near_y.max()) + 1 + _SMOOTH_HALO)
        x0 = max(0, int(near_x.min()) - _SMOOTH_HALO)
        x1 = min(width, int(near_x.max()) + 1 + _SMOOTH_HALO)
        box = source[y0:y1, x0:x1]
        samples = box.reshape(box.shape[0], box.shape[1], -1).astype(np.float64)
        rows, columns = np.mgrid[y0:y1, x0:x1]
        surface = _surface(
            (columns + reach.x).astype(np.float64).ravel(),
            (rows + reach.y).astype(np.float64).ravel(),
            model.size,
            coefficients,
        ).reshape(samples.shape)
        spread = np.maximum(model.sigma, 1e-12)
        residual = np.clip(samples - surface, -4.0 * spread, 4.0 * spread)
        weight = sky[y0:y1, x0:x1].astype(np.float64)
        total = gaussian_filter(weight, _SMOOTH_SIGMA, mode="constant", truncate=_TRUNCATE)
        at = (near_y - y0, near_x - x0)
        # Sky with too few samples around it counts less, down to the fitted surface alone.
        trust = np.minimum(total[at] / _MIN_SUPPORT, 1.0)
        local = np.empty((row.size, residual.shape[2]))
        for channel in range(residual.shape[2]):
            smooth = gaussian_filter(
                residual[..., channel] * weight, _SMOOTH_SIGMA, mode="constant", truncate=_TRUNCATE
            )
            local[:, channel] = trust * smooth[at] / np.maximum(total[at], 1e-6)
        x = (column + reach.x).astype(np.int64)
        y = (row + reach.y).astype(np.int64)
        own = _surface(x.astype(np.float64), y.astype(np.float64), model.size, coefficients)
        level = own + local
        noise = np.stack(
            [model.sigma[c] * _hash_normal(x, y, c) for c in range(level.shape[1])],
            axis=1,
        )
        values = level + noise
        return np.asarray(values[:, 0] if source.ndim == 2 else values, dtype=source.dtype)
