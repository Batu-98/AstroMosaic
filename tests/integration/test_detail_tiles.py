"""The CPU view's native tiles: which are asked for, kept and stretched."""

from collections.abc import Iterator

import numpy as np
import pytest

from astromosaic.core import Region
from astromosaic.display import DisplayFrame, TonedPicture, stretch_rgba
from astromosaic.photometry.photo import PhotoColor

pytest.importorskip("PySide6")

from astromosaic.ui.detail_tiles import TILE, DetailTiles

SIZE = (4000, 3000)


def _frame(window: Region, *, photo: bool = False) -> DisplayFrame:
    """Red follows the output column and green the row, so a misplaced tile shows."""
    y, x = np.mgrid[window.y : window.y + window.height, window.x : window.x + window.width]
    rgba = np.empty((window.height, window.width, 4), dtype=np.float32)
    rgba[..., 0], rgba[..., 1] = x / SIZE[0], y / SIZE[1]
    rgba[..., 2], rgba[..., 3] = 0.25, 1.0
    return DisplayFrame(
        SIZE, rgba, True, photo_levels=(0.0, 1.0) if photo else None,
        preserved_rgba=rgba * np.float32(0.5) if photo else None, tone_levels=(0.0, 1.0),
    )


def _fill(tiles: DetailTiles, visible: Region) -> Iterator[Region]:
    while (window := tiles.next_window(visible, SIZE)) is not None:
        tiles.add(window, _frame(window))
        yield window


def test_the_whole_view_is_filled_from_the_centre_without_repeats() -> None:
    tiles = DetailTiles()
    visible = Region(700, 300, 2153, 1126)
    windows = list(_fill(tiles, visible))
    assert windows[0].contains(Region(1776, 863, 1, 1))
    covered = np.zeros(SIZE[::-1], dtype=np.uint8)
    for window in windows:
        assert window.width * window.height <= 1024**2
        covered[window.slices] += 1
    assert (covered[visible.slices] == 1).all() and covered.max() == 1


def test_a_pan_asks_only_for_the_tiles_it_uncovers() -> None:
    tiles = DetailTiles()
    list(_fill(tiles, Region(512, 512, 1000, 500)))
    before = set(tiles.regions)
    assert tiles.next_window(Region(520, 516, 1000, 500), SIZE) is None
    for window in _fill(tiles, Region(1024, 512, 1000, 500)):
        assert not any(window.contains(region) for region in before)
    assert before < set(tiles.regions)


def test_tiles_end_at_the_edge_of_the_picture() -> None:
    tiles = DetailTiles()
    windows = list(_fill(tiles, Region(3800, 2900, 200, 100)))
    assert len(windows) == 1
    assert (windows[0].x + windows[0].width, windows[0].y + windows[0].height) == SIZE


def test_the_oldest_tiles_go_first_and_the_view_never_asks_for_more_than_fit() -> None:
    tiles = DetailTiles(limit=6)
    list(_fill(tiles, Region(0, 0, 2 * TILE, TILE)))
    list(_fill(tiles, Region(2 * TILE, 0, 2 * TILE, TILE)))
    assert tiles.next_window(Region(0, 0, 2 * TILE, TILE), SIZE) is None  # used again
    list(_fill(tiles, Region(0, TILE, 2 * TILE, 2 * TILE)))
    kept = set(tiles.regions)
    assert len(kept) == 6 and Region(0, 0, TILE, TILE) in kept
    assert Region(2 * TILE, 0, TILE, TILE) not in kept
    assert len(list(_fill(tiles, Region(0, 0, *SIZE)))) <= 6  # ends


@pytest.mark.parametrize("photo", (False, True))
@pytest.mark.parametrize("preserve", (False, True))
@pytest.mark.parametrize("midtones", (0.05, 0.25, 0.9))
def test_a_stored_picture_stretches_like_the_frame(
    photo: bool, preserve: bool, midtones: float
) -> None:
    window = Region(0, 0, 300, 200)
    frame = _frame(window, photo=photo)
    frame.rgba[:40] *= np.float32(0.01)  # dark values, where a stretch is steepest
    frame.rgba[50:60] = 0.0
    common = np.zeros((200, 300), dtype=bool)
    common[70:90] = True
    frame = DisplayFrame(
        SIZE, frame.rgba, True, common_coverage=common, photo_levels=frame.photo_levels,
        preserved_rgba=frame.preserved_rgba,
    )
    for highlight in (False, True):
        expected = stretch_rgba(
            frame, midtones, preserve_tone=preserve, highlight_common=highlight
        )
        got = TonedPicture(frame).rgba(midtones, preserve_tone=preserve, highlight_common=highlight)
        assert got.dtype == np.uint8
        np.testing.assert_allclose(got.astype(int), expected.astype(int), atol=1)


def test_images_follow_the_stretch_and_lie_on_their_regions() -> None:
    tiles = DetailTiles()
    visible = Region(600, 600, 900, 300)
    list(_fill(tiles, visible))
    linear = dict(tiles.images(visible, 0.5, preserve_tone=False, highlight_common=False))
    dark = dict(tiles.images(visible, 0.9, preserve_tone=False, highlight_common=False))
    assert linear.keys() == dark.keys()
    for region, image in linear.items():
        assert (image.width(), image.height()) == (region.width, region.height)
        assert abs(image.pixelColor(0, 0).red() - 255 * region.x / SIZE[0]) <= 1
        assert abs(image.pixelColor(0, 0).green() - 255 * region.y / SIZE[1]) <= 1
        assert dark[region].pixelColor(0, 0).red() < image.pixelColor(0, 0).red()
    assert not tiles.images(Region(3000, 2000, 100, 100), 0.5, False, False)


def test_native_tiles_show_the_photo_color() -> None:
    tiles, window, color = DetailTiles(), Region(0, 0, TILE, TILE), PhotoColor(50, -30)
    frame = _frame(window, photo=True)
    tiles.add(window, frame)
    ((_, plain),) = tiles.images(window, 0.3, False, False)
    ((_, shown),) = tiles.images(window, 0.3, False, False, color)
    point = plain.pixelColor(400, 300), shown.pixelColor(400, 300)
    expected = stretch_rgba(frame, 0.3, color=color)[300, 400]
    found = (point[1].red(), point[1].green(), point[1].blue())
    assert np.abs(np.array(found) - expected[:3].astype(int)).max() <= 1
    assert point[0] != point[1]
