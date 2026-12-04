"""One automatic sky mask from the horizon and structure estimates, with a review flag.

The horizon detector (``masking``) finds one sky/ground boundary per column; the R5a
structure estimate (``tonal_sky``) finds star-free structure and dark ground, trees
included. A cell is labeled only where both agree; elsewhere it stays unclassified, and
a mask whose estimates disagree too much, or whose boundary misses many columns, is
flagged for the user's review.
"""

from dataclasses import dataclass
from typing import Literal

import numpy as np
from scipy.ndimage import binary_dilation

from astromosaic.core import Tile
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, SKY, ForegroundSuggestion, SourceMask
from astromosaic.pipeline.masking import horizon_labels
from astromosaic.pipeline.tonal_sky import foreground_cells

# Starting values; tuned on the real regression sets.
REVIEW_DISAGREEMENT = 0.05
REVIEW_OPEN_COLUMNS = 0.10
_STRUCTURE_MARGIN = 1  # cells


@dataclass(frozen=True, slots=True)
class MaskEstimate:
    suggestion: ForegroundSuggestion
    mask: SourceMask | None  # None when the frame shows only sky
    state: Literal["auto", "review"]
    disagreement: float  # share of classified cells the two estimates label oppositely
    open_columns: float  # share of columns without both a sky and a foreground cell


def estimate_mask(
    thumb: Tile, source_size: tuple[int, int], context: JobContext
) -> MaskEstimate:
    context.check_cancelled()
    suggestion, horizon = horizon_labels(thumb)
    if suggestion == "sky-only":
        return MaskEstimate(suggestion, None, "auto", 0.0, 0.0)
    context.check_cancelled()
    structure = foreground_cells(thumb.pixels, thumb.valid)
    if structure is not None:
        # The structure cues stop just short of a crown's rim; one cell keeps it out of the sky.
        structure = binary_dilation(structure, iterations=_STRUCTURE_MARGIN)
    labels = horizon.copy()
    disagreement = 0.0
    if structure is not None:
        sky_by_horizon, ground_by_horizon = horizon == SKY, horizon == FOREGROUND
        crossed = (sky_by_horizon & structure) | (ground_by_horizon & ~structure)
        labels[crossed] = 0
        # Foreground structure the horizon left unlabeled (a tree above the ridge) is kept
        # out of the sky as unclassified; it never becomes sky.
        classified = np.count_nonzero(sky_by_horizon | ground_by_horizon)
        disagreement = np.count_nonzero(crossed) / classified if classified else 1.0
    has_sky = np.any(labels == SKY, axis=0)
    has_ground = np.any(labels == FOREGROUND, axis=0)
    open_columns = float(np.mean(~(has_sky & has_ground)))
    review = (
        suggestion == "uncertain"
        or disagreement > REVIEW_DISAGREEMENT
        or open_columns > REVIEW_OPEN_COLUMNS
    )
    return MaskEstimate(
        suggestion,
        SourceMask(source_size, labels.tobytes()),
        "review" if review else "auto",
        float(disagreement),
        open_columns,
    )
