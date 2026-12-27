"""Native tiles of the CPU view, kept in memory and stretched when they are shown."""

from __future__ import annotations

import os
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

from PySide6.QtGui import QImage

from astromosaic.core import Region
from astromosaic.display import DisplayFrame, TonedPicture
from astromosaic.photometry.halpha_settings import HalphaSettings
from astromosaic.photometry.photo import NEUTRAL_COLOR, PhotoColor

TILE = 512  # output pixels on a side; 2 x 2 tiles fill one request
# Tiles in memory: at most about 340 MiB with a photo's two tones, 540 MiB with H-alpha.
_LIMIT = 64
_WORKERS = min(4, os.cpu_count() or 1)

type _Halpha = tuple[HalphaSettings, bool]  # the blend, and whether its light is shown alone
type _Tone = tuple[float, bool, bool, PhotoColor, _Halpha | None]


@dataclass(slots=True, eq=False)
class _Tile:
    picture: TonedPicture
    tone: _Tone | None = None
    image: QImage | None = None

    def show(self, tone: _Tone) -> QImage:
        if self.image is None or self.tone != tone:
            midtones, preserve, highlight, color, halpha = tone
            if halpha != (self.tone[4] if self.tone is not None else None):
                settings, only = halpha or (HalphaSettings(0), False)
                self.picture.set_halpha(settings, only=only)
            pixels = self.picture.rgba(
                midtones, preserve_tone=preserve, highlight_common=highlight, color=color
            )
            height, width = pixels.shape[:2]
            self.image = QImage(
                pixels.data, width, height, width * 4, QImage.Format.Format_RGBA8888
            ).copy()
            self.tone = tone
        return self.image


class DetailTiles:
    """Tiles of the output grid at native scale, without tone, oldest use first."""

    def __init__(self, limit: int = _LIMIT) -> None:
        self._limit = limit
        self._tiles: OrderedDict[Region, _Tile] = OrderedDict()
        self._pool: ThreadPoolExecutor | None = None

    @property
    def regions(self) -> tuple[Region, ...]:
        return tuple(self._tiles)

    def clear(self) -> None:
        self._tiles.clear()

    def _wanted(self, visible: Region, size: tuple[int, int]) -> list[Region]:
        """The tiles under ``visible``, nearest to its centre first, as many as fit."""
        center_x, center_y = visible.x + visible.width / 2, visible.y + visible.height / 2
        tiles = _tiles_of(visible, size)
        tiles.sort(
            key=lambda tile: (tile.x + tile.width / 2 - center_x) ** 2
            + (tile.y + tile.height / 2 - center_y) ** 2
        )
        return tiles[: self._limit]

    def _missing(self, visible: Region, size: tuple[int, int]) -> list[Region]:
        wanted = self._wanted(visible, size)
        for tile in wanted:
            if tile in self._tiles:
                self._tiles.move_to_end(tile)
        return [tile for tile in wanted if tile not in self._tiles]

    def next_window(self, visible: Region, size: tuple[int, int]) -> Region | None:
        """The next tiles to render: up to 2 x 2 missing ones around the most central."""
        missing = self._missing(visible, size)
        if not missing:
            return None
        cells = {(tile.x // TILE, tile.y // TILE): tile for tile in missing}
        column, row = missing[0].x // TILE, missing[0].y // TILE
        blocks = [
            [(x + i, y + j) for j in range(rows) for i in range(columns)]
            for columns, rows in ((2, 2), (2, 1), (1, 2), (1, 1))
            for y in range(row - rows + 1, row + 1)
            for x in range(column - columns + 1, column + 1)
        ]
        block = next(block for block in blocks if all(cell in cells for cell in block))
        first, last = cells[block[0]], cells[block[-1]]
        return Region(
            first.x, first.y, last.x + last.width - first.x, last.y + last.height - first.y
        )

    def wants(self, window: Region, visible: Region, size: tuple[int, int]) -> bool:
        """Whether ``window`` holds a tile that the view still lacks."""
        return any(window.contains(tile) for tile in self._missing(visible, size))

    def add(self, window: Region, frame: DisplayFrame) -> None:
        """Keep the tiles of a rendered window; its picture is ``frame``."""
        right, bottom = window.x + window.width, window.y + window.height
        for tile in _tiles_of(window, (right, bottom)):
            x, y = max(tile.x, window.x), max(tile.y, window.y)
            part = Region(x, y, tile.x + tile.width - x, tile.y + tile.height - y)
            inner = Region(x - window.x, y - window.y, part.width, part.height).slices
            common, preserved = frame.common_coverage, frame.preserved_rgba
            self._tiles[part] = _Tile(TonedPicture(replace(
                frame,
                rgba=frame.rgba[inner],
                common_coverage=common[inner] if common is not None else None,
                preserved_rgba=preserved[inner] if preserved is not None else None,
                halpha=frame.halpha[inner] if frame.halpha is not None else None,
            )))
            self._tiles.move_to_end(part)
        while len(self._tiles) > self._limit:
            self._tiles.popitem(last=False)

    def shows(self, visible: Region) -> bool:
        return any(_overlap(tile, visible) for tile in self._tiles)

    def images(
        self, visible: Region, midtones: float, preserve_tone: bool, highlight_common: bool,
        color: PhotoColor = NEUTRAL_COLOR, halpha: _Halpha | None = None,
    ) -> list[tuple[Region, QImage]]:
        """The visible tiles with their tone; only a changed tone stretches them again."""
        tone = midtones, preserve_tone, highlight_common, color, halpha
        shown = [(region, tile) for region, tile in self._tiles.items() if _overlap(region, visible)]
        stale = [tile for _, tile in shown if tile.image is None or tile.tone != tone]
        if len(stale) > 1:
            if self._pool is None:
                self._pool = ThreadPoolExecutor(_WORKERS, thread_name_prefix="detail-tone")
            list(self._pool.map(lambda tile: tile.show(tone), stale))
        return [(region, tile.show(tone)) for region, tile in shown]


def _overlap(first: Region, second: Region) -> bool:
    return (
        first.x < second.x + second.width
        and second.x < first.x + first.width
        and first.y < second.y + second.height
        and second.y < first.y + first.height
    )


def _tiles_of(area: Region, size: tuple[int, int]) -> list[Region]:
    """The tiles of the fixed grid that ``area`` touches, cut at ``size``."""
    return [
        Region(x, y, min(TILE, size[0] - x), min(TILE, size[1] - y))
        for y in range(area.y // TILE * TILE, area.y + area.height, TILE)
        for x in range(area.x // TILE * TILE, area.x + area.width, TILE)
    ]
