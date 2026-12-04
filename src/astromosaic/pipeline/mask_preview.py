"""Small RGBA previews of a panel image with its sky mask, independent of Qt."""

import numpy as np
from numpy.typing import NDArray

from astromosaic.core.masks import FOREGROUND, SKY, UNCLASSIFIED

SKY_TINT = "#3D7DD8"
GROUND_TINT = "#4E9F5A"
HATCH = "#D0453A"
PREVIEW_SIZE = (96, 64)
_TINT_WEIGHT = 0.35
_HATCH_STEP = 4


def _rgb(color: str) -> NDArray[np.float32]:
    return np.array([int(color[i : i + 2], 16) for i in (1, 3, 5)], np.float32)


def _resample(image: NDArray[np.uint8], width: int, height: int) -> NDArray[np.uint8]:
    rows = (np.arange(height) * image.shape[0]) // height
    columns = (np.arange(width) * image.shape[1]) // width
    return np.asarray(image[rows[:, None], columns], np.uint8)


def mask_preview(
    display: NDArray[np.uint8],
    labels: NDArray[np.uint8] | None,
    size: tuple[int, int] = PREVIEW_SIZE,
) -> NDArray[np.uint8]:
    """Letter-box a grayscale display into ``size`` and tint sky, ground and unclassified cells."""
    if display.ndim != 2 or not display.size:
        raise ValueError("Expected a non-empty grayscale display image.")
    width, height = size
    source_height, source_width = display.shape
    scale = min(width / source_width, height / source_height)
    fit_width = max(1, min(width, round(source_width * scale)))
    fit_height = max(1, min(height, round(source_height * scale)))
    gray = _resample(display, fit_width, fit_height).astype(np.float32)
    rgb = np.repeat(gray[..., None], 3, axis=2)
    if labels is not None:
        cells = _resample(labels, fit_width, fit_height)
        for label, color in ((SKY, SKY_TINT), (FOREGROUND, GROUND_TINT)):
            selected = cells == label
            rgb[selected] = rgb[selected] * (1 - _TINT_WEIGHT) + _rgb(color) * _TINT_WEIGHT
        rows, columns = np.indices(cells.shape)
        hatch = (cells == UNCLASSIFIED) & ((rows + columns) % _HATCH_STEP == 0)
        rgb[hatch] = _rgb(HATCH)
    preview = np.zeros((height, width, 4), np.uint8)
    top, left = (height - fit_height) // 2, (width - fit_width) // 2
    preview[top : top + fit_height, left : left + fit_width, :3] = np.rint(rgb).astype(np.uint8)
    preview[top : top + fit_height, left : left + fit_width, 3] = 255
    return preview
