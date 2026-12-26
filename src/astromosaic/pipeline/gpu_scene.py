"""Panel data the desktop GPU mosaic viewer draws (R4a), without Qt or OpenGL."""

from dataclasses import dataclass, replace
from math import ceil, floor, log2
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.core import Region
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.geometry import PanelGeometry
from astromosaic.geometry.camera_sky import SkyGeometry
from astromosaic.geometry.footprint import PixelBounds
from astromosaic.geometry.node_grid import MISSING_LIMIT, PanelNodeGrid
from astromosaic.geometry.warp import WARP_NODE_SPACING
from astromosaic.io.decode_cache import load_levels
from astromosaic.photometry import PanelCorrection
from astromosaic.pipeline.native_pixels import NativePixels

# Upper bound for the level textures of one scene until page residency lands.
DEFAULT_SCENE_BYTES = 1024**3
# Detail grids use the CPU renderer's node lattice, so at unit step they are its nodes.
DETAIL_NODE_SPACING = WARP_NODE_SPACING
MAX_DETAIL_PIXELS = 32 * 1024**2  # detail raster pixels of one request
DETAIL_MARGIN = 0.25  # of the visible size on each side, so short pans stay covered


@dataclass(frozen=True, slots=True, eq=False)
class GpuLevel:
    """A finer pyramid level the viewer pages in for close views (memory-mapped)."""

    factor: int
    pixels: NDArray[np.float32]
    valid: NDArray[np.bool_]

    @property
    def size(self) -> tuple[int, int]:
        """Width and height in level pixels."""
        return self.valid.shape[1], self.valid.shape[0]

    @property
    def channels(self) -> int:
        return 3 if self.pixels.ndim == 3 else 1

    def read(self, region: Region) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
        return (
            np.asarray(self.pixels[region.slices], dtype=np.float32),
            np.asarray(self.valid[region.slices], dtype=np.bool_),
        )


@dataclass(frozen=True, slots=True, eq=False)
class PanelWarp:
    """What a background job needs to build further node grids of one panel."""

    geometry: SkyGeometry
    shift: tuple[float, float] = (0.0, 0.0)
    footprint: PixelBounds | None = None  # output pixels the panel can reach


ALPHA_SIGMA_PX = 1.5  # output pixels; the width of the join between sky and ground layers


@dataclass(frozen=True, slots=True, eq=False)
class GpuPanel:
    """One panel as the GPU compositor draws it.

    ``pixels`` and ``valid`` are one pyramid level (``factor`` source pixels per level
    pixel), always resident. ``grid`` maps raster indices of the scene to level-0 source
    pixels, about ``source_spacing`` source pixels apart. ``finer`` lists the levels below
    ``factor``, finest first, which the viewer pages in when one screen pixel covers less.
    """

    pixels: NDArray[np.float32]  # YX or YXC with three channels
    valid: NDArray[np.bool_]
    factor: int
    source_size: tuple[int, int]  # level-0 width, height
    grid: PanelNodeGrid
    weight: float = 1.0
    correction: PanelCorrection | None = None
    source_spacing: float = 0.0
    finer: tuple[GpuLevel, ...] = ()
    warp: PanelWarp | None = None
    feather: float = 0.0  # source pixels; see `pipeline.feather`
    layer: int = 0  # 0 sky, 1 ground (a Sky + Ground project's two layers)
    cache_key: str = ""  # the decode cache entry that holds the levels
    native: NativePixels | None = None  # level 0, read from the source file; None without it

    @property
    def levels(self) -> tuple[GpuLevel | NativePixels, ...]:
        """Every level below the resident one, finest first; native pixels when it has them."""
        return self.finer if self.native is None else (self.native, *self.finer)

    @property
    def nbytes(self) -> int:
        """Bytes held in memory; the finer levels stay in the decode cache files."""
        grid = self.grid
        return (
            self.pixels.nbytes
            + self.valid.size
            + grid.nodes.nbytes
            + grid.cells.nbytes
            + grid.overrides.nbytes
        )


