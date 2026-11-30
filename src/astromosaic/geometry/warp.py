"""Map output raster tiles to panel pixels from a verified sparse node grid."""

from dataclasses import dataclass
from typing import Self

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from numpy.typing import NDArray

from astromosaic.core import Region
from astromosaic.geometry import PanelGeometry, TileSky
from astromosaic.geometry.camera_sky import SkyGeometry

WARP_NODE_SPACING = 16  # raster pixels between nodes
WARP_TOLERANCE = 0.02  # source pixels at every check point
# Check points as cell fractions (column, row). The cubic error term of Catmull-Rom,
# t (1 - t) (1 - 2 t), vanishes at the cell center, so the center alone cannot detect it.
# Two quarter points with opposite row phases expose |ex| + |ey|; the center covers even terms.
_CHECKS = ((0.5, 0.5), (0.25, 0.25), (0.25, 0.75))


def _catmull_rom(t: NDArray[np.float64]) -> NDArray[np.float64]:
    t2, t3 = t * t, t * t * t
    return 0.5 * np.stack(
        (-t3 + 2 * t2 - t, 3 * t3 - 5 * t2 + 2, -3 * t3 + 4 * t2 + t, t3 - t2), axis=-1
    )


@dataclass(frozen=True, slots=True)
class _Axis:
    """One tile axis on a node lattice anchored to the whole raster.

    Nodes sit at raster indices k * spacing - phase, independent of the tile, so every
    tiling of the same raster interpolates from the same nodes and gives identical results.
    """

    scale: float
    offset: int
    spacing: int
    phase: int
    first_cell: int
    cells: int
    pixels: NDArray[np.float64]  # raster indices of the tile pixels
    cell: NDArray[np.intp]  # local cell per pixel
    # Pixels × (cells + 3) Catmull-Rom weights, four nonzero per row. A dense matrix lets
    # BLAS do the separable interpolation, which is faster than gathering and releases the GIL.
    matrix: NDArray[np.float64]

    @classmethod
    def build(cls, length: int, first: int, scale: float, offset: int, spacing: int) -> Self:
        # At unit scale anchor on output pixels, so preview windows and exports share nodes.
        phase = offset % spacing if scale == 1.0 else 0
        index = np.arange(first, first + length)
        global_cell = (index + phase) // spacing
        first_cell = int(global_cell[0])
        cells = int(global_cell[-1]) - first_cell + 1
        weights = _catmull_rom((index + phase - global_cell * spacing) / spacing)
        local = global_cell - first_cell
        matrix = np.zeros((length, cells + 3), dtype=np.float64)
        matrix[np.arange(length)[:, None], local[:, None] + np.arange(4)] = weights
        return cls(
            scale,
            offset,
            spacing,
            phase,
            first_cell,
            cells,
            index.astype(np.float64),
            local,
            matrix,
        )

    def coordinate(self, index: NDArray[np.float64]) -> NDArray[np.float64]:
        # Same raster-center convention as raster_pixels.
        return (index + 0.5) * self.scale - 0.5 + self.offset

    def lattice(self, fraction: float) -> NDArray[np.float64]:
        """Coordinates at one fractional position in each of the tile's cells."""
        cells = np.arange(self.first_cell, self.first_cell + self.cells, dtype=np.float64)
        return self.coordinate((cells + fraction) * self.spacing - self.phase)

    @property
    def nodes(self) -> NDArray[np.float64]:
        # One extra node before and two after the tile's cells give full Catmull-Rom support.
        cells = np.arange(self.first_cell - 1, self.first_cell + self.cells + 2)
        return self.coordinate((cells * self.spacing - self.phase).astype(np.float64))


def _grid(
    columns: NDArray[np.float64], rows: NDArray[np.float64]
) -> tuple[NDArray[np.float64], ...]:
    y, x = np.meshgrid(rows, columns, indexing="ij")
    return x.ravel(), y.ravel()


@dataclass(frozen=True, slots=True)
class WarpCells:
    """Exact node values and the state of every cell of one tile and panel."""

    x: NDArray[np.float64]  # (rows + 3, columns + 3) source x at each node
    y: NDArray[np.float64]
    node_usable: NDArray[np.bool_]
    interpolated: NDArray[np.bool_]  # (rows, columns): the cell passed every check
    # Any support node or check point maps into the panel. A cell without one is treated as
    # outside the panel, which holds while the panel spans more than three cells on the raster.
    touched: NDArray[np.bool_]


