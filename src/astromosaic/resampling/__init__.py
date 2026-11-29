"""Windowed, mask-aware bilinear sampling of original image data."""

from collections.abc import Callable
from dataclasses import dataclass
from math import ceil, floor
from typing import cast

import cv2
import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import map_coordinates

from astromosaic.core import Region, Tile
from astromosaic.io import PanelSource, PointSampleSource

_CENTER_TOLERANCE = 1e-7  # source pixels
_SUPPORT_TOLERANCE = 1e-10
_VISUAL_SUPPORT_TOLERANCE = 1e-5  # float32 weight sums
_REMAP_LIMIT = 32767  # OpenCV remap needs source and map sides below SHRT_MAX
_REMAP_COLUMNS = 1024

type _Samples = tuple[NDArray[np.intp], NDArray[np.float64]]
type VisualSamples = tuple[NDArray[np.intp], NDArray[np.float32]]
type PreviewInterpolator = Callable[
    [NDArray[np.float64], NDArray[np.float32]], NDArray[np.float64] | None
]


@dataclass(frozen=True, slots=True)
class SamplingWindow:
    region: Region
    indices: NDArray[np.intp]
    coordinates: NDArray[np.float64]


def source_window(
    x: NDArray[np.float64],
    y: NDArray[np.float64],
    usable: NDArray[np.bool_],
    width: int,
    height: int,
) -> SamplingWindow | None:
    # Give coordinates computed at the same half-pixel edge a stable side of the footprint.
    inside = (
        usable
        & (x >= -0.5 - _CENTER_TOLERANCE)
        & (x < width - 0.5 - _CENTER_TOLERANCE)
        & (y >= -0.5 - _CENTER_TOLERANCE)
        & (y < height - 0.5 - _CENTER_TOLERANCE)
    )
    indices = np.flatnonzero(inside)
    if not indices.size:
        return None

    sx = np.clip(x[indices], 0, width - 1)
    sy = np.clip(y[indices], 0, height - 1)
    for axis in (sx, sy):
        nearest = np.rint(axis)
        np.copyto(axis, nearest, where=np.abs(axis - nearest) <= _CENTER_TOLERANCE)

    left, top = floor(sx.min()), floor(sy.min())
    # Include every pixel with nonzero bilinear weight, including across tile seams.
    right, bottom = ceil(sx.max()) + 1, ceil(sy.max()) + 1
    return SamplingWindow(
        Region(left, top, right - left, bottom - top), indices, np.stack((sy - top, sx - left))
    )


def _bilinear_points(
    window: SamplingWindow,
) -> tuple[NDArray[np.float64], NDArray[np.intp], NDArray[np.intp]]:
    y, x = window.coordinates
    row, column = y.astype(np.intp), x.astype(np.intp)
    below = np.minimum(row + 1, window.region.height - 1)
    right = np.minimum(column + 1, window.region.width - 1)
    return (
        np.column_stack((y - row, x - column)),
        np.column_stack((row, row, below, below)),
        np.column_stack((column, right, column, right)),
    )


def _interpolate_preview(
    interpolate: PreviewInterpolator,
    window: SamplingWindow,
    fraction: NDArray[np.float64],
    pixels: NDArray[np.float32],
) -> _Samples | None:
    result = interpolate(fraction, pixels)
    if result is None:
        return None
    has_support = result[:, 0] >= 1 - _SUPPORT_TOLERANCE
    channels = pixels.shape[-1]
    values = result[has_support, 1 : channels + 1]
    return window.indices[has_support], values[:, 0] if channels == 1 else values


def sample_source_points(
    source: PanelSource, window: SamplingWindow, interpolate: PreviewInterpolator
) -> _Samples | None:
    if not isinstance(source, PointSampleSource):
        return None
    fraction, rows, columns = _bilinear_points(window)
    pixels = source.read_sample_pixels(rows + window.region.y, columns + window.region.x)
    if pixels is None:
        return None
    return _interpolate_preview(interpolate, window, fraction, pixels)


