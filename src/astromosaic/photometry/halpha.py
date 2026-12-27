"""The numbers of the H-alpha blend, in linear light (ADR-0056).

A color camera behind an H-alpha filter also records stars, the Milky Way and sky glow.
``fit_frame`` finds how much of the frame's own green, of the red of the color picture and of
a plane make up that other light. What is left is the H-alpha light, which ``add_halpha``
adds to the red of the picture.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import binary_dilation, gaussian_filter, median_filter, minimum_filter

FloatArray = NDArray[np.float64]

MIN_BLOCKS = 2_000
_FIT_ROUNDS = 20
# Bright red areas are left out of the fit, so it rejects more on that side.
_REJECT_ABOVE, _REJECT_BELOW = 2.0, 3.0
_RATIO_NOISE, _RATIO_BLOCKS = 5.0, 50
_STAR_HIT, _COLOR_STAR = 3.0, 5.0  # sigmas above the median of the surroundings
SMOOTH_REACH = 3.0  # the smoothing reads this many sigmas around a pixel
# The 99.5th percentile of the layer gets this exponent at full strength.
_GAIN, _GAIN_NOISE = 0.36, 10.0


@dataclass(frozen=True, slots=True)
class HalphaFit:
    """Shares of the other light in the red of one H-alpha frame."""

    green: float
    red: float  # share of the red of the color picture
    plane: tuple[float, float, float]  # offset, and slopes along x and y
    noise: float  # robust scatter of the blocks around the fit
    blocks: int


@dataclass(frozen=True, slots=True)
class HalphaTone:
    strength: int
    threshold: float
    gain: float
    noise: float


def _clipped_fit(columns: FloatArray, target: FloatArray) -> tuple[FloatArray, float]:
    used = np.ones(target.size, dtype=np.bool_)
    values = np.zeros(columns.shape[1])
    noise = 0.0
    for _ in range(_FIT_ROUNDS):
        values = np.linalg.lstsq(columns[used], target[used], rcond=None)[0]
        rest = target - columns @ values
        # Bright nebulae shift the first fits, so the limits follow the median of the sky.
        rest -= np.median(rest[used])
        noise = 1.4826 * float(np.median(np.abs(rest[used])))
        keep = (rest <= _REJECT_ABOVE * noise) & (rest >= -_REJECT_BELOW * noise)
        if np.array_equal(keep, used) or 2 * np.count_nonzero(keep) < MIN_BLOCKS:
            break
        used = keep
    return values, noise


def fit_frame(
    own_red: FloatArray,
    own_green: FloatArray,
    color_red: FloatArray,
    x: FloatArray,
    y: FloatArray,
    star_light: int = 0,
) -> HalphaFit | None:
    """Fit the other light of one frame on block medians; None with too little sky.

    ``x`` and ``y`` are frame pixels from the center, divided by the frame width.
    ``star_light`` changes the share of the color picture by that percentage; the other
    terms are then fitted again.
    """
    finite = np.isfinite(own_red) & np.isfinite(own_green) & np.isfinite(color_red)
    finite &= np.isfinite(x) & np.isfinite(y)
    blocks = int(np.count_nonzero(finite))
    if blocks < MIN_BLOCKS:
        return None
    red, green, color = (
        np.asarray(item[finite], dtype=np.float64) for item in (own_red, own_green, color_red)
    )
    plane = np.column_stack((np.ones(blocks), x[finite], y[finite]))
    values, noise = _clipped_fit(np.column_stack((green, color, plane)), red)
    share = float(values[1])
    rest = np.delete(values, 1)
    if star_light:
        share *= 1 + star_light / 100
        rest, noise = _clipped_fit(np.column_stack((green, plane)), red - share * color)
    offset, along_x, along_y = (float(value) for value in rest[1:])
    return HalphaFit(float(rest[0]), share, (offset, along_x, along_y), noise, blocks)


def frame_ratio(reference: FloatArray, other: FloatArray, noise: float) -> float:
    """The factor that brings ``other`` to the H-alpha brightness of ``reference``."""
    bright = (reference > _RATIO_NOISE * noise) & (other > _RATIO_NOISE * noise)
    bright &= np.isfinite(reference) & np.isfinite(other)
    if np.count_nonzero(bright) < _RATIO_BLOCKS:
        return 1.0
    return float(np.median(reference[bright] / other[bright]))


def scatter(values: NDArray[np.float32]) -> float:
    """Robust sigma around the median, from the values below it: nebulae are only above."""
    low, middle = np.percentile(values, (25, 50))
    return 1.4826 * float(middle - low)


def star_sigmas(
    layer: NDArray[np.float32], guide: NDArray[np.float32], valid: NDArray[np.bool_], window: int
) -> tuple[float, float]:
    """How much single pixels of both images scatter around their surroundings."""

    def sigma(image: NDArray[np.float32]) -> float:
        rest = (image - _local_median(image, valid, window))[valid]
        return 1.4826 * float(np.median(np.abs(rest)))

    return sigma(layer), sigma(guide)


def _local_median(
    image: NDArray[np.float32], valid: NDArray[np.bool_], window: int
) -> NDArray[np.float32]:
    """The median of the valid pixels in the window around each valid pixel."""
    filled = np.where(valid, image, np.float32(0)).astype(np.float32, copy=False)
    # OpenCV is some 20 times faster, but takes float32 only up to a window of 5.
    around = np.asarray(
        cv2.medianBlur(filled, window) if window in (3, 5) else median_filter(filled, size=window)
    )
    whole = minimum_filter(valid, size=window)
    rows, columns = np.nonzero(valid & ~whole)
    if rows.size:
        step = np.arange(window)
        missing = np.float32(np.nan)
        padded = np.pad(np.where(valid, image, missing), window // 2, constant_values=missing)
        near = padded[rows[:, None, None] + step[:, None], columns[:, None, None] + step]
        near = np.sort(near.reshape(rows.size, -1), axis=1)  # NaN goes to the end
        count = np.count_nonzero(np.isfinite(near), axis=1)
        each = np.arange(rows.size)
        around[rows, columns] = (near[each, (count - 1) // 2] + near[each, count // 2]) / 2
    return around


def clean_stars(
    layer: NDArray[np.float32],
    guide: NDArray[np.float32],
    valid: NDArray[np.bool_],
    window: int,
    layer_sigma: float,
    guide_sigma: float,
) -> NDArray[np.float32]:
    """Replace star remains by the median around them, only where ``guide`` has a star.

    ``guide`` is the green of the color picture. A small bright knot that only the layer
    shows is nebula and stays.
    """
    light = np.where(valid, layer, np.float32(0))
    color = np.where(valid, guide, np.float32(0))
    around = _local_median(layer, valid, window)
    star = valid & (color - _local_median(guide, valid, window) > _COLOR_STAR * guide_sigma)
    star = binary_dilation(star, structure=np.ones((3, 3), dtype=np.bool_))
    hit = valid & star & (np.abs(light - around) > _STAR_HIT * layer_sigma)
    return np.where(hit, around, light).astype(np.float32, copy=False)


def smooth_layer(
    layer: NDArray[np.float32], valid: NDArray[np.bool_], sigma: float
) -> NDArray[np.float32]:
    """Gaussian smoothing of the valid pixels; the others are zero and lend no light."""
    light = np.where(valid, layer, np.float32(0)).astype(np.float32, copy=False)
    if sigma <= 0:
        return light
    total = gaussian_filter(light, sigma, truncate=SMOOTH_REACH, mode="constant")
    weight = gaussian_filter(
        valid.astype(np.float32), sigma, truncate=SMOOTH_REACH, mode="constant"
    )
    out = np.zeros_like(light)
    np.divide(total, weight, out=out, where=valid)
    return out


def layer_gain(p995: float, noise: float) -> float:
    """The exponent per unit of light at full strength, from the brightness of the layer.

    The noise sets a floor, so a layer without nebulae is not blown up to a red haze.
    """
    level = max(p995, _GAIN_NOISE * noise)
    return _GAIN / level if level > 0 else 0.0


def add_halpha(
    pixels: NDArray[np.float32], layer: NDArray[np.float32], tone: HalphaTone, white: float
) -> None:
    """Add the H-alpha light to the red of ``pixels`` in place.

    ``layer`` holds the light and the weight per pixel. Red approaches ``white`` without
    passing it and never falls; green and blue stay as they are.
    """
    if tone.strength <= 0 or tone.gain <= 0:
        return
    limit = np.float32(white)
    if float(limit) > white:  # the float32 below it, so that rounding cannot pass white
        limit = np.nextafter(limit, np.float32(-np.inf))
    light = layer[..., 0] - np.float32(tone.threshold * tone.noise)
    red = pixels[..., 0]
    # Missing light or a missing pixel compares false and stays.
    chosen = (light > 0) & (layer[..., 1] > 0) & (red < limit)
    before = red[chosen].astype(np.float64)
    amount = tone.gain * tone.strength / 100 * layer[..., 1][chosen] * light[chosen]
    after = before - (white - before) * np.expm1(-amount.astype(np.float64))
    red[chosen] = np.minimum(after.astype(np.float32), limit)