@dataclass(frozen=True, slots=True)
class TileWarp:
    """Output → panel coordinates for one raster tile.

    The exact mapping is evaluated on a node grid every `spacing` raster pixels and
    interpolated with separable Catmull-Rom weights. A cell is interpolated only when its
    sixteen support nodes and its check points map, and the interpolated value at each check
    point lies within `tolerance` source pixels of the exact one. Other cells are evaluated
    exactly, which keeps domain edges and strongly curved regions on the reference path.
    """

    target: PanelGeometry
    columns: _Axis
    rows: _Axis
    points: TileSky  # nodes, then each check lattice
    tolerance: float

    @classmethod
    def from_region(
        cls,
        target: PanelGeometry,
        region: Region,
        scale: tuple[float, float] = (1.0, 1.0),
        origin: tuple[int, int] = (0, 0),
        *,
        spacing: int = WARP_NODE_SPACING,
        tolerance: float = WARP_TOLERANCE,
        always: bool = False,
    ) -> Self | None:
        """Return None when exact evaluation of the tile is cheaper than the grid.

        ``always`` builds the grid regardless, as the GPU viewer needs one per panel.
        """
        if spacing < 1:
            raise ValueError("The warp node spacing must be positive.")
        columns = _Axis.build(region.width, region.x, scale[0], origin[0], spacing)
        rows = _Axis.build(region.height, region.y, scale[1], origin[1], spacing)
        cells = columns.cells * rows.cells
        if (
            not always
            and (columns.cells + 3) * (rows.cells + 3) + len(_CHECKS) * cells
            >= region.width * region.height
        ):
            return None
        # Nodes and check points share one exact evaluation to keep per-call overhead low.
        points = [_grid(columns.nodes, rows.nodes)]
        points += [_grid(columns.lattice(fx), rows.lattice(fy)) for fx, fy in _CHECKS]
        sky = TileSky.from_pixels(
            target, np.concatenate([x for x, _ in points]), np.concatenate([y for _, y in points])
        )
        return cls(target, columns, rows, sky, tolerance)

    def cells(self, geometry: SkyGeometry, shift: tuple[float, float] = (0.0, 0.0)) -> WarpCells:
        """Evaluate the nodes and check points and classify every cell."""
        rows, columns = self.rows, self.columns
        node_shape = (rows.cells + 3, columns.cells + 3)
        cell_shape = (rows.cells, columns.cells)
        nodes, cells = node_shape[0] * node_shape[1], cell_shape[0] * cell_shape[1]
        all_x, all_y, all_usable = self.points.in_panel(geometry, shift)
        grid_x, grid_y = all_x[:nodes].reshape(node_shape), all_y[:nodes].reshape(node_shape)

        node_usable = all_usable[:nodes].reshape(node_shape)
        ok = sliding_window_view(node_usable, (4, 4)).all(axis=(2, 3))
        touched = sliding_window_view(node_usable, (4, 4)).any(axis=(2, 3))
        with np.errstate(invalid="ignore"):
            for index, (fx, fy) in enumerate(_CHECKS):
                part = slice(nodes + index * cells, nodes + (index + 1) * cells)
                check_usable = all_usable[part].reshape(cell_shape)
                error = np.hypot(
                    _at_fraction(grid_x, fx, fy) - all_x[part].reshape(cell_shape),
                    _at_fraction(grid_y, fx, fy) - all_y[part].reshape(cell_shape),
                )
                ok &= check_usable & (error <= self.tolerance)
                touched |= check_usable
        return WarpCells(grid_x, grid_y, node_usable, ok, touched)

    def in_panel(
        self, geometry: SkyGeometry, shift: tuple[float, float] = (0.0, 0.0)
    ) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.bool_]]:
        rows, columns = self.rows, self.columns
        state = self.cells(geometry, shift)
        with np.errstate(invalid="ignore"):
            # Zero weights do not mask NaN in a product, so unusable nodes become zero first;
            # every cell that depends on one is evaluated exactly below.
            grid = np.where(state.node_usable, np.stack((state.x, state.y)), 0.0)
            source_x, source_y = (rows.matrix @ grid @ columns.matrix.T).reshape(2, -1)
        mapped = state.interpolated[np.ix_(rows.cell, columns.cell)].ravel()

        exact = np.flatnonzero(~mapped)
        if exact.size:
            width = columns.cell.size
            exact_x, exact_y, exact_usable = self.exact(
                geometry, columns.pixels[exact % width], rows.pixels[exact // width], shift
            )
            source_x[exact], source_y[exact], mapped[exact] = exact_x, exact_y, exact_usable
        return source_x, source_y, mapped

    def exact(
        self,
        geometry: SkyGeometry,
        columns: NDArray[np.float64],
        rows: NDArray[np.float64],
        shift: tuple[float, float] = (0.0, 0.0),
    ) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.bool_]]:
        """Evaluate raster indices exactly, without the node grid."""
        x, y = self.columns.coordinate(columns), self.rows.coordinate(rows)
        return TileSky.from_pixels(self.target, x, y).in_panel(geometry, shift)


def _at_fraction(nodes: NDArray[np.float64], fx: float, fy: float) -> NDArray[np.float64]:
    """Interpolate every cell at one fractional position."""
    wx, wy = _catmull_rom(np.array(fx)), _catmull_rom(np.array(fy))
    windows = sliding_window_view(nodes, (4, 4))
    result: NDArray[np.float64] = np.einsum("ijab,a,b->ij", windows, wy, wx)
    return result
