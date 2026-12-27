"""Color gains of a whole panorama from stars of known color.

The light of many stars is added up before any ratio is taken. A star covers one or two
pixels, which fall on random colors of the Bayer pattern, so the ratios of single stars
scatter by a stop and their average is biased.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

type FloatArray = NDArray[np.float64]
type Gains = tuple[float, float, float]

SUN_COLOR = 0.82  # Gaia BP-RP of a star like the Sun, which the gains make neutral
MIN_STARS = 100
MAX_ERROR_STOPS = 0.1
_REFERENCE_MAGNITUDE = 6.0
_MAX_LIGHT_FACTOR = 3.0  # off the median: a saturated, blended or wrong star
_RESAMPLES = 100


@dataclass(frozen=True, slots=True)
class StarColor:
    """The measured gains, or the reason why the picture keeps its color."""

    gains: Gains | None = None  # the smallest is 1, so clipped highlights stay white
    stars: int = 0
    red_stops: float = 0.0  # red over green of a Sun-like star before the gains
    blue_stops: float = 0.0
    red_error: float = 0.0  # one standard deviation, from resampled stars
    blue_error: float = 0.0
    reason: str | None = None

    def line(self) -> str:
        """The result as one line for a report."""
        if self.gains is None:
            return f"Auto color not applied: {self.reason}."
        red, green, blue = self.gains
        return (
            f"Auto color from {self.stars:,} stars: gains {red:.2f} / {green:.2f} / {blue:.2f} "
            f"(red {self.red_stops:+.2f} ± {self.red_error:.2f}, "
            f"blue {self.blue_stops:+.2f} ± {self.blue_error:.2f} stops against green)."
        )


def star_color(
    flux: FloatArray, magnitude: FloatArray, color: FloatArray, star: NDArray[np.int64]
) -> StarColor:
    """Gains from RGB star light, catalog magnitudes, BP-RP colors and star numbers.

    A star measured in several panels has several rows with one number and counts once.
    Rows are only dropped for their light against the catalog, never for one weak or bright
    channel, which would prefer stars of one color.
    """
    finite = np.isfinite(flux).all(axis=1) & np.isfinite(color)
    light = flux[finite] * 10 ** (0.4 * (magnitude[finite] - _REFERENCE_MAGNITUDE))[:, None]
    color, star = color[finite], star[finite]
    if np.unique(star).size < MIN_STARS:
        return _too_few(np.unique(star).size)
    middle = np.median(light, axis=0)
    if not (middle > 0).all():
        return StarColor(reason="The catalog stars are too faint in the panels")
    # In units of the channel medians, the cut does not depend on the color of the picture.
    total = (light / middle).mean(axis=1)
    typical = float(np.median(total))
    keep = (total > typical / _MAX_LIGHT_FACTOR) & (total < typical * _MAX_LIGHT_FACTOR)
    light, color, star = light[keep], color[keep], star[keep]
    numbers, row_star = np.unique(star, return_inverse=True)
    if numbers.size < MIN_STARS:
        return _too_few(numbers.size)

    # One line per star: the sums of its light and color and its number of rows.
    rows = np.column_stack((light, color, np.ones(color.size)))
    stars = np.zeros((numbers.size, rows.shape[1]))
    np.add.at(stars, row_star, rows)
    blue_half = stars[:, 3] / stars[:, 4] <= np.median(color)
    if blue_half.all():
        return StarColor(reason="The catalog stars all have the same color")
    halves = np.where(blue_half[:, None, None], [[1.0], [0.0]], [[0.0], [1.0]]) * stars[:, None, :]

    ratios = _sun_ratios(halves.sum(axis=0)[None])[0]
    random = np.random.default_rng(0)
    counts = random.multinomial(
        numbers.size, np.full(numbers.size, 1 / numbers.size), size=_RESAMPLES
    )
    repeats = _sun_ratios(np.tensordot(counts.astype(np.float64), halves, axes=1))
    error = repeats.std(axis=0)
    if not (np.isfinite(ratios).all() and np.isfinite(error).all()):
        return StarColor(stars=numbers.size, reason="The star colors could not be measured")
    if (error > MAX_ERROR_STOPS).any():
        return StarColor(stars=numbers.size, reason="The star colors scatter too much")
    gains = np.array([2.0 ** -ratios[0], 1.0, 2.0 ** -ratios[1]])
    red, green, blue = (float(gain) for gain in gains / gains.min())
    return StarColor(
        (red, green, blue),
        int(numbers.size),
        float(ratios[0]),
        float(ratios[1]),
        float(error[0]),
        float(error[1]),
    )


def _too_few(count: int) -> StarColor:
    return StarColor(stars=count, reason=f"Only {count} catalog stars found, {MIN_STARS} needed")


def _sun_ratios(halves: FloatArray) -> FloatArray:
    """Red and blue over green in stops at the Sun's color, from sums per color half.

    ``halves`` is (n, 2, 5): RGB light, color and count of the bluer and the redder half.
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        ratios = np.log2(halves[..., (0, 2)] / halves[..., 1:2])
        colors = halves[..., 3] / halves[..., 4]
        slope = (ratios[:, 1] - ratios[:, 0]) / (colors[:, 1] - colors[:, 0])[:, None]
        result: FloatArray = ratios[:, 0] + slope * (SUN_COLOR - colors[:, 0])[:, None]
    return result
