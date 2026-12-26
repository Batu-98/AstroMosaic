"""Draw the tiles of a photo export with the viewer's OpenGL compositor.

It runs in its own thread, so the export encodes and writes tiles beside it. It raises on
anything it cannot draw from native pixels; ``pipeline.scene_render`` then uses the CPU.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace
from queue import Empty, Full, Queue
from threading import Event, Thread

import numpy as np
from PySide6.QtGui import QOffscreenSurface

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.pipeline.composition import LayerView
from astromosaic.pipeline.gpu_scene import GpuDetail, GpuScene, build_detail
from astromosaic.pipeline.native_pixels import NativePixels
from astromosaic.ui.gpu_mosaic import (
    DEFAULT_VRAM_SHARE,
    GpuMosaicCompositor,
    GpuMosaicUnavailable,
    NativePage,
    PreparedPage,
    offscreen_compositor,
    offscreen_surface,
    prepare_page,
)

_TEXTURE_LIMIT = 4 * 1024**3  # the viewer keeps its own textures beside these
_READERS = max(1, min(8, os.cpu_count() or 1))
_AHEAD = 2  # tiles whose pages are read while one is drawn
_DRAWN = 2  # finished tiles that may wait for the writer
_WAIT = 0.1  # seconds between looks at a cancellation


class OpenGLExportRenderer:
    """A `SceneRenderer`. Create and close it on the GUI thread; draw on any thread."""

    name = "OpenGL"

    def __init__(self, vram_share: float = DEFAULT_VRAM_SHARE) -> None:
        self._vram_share = vram_share
        self._surface: QOffscreenSurface | None = offscreen_surface()

    def close(self) -> None:
        surface, self._surface = self._surface, None
        if surface is not None:
            surface.destroy()

    def tiles(
        self, scene: GpuScene, regions: Sequence[Region], view: LayerView, context: JobContext,
        memory_bytes: int,
    ) -> Iterator[Tile]:
        surface = self._surface
        if surface is None:
            raise GpuMosaicUnavailable("The GPU export renderer is closed.")
        drawn: Queue[Tile | BaseException] = Queue(_DRAWN)
        stop = Event()

        def put(item: Tile | BaseException) -> None:
            while not stop.is_set():
                try:
                    return drawn.put(item, timeout=_WAIT)
                except Full:
                    continue

        def draw() -> None:
            try:
                with offscreen_compositor(surface) as compositor:
                    budget = compositor.budget_for(self._vram_share)
                    compositor.texture_budget = min(budget, _TEXTURE_LIMIT)
                    _draw(compositor, scene, regions, view, memory_bytes, stop, put)
            except BaseException as error:  # handed to the export's thread
                put(error)

        thread = Thread(target=draw, name="gpu-export", daemon=True)
        thread.start()
        try:
            for _ in regions:
                while True:
                    context.check_cancelled()
                    try:
                        item = drawn.get(timeout=_WAIT)
                        break
                    except Empty:
                        if not thread.is_alive() and drawn.empty():
                            raise GpuMosaicUnavailable("The GPU export thread ended.") from None
                if isinstance(item, BaseException):
                    raise item
                yield item
        finally:
            stop.set()
            thread.join()


def _draw(
    compositor: GpuMosaicCompositor, scene: GpuScene, regions: Sequence[Region],
    view: LayerView, memory_bytes: int, stop: Event, put: Callable[[Tile], None],
) -> None:
    # Without the reduced levels every panel is drawn from native pixels, as the CPU does.
    compositor.set_panels([replace(panel, finer=()) for panel in scene.panels])
    exact = any(panel.grid.overrides.size for panel in scene.panels)
    width, height = scene.output_size
    scale_x, scale_y = scene.raster_scale
    step = (1 / scale_x, 1 / scale_y)
    halo = int(4 * scene.alpha_sigma + 0.5) + 1  # the blend edge reads the rows around a tile
    pages: dict[NativePage, Future[PreparedPage]] = {}
    details: dict[int, Future[GpuDetail]] = {}
    held = 0

    def frame(region: Region) -> tuple[Region, tuple[int, int], tuple[float, float]]:
        grown = region.with_halo(width, height, halo)
        origin = ((grown.x + 0.5) / scale_x - 0.5, (grown.y + 0.5) / scale_y - 0.5)
        return grown, (grown.width, grown.height), origin

    def read(level: NativePixels, owned: tuple[int, int, int, int]) -> PreparedPage:
        nonlocal held
        future = pages.pop(NativePage(level, owned), None)
        if future is None:
            return prepare_page(level, owned)
        page = future.result()
        held -= page.nbytes
        return page

    with ThreadPoolExecutor(_READERS, thread_name_prefix="gpu-export-pages") as readers:
        try:
            for number, region in enumerate(regions):
                for near in range(number, min(number + 1 + _AHEAD, len(regions))):
                    grown, size, origin = frame(regions[near])
                    if exact and near not in details:
                        details[near] = readers.submit(build_detail, scene, grown, 1)
                    for page in compositor.missing_native_pages(size, origin, step):
                        if page not in pages and (near == number or held < memory_bytes):
                            pages[page] = readers.submit(prepare_page, page.level, page.owned)
                            held += page.nbytes
                if stop.is_set():
                    return
                grown, size, origin = frame(region)
                if exact:
                    detail = details.pop(number).result()
                    used = any(grid is not None for grid in detail.grids)
                    compositor.set_detail(detail if used else None)
                compositor.load_native_pages(size, origin, step, read)
                picture = compositor.render(
                    size, origin, step, view=view, alpha_sigma=scene.alpha_sigma
                )
                if compositor.context_is_lost():
                    raise GpuMosaicUnavailable("The graphics driver was reset.")
                if not compositor.complete or any(f != 1 for f in compositor.drawn_factors):
                    raise GpuMosaicUnavailable("A panel has no native pixels in video memory.")
                inner = Region(
                    region.x - grown.x, region.y - grown.y, region.width, region.height
                ).slices
                put(Tile(
                    region, np.array(picture[inner][..., :3]), picture[inner][..., 3] > 0
                ))
        finally:
            for page_read in pages.values():
                page_read.cancel()
            for grids in details.values():
                grids.cancel()
