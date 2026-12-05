"""Sky pixels for the R5a tonal samples, found on a reduced decode-cache level.

Overlap samples on trees, buildings or the ground do not follow the sky model: the
foreground stays fixed while the sky turns between exposures, and lit trees differ
from frame to frame. Without a saved sky mask, a panel's foreground is estimated
from two cues on the 8× level:

* structure that survives a 3 × 3 median: stars are single pixels at this level and
  vanish, while foliage, branches and horizon edges remain;
* no stars at all over a wide window, and dark pixels along its edge: dark ground
  and tree silhouettes.

Small or enclosed sky islands inside the foreground are dropped. A dilated mask selects the
samples; a feathered weight lets the renderers apply the sky offsets and gradients to the
sky only.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import binary_dilation, gaussian_filter, label, median_filter, uniform_filter

_STAR_MEDIAN = 3  # removes stars, single pixels at the 8× level; 5 leaves dark trees open
_STRUCTURE_MEDIAN = 7
_STRUCTURE_LIMIT = 1.2  # star-free structure, in sky noise; open sky is about 0.4
_CALM_LIMIT = 1.5  # first pass, in the noise of the whole level
_PEAK_SIGMA = 5.0
_STRUCTURE_WINDOW = 9
_EMPTY_WINDOW = 31  # pixels at the 8× level (about 250 source pixels)
_DILATION = 4  # margin of the sample mask
_FEATHER = 1.5  # reduced pixels; softens the edge of the render weight
_DARK_FRACTION = 0.6  # of the median sky level, next to star-free ground
_MIN_ISLAND = 0.02  # sky components smaller than this fraction of the level are dropped
_MAX_ENCLOSED = 0.1  # the same for components that do not reach the frame edge


def _spread(values: NDArray[np.float64]) -> float:
    return max(1.4826 * float(np.median(np.abs(values))), 1e-12)


def _stars(
    residual: NDArray[np.float64],
    structure: NDArray[np.float64],
    valid: NDArray[np.bool_],
    noise: float,
    floor: float = 0.0,
    glints: NDArray[np.bool_] | None = None,
) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
    """Structured pixels, and pixels without a star in a wide window around them."""
    structured = structure > max(_STRUCTURE_LIMIT * noise, floor)
    # Stars count only where it is calm; edges and foliage also leave single-pixel peaks.
    peaks = (residual > _PEAK_SIGMA * noise) & valid & ~structured
    if glints is not None:
        peaks &= ~glints
    # A window mean below half a peak is empty; it absorbs the filter's rounding.
    density = uniform_filter(peaks.astype(np.float64), _EMPTY_WINDOW, mode="nearest")
    return structured, density < 0.5 / _EMPTY_WINDOW**2


type _Measures = tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], float]


def _measures(pixels: NDArray[np.floating], valid: NDArray[np.bool_]) -> _Measures | None:
    """Smoothed level, star residual, structure and sky noise; None when too small."""
    luma = np.asarray(pixels, dtype=np.float64)
    if luma.ndim == 3:
        luma = luma.mean(axis=2)
    if luma.shape[0] < _EMPTY_WINDOW or luma.shape[1] < _EMPTY_WINDOW or not valid.any():
        return None
    luma = np.where(valid, luma, np.median(luma[valid]))
    smooth = median_filter(luma, size=_STAR_MEDIAN, mode="nearest")
    residual = luma - smooth
    structure = uniform_filter(
        np.abs(smooth - median_filter(smooth, size=_STRUCTURE_MEDIAN, mode="nearest")),
        _STRUCTURE_WINDOW,
        mode="nearest",
    )
    # The noise of the whole level includes the foreground. Measure it again on the calm
    # part, and once more on its starry part: dark ground is calm but quieter than sky.
    noise = _spread(residual[valid])
    calm = valid & (structure < _CALM_LIMIT * noise)
    if calm.any():
        noise = _spread(residual[calm])
        _, starless = _stars(residual, structure, valid, noise)
        if np.any(calm & ~starless):
            noise = _spread(residual[calm & ~starless])
    return smooth, residual, structure, noise


def _contrast_floor(
    measures: _Measures, valid: NDArray[np.bool_], min_contrast: float
) -> float:
    """``min_contrast`` of the open sky's level, in the units of the structure."""
    if min_contrast <= 0:
        return 0.0
    smooth, residual, structure, noise = measures
    structured, empty = _stars(residual, structure, valid, noise)
    open_sky = valid & ~structured & ~empty
    return min_contrast * float(np.median(smooth[open_sky] if open_sky.any() else smooth[valid]))


