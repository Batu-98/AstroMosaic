"""Check that packed GPU node grids reproduce the CPU warp mapping."""

from __future__ import annotations

import numpy as np
import pytest
from warp_reference import _geometry, _output, _wide_sip_panel

from astromosaic.core import Region
from astromosaic.geometry import PanelGeometry, sky_output_wcs
from astromosaic.geometry.node_grid import INTERPOLATED, OUTSIDE, PanelNodeGrid
from astromosaic.geometry.warp import TileWarp


def _assert_matches_cpu(
    target: PanelGeometry,
    panel: PanelGeometry,
    region: Region,
    scale: tuple[float, float] = (1.0, 1.0),
    origin: tuple[int, int] = (0, 0),
    shift: tuple[float, float] = (0.0, 0.0),
    tolerance: float = 0.02,
) -> PanelNodeGrid:
    grid = PanelNodeGrid.build(target, panel, region, scale, origin, shift, tolerance=tolerance)
    warp = TileWarp.from_region(target, region, scale, origin, tolerance=tolerance, always=True)
    assert warp is not None
    expected_x, expected_y, expected_usable = warp.in_panel(panel, shift)
    rows, columns = np.indices((region.height, region.width))
    x, y, usable = grid.evaluate(
        (columns + region.x).ravel().astype(np.int64), (rows + region.y).ravel().astype(np.int64)
    )
    np.testing.assert_array_equal(usable, expected_usable)
    # Nodes and overrides are float32 for upload.
    np.testing.assert_allclose(x[usable], expected_x[usable], atol=2e-3, rtol=0)
    np.testing.assert_allclose(y[usable], expected_y[usable], atol=2e-3, rtol=0)
    return grid


@pytest.mark.parametrize(
    ("region", "scale", "origin"),
    [
        (Region(0, 0, 160, 107), (60.0, 59.8), (0, 0)),
        (Region(37, 21, 200, 150), (1.0, 1.0), (4003, 2995)),
    ],
)
def test_node_grid_matches_cpu_warp_on_distorted_panel(
    region: Region, scale: tuple[float, float], origin: tuple[int, int]
) -> None:
    panel = _wide_sip_panel()
    target = _output(panel, "ZEA", (9600, 6400))
    grid = _assert_matches_cpu(target, panel, region, scale, origin, shift=(0.3, -0.2))
    # At 60x reduction a 16 px cell spans about 960 source px, beyond the 0.02 px check.
    expected = 0.9 if scale == (1.0, 1.0) else 0.0
    assert (grid.cells == INTERPOLATED).mean() >= expected


def test_domain_edges_use_override_slots_and_outside_cells() -> None:
    region = Region(0, 0, 256, 256)
    target = _geometry(
        sky_output_wcs((10.0, 40.0), (256, 256), 4100.0, 0.0, region, projection="ZEA")
    )
    panel = _geometry(
        sky_output_wcs((10.0, 40.0), (256, 256), 4300.0, 31.0, region, projection="ZEA")
    )
    grid = _assert_matches_cpu(target, panel, region)
    assert (grid.cells == OUTSIDE).any()
    assert (grid.cells > 0).sum() == len(grid.overrides) > 0


def test_strict_tolerance_evaluates_every_touched_cell_exactly() -> None:
    panel = _wide_sip_panel()
    target = _output(panel, "TAN", (9600, 6400))
    grid = _assert_matches_cpu(target, panel, Region(4000, 3000, 70, 50), tolerance=-1.0)
    assert not (grid.cells == INTERPOLATED).any()
