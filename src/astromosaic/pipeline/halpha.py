"""The H-alpha layer of a color picture (ADR-0056).

H-alpha frames are rendered like any other panels, on the grid of the color picture. Their
corrections turn red and green into H-alpha light, as far as one frame can tell it apart; the
red of the color picture is taken off per tile. ``photometry.halpha`` holds the numbers.

The fit of a frame and the star sigmas are measured on grids of their own around the frame.
The view, the crop and the projection of the picture therefore do not change the layer.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass, replace
from math import ceil, hypot, isfinite, isqrt
from pathlib import Path
from threading import Lock
from typing import Any
from uuid import uuid4

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import distance_transform_edt, map_coordinates

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.core.step_counts import record_step
from astromosaic.geometry import TileSky
from astromosaic.geometry.camera_sky import (
    CameraGeometry,
    SkyGeometry,
    geometry_key,
    pixel_scale_arcsec,
)
from astromosaic.geometry.warp import TileWarp
from astromosaic.io import PanelSource, SkyMask, open_panel
from astromosaic.io.decode_cache import CachedPanelSource, default_decode_cache
from astromosaic.photometry import PanelCorrection
from astromosaic.photometry.halpha import (
    SMOOTH_REACH,
    HalphaFit,
    HalphaTone,
    clean_stars,
    fit_frame,
    frame_ratio,
    layer_gain,
    scatter,
    smooth_layer,
    star_sigmas,
)
from astromosaic.photometry.halpha_settings import HalphaSettings
from astromosaic.pipeline.enhancement import EnhancedRaster
from astromosaic.pipeline.feather import FEATHER_FLOOR, feather_width
from astromosaic.pipeline.mosaic import (
    RenderSpec,
    _cacheable,
    _decode_settings,
    _Panel,
    _prepare_mosaic,
    _PreparedMosaic,
    _read_lock,
    _Scale,
    _WorkingBudget,
)
from astromosaic.pipeline.photo_color import resolve_photo_profile
from astromosaic.pipeline.photo_preparation import PhotoInputs
from astromosaic.pipeline.step_store import Step, StepStore, default_step_store

FloatArray = NDArray[np.float64]
Image = NDArray[np.float32]
Mask = NDArray[np.bool_]

LITTLE_SKY = "Too little sky in common with the color panels"
NOT_ALIGNED = "Not aligned with the color panels"
NEEDS_MASK = "Needs a sky mask or the role Sky"
NEEDS_COLOR = "H-alpha needs a color frame"
MONO_PICTURE = "The color panels have only one channel"
NO_PHOTO = "The color picture is not a photo. Assign a photo profile"
NO_SKY = "Its mask has no sky"

_FADE_EDGE = 1024  # values on the long side of a fade map
# The frame's diagonal on the fit grid: that of the frame itself within these limits.
_MIN_FIT_EDGE, _FIT_EDGE = 1000, 3000
_FIT_TILE = 512
# Pictures, masks, coordinates and medians that the fit holds beside its render tiles.
_FIT_BYTES_PER_PIXEL = 48
_MIN_PIECE = 32  # a sigma window is not cut smaller
_BLOCK = 8
_BRIGHT = 99.5  # percentile of the layer that sets the gain
_STAR_WINDOW, _MIN_STAR_WINDOW = 7.0, 2.0  # H-alpha frame pixels, raster pixels
_SMOOTHING, _MIN_SMOOTHING = 2.5, 0.3
_SIGMA_EDGE = 256
# Where the star sigmas are measured: parts of the frame's sides from its middle.
_SIGMA_PLACES = tuple((x, y) for y in (-0.3, 0.0, 0.3) for x in (-0.3, 0.0, 0.3) if x or y)


@dataclass(frozen=True, slots=True)
class HalphaInputs:
    """The marked panels of a project as the renderer takes them."""

    settings: HalphaSettings
    numbers: tuple[int, ...]  # one-based project panel numbers, in input order
    paths: tuple[Path, ...]
    weights: tuple[float, ...]
    cameras: Mapping[int, CameraGeometry]
    sky_masks: Mapping[int, SkyMask]
    photo_inputs: PhotoInputs
    enhanced: Mapping[int, EnhancedRaster]
    raw_white_balance: RawWhiteBalance | None
    left_out: tuple[tuple[int, str], ...] = ()  # known before a file is opened


@dataclass(frozen=True, slots=True)
class HalphaReport:
    """The project panels of the layer, and the marked ones that it lacks with the reason."""

    panels: tuple[int, ...]
    left_out: tuple[tuple[int, str], ...]
    tone: HalphaTone | None = None  # with the project's settings; None without a layer


# The correction of one frame -----------------------------------------------------------------


@dataclass(frozen=True, slots=True, eq=False)
class FadeMap:
    """Weight of a frame's pixels: it rises from the edge of the frame or of its sky mask."""

    values: Image
    step: float  # frame pixels per value

    def __call__(self, x: FloatArray, y: FloatArray) -> FloatArray:
        places = [(np.asarray(item) + 0.5) / self.step - 0.5 for item in (y, x)]
        return np.asarray(
            map_coordinates(self.values, places, output=np.float64, order=1, mode="nearest")
        )


