"""Feather blending weights (R5b): a panel's weight fades toward its frame edge.

With a constant weight per panel, the blend changes abruptly where one panel's
coverage ends, so any remaining brightness difference shows as a line along the frame
edge. A feather lets each panel fade out over ``feather`` source pixels instead, as
distance-weighted blending does in PTGui and Mosaic Master. The GPU viewer evaluates the
same function (`ui/gpu_mosaic.py`).
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

FEATHER_FRACTION = 0.15  # of the shorter frame side, for nightscape panels
# A small floor keeps the frame edge covered where no other panel reaches.
FEATHER_FLOOR = 1e-3


def feather_width(width: int, height: int) -> float:
    """The default feather of a frame, in source pixels."""
    return FEATHER_FRACTION * min(width, height)


def feather_weight(
    x: NDArray[np.float64], y: NDArray[np.float64], width: int, height: int, feather: float
) -> NDArray[np.float64]:
    """Weight in (0, 1] from the distance of source pixels to the frame edge.

    The edge lies half a pixel outside the first and last pixel centers; the weight rises
    as a smoothstep over ``feather`` pixels from there. ``feather <= 0`` gives ones.
    """
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    if feather <= 0:
        return np.ones(np.broadcast(x, y).shape)
    distance = np.minimum(
        np.minimum(x + 0.5, width - 0.5 - x), np.minimum(y + 0.5, height - 0.5 - y)
    )
    t = np.clip(distance / feather, 0.0, 1.0)
    return np.maximum(t * t * (3 - 2 * t), FEATHER_FLOOR)