def _sample_accelerated(
    tile: Tile, window: SamplingWindow, interpolate: PreviewInterpolator
) -> _Samples | None:
    fraction, rows, columns = _bilinear_points(window)
    pixels = tile.pixels[rows, columns]
    pixels[~tile.valid[rows, columns]] = np.nan
    if pixels.ndim == 2:
        pixels = pixels[..., None]
    return _interpolate_preview(interpolate, window, fraction, pixels)


def sample_panel(
    tile: Tile,
    window: SamplingWindow,
    *,
    interpolate: PreviewInterpolator | None = None,
    visual: bool = False,
) -> _Samples | VisualSamples:
    """Sample a mosaic panel: preview interpolator, then OpenCV for visual output, then `sample`."""
    if interpolate is not None:
        accelerated = _sample_accelerated(tile, window, interpolate)
        if accelerated is not None:
            return accelerated
    if visual:
        fast = sample_visual(tile, window)
        if fast is not None:
            return fast
    return sample(tile, window)


def sample(
    tile: Tile, window: SamplingWindow, *, interpolate: PreviewInterpolator | None = None
) -> _Samples:
    if interpolate is not None:
        accelerated = _sample_accelerated(tile, window, interpolate)
        if accelerated is not None:
            return accelerated
    support = map_coordinates(
        tile.valid, window.coordinates, order=1, output=np.float64, prefilter=False
    )
    has_support = support >= 1 - _SUPPORT_TOLERANCE
    # Zero the missing payloads for interpolation. The separate mask gates each sample.
    coordinates = window.coordinates[:, has_support]
    normalization = support[has_support]
    if tile.pixels.ndim == 2:
        np.copyto(tile.pixels, 0, where=~tile.valid)
        values = map_coordinates(
            tile.pixels, coordinates, order=1, output=np.float64, prefilter=False
        )
    else:
        np.copyto(tile.pixels, 0, where=~tile.valid[..., None])
        values = np.stack(
            [
                map_coordinates(plane, coordinates, order=1, output=np.float64, prefilter=False)
                for plane in np.moveaxis(tile.pixels, -1, 0)
            ],
            axis=-1,
        )
        normalization = normalization[:, None]
    return window.indices[has_support], cast(NDArray[np.float64], values / normalization)


def sample_visual(tile: Tile, window: SamplingWindow) -> VisualSamples | None:
    """Bilinear float32 sampling of all channels and the mask in one OpenCV call.

    OpenCV quantizes sample positions to 1/32 source pixel, so values may differ from
    `sample` by the local gradient over up to 1/64 pixel, and coverage may differ next
    to invalid pixels. Returns None when the window exceeds OpenCV's size limits.
    """
    region, count = window.region, window.indices.size
    rows = -(-count // _REMAP_COLUMNS)
    if max(region.width, region.height, rows) >= _REMAP_LIMIT:
        return None
    pixels = tile.pixels if tile.pixels.ndim == 3 else tile.pixels[..., None]
    channels = pixels.shape[-1]
    stack = np.empty((region.height, region.width, channels + 1), dtype=np.float32)
    np.copyto(stack[..., :channels], pixels)
    stack[..., :channels][~tile.valid] = 0
    stack[..., channels] = tile.valid
    # Padding points at -1 sample only the zero border and get no support.
    maps = np.full((2, rows * _REMAP_COLUMNS), -1, dtype=np.float32)
    maps[0, :count], maps[1, :count] = window.coordinates[1], window.coordinates[0]
    remapped = cv2.remap(
        stack,
        maps[0].reshape(rows, _REMAP_COLUMNS),
        maps[1].reshape(rows, _REMAP_COLUMNS),
        cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0,
    )
    result = np.asarray(remapped, dtype=np.float32).reshape(-1, channels + 1)[:count]
    support = result[:, channels]
    has_support = support >= 1 - _VISUAL_SUPPORT_TOLERANCE
    values = result[has_support, :channels] / support[has_support, None]
    return window.indices[has_support], values[:, 0] if channels == 1 else values
