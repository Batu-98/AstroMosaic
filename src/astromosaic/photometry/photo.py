"""Linked preview tone and the standard sRGB output transfer."""

from dataclasses import dataclass
from math import isfinite

import numpy as np
from numpy.typing import NDArray

from astromosaic.core import Tile

MIN_MIDTONES = 5
MAX_MIDTONES = 95
DEFAULT_MIDTONES = 25
LUMINANCE = (0.2126, 0.7152, 0.0722)  # of linear sRGB
# Shares of the picture's bright level. Below the first one color is only noise and the sensor's
# offset, multiplied by the white balance; from the second one on it stays as it is.
SHADOW_FADE = (0.15, 0.45)
_SHADOW_PERCENTILE = 75.0  # the sky, also when the ground fills more than half the picture


@dataclass(frozen=True, slots=True)
class PhotoTone:
    """How a photo leaves linear sRGB. An export measures the levels that are not given."""

    midtones: float | None  # None keeps the tone and only applies ``neutral_shadows``
    levels: tuple[float, float] | None = None
    neutral_shadows: bool = False
    shadow_level: float | None = None

    def __post_init__(self) -> None:
        if self.midtones is not None:
            validate_midtones(self.midtones)
        if self.shadow_level is not None and not (
            isfinite(self.shadow_level) and self.shadow_level > 0
        ):
            raise ValueError("Expected a finite photo shadow level above zero.")
        if self.levels is not None:
            black, white = self.levels
            if not (isfinite(black) and isfinite(white) and black <= white):
                raise ValueError("Expected finite photo tone levels in black-to-white order.")


def validate_midtones(midtones: float) -> None:
    if not MIN_MIDTONES / 100 <= midtones <= MAX_MIDTONES / 100:
        raise ValueError("Expected preview midtones between 0.05 and 0.95.")


def preview_levels(samples: NDArray[np.float64]) -> tuple[float, float]:
    black, white = np.percentile(samples, (1.0, 99.5))
    if black == white:
        black, white = samples.min(), samples.max()
    return float(black), float(white)


def shadow_level(samples: NDArray[np.floating]) -> float | None:
    """The bright level of linear RGB samples that `neutralize_shadows` measures against."""
    if samples.ndim != 2 or not samples.size:
        return None
    level = float(np.percentile(samples.mean(axis=1), _SHADOW_PERCENTILE))
    return level if isfinite(level) and level > 0 else None


def neutralize_shadows(pixels: NDArray[np.float32], level: float) -> None:
    """Fade linear RGB to its own luminance in place where it is far darker than ``level``.

    The mean of the channels measures how dark a pixel is: luminance counts red so little that
    trees in the light of a fire would pass for dark. Brighter pixels keep their exact values,
    and so do non-finite ones.
    """
    light = pixels.mean(axis=-1)
    low, high = (np.float32(share * level) for share in SHADOW_FADE)
    dark = light < high
    keep = np.clip((light[dark] - low) / (high - low), 0.0, 1.0)
    keep *= keep * (3 - 2 * keep)
    color = pixels[dark]
    gray = (color @ np.array(LUMINANCE, dtype=np.float32))[:, None]
    pixels[dark] = gray + (color - gray) * keep[:, None]


def normalize_levels(samples: NDArray[np.float64], levels: tuple[float, float]) -> None:
    black, white = levels
    if black == white:
        samples.fill(0.5)
    else:
        samples -= black
        samples /= white - black
        np.clip(samples, 0.0, 1.0, out=samples)


def stretch_midtones(samples: NDArray[np.float32], midtones: float) -> NDArray[np.float32]:
    return ((midtones - 1.0) * samples) / (((2.0 * midtones - 1.0) * samples) - midtones)


def encode_srgb(samples: NDArray[np.float32]) -> None:
    """Encode unit-range linear sRGB in place."""
    np.clip(samples, 0.0, 1.0, out=samples)
    high = samples > np.float32(0.0031308)
    np.power(samples, np.float32(1 / 2.4), out=samples, where=high)
    np.multiply(samples, np.float32(1.055), out=samples, where=high)
    np.subtract(samples, np.float32(0.055), out=samples, where=high)
    np.logical_not(high, out=high)
    np.multiply(samples, np.float32(12.92), out=samples, where=high)


def encode_photo_tile(tile: Tile, tone: PhotoTone | None, bit_depth: int = 16) -> None:
    """Replace the render tile with sRGB codes: integers held exactly in its float32 buffer,
    or the unit range at 32 bits."""
    pixels = tile.pixels
    if tone is not None and tone.shadow_level is not None and tone.neutral_shadows:
        neutralize_shadows(pixels, tone.shadow_level)
    if tone is not None and tone.midtones is not None:
        assert tone.levels is not None
        normalized = pixels.astype(np.float64)
        normalize_levels(normalized, tone.levels)
        pixels[:] = stretch_midtones(normalized.astype(np.float32), tone.midtones)
    pixels[~tile.valid] = 0.0
    encode_srgb(pixels)
    if bit_depth < 32:
        pixels *= np.float32(2**bit_depth - 1)
        np.rint(pixels, out=pixels)