def fade_map(valid: Mask, step: float, width: float) -> FadeMap:
    """The fade over ``width`` frame pixels; one value of ``valid`` covers ``step`` pixels."""
    factor = ceil(max(valid.shape) / _FADE_EDGE)
    if factor > 1:
        rows, columns = (ceil(side / factor) for side in valid.shape)
        padded = np.zeros((rows * factor, columns * factor), dtype=np.bool_)
        padded[: valid.shape[0], : valid.shape[1]] = valid
        valid = padded.reshape(rows, factor, columns, factor).any(axis=(1, 3))
        step *= factor
    distance = distance_transform_edt(np.pad(valid, 1))[1:-1, 1:-1] - 0.5
    t = np.clip(distance * step / width, 0.0, 1.0)
    return FadeMap(np.maximum(t * t * (3 - 2 * t), FEATHER_FLOOR).astype(np.float32), step)


def _frame_place(
    x: FloatArray, y: FloatArray, width: int, height: int
) -> tuple[FloatArray, FloatArray]:
    """Frame pixels from the center in frame widths, the coordinates of the plane."""
    return (x - (width - 1) / 2) / width, (y - (height - 1) / 2) / width


def _plane(
    plane: tuple[float, float, float], x: FloatArray, y: FloatArray, width: int, height: int
) -> FloatArray:
    across, down = _frame_place(x, y, width, height)
    return plane[0] + plane[1] * across + plane[2] * down


@dataclass(frozen=True, slots=True)
class HalphaCorrection(PanelCorrection):
    """Turns the RGB of a corrected H-alpha frame into light and share.

    Light is red without the shares of green and of the plane; share is the part of the color
    picture's red that is still in it. Both are linear, so frames blend before it is taken off.
    """

    green: float = 0.0
    red: float = 0.0
    plane: tuple[float, float, float] = (0.0, 0.0, 0.0)
    ratio: float = 1.0

    def apply(
        self,
        values: NDArray[np.float32] | NDArray[np.float64],
        x: FloatArray,
        y: FloatArray,
        width: int,
        height: int,
    ) -> None:
        PanelCorrection.apply(self, values, x, y, width, height)
        light = values[..., 0] - self.green * values[..., 1]
        light -= _plane(self.plane, x, y, width, height)
        values[..., 0] = self.ratio * light
        values[..., 1] = self.ratio * self.red
        values[..., 2] = 0.0


# The layer -----------------------------------------------------------------------------------


def _star_window(per_frame_pixel: float) -> int:
    """The odd window of the star step in raster pixels; 0 where stars are too small for it."""
    size = _STAR_WINDOW * per_frame_pixel
    return 0 if size < _MIN_STAR_WINDOW else max(3, 2 * round((size - 1) / 2) + 1)


def _smoothing(per_frame_pixel: float) -> float:
    sigma = _SMOOTHING * per_frame_pixel
    return 0.0 if sigma < _MIN_SMOOTHING else sigma


def _finished(
    light: Image, guide: Image, valid: Mask, per_frame_pixel: float, sigmas: tuple[float, float]
) -> Image:
    window = _star_window(per_frame_pixel)
    if window and isfinite(sigmas[0]) and isfinite(sigmas[1]):
        light = clean_stars(light, guide, valid, window, *sigmas)
    return smooth_layer(light, valid, _smoothing(per_frame_pixel))


