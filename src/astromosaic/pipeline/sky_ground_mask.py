"""One automatic sky mask per panel: find the sky, and the rest is ground.

The structure estimate (``tonal_sky``) marks star-free structure and dark ground, trees
included; texture fainter than a few percent of the sky level is left to the sky. Ground is the part of it that reaches the bottom of the frame or the lower
part of its sides, grown into the dark cells it touches (the starless-looking inside of
a dark tree); structure floating in the sky, such as the Milky Way, stays sky. Sky is
what remains and reaches the top of the frame; pockets of it enclosed by ground become
ground. The horizon detector (``masking``) is only a cross-check: a mask that disagrees
with it too much is flagged for the user's review.
"""

from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import binary_dilation, label

from astromosaic.core import Tile
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, SKY, ForegroundSuggestion, SourceMask
from astromosaic.pipeline.masking import horizon_labels
from astromosaic.pipeline.tonal_sky import foreground_cells, star_peaks

# Tuned on pano16, pano16-denoise and panaroma1 (2026-12-05).
REVIEW_DISAGREEMENT = 0.10  # share of the horizon's confident cells labeled the other way
MIN_GROUND = 0.002  # smaller ground is noise at the frame edge, not foreground
_DARK_FRACTION = 0.6  # of the median sky level
_MARGIN = 1  # cells; the structure cues stop just short of a crown's rim
_MIN_CONTRAST = 0.07  # of the sky level; Milky Way texture measured 0.04-0.06, trees above


@dataclass(frozen=True, slots=True)
class MaskEstimate:
    suggestion: ForegroundSuggestion
    mask: SourceMask | None  # None when the frame shows only sky, or nothing was found
    state: Literal["auto", "review"]
    disagreement: float  # share of the horizon's confident cells labeled the other way
    glints_unchecked: bool = False  # too few measurable peaks to look for glints


def _touching(mask: NDArray[np.bool_], seeds: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """The connected parts of ``mask`` that contain a seed cell."""
    labels, count = label(mask)
    keep = np.zeros(count + 1, dtype=np.bool_)
    keep[np.unique(labels[seeds & mask])] = True
    keep[0] = False
    return np.asarray(keep[labels], dtype=np.bool_)


def _edge(shape: tuple[int, int], *, bottom: bool) -> NDArray[np.bool_]:
    """The bottom row and the lower third of the sides, or the top row and upper third."""
    height = shape[0]
    edge = np.zeros(shape, dtype=np.bool_)
    rows = slice(2 * height // 3, height) if bottom else slice(0, (height + 2) // 3)
    edge[-1 if bottom else 0] = True
    edge[rows, 0] = edge[rows, -1] = True
    return edge


def peak_cells(pixels: NDArray[np.floating], valid: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """The thumbnail peaks ``ground_cells`` counts as stars; candidates for glints."""
    return star_peaks(pixels, valid, min_contrast=_MIN_CONTRAST)


def ground_cells(
    pixels: NDArray[np.floating],
    valid: NDArray[np.bool_],
    glints: NDArray[np.bool_] | None = None,
) -> NDArray[np.bool_] | None:
    """Ground cells of a thumbnail; None when it is too small to judge.

    ``glints`` are thumbnail peaks too wide to be stars (``peak_shape.wide_peaks``).
    """
    cue = foreground_cells(pixels, valid, min_contrast=_MIN_CONTRAST, glints=glints)
    if cue is None:
        return None
    ground = _touching(cue, _edge(cue.shape, bottom=True))
    luma = np.asarray(pixels, dtype=np.float64)
    if luma.ndim == 3:
        luma = luma.mean(axis=2)
    # Unsmoothed, so a limb one or two cells wide stays joined to its tree.
    luma = np.where(valid, luma, np.median(luma[valid]))
    if ground.any() and not ground.all():
        dark = luma < _DARK_FRACTION * float(np.median(luma[~ground]))
        ground = _touching(ground | dark, ground)
    ground = binary_dilation(ground, iterations=_MARGIN)
    sky = _touching(~ground, _edge(cue.shape, bottom=False))
    return np.asarray(~sky, dtype=np.bool_)


def estimate_mask(
    thumb: Tile,
    source_size: tuple[int, int],
    context: JobContext,
    *,
    glints: NDArray[np.bool_] | None = None,
) -> MaskEstimate:
    context.check_cancelled()
    horizon_suggestion, horizon = horizon_labels(thumb)
    context.check_cancelled()
    ground = ground_cells(thumb.pixels, thumb.valid, glints)
    ground_fraction = float(np.mean(ground)) if ground is not None else 0.0
    if ground is None or ground_fraction < MIN_GROUND:
        if horizon_suggestion == "sky-only":
            return MaskEstimate("sky-only", None, "auto", 0.0)
        # The horizon sees ground the sky estimate does not: the user decides.
        return MaskEstimate("uncertain", None, "review", 1.0)
    if ground.all() and horizon_suggestion != "sky-only":
        # No starry sky anywhere (a starless or synthetic frame): the horizon is all there is.
        labels = np.where(horizon == SKY, SKY, FOREGROUND).astype(np.uint8)
        return MaskEstimate("mixed", SourceMask(source_size, labels.tobytes()), "review", 0.0)
    confident = horizon != 0
    # Where the horizon's sky label and the ground label coincide, the two methods disagree.
    mismatch = (horizon[confident] == SKY) == ground[confident]
    disagreement = float(np.mean(mismatch)) if confident.any() else 0.0
    labels = np.where(ground, FOREGROUND, SKY).astype(np.uint8)
    return MaskEstimate(
        "mixed",
        SourceMask(source_size, labels.tobytes()),
        "review" if disagreement > REVIEW_DISAGREEMENT else "auto",
        disagreement,
    )
