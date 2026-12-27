"""Linked preview tone and the standard sRGB output transfer."""

from dataclasses import dataclass
from math import isfinite

import numpy as np
from numpy.typing import NDArray

from astromosaic.core import Tile
from astromosaic.photometry.halpha import HalphaTone, add_halpha
from astromosaic.photometry.star_color import Gains

MIN_MIDTONES = 5
MAX_MIDTONES = 95
DEFAULT_MIDTONES = 25
LUMINANCE = (0.2126, 0.7152, 0.0722)  # of linear sRGB
# Shares of the picture's bright level. Below the first one color is only noise and the sensor's
# offset, multiplied by the white balance; from the second one on it stays as it is.
SHADOW_FADE = (0.15, 0.45)
_SHADOW_PERCENTILE = 75.0  # the sky, also when the ground fills more than half the picture


MAX_COLOR = 100


@dataclass(frozen=True, slots=True)
class PhotoColor:
    """The user's change of the finished photo's color, each value from -100 to 100."""

    temperature: int = 0  # blue to amber
    tint: int = 0  # green to magenta

    def __post_init__(self) -> None:
        for value in (self.temperature, self.tint):
            if isinstance(value, bool) or not isinstance(value, int) or abs(value) > MAX_COLOR:
                raise ValueError(f"Expected photo colors from -{MAX_COLOR} to {MAX_COLOR}.")

    @property
    def is_neutral(self) -> bool:
        return self.temperature == 0 and self.tint == 0

    @property
    def opposite(self) -> "PhotoColor":
        """The color that undoes this one."""
        return PhotoColor(-self.temperature, -self.tint)

    def strengths(self) -> Gains:
        """The factor that dark red, green and blue get; brighter values change less."""
        t, n = self.temperature / MAX_COLOR, self.tint / MAX_COLOR
        return 2 ** (0.5 * t + 0.25 * n), 2 ** (-0.5 * n), 2 ** (-0.5 * t + 0.25 * n)


NEUTRAL_COLOR = PhotoColor()


@dataclass(frozen=True, slots=True)
class PhotoTone:
    """How a photo leaves linear sRGB. An export measures the levels that are not given."""

    midtones: float | None  # None keeps the tone and only applies the color settings
    levels: tuple[float, float] | None = None
    neutral_shadows: bool = False
    shadow_level: float | None = None
    gains: Gains | None = None  # of *Auto color*; the levels are measured with them
    color: PhotoColor = NEUTRAL_COLOR
    halpha: HalphaTone | None = None  # the light added to red; the levels are measured without

    def __post_init__(self) -> None:
        if self.midtones is not None:
            validate_midtones(self.midtones)
        if self.shadow_level is not None and not (
            isfinite(self.shadow_level) and self.shadow_level > 0
        ):
            raise ValueError("Expected a finite photo shadow level above zero.")
        if self.gains is not None and not all(isfinite(g) and g > 0 for g in self.gains):
            raise ValueError("Expected finite photo color gains above zero.")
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
    # Six digits: the previews of the window and of an export differ in the last bit.
    level = float(f"{np.percentile(samples.mean(axis=1), _SHADOW_PERCENTILE):.6g}")
    return level if isfinite(level) and level > 0 else None


def apply_gains(pixels: NDArray[np.float32], gains: Gains) -> None:
    """Multiply linear RGB in place by one gain per channel."""
    pixels *= np.array(gains, dtype=np.float32)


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


def channel_midtones(midtones: float | None, color: PhotoColor) -> Gains:
    """The midtones of red, green and blue that also apply ``color``; None keeps the tone.

    The stretch is ``k x / (1 + (k - 1) x)`` with ``k = (1 - m) / m``, and the color has the
    same form, so that both are one curve with the product of the two factors. It keeps black
    and white, so clipped star cores do not take a tint.
    """
    k = 1.0 if midtones is None else (1.0 - midtones) / midtones
    red, green, blue = (1.0 / (1.0 + k * strength) for strength in color.strengths())
    return red, green, blue


def color_curve(
    samples: NDArray[np.float32], midtones: float | None, color: PhotoColor
) -> NDArray[np.float32]:
    """Stretch and color of unit-range linear RGB; without a color, the plain stretch."""
    if not color.is_neutral:
        return stretch_midtones(
            samples, np.array(channel_midtones(midtones, color), dtype=np.float32)
        )
    return samples if midtones is None else stretch_midtones(samples, midtones)


def stretch_midtones(
    samples: NDArray[np.float32], midtones: float | NDArray[np.float32]
) -> NDArray[np.float32]:
    """The midtones stretch, with one value or one per channel."""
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


def encode_photo_tile(
    tile: Tile,
    tone: PhotoTone | None,
    bit_depth: int = 16,
    halpha: NDArray[np.float32] | None = None,
) -> None:
    """Replace the render tile with sRGB codes: integers held exactly in its float32 buffer,
    or the unit range at 32 bits. ``halpha`` is the light and weight that ``tone`` blends."""
    pixels = tile.pixels
    if tone is not None and tone.gains is not None:
        apply_gains(pixels, tone.gains)
    if tone is not None and tone.shadow_level is not None and tone.neutral_shadows:
        neutralize_shadows(pixels, tone.shadow_level)
    if tone is not None and tone.halpha is not None and halpha is not None:
        curve = tone.midtones is not None and tone.levels is not None
        add_halpha(pixels, halpha, tone.halpha, tone.levels[1] if curve and tone.levels else 1.0)
    if tone is not None and tone.midtones is not None:
        assert tone.levels is not None
        normalized = pixels.astype(np.float64)
        normalize_levels(normalized, tone.levels)
        pixels[:] = color_curve(normalized.astype(np.float32), tone.midtones, tone.color)
    elif tone is not None and not tone.color.is_neutral:
        np.clip(pixels, 0.0, 1.0, out=pixels)  # the curve has a pole above the unit range
        pixels[:] = color_curve(pixels, None, tone.color)
    pixels[~tile.valid] = 0.0
    encode_srgb(pixels)
    if bit_depth < 32:
        pixels *= np.float32(2**bit_depth - 1)
        np.rint(pixels, out=pixels)
