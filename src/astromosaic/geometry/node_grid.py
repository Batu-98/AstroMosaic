"""Per-panel warp node grids packed for the GPU mosaic viewer.

The viewer interpolates the same verified Catmull-Rom node grid as the CPU renderer
(`geometry.warp.TileWarp`). Cells that failed the CPU check carry exact source
coordinates for each of their pixels in an override slot.
"""

from dataclasses import dataclass
from typing import Self

import numpy as np
from numpy.typing import NDArray

from astromosaic.core import Region
from astromosaic.geometry import PanelGeometry
from astromosaic.geometry.camera_sky import SkyGeometry
from astromosaic.geometry.warp import WARP_NODE_SPACING, WARP_TOLERANCE, TileWarp, _catmull_rom

OUTSIDE = -1
INTERPOLATED = 0
# Unmapped coordinates. Shaders compare against it because NaN tests are unreliable there.
MISSING = np.float32(-1e30)
MISSING_LIMIT = -1e29


@dataclass(frozen=True, slots=True)
class PanelNodeGrid:
    """Output raster → panel pixel mapping of one panel over one raster region.

    ``cells`` holds ``OUTSIDE``, ``INTERPOLATED`` or the 1-based override slot of a cell
    that is evaluated exactly. A raster index ``r`` lies in global cell
    ``(r + phase) // spacing``; ``nodes[j, i]`` belongs to global cell ``first_cell - 1 + i``
    in columns and ``first_cell - 1 + j`` in rows, as in `TileWarp`.
    """

    region: Region
    spacing: int
    phase: tuple[int, int]
    first_cell: tuple[int, int]
    nodes: NDArray[np.float32]  # (rows + 3, columns + 3, 2) source x, y or MISSING
    cells: NDArray[np.int32]  # (rows, columns)
    overrides: NDArray[np.float32]  # (slots, spacing, spacing, 2) source x, y or MISSING

    @classmethod
    def build(
        cls,
        target: PanelGeometry,
        geometry: SkyGeometry,
        region: Region,
        scale: tuple[float, float] = (1.0, 1.0),
        origin: tuple[int, int] = (0, 0),
        shift: tuple[float, float] = (0.0, 0.0),
        *,
        spacing: int = WARP_NODE_SPACING,
        tolerance: float = WARP_TOLERANCE,
    ) -> Self:
        warp = TileWarp.from_region(
            target, region, scale, origin, spacing=spacing, tolerance=tolerance, always=True
        )
        if warp is None:  # pragma: no cover - ``always`` builds every grid
            raise AssertionError("The node grid was not built.")
        state = warp.cells(geometry, shift)
        nodes = np.where(
            state.node_usable[..., None], np.stack((state.x, state.y), axis=-1), MISSING
        ).astype(np.float32)

        cells = np.full(state.interpolated.shape, OUTSIDE, dtype=np.int32)
        cells[state.interpolated] = INTERPOLATED
        exact = np.flatnonzero(state.touched & ~state.interpolated)
        cells.flat[exact] = np.arange(1, exact.size + 1, dtype=np.int32)

        columns, rows = warp.columns, warp.rows
        overrides = np.full((exact.size, spacing, spacing, 2), MISSING, dtype=np.float32)
        if exact.size:
            offsets = np.arange(spacing)
            cell_x = (columns.first_cell + exact % columns.cells) * spacing - columns.phase
            cell_y = (rows.first_cell + exact // columns.cells) * spacing - rows.phase
            x = np.broadcast_to(cell_x[:, None, None] + offsets[None, None, :], overrides.shape[:3])
            y = np.broadcast_to(cell_y[:, None, None] + offsets[None, :, None], overrides.shape[:3])
            inside = (
                (x >= region.x)
                & (x < region.x + region.width)
                & (y >= region.y)
                & (y < region.y + region.height)
            )
            source_x, source_y, usable = warp.exact(
                geometry, x[inside].astype(np.float64), y[inside].astype(np.float64), shift
            )
            values = np.full((source_x.size, 2), MISSING, dtype=np.float32)
            values[usable, 0], values[usable, 1] = source_x[usable], source_y[usable]
            overrides[inside] = values
        return cls(
            region,
            spacing,
            (columns.phase, rows.phase),
            (columns.first_cell, rows.first_cell),
            nodes,
            cells,
            overrides,
        )

    def evaluate(
        self, columns: NDArray[np.int64], rows: NDArray[np.int64]
    ) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.bool_]]:
        """Reference lookup for integer raster indices, mirroring the viewer shader."""
        spacing = self.spacing
        global_x, global_y = columns + self.phase[0], rows + self.phase[1]
        cell_x = global_x // spacing - self.first_cell[0]
        cell_y = global_y // spacing - self.first_cell[1]
        source = np.full((columns.size, 2), np.nan)
        height, width = self.cells.shape
        known = (cell_x >= 0) & (cell_x < width) & (cell_y >= 0) & (cell_y < height)
        state = np.full(columns.size, OUTSIDE, dtype=np.int32)
        state[known] = self.cells[cell_y[known], cell_x[known]]

        smooth = np.flatnonzero(state == INTERPOLATED)
        if smooth.size:
            wx = _catmull_rom((global_x[smooth] % spacing) / spacing)
            wy = _catmull_rom((global_y[smooth] % spacing) / spacing)
            taps = np.arange(4)
            patches = self.nodes[
                cell_y[smooth, None, None] + taps[None, :, None],
                cell_x[smooth, None, None] + taps[None, None, :],
            ].astype(np.float64)
            source[smooth] = np.einsum("nabc,na,nb->nc", patches, wy, wx)

        exact = np.flatnonzero(state > 0)
        if exact.size:
            values = self.overrides[
                state[exact] - 1, global_y[exact] % spacing, global_x[exact] % spacing
            ].astype(np.float64)
            values[values[:, 0] < MISSING_LIMIT] = np.nan
            source[exact] = values
        usable = np.isfinite(source[:, 0])
        return source[:, 0], source[:, 1], usable
