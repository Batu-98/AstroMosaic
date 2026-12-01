"""Check the GPU viewer's detail node grids for close views (R4a), without OpenGL."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
from warp_reference import detail_scene, exact_cell_center

from astromosaic.core import Region
from astromosaic.geometry.warp import TileWarp
from astromosaic.pipeline.gpu_scene import (
    MAX_DETAIL_PIXELS,
    build_detail,
    detail_request,
)


def test_close_views_request_a_power_of_two_step() -> None:
    scene, _ = detail_scene()
    visible = Region(4000, 3000, 800, 400)
    # The overview raster covers 24 output pixels; at 20 per screen pixel it suffices.
    assert detail_request(scene, visible, 20.0) is None
    assert detail_request(replace(scene, target=None), visible, 1.0) is None
    window, step = detail_request(scene, visible, 1.0) or (None, 0)
    # A quarter of the visible size on each side keeps short pans covered.
    assert step == 1 and window == Region(3800, 2900, 1200, 600)
    assert detail_request(scene, visible, 5.0) == (Region(3800, 2900, 1200, 600), 4)
    # Near the grid edge the window is clipped, and a huge view gets a coarser step.
    assert detail_request(scene, Region(0, 0, 400, 200), 0.5) == (Region(0, 0, 500, 250), 1)
    window, step = detail_request(scene, Region(0, 0, 9600, 6400), 1.0) or (None, 0)
    assert step == 2 and window == Region(0, 0, 9600, 6400)
    assert (9600 // step) * (6400 // step) <= MAX_DETAIL_PIXELS


def test_detail_grids_replace_exact_overview_cells_only() -> None:
    scene, panel = detail_scene()
    x, y = exact_cell_center(scene)
    visible = Region(x - 160, y - 100, 320, 200)
    request = detail_request(scene, visible, 1.0)
    assert request is not None
    detail = build_detail(scene, *request)
    grid = detail.grids[0]
    assert grid is not None and detail.step == 1 and detail.nbytes > 0
    assert detail.covers(visible, 1) and not detail.covers(visible, 2)
    assert not detail.covers(Region(0, 0, 320, 200), 1)
    # At unit step the detail grid is the CPU renderer's lattice on output pixels.
    rows, columns = np.indices((visible.height, visible.width))
    sx, sy, usable = grid.evaluate(
        (columns + visible.x).ravel().astype(np.int64), (rows + visible.y).ravel().astype(np.int64)
    )
    warp = TileWarp.from_region(scene.target, visible, always=True)  # type: ignore[arg-type]
    assert warp is not None
    ex, ey, expected = warp.in_panel(panel)
    np.testing.assert_array_equal(usable, expected)
    assert expected.any()
    assert float(np.hypot(sx[usable] - ex[usable], sy[usable] - ey[usable]).max()) <= 0.02

    # Where the overview grid interpolates every cell, it stays: no detail grid is built.
    cells = scene.panels[0].grid.cells
    smooth = np.argwhere(
        np.lib.stride_tricks.sliding_window_view(cells == 0, (8, 8)).all(axis=(2, 3))
    )
    assert smooth.size
    row, column = smooth[len(smooth) // 2]
    spacing, scale = scene.panels[0].grid.spacing, scene.raster_scale
    quiet = Region(
        round(((column + 3) * spacing + 0.5) * scale[0]),
        round(((row + 3) * spacing + 0.5) * scale[1]),
        64,
        64,
    )
    assert build_detail(scene, quiet, 1).grids == (None,)