def star_peaks(
    pixels: NDArray[np.floating], valid: NDArray[np.bool_], *, min_contrast: float = 0.0
) -> NDArray[np.bool_]:
    """Single-cell peaks that ``foreground_cells`` with the same ``min_contrast`` counts as stars."""
    measures = _measures(pixels, valid)
    if measures is None:
        return np.zeros(valid.shape, dtype=np.bool_)
    _, residual, structure, noise = measures
    floor = _contrast_floor(measures, valid, min_contrast)
    structured = structure > max(_STRUCTURE_LIMIT * noise, floor)
    return np.asarray((residual > _PEAK_SIGMA * noise) & valid & ~structured, dtype=np.bool_)


def foreground_cells(
    pixels: NDArray[np.floating],
    valid: NDArray[np.bool_],
    *,
    min_contrast: float = 0.0,
    glints: NDArray[np.bool_] | None = None,
) -> NDArray[np.bool_] | None:
    """Foreground cues before dilation; None when the level is too small to judge.

    The glint filter is a choice of the mask estimate; the tonal sky estimate calls this
    without ``glints`` and counts every peak as a star.

    ``min_contrast`` drops structure fainter than that share of the sky level: in a
    denoised frame the Milky Way's texture rises above the low noise, while tree edges
    and lit foliage stay well above a few percent of the sky. ``glints`` are peaks too
    wide to be stars (lit foliage); they do not count as stars.
    """
    measures = _measures(pixels, valid)
    if measures is None:
        return None
    smooth, residual, structure, noise = measures
    # Stars on faint texture count again, so a faint glow is not taken for empty ground.
    floor = _contrast_floor(measures, valid, min_contrast)
    structured, empty = _stars(residual, structure, valid, noise, floor, glints=glints)
    foreground = structured | empty | ~valid
    # A star-free window places the edge of dark ground only to within half its width;
    # there, dark pixels belong to the ground too. Elsewhere darkness alone would also
    # take the vignetted corners of a sky panel.
    if empty.any() and np.any(~foreground):
        level = float(np.median(smooth[~foreground]))
        border = binary_dilation(empty, iterations=_EMPTY_WINDOW // 2 + 1)
        foreground |= border & (smooth < _DARK_FRACTION * level)
    return np.asarray(foreground, dtype=np.bool_)


def _open_sky(foreground: NDArray[np.bool_], dilation: int) -> NDArray[np.bool_]:
    sky = ~binary_dilation(foreground, iterations=dilation) if dilation else ~foreground
    labels, count = label(sky)
    if count:
        sizes = np.bincount(labels.ravel(), minlength=count + 1)
        edge = np.zeros(count + 1, dtype=np.bool_)
        edge[np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1]))] = True
        # Gaps inside trees are enclosed by foreground; open sky reaches the frame edge.
        small = (sizes < _MIN_ISLAND * sky.size) | (~edge & (sizes < _MAX_ENCLOSED * sky.size))
        small[0] = False
        sky[small[labels]] = False
    return np.asarray(sky, dtype=np.bool_)


def sky_estimate(
    pixels: NDArray[np.floating], valid: NDArray[np.bool_]
) -> tuple[NDArray[np.bool_], NDArray[np.uint8]]:
    """Open sky of a reduced level: a strict mask for samples and a soft render weight.

    The mask keeps a margin around the foreground, so samples never touch it. The
    weight (0 to 255) follows the foreground edge closely and is feathered, so the sky
    terms fade out over a few reduced pixels instead of stepping at the edge.
    """
    valid = np.asarray(valid, dtype=np.bool_)
    foreground = foreground_cells(pixels, valid)
    if foreground is None:
        return valid.copy(), np.full(valid.shape, 255, dtype=np.uint8)
    mask = _open_sky(foreground, _DILATION) & valid
    soft = gaussian_filter(_open_sky(foreground, 1).astype(np.float32), _FEATHER)
    weight = np.clip(np.rint(255 * soft), 0, 255).astype(np.uint8)
    return mask, weight


def sky_pixels(pixels: NDArray[np.floating], valid: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """True where a reduced level shows open sky with a margin; shape of ``valid``."""
    return sky_estimate(pixels, valid)[0]