@dataclass(frozen=True, slots=True, eq=False)
class GpuScene:
    """Every panel of one preview on a node-grid raster covering the output grid.

    Raster index ``r`` is output coordinate ``(r + 0.5) * output / raster - 0.5``.
    ``target`` is the output geometry when every panel carries its `PanelWarp`, so
    detail grids can be built for close views.
    """

    raster_size: tuple[int, int]
    output_size: tuple[int, int]
    panels: tuple[GpuPanel, ...]
    target: PanelGeometry | None = None
    alpha_sigma: float = ALPHA_SIGMA_PX  # output pixels; the ground layer's blend edge
    # The ground offset the ground panels were placed with, and the level frame it turns
    # in, so the viewer can draw a dragged offset relative to the scene (S4b).
    ground_offset: GroundOffset = GroundOffset()
    ground_level: NDArray[np.float64] | None = None
    scene_id: str = ""  # names a scene that the preview process sent

    @property
    def layers(self) -> tuple[int, ...]:
        """The layer id of each panel; a scene with a ground layer holds ids 0 and 1."""
        return tuple(panel.layer for panel in self.panels)

    @property
    def nbytes(self) -> int:
        return sum(panel.nbytes for panel in self.panels)

    @property
    def raster_scale(self) -> tuple[float, float]:
        """Output pixels per raster index."""
        return (
            self.output_size[0] / self.raster_size[0],
            self.output_size[1] / self.raster_size[1],
        )


def without_pixels(scene: GpuScene) -> GpuScene:
    """The scene without its levels: small enough to send, and enough for detail grids."""
    panels = tuple(
        replace(
            panel,
            pixels=np.empty((0, 0, *panel.pixels.shape[2:]), dtype=np.float32),
            valid=np.empty((0, 0), dtype=np.bool_),
            finer=(),
        )
        for panel in scene.panels
    )
    return replace(scene, panels=panels)


def open_scene(scene: GpuScene, root: Path) -> GpuScene:
    """A scene that was sent without pixels, with its levels from the decode cache ``root``.

    An entry that is gone or incomplete raises an ``OSError``.
    """
    panels = []
    for panel in scene.panels:
        try:
            levels = load_levels(root / panel.cache_key)
        except ValueError as error:
            raise OSError(f"A decode cache entry of the preview is gone: {error}") from error
        level = next((item for item in levels if item.factor == panel.factor), None)
        if level is None:
            raise OSError("A decode cache entry of the preview has no level of its scale.")
        panels.append(
            replace(
                panel,
                pixels=np.array(level.pixels, dtype=np.float32),
                valid=np.array(level.valid, dtype=np.bool_),
                finer=tuple(
                    GpuLevel(item.factor, item.pixels, item.valid)
                    for item in levels
                    if item.factor < panel.factor
                ),
            )
        )
    return replace(scene, panels=tuple(panels))


@dataclass(frozen=True, slots=True, eq=False)
class GpuDetail:
    """Node grids on a finer raster over one output window of a scene.

    Detail raster index ``q`` is output coordinate ``(q + 0.5) * step - 0.5``. ``window``
    is in detail raster indices. ``grids`` follows the scene's panels; None keeps a
    panel's overview grid, whose interpolated cells are accurate at any zoom.
    """

    scene: GpuScene
    step: int
    window: Region
    grids: tuple[PanelNodeGrid | None, ...]

    @property
    def raster_scale(self) -> tuple[float, float]:
        """Detail raster indices per scene raster index."""
        scale = self.scene.raster_scale
        return scale[0] / self.step, scale[1] / self.step

    @property
    def nbytes(self) -> int:
        return sum(
            grid.nodes.nbytes + grid.cells.nbytes + grid.overrides.nbytes
            for grid in self.grids
            if grid is not None
        )

    def covers(self, window: Region, step: int) -> bool:
        """True when this detail serves an output ``window`` at ``step``."""
        return step == self.step and self.window.contains(_detail_window(window, step))


def detail_request(
    scene: GpuScene, visible: Region, output_per_pixel: float
) -> tuple[Region, int] | None:
    """Output window and step of the detail grids a close view needs, or None.

    ``visible`` is the visible part of the output grid and ``output_per_pixel`` the output
    pixels per framebuffer pixel. Interpolated overview cells are accurate at any zoom,
    but an exact overview cell holds one source position per raster pixel, so it shows
    blocks once a raster pixel covers two or more framebuffer pixels. The detail raster
    then follows the framebuffer: a power-of-two step not coarser than one pixel.
    """
    if scene.target is None or any(panel.warp is None for panel in scene.panels):
        return None
    if output_per_pixel * 2 > min(scene.raster_scale):
        return None
    step = 2 ** floor(log2(max(1.0, output_per_pixel)))
    width, height = scene.output_size
    pad_x = ceil(visible.width * DETAIL_MARGIN)
    pad_y = ceil(visible.height * DETAIL_MARGIN)
    left, top = max(0, visible.x - pad_x), max(0, visible.y - pad_y)
    right = min(width, visible.x + visible.width + pad_x)
    bottom = min(height, visible.y + visible.height + pad_y)
    if right <= left or bottom <= top:
        return None
    window = Region(left, top, right - left, bottom - top)
    while ceil(window.width / step) * ceil(window.height / step) > MAX_DETAIL_PIXELS:
        step *= 2
    if step * 2 > min(scene.raster_scale):
        return None
    return window, step


