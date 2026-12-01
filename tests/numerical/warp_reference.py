"""Shared synthetic geometry for warp, node grid and GPU compositor checks."""

from __future__ import annotations

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS
from astropy.wcs.utils import wcs_to_celestial_frame

from astromosaic.core import Region
from astromosaic.geometry import PanelGeometry, SkyProjection, sky_output_wcs
from astromosaic.geometry.node_grid import PanelNodeGrid
from astromosaic.pipeline.gpu_scene import GpuPanel, GpuScene, PanelWarp

WIDTH, HEIGHT = 6000, 4000


def _geometry(wcs: WCS) -> PanelGeometry:
    return PanelGeometry(wcs, wcs_to_celestial_frame(wcs))


def _wide_sip_panel() -> PanelGeometry:
    """A rotated 50 x 34 degree TAN-SIP field with strong third-order distortion."""
    scale = 30 / 3600
    header = fits.Header()
    header.update(
        CTYPE1="RA---TAN-SIP",
        CTYPE2="DEC--TAN-SIP",
        CRPIX1=3001.2,
        CRPIX2=2000.7,
        CRVAL1=271.3,
        CRVAL2=-24.6,
        CD1_1=-scale * 0.94,
        CD1_2=-scale * 0.34,
        CD2_1=scale * 0.34,
        CD2_2=-scale * 0.94,
        A_ORDER=3,
        B_ORDER=3,
        A_2_0=2e-6,
        A_1_1=-1.5e-6,
        A_3_0=-2.2e-9,
        A_1_2=-2.0e-9,
        B_0_2=1.8e-6,
        B_1_1=1.2e-6,
        B_0_3=-2.1e-9,
        B_2_1=-2.3e-9,
    )
    return _geometry(WCS(header))


def _output(
    panel: PanelGeometry, projection: SkyProjection, size: tuple[int, int]
) -> PanelGeometry:
    center = panel.wcs.pixel_to_world_values((WIDTH - 1) / 2, (HEIGHT - 1) / 2)
    wcs = sky_output_wcs(
        (float(center[0]), float(center[1])),
        size,
        30.0,
        17.0,
        Region(0, 0, *size),
        projection=projection,
    )
    return _geometry(wcs)


def detail_scene(levels: bool = False) -> tuple[GpuScene, PanelGeometry]:
    """The wide SIP panel on a 24x reduced ZEA overview, with exact (override) cells.

    ``levels`` gives the panel a level-16 image of ones for color renders.
    """
    panel = _wide_sip_panel()
    size, raster = (9600, 6400), (400, 267)
    target = _output(panel, "ZEA", size)
    scale = (size[0] / raster[0], size[1] / raster[1])
    grid = PanelNodeGrid.build(target, panel, Region(0, 0, *raster), scale, spacing=8)
    shape = (-(-HEIGHT // 16), -(-WIDTH // 16))
    pixels = np.ones((*shape, 3), np.float32) if levels else np.zeros((1, 1, 3), np.float32)
    valid = np.ones(pixels.shape[:2], np.bool_)
    gpu_panel = GpuPanel(pixels, valid, 16, (WIDTH, HEIGHT), grid, warp=PanelWarp(panel))
    return GpuScene(raster, size, (gpu_panel,), target), panel


def exact_cell_center(scene: GpuScene) -> tuple[int, int]:
    """Output pixel at the center of an exact cell that lies well inside the detector."""
    grid = scene.panels[0].grid
    cells = np.argwhere(grid.cells > 0)
    half = grid.spacing // 2
    raster_x = (cells[:, 1] + grid.first_cell[0]) * grid.spacing - grid.phase[0] + half
    raster_y = (cells[:, 0] + grid.first_cell[1]) * grid.spacing - grid.phase[1] + half
    x, y, usable = grid.evaluate(raster_x.astype(np.int64), raster_y.astype(np.int64))
    inside = np.flatnonzero(
        usable & (x > 400) & (x < WIDTH - 400) & (y > 400) & (y < HEIGHT - 400)
    )
    assert inside.size, "The reduced overview has no exact cells on the detector."
    chosen = inside[inside.size // 2]
    scale = scene.raster_scale
    return (
        round((raster_x[chosen] + 0.5) * scale[0] - 0.5),
        round((raster_y[chosen] + 0.5) * scale[1] - 0.5),
    )
