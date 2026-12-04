import numpy as np

from astromosaic.core.masks import FOREGROUND, SKY, UNCLASSIFIED, SourceMask, shift_boundary
from astromosaic.pipeline.mask_preview import GROUND_TINT, HATCH, SKY_TINT, mask_preview


def _rgb(color: str) -> np.ndarray:
    return np.array([int(color[i : i + 2], 16) for i in (1, 3, 5)])


def _closer_to(pixel: np.ndarray, color: str, other: str) -> bool:
    return bool(np.abs(pixel - _rgb(color)).sum() < np.abs(pixel - _rgb(other)).sum())


def test_mask_preview_tints_sky_and_ground_and_hatches_unclassified() -> None:
    display = np.full((40, 60), 128, np.uint8)
    labels = np.zeros((40, 60), np.uint8)
    labels[:15] = SKY
    labels[25:] = FOREGROUND
    rgba = mask_preview(display, labels, (60, 40))
    assert rgba.shape == (40, 60, 4) and rgba.dtype == np.uint8
    assert np.all(rgba[..., 3] == 255)
    assert _closer_to(rgba[5, 5, :3].astype(int), SKY_TINT, GROUND_TINT)
    assert _closer_to(rgba[35, 5, :3].astype(int), GROUND_TINT, SKY_TINT)
    band = rgba[16:24, :, :3].reshape(-1, 3)
    assert np.any(np.all(band == _rgb(HATCH), axis=1))
    assert not np.any(np.all(rgba[:15, :, :3].reshape(-1, 3) == _rgb(HATCH), axis=1))


def test_mask_preview_letterboxes_and_resamples_the_labels() -> None:
    display = np.full((50, 50), 200, np.uint8)  # square image into a 96 x 64 cell
    labels = np.full((10, 10), SKY, np.uint8)  # a coarser mask grid than the display
    rgba = mask_preview(display, labels)
    assert rgba.shape == (64, 96, 4)
    assert np.all(rgba[:, :10, 3] == 0) and np.all(rgba[:, -10:, 3] == 0)
    assert np.all(rgba[:, 20:76, 3] == 255)


def test_mask_preview_without_a_mask_shows_the_image() -> None:
    display = np.full((64, 96), 90, np.uint8)
    rgba = mask_preview(display, None)
    assert np.all(rgba[..., :3] == 90) and np.all(rgba[..., 3] == 255)


def _column(mask: SourceMask) -> list[int]:
    return [int(value) for value in mask.grid()[:, 0]]


def test_shift_boundary_moves_the_edge_by_one_cell() -> None:
    labels = bytes([SKY, SKY, UNCLASSIFIED, FOREGROUND, FOREGROUND])
    mask = SourceMask((1, 5), labels)
    grown_sky = shift_boundary(mask, "sky")
    assert _column(grown_sky) == [SKY, SKY, SKY, FOREGROUND, FOREGROUND]
    assert _column(shift_boundary(mask, "ground")) == [SKY, SKY, FOREGROUND, FOREGROUND, FOREGROUND]
    assert _column(shift_boundary(grown_sky, "sky")) == [SKY, SKY, SKY, SKY, FOREGROUND]
    assert shift_boundary(grown_sky, "sky").source_size == (1, 5)