def _detail_window(window: Region, step: int) -> Region:
    """Detail raster indices whose output coordinates cover an output window."""
    left, top = window.x // step, window.y // step
    right = -(-(window.x + window.width) // step)
    bottom = -(-(window.y + window.height) // step)
    return Region(left, top, right - left, bottom - top)


def _has_exact_cells(panel: GpuPanel, scene: GpuScene, window: Region) -> bool:
    """True when exact overview cells under an output window can reach the detector.

    Domain-edge cells often map only beyond the detector, where the viewer discards
    every sample anyway; they need no detail grid.
    """
    grid = panel.grid
    scale = scene.raster_scale
    columns = (
        floor((window.x + 0.5) / scale[0] - 0.5),
        ceil((window.x + window.width - 0.5) / scale[0] - 0.5),
    )
    rows = (
        floor((window.y + 0.5) / scale[1] - 0.5),
        ceil((window.y + window.height - 0.5) / scale[1] - 0.5),
    )
    cells_x = [(value + grid.phase[0]) // grid.spacing - grid.first_cell[0] for value in columns]
    cells_y = [(value + grid.phase[1]) // grid.spacing - grid.first_cell[1] for value in rows]
    height, width = grid.cells.shape
    x0, x1 = max(0, cells_x[0]), min(width - 1, cells_x[1])
    y0, y1 = max(0, cells_y[0]), min(height - 1, cells_y[1])
    if x1 < x0 or y1 < y0:
        return False
    slots = grid.cells[y0 : y1 + 1, x0 : x1 + 1]
    slots = slots[slots > 0]
    if not slots.size:
        return False
    source = grid.overrides[slots - 1].reshape(-1, 2).astype(np.float64)
    source = source[source[:, 0] > MISSING_LIMIT]
    # Between raster pixels the exact position moves by up to one raster pixel's spacing.
    margin = (panel.source_spacing or float(grid.spacing)) + 1.0
    width, height = panel.source_size
    return bool(
        (
            (source[:, 0] > -0.5 - margin)
            & (source[:, 0] < width - 0.5 + margin)
            & (source[:, 1] > -0.5 - margin)
            & (source[:, 1] < height - 0.5 + margin)
        ).any()
    )


def _panel_region(footprint: PixelBounds | None, step: int, window: Region) -> Region | None:
    """Detail raster indices of the window that can reach a footprint, padded by two cells."""
    if footprint is None:
        return window
    pad = 2 * DETAIL_NODE_SPACING
    left = max(window.x, floor((footprint.left + 0.5) / step - 0.5) - pad)
    top = max(window.y, floor((footprint.top + 0.5) / step - 0.5) - pad)
    right = min(window.x + window.width, ceil((footprint.right + 0.5) / step - 0.5) + pad + 1)
    bottom = min(window.y + window.height, ceil((footprint.bottom + 0.5) / step - 0.5) + pad + 1)
    if right <= left or bottom <= top:
        return None
    return Region(left, top, right - left, bottom - top)


def build_detail(
    scene: GpuScene, window: Region, step: int, context: JobContext = DEFAULT_JOB_CONTEXT
) -> GpuDetail:
    """Build detail grids over an output window for panels with exact cells there.

    Safe on a worker thread: it reads the scene and evaluates the panel geometry only.
    """
    target = scene.target
    if target is None:
        raise ValueError("The GPU scene carries no output geometry for detail grids.")
    detail_window = _detail_window(window, step)
    grids: list[PanelNodeGrid | None] = []
    for panel in scene.panels:
        context.check_cancelled()
        warp = panel.warp
        if warp is None:
            raise ValueError("A GPU scene panel carries no geometry for detail grids.")
        region = (
            _panel_region(warp.footprint, step, detail_window)
            if _has_exact_cells(panel, scene, window)
            else None
        )
        grids.append(
            None
            if region is None
            else PanelNodeGrid.build(
                target,
                warp.geometry,
                region,
                (float(step), float(step)),
                shift=warp.shift,
                spacing=DETAIL_NODE_SPACING,
            )
        )
    return GpuDetail(scene, step, detail_window, tuple(grids))
