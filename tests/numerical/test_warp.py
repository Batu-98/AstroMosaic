"""Check the sparse warp node grid against exact per-pixel WCS evaluation."""

from __future__ import annotations

import numpy as np
import pytest
from astropy.io import fits
from astropy.wcs import WCS
from astropy.wcs.utils import wcs_to_celestial_frame

from astromosaic.core import Region
from astromosaic.geometry import PanelGeometry, SkyProjection, TileSky, sky_output_wcs
from astromosaic.geometry.warp import WARP_TOLERANCE, TileWarp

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


def _compare(
    target: PanelGeometry,
    panel: PanelGeometry,
    region: Region,
    scale: tuple[float, float] = (1.0, 1.0),
    shift: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, int, int]:
    exact_x, exact_y, exact_usable = TileSky.from_output(target, region, scale).in_panel(
        panel, shift
    )
    warp = TileWarp.from_region(target, region, scale)
    assert warp is not None
    grid_x, grid_y, grid_usable = warp.in_panel(panel, shift)
    np.testing.assert_array_equal(grid_usable, exact_usable)
    inside = exact_usable & (exact_x > -0.5) & (exact_x < WIDTH - 0.5)
    inside &= (exact_y > -0.5) & (exact_y < HEIGHT - 0.5)
    error = np.hypot(grid_x - exact_x, grid_y - exact_y)[inside]
    return float(error.max(initial=0.0)), int(inside.sum()), int((~exact_usable).sum())


@pytest.mark.parametrize("projection", ["TAN", "ZEA"])
def test_grid_matches_exact_mapping_on_distorted_wide_panel(projection: SkyProjection) -> None:
    panel = _wide_sip_panel()
    size = (9600, 6400)
    target = _output(panel, projection, size)
    worst, covered = 0.0, 0
    for y in range(0, size[1], 1100):
        for x in range(0, size[0], 1300):
            region = Region(x, y, min(128, size[0] - x), min(96, size[1] - y))
            error, inside, _ = _compare(target, panel, region, shift=(0.3, -0.2))
            worst, covered = max(worst, error), covered + inside
    assert covered > 100_000
    assert worst <= WARP_TOLERANCE


def test_reduced_preview_tile_matches_exact_mapping() -> None:
    panel = _wide_sip_panel()
    size = (9600, 6400)
    target = _output(panel, "ZEA", size)
    error, inside, _ = _compare(target, panel, Region(0, 0, 160, 107), scale=(60.0, 59.8))
    assert inside > 1000
    assert error <= WARP_TOLERANCE


def test_domain_edge_cells_fall_back_to_exact_evaluation() -> None:
    # At 30 degrees per pixel the ZEA disk edge crosses the tile.
    wcs = sky_output_wcs(
        (10.0, 40.0), (64, 64), 108_000.0, 0.0, Region(0, 0, 64, 64), projection="ZEA"
    )
    target = _geometry(wcs)
    panel_wcs = sky_output_wcs(
        (200.0, -30.0), (64, 64), 108_000.0, 31.0, Region(0, 0, 64, 64), projection="ZEA"
    )
    region = Region(0, 0, 64, 64)
    _, inside, unusable = _compare(target, _geometry(panel_wcs), region)
    assert inside and unusable


def test_unmapped_nodes_do_not_spread_into_interpolated_cells() -> None:
    # The ZEA disk (radius about 100 px) leaves the tile corners unmapped while most
    # interior cells interpolate, so a NaN node must stay local to the cells it supports.
    region = Region(0, 0, 256, 256)
    target = _geometry(
        sky_output_wcs((10.0, 40.0), (256, 256), 4100.0, 0.0, region, projection="ZEA")
    )
    panel = _geometry(
        sky_output_wcs((10.0, 40.0), (256, 256), 4300.0, 31.0, region, projection="ZEA")
    )
    error, inside, unusable = _compare(target, panel, region)
    assert inside > 20_000 and unusable > 5_000
    assert error <= WARP_TOLERANCE


def test_failed_check_and_small_tiles_use_exact_values() -> None:
    panel = _wide_sip_panel()
    target = _output(panel, "TAN", (9600, 6400))
    region = Region(4000, 3000, 64, 48)
    exact = TileSky.from_output(target, region).in_panel(panel)
    strict = TileWarp.from_region(target, region, tolerance=-1.0)
    assert strict is not None
    for grid, reference in zip(strict.in_panel(panel), exact, strict=True):
        np.testing.assert_array_equal(grid, reference)
    assert TileWarp.from_region(target, Region(0, 0, 4, 4)) is None


def test_tilings_share_nodes_and_give_identical_coordinates() -> None:
    panel = _wide_sip_panel()
    target = _output(panel, "ZEA", (9600, 6400))
    whole = Region(3000, 2000, 96, 80)
    expected = [values.reshape(80, 96) for values in _warp(target, whole).in_panel(panel)]
    for x, y, width, height in ((3000, 2000, 37, 80), (3037, 2000, 59, 29), (3037, 2029, 59, 51)):
        part = _warp(target, Region(x, y, width, height)).in_panel(panel)
        rows, columns = slice(y - 2000, y - 2000 + height), slice(x - 3000, x - 3000 + width)
        part_x, part_y, part_usable = (values.reshape(height, width) for values in part)
        # SIP inversion iterates per batch, so exact values agree to its 1e-8 px tolerance.
        np.testing.assert_array_equal(part_usable, expected[2][rows, columns])
        np.testing.assert_allclose(part_x, expected[0][rows, columns], rtol=0, atol=1e-8)
        np.testing.assert_allclose(part_y, expected[1][rows, columns], rtol=0, atol=1e-8)


def _warp(target: PanelGeometry, region: Region) -> TileWarp:
    warp = TileWarp.from_region(target, region)
    assert warp is not None
    return warp
