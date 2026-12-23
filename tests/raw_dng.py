"""Write small synthetic Bayer DNG files, so the RAW tests need no camera files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import tifffile
from numpy.typing import NDArray

_BYTE, _ASCII, _SHORT, _LONG, _RATIONAL = 1, 2, 3, 4, 5
_CFA = 32803  # photometric interpretation of a color filter array


def write_dng(
    path: Path,
    mosaic: NDArray[np.uint16],
    *,
    model: str = "NIKON D5300",
    make: str = "NIKON CORPORATION",
    black: tuple[int, int, int, int] = (600, 600, 600, 600),
    white: int = 16383,
    orientation: int = 1,
    as_shot: tuple[float, float, float] = (2.0, 1.0, 1.43),
) -> None:
    """Write ``mosaic`` (rows of an RGGB sensor) as an uncompressed DNG.

    LibRaw takes the color matrix and the daylight white balance from the camera name, so
    the default D5300 name gives a usable file and an unknown name gives a zero matrix.
    ``black`` is the level of each cell of the 2 x 2 pattern in row order: R, G, G, B.
    """
    if mosaic.dtype != np.uint16 or mosaic.ndim != 2:
        raise ValueError("Expected a two-dimensional UInt16 mosaic.")
    neutral = [number for value in as_shot for number in (round(10_000 / value), 10_000)]
    tags: list[tuple[int, int, int, Any, bool]] = [
        (271, _ASCII, 0, make, True),
        (272, _ASCII, 0, model, True),
        (274, _SHORT, 1, orientation, True),
        (33421, _SHORT, 2, (2, 2), True),  # CFARepeatPatternDim
        (33422, _BYTE, 4, bytes([0, 1, 1, 2]), True),  # CFAPattern: R G / G B
        (33434, _RATIONAL, 1, (10, 1), True),  # ExposureTime [s]
        (33437, _RATIONAL, 1, (4, 1), True),  # FNumber
        (37386, _RATIONAL, 1, (24, 1), True),  # FocalLength [mm]
        (50706, _BYTE, 4, bytes([1, 4, 0, 0]), True),  # DNGVersion
        (50708, _ASCII, 0, model, True),  # UniqueCameraModel
        (50713, _SHORT, 2, (2, 2), True),  # BlackLevelRepeatDim
        (50714, _RATIONAL, 4, tuple(n for level in black for n in (level, 1)), True),
        (50717, _LONG, 1, white, True),  # WhiteLevel
        (50728, _RATIONAL, 3, tuple(neutral), True),  # AsShotNeutral
        (50778, _SHORT, 1, 21, True),  # CalibrationIlluminant1: D65
    ]
    tifffile.imwrite(path, mosaic, photometric=_CFA, metadata=None, extratags=tags)
