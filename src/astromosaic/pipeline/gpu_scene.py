"""Panel data the desktop GPU mosaic viewer draws (R4a), without Qt or OpenGL."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from astromosaic.geometry.node_grid import PanelNodeGrid
from astromosaic.photometry import PanelCorrection

# Upper bound for the level textures of one scene until page residency lands.
DEFAULT_SCENE_BYTES = 1024**3


@dataclass(frozen=True, slots=True, eq=False)
class GpuPanel:
    """One panel as the GPU compositor draws it.

    ``pixels`` and ``valid`` are one pyramid level (``factor`` source pixels per level
    pixel). ``grid`` maps raster indices of the scene to level-0 source pixels.
    """

    pixels: NDArray[np.float32]  # YX or YXC with three channels
    valid: NDArray[np.bool_]
    factor: int
    source_size: tuple[int, int]  # level-0 width, height
    grid: PanelNodeGrid
    weight: float = 1.0
    correction: PanelCorrection | None = None

    @property
    def nbytes(self) -> int:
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
    """

    raster_size: tuple[int, int]
    output_size: tuple[int, int]
    panels: tuple[GpuPanel, ...]

    @property
    def nbytes(self) -> int:
        return sum(panel.nbytes for panel in self.panels)