@dataclass(frozen=True, slots=True, eq=False)
class HalphaLayer:
    """The joined H-alpha frames on the grid of a color picture."""

    mosaic: _PreparedMosaic  # its panels give light and share
    gain: float
    noise: float  # of the finished layer
    source_arcsec: float  # per pixel of the reference frame
    places: tuple[tuple[float, float], ...]  # sky positions of the sigma windows
    key: str | None  # names the frames and their fits; None without a decode cache
    token: str  # the same for this preparation only

    def tile(
        self,
        color: _PreparedMosaic,
        region: Region,
        scale: _Scale,
        budget: _WorkingBudget,
        context: JobContext,
    ) -> Image | None:
        """Light and weight per pixel of ``region``; None when the budget is exhausted."""
        color = replace(color, halpha=None)
        arcsec = color.spec.scale_arcsec * scale[0]
        ratio = self.source_arcsec / arcsec
        window = _star_window(ratio)
        halo = int(SMOOTH_REACH * _smoothing(ratio) + 0.5) + (window // 2 + 1 if window else 0)
        raster = (round(color.size[0] / scale[0]), round(color.size[1] / scale[1]))
        x, y = max(0, region.x - halo), max(0, region.y - halo)
        grown = Region(
            x,
            y,
            min(raster[0], region.x + region.width + halo) - x,
            min(raster[1], region.y + region.height + halo) - y,
        )
        held = 80 * grown.width * grown.height
        if not budget.reserve(held):
            return None
        local = _WorkingBudget(budget.limit - held)
        pair = _light_and_guide(self.mosaic, color, grown, scale, local, context)
        budget.reserve(local.peak + held)
        if pair is None:
            return None
        out = np.zeros((region.height, region.width, 2), dtype=np.float32)
        light, guide, fade, valid = pair
        if not valid.any():
            return out
        sigmas = (np.inf, np.inf)
        if window:
            found = self.star_sigmas(color, arcsec, local, context)
            budget.reserve(local.peak + held)
            if found is None:
                return None
            sigmas = found
        context.check_cancelled()
        light = _finished(light, guide, valid, ratio, sigmas)
        inner = (
            slice(region.y - y, region.y - y + region.height),
            slice(region.x - x, region.x - x + region.width),
        )
        out[..., 0] = light[inner]
        out[..., 1] = np.where(valid[inner], fade[inner], np.float32(0))
        return out

    def star_sigmas(
        self, color: _PreparedMosaic, arcsec: float, budget: _WorkingBudget, context: JobContext
    ) -> tuple[float, float] | None:
        """The scatter of the layer and of the color picture's green, at one raster scale.

        It is measured once per scale, in windows at fixed places of the reference frame.
        None when the budget is exhausted.
        """
        # The gap fill of a ground alignment is not in the key, and not sky either.
        panels = [
            panel if panel.plain is None else replace(panel, source=panel.plain, plain=None)
            for panel in color.panels
        ]
        color = replace(color, panels=panels, halpha=None)
        inputs = (round(arcsec, 6), _reading(self.mosaic), _reading(color))
        with _sigma_lock:
            known = _sigmas.get((self.token, inputs))
            if known is None:
                known = self._measured_sigmas(color, arcsec, inputs, budget, context)
                if known is None:
                    return None
                if len(_sigmas) >= _KEPT_SIGMAS:
                    _sigmas.pop(next(iter(_sigmas)))
                _sigmas[self.token, inputs] = known
        return known

    def _measured_sigmas(
        self,
        color: _PreparedMosaic,
        arcsec: float,
        inputs: object,
        budget: _WorkingBudget,
        context: JobContext,
    ) -> tuple[float, float] | None:
        store = default_step_store() if self.key is not None else StepStore(None)
        key = (repr((self.key, inputs)),)
        found = store.load(HALPHA_NOISE, key)
        if found is not None:
            return found.value
        window = _star_window(self.source_arcsec / arcsec)
        whole = Region(0, 0, _SIGMA_EDGE, _SIGMA_EDGE)
        measured = []
        held = 80 * _SIGMA_EDGE**2
        if not budget.reserve(held):
            return None
        local = _WorkingBudget(budget.limit - held)
        for place in self.places:
            grid = _around(place, _SIGMA_EDGE, arcsec, color.spec)
            pair = _in_pieces(_moved(self.mosaic, grid), _moved(color, grid), whole, local, context)
            budget.reserve(local.peak + held)
            if pair is None:
                return None
            light, guide, _, valid = pair
            if np.count_nonzero(valid) >= whole.width * whole.height // 4:
                measured.append(star_sigmas(light, guide, valid, window))
        # The median of the windows, so a star cluster or a nebula in one does not count.
        sigmas = (np.inf, np.inf)
        if measured:
            light_sigma, guide_sigma = np.median(np.array(measured), axis=0)
            sigmas = float(light_sigma), float(guide_sigma)
        record_step(HALPHA_NOISE.name, "computed")
        store.save(HALPHA_NOISE, key, sigmas)
        return sigmas


def _light_and_guide(
    halpha: _PreparedMosaic,
    color: _PreparedMosaic,
    region: Region,
    scale: _Scale,
    budget: _WorkingBudget,
    context: JobContext,
) -> tuple[Image, Image, Image, Mask] | None:
    """H-alpha light, green of the color picture, fade and validity; None without room."""
    frames = halpha.try_tile(region, scale, budget, context)
    if frames is None:
        return None
    valid = frames.tile.valid
    if not valid.any():
        empty = np.zeros(valid.shape, dtype=np.float32)
        return empty, empty, empty, valid
    picture = color.try_tile(region, scale, budget, context)
    if picture is None:
        return None
    valid = valid & picture.tile.valid
    assert frames.fade is not None
    light, share = frames.tile.pixels[..., 0], frames.tile.pixels[..., 1]
    with np.errstate(invalid="ignore"):
        rest = light - share * picture.tile.pixels[..., 0]
    return rest, picture.tile.pixels[..., 1], frames.fade, valid


def _in_pieces(
    halpha: _PreparedMosaic,
    color: _PreparedMosaic,
    region: Region,
    budget: _WorkingBudget,
    context: JobContext,
) -> tuple[Image, Image, Image, Mask] | None:
    """``_light_and_guide`` of a square region, cut smaller while the budget is too small."""
    context.check_cancelled()
    found = _light_and_guide(halpha, color, region, (1.0, 1.0), budget, context)
    edge = region.width // 2
    if found is not None or edge < _MIN_PIECE:
        return found
    rows = []
    for y in (region.y, region.y + edge):
        row = []
        for x in (region.x, region.x + edge):
            piece = _in_pieces(halpha, color, Region(x, y, edge, edge), budget, context)
            if piece is None:
                return None
            row.append(piece)
        rows.append([np.concatenate(items, axis=1) for items in zip(*row, strict=True)])
    light, guide, fade, valid = (np.concatenate(items) for items in zip(*rows, strict=True))
    return light, guide, fade, valid


_KEPT_SIGMAS = 64
_sigma_lock = Lock()
_sigmas: dict[tuple[str, object], tuple[float, float]] = {}


def _reading(mosaic: _PreparedMosaic) -> tuple[object, ...]:
    """How the panels are sampled: original pixels, a pyramid or one fixed level."""
    return (
        mosaic.preview and mosaic.visual_only,
        *(
            (
                bool(getattr(panel.source, "pyramid", False)),
                level.factor if (level := getattr(panel.source, "fixed_level", None)) else 1,
            )
            for panel in mosaic.panels
        ),
    )


# Grids around a frame ------------------------------------------------------------------------


def _around(place: tuple[float, float], edge: int, arcsec: float, spec: RenderSpec) -> RenderSpec:
    return RenderSpec(
        center=place,
        size=(edge, edge),
        scale_arcsec=arcsec,
        projection="ZEA",
        tile_size=_FIT_TILE,
        max_working_bytes=spec.max_working_bytes,
        max_output_bytes=spec.max_output_bytes,
    )


def _moved(mosaic: _PreparedMosaic, grid: RenderSpec) -> _PreparedMosaic:
    """The same panels on another grid; their footprints belong to the old one."""
    return replace(
        mosaic,
        target=grid.output_geometry(),
        panels=[replace(panel, footprint=None) for panel in mosaic.panels],
        size=grid.size,
        spec=grid,
        footprint_bytes=0,
        halpha=None,
    )


def _sky_place(geometry: SkyGeometry, x: float, y: float) -> tuple[float, float]:
    sky = geometry.forward(np.array([x]), np.array([y])).spherical
    return float(sky.lon.deg[0]) % 360, float(sky.lat.deg[0])


def _frame_scale(panel: _Panel) -> float:
    return float(np.mean(pixel_scale_arcsec(panel.geometry)))


# The fit -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, eq=False)
class _FrameLight:
    """What the fit grid of one frame tells about it."""

    fit: HalphaFit
    bright: float  # percentile of the finished layer
    noise: float  # scatter of the finished layer
    blocks: Image  # its light in blocks of the fit grid, NaN outside


def _encode_light(value: _FrameLight | None) -> dict[str, NDArray[Any]]:
    if value is None:
        return {}
    fit = value.fit
    numbers = (fit.green, fit.red, *fit.plane, fit.noise, fit.blocks, value.bright, value.noise)
    return {"numbers": np.array(numbers, dtype=np.float64), "blocks": value.blocks}


def _decode_light(data: Mapping[str, NDArray[Any]]) -> _FrameLight | None:
    if "numbers" not in data:
        return None
    green, red, offset, across, down, scattered, count, bright, noise = map(float, data["numbers"])
    fit = HalphaFit(green, red, (offset, across, down), scattered, int(count))
    return _FrameLight(fit, bright, noise, data["blocks"])


HALPHA_FIT: Step[_FrameLight | None] = Step("halpha-fit", 1, _encode_light, _decode_light)
HALPHA_NOISE: Step[tuple[float, float]] = Step(
    "halpha-noise",
    1,
    lambda value: {"sigmas": np.array(value, dtype=np.float64)},
    lambda data: (float(data["sigmas"][0]), float(data["sigmas"][1])),
)


def _fit_grid(panel: _Panel, spec: RenderSpec) -> RenderSpec:
    descriptor = panel.source.descriptor
    width, height = descriptor.width, descriptor.height
    place = _sky_place(panel.geometry, (width - 1) / 2, (height - 1) / 2)
    diagonal = hypot(width, height)
    room = isqrt(spec.working_bytes // (2 * _FIT_BYTES_PER_PIXEL))
    edge = min(ceil(min(max(diagonal, _MIN_FIT_EDGE), _FIT_EDGE) / _BLOCK), room // _BLOCK) * _BLOCK
    return _around(place, edge, _frame_scale(panel) * diagonal / edge, spec)


class _FitSources:
    """The panels as the fit reads them, whatever the picture itself reads.

    A preview has averaged levels where an export reads original pixels. Here every panel is
    read from one level of the decode cache, so both find the same numbers.
    """

    def __init__(self, inputs: ExitStack, spec: RenderSpec, context: JobContext) -> None:
        self._inputs, self._spec, self._context = inputs, spec, context
        self._cached: dict[int, PanelSource] = {}

    def panel(self, panel: _Panel, path: Path, arcsec: float) -> tuple[_Panel, object | None]:
        """``panel`` for a grid of ``arcsec`` per pixel, and what identifies its pixels."""
        source = self._open(panel.plain if panel.plain is not None else panel.source, path)
        key: object | None = None
        if isinstance(source, CachedPanelSource):
            level = source.level_for(arcsec / _frame_scale(panel))
            factor = 1 if level is None else level.factor
            key = (
                source.key, factor, geometry_key(panel.geometry), panel.weight, panel.feather,
                _correction_key(panel.correction),
            )  # fmt: skip
            source = source.original if level is None else source.with_fixed_level(factor)
        reader = panel.reader if panel.reader is not None else getattr(source, "lock_key", None)
        return (
            replace(panel, source=source, plain=None, ground=None, native=None, reader=reader),
            key,
        )

    def _open(self, source: PanelSource, path: Path) -> PanelSource:
        known = self._cached.get(id(source))
        if known is None:
            known = self._cached[id(source)] = self._from_cache(source, path)
        return known

    def _from_cache(self, source: PanelSource, path: Path) -> PanelSource:
        cache = default_decode_cache()
        if isinstance(source, CachedPanelSource) or cache is None:
            return source
        settings = _decode_settings(source)
        if settings is None or not _cacheable(source):
            return source
        try:
            return self._inputs.enter_context(
                cache.open(
                    source, path, settings,
                    build_bytes=max(1, self._spec.working_bytes // 2), context=self._context,
                )
            )  # fmt: skip
        except OSError:
            return source


def _correction_key(correction: PanelCorrection | None) -> str:
    """Every number that changes the pixels; the sky weight follows from the panel itself."""
    if correction is None:
        return ""
    tonal = correction.tonal
    terms = None if tonal is None else (replace(tonal, sky=None), tonal.sky is not None)
    return repr((correction.shift, correction.gain, correction.background, terms))


def _rendered(
    mosaic: _PreparedMosaic, window: Region, channels: int, context: JobContext
) -> tuple[Image, Mask]:
    """The first channels of ``window`` on the mosaic's own grid."""
    # Previews sample photos in another way than exports, so their mode is switched off.
    raster = replace(mosaic, preview=False).raster()
    pixels = np.full((window.height, window.width, channels), np.nan, dtype=np.float32)
    valid = np.zeros((window.height, window.width), dtype=np.bool_)
    # `_fit_grid` leaves at least half of the job's bytes to the tiles.
    held = _FIT_BYTES_PER_PIXEL * mosaic.size[0] * mosaic.size[1]
    budget = _WorkingBudget(mosaic.spec.working_bytes - held)
    for rendered in raster.tiles(*mosaic.size, budget, context, window=window):
        region = rendered.tile.region
        rows = slice(region.y - window.y, region.y - window.y + region.height)
        columns = slice(region.x - window.x, region.x - window.x + region.width)
        pixels[rows, columns] = rendered.tile.pixels[..., :channels]
        valid[rows, columns] = rendered.tile.valid
    return pixels, valid


def _covered(valid: Mask) -> Region | None:
    """The covered part of a grid, in whole blocks."""
    rows, columns = np.flatnonzero(valid.any(axis=1)), np.flatnonzero(valid.any(axis=0))
    if not rows.size:
        return None
    top, left = rows[0] // _BLOCK * _BLOCK, columns[0] // _BLOCK * _BLOCK
    bottom, right = (-(-(ends[-1] + 1) // _BLOCK) * _BLOCK for ends in (rows, columns))
    return Region(int(left), int(top), int(right - left), int(bottom - top))


def _in_blocks[T: np.generic](values: NDArray[T]) -> NDArray[T]:
    rows, columns = values.shape[0] // _BLOCK, values.shape[1] // _BLOCK
    parts = values.reshape(rows, _BLOCK, columns, _BLOCK).swapaxes(1, 2)
    return parts.reshape(rows, columns, _BLOCK * _BLOCK)


def _block_medians(values: Image, whole: Mask) -> FloatArray:
    out = np.full(whole.shape, np.nan)
    out[whole] = np.median(_in_blocks(values)[whole], axis=-1)
    return out


def _measure_frame(
    halpha: _PreparedMosaic,
    color: _PreparedMosaic,
    star_light: int,
    context: JobContext,
) -> _FrameLight | None:
    """Fit one frame on its grid, where ``halpha`` holds only this frame."""
    (panel,) = halpha.panels
    grid = halpha.spec
    whole_grid = Region(0, 0, *grid.size)
    own, valid = _rendered(halpha, whole_grid, 2, context)
    window = _covered(valid)
    if window is None:
        return None
    own, valid = own[window.slices], valid[window.slices]
    picture, seen = _rendered(color, window, 2, context)
    valid &= seen
    whole = _in_blocks(valid).all(axis=-1)
    descriptor = panel.source.descriptor
    size = descriptor.width, descriptor.height
    middle = (_BLOCK - 1) / 2
    columns, rows = np.meshgrid(
        window.x + np.arange(whole.shape[1]) * _BLOCK + middle,
        window.y + np.arange(whole.shape[0]) * _BLOCK + middle,
    )
    x, y, usable = TileSky.from_pixels(halpha.target, columns.ravel(), rows.ravel()).in_panel(
        panel.geometry
    )
    whole &= usable.reshape(whole.shape)
    across, down = _frame_place(x, y, *size)
    medians = [
        _block_medians(image, whole).ravel()
        for image in (own[..., 0], own[..., 1], picture[..., 0])
    ]
    context.check_cancelled()
    fit = fit_frame(medians[0], medians[1], medians[2], across, down, star_light)
    if fit is None:
        return None
    light = own[..., 0] - fit.green * own[..., 1] - fit.red * picture[..., 0]
    for top in range(0, window.height, _FIT_TILE):
        strip = Region(window.x, window.y + top, window.width, min(_FIT_TILE, window.height - top))
        warp = TileWarp.from_region(halpha.target, strip, always=True)
        assert warp is not None
        px, py, _ = warp.in_panel(panel.geometry)
        part = light[top : top + strip.height]
        part -= _plane(fit.plane, px, py, *size).reshape(part.shape).astype(np.float32)
    guide, per_pixel = picture[..., 1], _frame_scale(panel) / grid.scale_arcsec
    star_window = _star_window(per_pixel)
    sigmas = star_sigmas(light, guide, valid, star_window) if star_window else (np.inf, np.inf)
    light = _finished(light.astype(np.float32, copy=False), guide, valid, per_pixel, sigmas)
    context.check_cancelled()
    blocks = np.full(tuple(side // _BLOCK for side in reversed(grid.size)), np.nan, np.float32)
    top, left = window.y // _BLOCK, window.x // _BLOCK
    blocks[top : top + whole.shape[0], left : left + whole.shape[1]] = _block_medians(light, whole)
    values = light[valid]
    return _FrameLight(fit, float(np.percentile(values, _BRIGHT)), scatter(values), blocks)


def _ratios(frames: Sequence[_FrameLight], grids: Sequence[RenderSpec]) -> tuple[int, list[float]]:
    """The reference frame and the factor of every frame, through the sky that they share."""
    reference = max(range(len(frames)), key=lambda index: frames[index].fit.blocks)
    ratios = {reference: 1.0}
    pairs: dict[tuple[int, int], tuple[int, FloatArray]] = {}
    while len(ratios) < len(frames):
        best: tuple[int, int, int] | None = None
        for known in ratios:
            for other in range(len(frames)):
                if other in ratios:
                    continue
                if (known, other) not in pairs:
                    seen = _seen_from(grids[known], grids[other], frames[other].blocks)
                    shared = np.isfinite(seen) & np.isfinite(frames[known].blocks)
                    pairs[known, other] = int(np.count_nonzero(shared)), seen
                count = pairs[known, other][0]
                if best is None or count > best[0]:
                    best = count, known, other
        assert best is not None
        _, known, other = best
        noise = max(frames[known].fit.noise, frames[other].fit.noise)  # of blocks as well
        shown = frames[known].blocks.astype(np.float64)
        ratios[other] = ratios[known] * frame_ratio(shown, pairs[known, other][1], noise)
    return reference, [ratios[index] for index in range(len(frames))]


def _seen_from(grid: RenderSpec, other: RenderSpec, blocks: Image) -> FloatArray:
    """``blocks`` of the grid ``other`` at the block centers of ``grid``."""
    centers = np.arange(grid.size[0] // _BLOCK) * _BLOCK + (_BLOCK - 1) / 2
    columns, rows = np.meshgrid(centers, centers)
    sky = TileSky.from_pixels(grid.output_geometry(), columns.ravel(), rows.ravel())
    x, y, usable = sky.in_panel(other.output_geometry())
    places = [np.where(usable, (item - (_BLOCK - 1) / 2) / _BLOCK, -1e6) for item in (y, x)]
    seen = map_coordinates(blocks.astype(np.float64), places, order=1, mode="constant", cval=np.nan)
    return np.asarray(seen, dtype=np.float64).reshape(columns.shape)


# Preparing the layer -------------------------------------------------------------------------


def _valid_pixels(panel: _Panel, budget: int, context: JobContext) -> tuple[Mask, float]:
    """Where a frame has pixels, in cells of so many frame pixels."""
    source = panel.source
    if isinstance(source, CachedPanelSource) and source.levels:
        small = (item for item in source.levels if max(item.valid.shape) <= _FADE_EDGE)
        level = next(small, source.levels[-1])
        return np.array(level.valid, dtype=np.bool_), float(level.factor)
    width, height = source.descriptor.width, source.descriptor.height
    step = ceil(max(width, height) / _FADE_EDGE)
    out = np.zeros((ceil(height / step), ceil(width / step)), dtype=np.bool_)
    rows = step
    while rows < height and source.tile_bytes(Region(0, 0, width, min(height, 2 * rows))) < budget:
        rows *= 2
    for top in range(0, height, rows):
        context.check_cancelled()
        strip = Region(0, top, width, min(rows, height - top))
        with _read_lock(source, panel.reader):
            y, x = np.nonzero(source.read_tile(strip).valid)
        out[(y + top) // step, x // step] = True
    return out, float(step)


def _refusal(inputs: HalphaInputs, index: int, spec: RenderSpec) -> str | None:
    """Why the file cannot give light, by the rules of a photo export also in a preview."""
    raster = inputs.enhanced.get(index)
    with open_panel(
        inputs.paths[index],
        max_tile_bytes=spec.working_bytes,
        keep_icc=True,
        enhancement=raster.wrap if raster is not None else None,
        raw_white_balance=inputs.raw_white_balance,
    ) as source:
        if source.descriptor.channel_layout != "rgb":
            return NEEDS_COLOR
        photo = inputs.photo_inputs
        try:
            resolve_photo_profile(source, photo.profiles.get(index), photo.settings.profile)
        except (OSError, ValueError) as error:
            return f"The file {error}"
    return None


def _kept(inputs: HalphaInputs, indices: Sequence[int]) -> HalphaInputs:
    def local[T](items: Mapping[int, T]) -> dict[int, T]:
        return {new: items[old] for new, old in enumerate(indices) if old in items}

    photo = inputs.photo_inputs
    return replace(
        inputs,
        numbers=tuple(inputs.numbers[index] for index in indices),
        paths=tuple(inputs.paths[index] for index in indices),
        weights=tuple(inputs.weights[index] for index in indices),
        cameras=local(inputs.cameras),
        sky_masks=local(inputs.sky_masks),
        photo_inputs=replace(
            photo, profiles=local(photo.profiles), exposure_ev=local(photo.exposure_ev)
        ),
        enhanced=local(inputs.enhanced),
    )


def attach_halpha(
    color: _PreparedMosaic,
    paths: Sequence[Path],
    halpha: HalphaInputs,
    inputs: ExitStack,
    context: JobContext,
) -> _PreparedMosaic:
    """``color`` with the layer of the H-alpha frames, which stay open with ``inputs``."""
    left_out = list(halpha.left_out)

    def result(layer: HalphaLayer | None, numbers: Sequence[int]) -> _PreparedMosaic:
        chosen, tone = halpha.settings, None
        if layer is not None:
            tone = HalphaTone(chosen.strength, chosen.threshold, layer.gain, layer.noise)
        report = HalphaReport(tuple(numbers), tuple(sorted(left_out)), tone)
        extra = 0 if layer is None else layer.mosaic.profile_bytes
        return replace(
            color, halpha=layer, halpha_report=report, profile_bytes=color.profile_bytes + extra
        )

    if color.channels != 3 or not color.visual_only:
        reason = MONO_PICTURE if color.channels != 3 else NO_PHOTO
        left_out += [(number, reason) for number in halpha.numbers]
        return result(None, ())
    usable = []
    for index, number in enumerate(halpha.numbers):
        refusal = _refusal(halpha, index, color.spec)
        if refusal is None:
            usable.append(index)
        else:
            left_out.append((number, refusal))
    halpha = _kept(halpha, usable)
    if not halpha.paths:
        return result(None, ())
    photo = halpha.photo_inputs
    settings = replace(photo.settings, exposure="manual", brightness="off", auto_color=False)
    frames = inputs.enter_context(
        _prepare_mosaic(
            halpha.paths,
            color.spec,
            None,
            weights=halpha.weights,
            filter_name="H-alpha",
            assume_surface_brightness=True,
            sky_masks=halpha.sky_masks,
            wcs_sidecars=None,
            refinement=None,
            context=context,
            intent="preview" if color.preview else "photo",
            photo_inputs=replace(photo, settings=settings),
            cameras=halpha.cameras,
            fixed_grid=True,
            enhanced=halpha.enhanced,
            raw_white_balance=halpha.raw_white_balance,
        )
    )
    sources = _FitSources(inputs, color.spec, context)
    store = default_step_store()
    grids, lights, keys, chosen = [], [], [], []
    for index, panel in enumerate(frames.panels):
        context.check_cancelled()
        grid = _fit_grid(panel, color.spec)
        own, own_key = sources.panel(
            replace(panel, feather=0.0), halpha.paths[index], grid.scale_arcsec
        )
        seen = [
            sources.panel(item, path, grid.scale_arcsec)
            for item, path in zip(color.panels, paths, strict=True)
        ]
        known = own_key is not None and all(key is not None for _, key in seen)
        key = (repr((halpha.settings.star_light, grid.size, own_key, [key for _, key in seen])),)
        found = store.load(HALPHA_FIT, key) if known else None
        if found is None:
            light = _measure_frame(
                _moved(replace(frames, panels=[own]), grid),
                _moved(replace(color, panels=[item for item, _ in seen]), grid),
                halpha.settings.star_light,
                context,
            )
            record_step(HALPHA_FIT.name, "computed")
            if known:
                store.save(HALPHA_FIT, key, light)
        else:
            light = found.value
        if light is None:
            left_out.append((halpha.numbers[index], LITTLE_SKY))
            continue
        chosen.append(index)
        grids.append(grid)
        lights.append(light)
        keys.append(key[0] if known else None)
    if not chosen:
        return result(None, ())
    reference, ratios = _ratios(lights, grids)
    panels = []
    for index, light, ratio in zip(chosen, lights, ratios, strict=True):
        panel = frames.panels[index]
        descriptor = panel.source.descriptor
        valid, step = _valid_pixels(panel, color.spec.working_bytes // 4, context)
        fade = fade_map(valid, step, feather_width(descriptor.width, descriptor.height))
        base = panel.correction if panel.correction is not None else PanelCorrection()
        correction = HalphaCorrection(
            base.shift, base.gain, base.background, base.tonal,
            light.fit.green, light.fit.red, light.fit.plane, ratio,
        )  # fmt: skip
        panels.append(replace(panel, correction=correction, feather=0.0, fade=fade, footprint=None))
    first, main = lights[reference], panels[reference]
    width, height = main.source.descriptor.width, main.source.descriptor.height
    # One threshold serves the whole layer, so the noisiest frame sets it.
    noise = max(ratio * light.noise for light, ratio in zip(lights, ratios, strict=True))
    layer = HalphaLayer(
        replace(frames, panels=panels, footprint_bytes=0),
        layer_gain(first.bright, noise),
        noise,
        _frame_scale(main),
        tuple(
            _sky_place(main.geometry, (width - 1) / 2 + x * width, (height - 1) / 2 + y * height)
            for x, y in _SIGMA_PLACES
        ),
        None if None in keys else repr((keys, ratios)),
        uuid4().hex,
    )
    return result(layer, [halpha.numbers[index] for index in chosen])
